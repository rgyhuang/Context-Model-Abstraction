"""Calibration of the adaptive merge cost against the real model (M2).

The adaptive cost is the counterpart of Kroer & Sandholm's bound-minimizing
distance: the predicted change in code length if two contexts merge. It uses
the Dirichlet-multinomial code length (Forchhammer & Wu 2007), which ignores
Witten-Bell's back-off to the parent, so it needs checking before RQ3 relies on
it. This is the check CLAUDE.md asks for: on about 100 context pairs from a real
file, compare the proxy with the exact Witten-Bell bits gained or lost on the
prefix when only that pair shares a table from the first byte (`ctc eval
--apply-at-start` with a two-line group file).

Pairs are drawn the way agglomerative clustering forms candidates: two contexts
with the same most frequent next byte. The stratum "all" samples such pairs
uniformly, which is mostly contexts seen once. The stratum "decisions" keeps only
pairs a clustering actually has to decide: both contexts seen at least 3 times,
with different distributions (so the lossless pre-pass would not merge them).

Writes results/m2_calibration.csv (one row per pair) and
results/m2_calibration_summary.csv (rank correlation per stratum, file, order
and cost).
Refuses to run on a dirty tree.

Usage: .venv/bin/python -m harness.calibrate [--allow-dirty]
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy import stats

from harness.corpus import FILES, REPO_ROOT
from harness.counts import load_counts, write_groups
from harness.distances import MergeCost

CTC = REPO_ROOT / "ctc" / "target" / "release" / "ctc"
OUT = REPO_ROOT / "results" / "m2_calibration.csv"
SUMMARY = REPO_ROOT / "results" / "m2_calibration_summary.csv"
FILE_NAMES = ("paper2", "progc", "obj2")
ORDERS = (5, 4)
N_PAIRS = 100
SEED = 0
SPLIT = 0.5
ALPHAS = (0.5, 1 / 16, 1 / 256)
STRATA = {"all": (1, False), "decisions": (3, True)}


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def _ctc(*args: str) -> dict:
    r = subprocess.run([str(CTC), *args], cwd=REPO_ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ctc {' '.join(args)} failed: {r.stderr.strip()}")
    return json.loads(r.stdout)


def sample_pairs(
    A: np.ndarray, n_pairs: int, rng: np.random.Generator, min_count: int, distinct: bool
) -> list[tuple[int, int]]:
    """Pairs with the same most frequent next byte, without repeats.

    Only contexts seen at least ``min_count`` times qualify. With ``distinct``,
    pairs with identical distributions are skipped.
    """
    top = A.argmax(axis=1)
    totals = A.sum(axis=1)
    ok = np.flatnonzero(totals >= min_count)
    cells = {int(b): ok[top[ok] == b] for b in np.unique(top[ok])}
    usable = np.concatenate([c for c in cells.values() if c.size >= 2] or [np.array([], dtype=int)])
    usable.sort()
    seen: set[tuple[int, int]] = set()
    pairs: list[tuple[int, int]] = []
    tries = 0
    while usable.size and len(pairs) < n_pairs and tries < 200 * n_pairs:
        tries += 1
        a = int(usable[rng.integers(usable.size)])
        cell = cells[int(top[a])]
        b = int(cell[rng.integers(cell.size)])
        pair = (min(a, b), max(a, b))
        if a == b or pair in seen:
            continue
        if distinct and (A[a] * totals[b] == A[b] * totals[a]).all():
            continue
        seen.add(pair)
        pairs.append(pair)
    return pairs


def evaluate_pair(rel: str, order: int, ctx_a: bytes, ctx_b: bytes, tmp: Path, tag: str) -> float:
    """Prefix bits when only this pair shares one table from the first byte."""
    path = tmp / f"pair_{tag}.tsv"
    write_groups(path, [ctx_a, ctx_b], [0, 0])
    j = _ctc(
        "eval", rel, "--order", str(order), "--split", str(SPLIT),
        "--reduce", f"group:{path}+grow", "--apply-at-start", "--json",
    )
    return float(j["prefix_bits"])


def run_file(f, order: int, tmp: Path) -> tuple[list[dict], str]:
    base = _ctc("eval", f.relpath, "--order", str(order), "--split", str(SPLIT), "--reduce", "none", "--json")
    tsv = tmp / f"{f.name}_{order}.tsv"
    subprocess.run(
        [str(CTC), "counts", f.relpath, "--order", str(order), "--split", str(SPLIT), "-o", str(tsv)],
        cwd=REPO_ROOT, check=True, capture_output=True,
    )
    c = load_counts(tsv)
    A = c.counts.toarray()
    strata = []
    for si, (name, (min_count, distinct)) in enumerate(sorted(STRATA.items())):
        # Seed from the file name's bytes: several corpus files share a name length.
        rng = np.random.default_rng([SEED, order, si, *f.name.encode()])
        strata += [(name, p) for p in sample_pairs(A, N_PAIRS, rng, min_count, distinct)]
    costs = {a: MergeCost("adaptive", a) for a in ALPHAS}
    hindsight = MergeCost("hindsight")

    def one(ip: tuple[int, tuple[str, tuple[int, int]]]) -> dict:
        i, (stratum, (a, b)) = ip
        row = {
            "file": f.name, "kind": f.kind, "order": order, "split": SPLIT,
            "stratum": stratum, "pair": i,
            "ctx_a": c.contexts[a].hex(), "ctx_b": c.contexts[b].hex(),
            "n_a": int(A[a].sum()), "n_b": int(A[b].sum()),
            "cost_hindsight": hindsight.pair(A[a], A[b]),
        }
        for alpha, cost in costs.items():
            row[f"cost_adaptive_{alpha:g}"] = cost.pair(A[a], A[b])
        bits = evaluate_pair(f.relpath, order, c.contexts[a], c.contexts[b], tmp, f"{f.name}_{order}_{i}")
        row["wb_delta_bits"] = bits - float(base["prefix_bits"])
        row["seed"] = SEED
        row["git_rev"] = base["git_rev"]
        return row

    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(one, enumerate(strata)))
    return rows, base["git_rev"]


def summarize(rows: list[dict]) -> list[dict]:
    """Spearman rank correlation of each proxy with the true change in bits."""
    out = []
    keys = sorted({(r["stratum"], r["file"], r["kind"], r["order"]) for r in rows})
    cost_cols = ["cost_hindsight"] + [f"cost_adaptive_{a:g}" for a in ALPHAS]
    for stratum, name, kind, order in keys:
        sel = [r for r in rows if (r["stratum"], r["file"], r["kind"], r["order"]) == (stratum, name, kind, order)]
        delta = np.array([r["wb_delta_bits"] for r in sel], float)
        for col in cost_cols:
            x = np.array([r[col] for r in sel], float)
            rho = stats.spearmanr(x, delta).statistic
            out.append({
                "stratum": stratum, "file": name, "kind": kind, "order": order,
                "cost": col, "n_pairs": len(sel),
                "spearman": float(rho),
                "sign_agreement": float(np.mean((x < 0) == (delta < 0))),
                "mean_proxy_bits": float(x.mean()),
                "mean_wb_delta_bits": float(delta.mean()),
                "frac_wb_delta_negative": float(np.mean(delta < 0)),
                "git_rev": sel[0]["git_rev"],
            })
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--allow-dirty", action="store_true")
    args = ap.parse_args()
    subprocess.run(
        ["cargo", "build", "--release", "--quiet", "--manifest-path", str(REPO_ROOT / "ctc" / "Cargo.toml")],
        check=True,
    )
    dirty = bool(_git("status", "--porcelain", "--", "ctc", "harness", "scripts", "configs"))
    if dirty and not args.allow_dirty:
        print("calibrate: working tree has uncommitted changes; commit first", file=sys.stderr)
        return 1
    by_name = {f.name: f for f in FILES}
    rows: list[dict] = []
    with tempfile.TemporaryDirectory() as td:
        for name in FILE_NAMES:
            for order in ORDERS:
                got, rev = run_file(by_name[name], order, Path(td))
                head = _git("rev-parse", "--short=12", "HEAD")
                if not dirty and rev != head:
                    print(f"calibrate: binary reports {rev}, HEAD is {head}", file=sys.stderr)
                    return 1
                rows.extend(got)
                print(f"calibrate: {name} D={order}: {len(got)} pairs", flush=True)
    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    summary = summarize(rows)
    with open(SUMMARY, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summary[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(summary)
    for s in summary:
        print(f"{s['stratum']:9s} {s['file']:8s} D={s['order']} {s['cost']:26s} n={s['n_pairs']:3d} rho={s['spearman']:+.3f} sign={s['sign_agreement']:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
