"""M1 check: round trip and size check on all 25 corpus files.

For each file, each order D in (4, 5) and each spec (`none` and `depth:0..D-1`)
this runs `ctc check` (compress, decompress, byte compare, real size vs ideal
length, two-sided) and `ctc eval --split 0.5` (heldout_bpb), and writes
results/m1_check.csv. Both orders are recorded because CLAUDE.md pre-registers
D = 5 (primary) and D = 4 (secondary) for the grid.

Refuses to run on a dirty tree, so every row's git_rev names committed code.

Usage: .venv/bin/python -m harness.m1_check [--allow-dirty]
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from harness.corpus import REPO_ROOT, corpus_files

CTC = REPO_ROOT / "ctc" / "target" / "release" / "ctc"
OUT = REPO_ROOT / "results" / "m1_check.csv"
ORDERS = (4, 5)


def specs(order: int) -> list[str]:
    return ["none"] + [f"depth:{d}" for d in range(order)]


COLUMNS = [
    "file", "corpus", "kind", "order", "reduce", "n_bytes", "real_bytes",
    "ideal_bits", "quant_bits", "n_below_floor", "ideal_bpb", "quant_bpb",
    "real_bpb", "real_minus_ideal_pct", "real_minus_quant_pct", "heldout_bpb",
    "split", "roundtrip_ok", "size_ok", "coder_ok", "seed", "git_rev", "runtime_s",
]


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


def _ctc(*args: str) -> dict:
    r = subprocess.run([str(CTC), *args], cwd=REPO_ROOT, capture_output=True, text=True)
    # `check` exits nonzero when a check fails but still prints its JSON.
    if not r.stdout.strip():
        raise RuntimeError(f"ctc {' '.join(args)} failed: {r.stderr.strip()}")
    return json.loads(r.stdout)


def run_one(f, order: int, spec: str) -> dict:
    rel = f.relpath
    c = _ctc("check", rel, "--order", str(order), "--reduce", spec, "--json")
    e = _ctc("eval", rel, "--order", str(order), "--split", "0.5", "--reduce", spec,
             "--seed", "0", "--json")
    row = {k: c.get(k) for k in COLUMNS if k in c}
    row.update(file=f.name, corpus=f.corpus, kind=f.kind, heldout_bpb=e["heldout_bpb"],
               split=e["split"], seed=e["seed"])
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--allow-dirty", action="store_true",
                    help="run on uncommitted code (rows are then marked -dirty)")
    args = ap.parse_args()
    subprocess.run(["cargo", "build", "--release", "--quiet", "--manifest-path",
                    str(REPO_ROOT / "ctc" / "Cargo.toml")], check=True)
    # Modified or untracked files in anything that produces the numbers.
    dirty = bool(_git("status", "--porcelain", "--", "ctc", "harness", "scripts", "configs"))
    if dirty and not args.allow_dirty:
        print("m1_check: working tree has uncommitted changes; commit first", file=sys.stderr)
        return 1
    files = corpus_files()
    jobs = [(f, o, s) for f in files for o in ORDERS for s in specs(o)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(lambda j: run_one(*j), jobs))
    head = _git("rev-parse", "--short=12", "HEAD")
    revs = {r["git_rev"] for r in rows}
    if not dirty and revs != {head}:
        print(f"m1_check: binary reports {revs}, HEAD is {head}", file=sys.stderr)
        return 1
    if dirty:  # ctc marks only its own crate dirty; mark an edited harness or config too
        for r in rows:
            r["git_rev"] = r["git_rev"].removesuffix("-dirty") + "-dirty"
    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if not (r["roundtrip_ok"] and r["size_ok"] and r["coder_ok"])]
    print(f"m1_check: wrote {len(rows)} rows to {OUT.relative_to(REPO_ROOT)}; "
          f"{len(bad)} failed")
    for r in bad:
        print(f"  FAILED {r['file']} D={r['order']} {r['reduce']}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
