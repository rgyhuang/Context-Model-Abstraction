"""Post-freeze (2026-12-08): standard compressors next to `ctc`, as a sanity reference.

The report makes no claim about compression performance, but a reader needs to
see that the test bed is an ordinary compressor. This puts `ctc` (`--reduce
none`, D = 5 and D = 4) next to bzip2, xz, gzip and PPMd on the 24 distinct
corpus files (`ptt5` is left out: it equals `pic`). It is not a method and
changes no result.

The quantity is the **whole-file** size: every compressor codes the whole file
from an empty model, and its size includes the format's header (the raw PPMd
stream has none). That is a different quantity from every other bpb in the
project, which is held-out bpb (the second half, coded by a model built from the
first half). The CSV column is therefore `whole_file_bpb`, never `heldout_bpb`.

- `ctc`: `ctc check FILE --order D --reduce none --json`, which compresses,
  decodes, compares, and checks the real size against the model's code length.
- bzip2, xz and gzip at their strongest settings through Python's `bz2`, `lzma`
  and `gzip` modules, so nothing depends on installed binaries.
- PPMd variant I through `pyppmd`, whose Ppmd8 code (Igor Pavlov's) is based
  on Dmitry Shkarin's PPMd var.I of 2002; the source names no revision. It runs
  at order 5, to match `ctc`'s primary order, with 256 MB of model memory. Every file is also compressed with 64 MB,
  and the two outputs must be identical, which shows that memory never binds.

Every reference output is decompressed and compared, and compressed twice to
check that it is deterministic. Aggregates are total bits over total bytes, text
and binary separately, as everywhere in the report.

Writes results/post_reference.csv and results/post_reference_numbers.txt (the
numbers the report quotes, computed from the CSV after it is written). Refuses a
dirty tree, as harness.m1_check does.

Usage: .venv/bin/python -m harness.reference [--allow-dirty]
"""

from __future__ import annotations

import argparse
import bz2
import csv
import ctypes
import gzip
import json
import lzma
import subprocess
import sys
import zlib
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from harness.corpus import REPO_ROOT, CorpusFile, corpus_files

CTC = REPO_ROOT / "ctc" / "target" / "release" / "ctc"
OUT = REPO_ROOT / "results" / "post_reference.csv"
NUMBERS = REPO_ROOT / "results" / "post_reference_numbers.txt"

CTC_ORDERS = (5, 4)
PPMD_ORDER = 5
PPMD_MEM = 256 << 20
PPMD_CHECK_MEM = 64 << 20  # must give identical bytes: memory is not binding
DUPLICATE = "ptt5"  # byte-identical to Calgary's pic

COLUMNS = [
    "file", "corpus", "kind", "compressor", "settings", "version", "n_bytes",
    "out_bytes", "whole_file_bpb", "roundtrip_ok", "deterministic_ok",
    "mem_not_binding", "size_ok", "git_rev",
]


# ---------------------------------------------------------------- references


def _lib_version(module_file: str, symbol: str) -> str:
    """The version string a C library reports, read through the extension that links it."""
    try:
        fn = getattr(ctypes.CDLL(module_file), symbol)
        fn.restype = ctypes.c_char_p
        return fn().decode()
    except (OSError, AttributeError):
        return "unknown"


def _bzip2_version() -> str:
    import _bz2
    return "libbz2 " + _lib_version(_bz2.__file__, "BZ2_bzlibVersion")


def _xz_version() -> str:
    import _lzma
    return "liblzma " + _lib_version(_lzma.__file__, "lzma_version_string")


def _ppmd_compress(data: bytes, mem: int = PPMD_MEM) -> bytes:
    import pyppmd
    return pyppmd.compress(data, max_order=PPMD_ORDER, mem_size=mem, variant="I")


def _ppmd_decompress(data: bytes) -> bytes:
    import pyppmd
    return pyppmd.decompress(data, max_order=PPMD_ORDER, mem_size=PPMD_MEM, variant="I")


def _ppmd_version() -> str:
    import pyppmd
    return f"pyppmd {pyppmd.__version__}"


@dataclass(frozen=True)
class Reference:
    """A standard compressor run in process."""

    name: str
    settings: str
    compress: Callable[[bytes], bytes]
    decompress: Callable[[bytes], bytes]
    version: Callable[[], str]


REFERENCES: tuple[Reference, ...] = (
    Reference("bzip2", "level 9 (bzip2 -9)",
              lambda d: bz2.compress(d, compresslevel=9), bz2.decompress, _bzip2_version),
    Reference("xz", "preset 9 | PRESET_EXTREME (xz -9e), CRC64 check",
              lambda d: lzma.compress(d, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC64,
                                      preset=9 | lzma.PRESET_EXTREME),
              lzma.decompress, _xz_version),
    Reference("gzip", "level 9, mtime 0, no file name (gzip -9 -n)",
              lambda d: gzip.compress(d, compresslevel=9, mtime=0), gzip.decompress,
              lambda: f"zlib {zlib.ZLIB_RUNTIME_VERSION}"),
    Reference("ppmd", f"variant I, order {PPMD_ORDER}, {PPMD_MEM >> 20} MB, raw stream with end mark",
              _ppmd_compress, _ppmd_decompress, _ppmd_version),
)
REFERENCE_NAMES = tuple(r.name for r in REFERENCES)
CTC_NAMES = tuple(f"ctc_d{d}" for d in CTC_ORDERS)
COMPRESSORS = CTC_NAMES + REFERENCE_NAMES  # the column order of the numbers file


def _bpb(out_bytes: int, n_bytes: int) -> float:
    return 8 * out_bytes / n_bytes if n_bytes else float("nan")


def measure_reference(ref: Reference, data: bytes) -> dict:
    """One row's measured fields: size, bpb and the checks, for one input."""
    out = ref.compress(data)
    row = {
        "compressor": ref.name, "settings": ref.settings, "version": ref.version(),
        "n_bytes": len(data), "out_bytes": len(out), "whole_file_bpb": _bpb(len(out), len(data)),
        "roundtrip_ok": ref.decompress(out) == data,
        "deterministic_ok": ref.compress(data) == out,
        "mem_not_binding": "", "size_ok": "",
    }
    if ref.name == "ppmd":
        row["mem_not_binding"] = _ppmd_compress(data, PPMD_CHECK_MEM) == out
    return row


def measure_ctc(path: str, order: int) -> dict:
    """`ctc check` on one file: the real compressed size, with its round trip and size checks."""
    r = subprocess.run([str(CTC), "check", path, "--order", str(order), "--reduce", "none",
                        "--json"], cwd=REPO_ROOT, capture_output=True, text=True)
    # `check` exits nonzero when a check fails but still prints its JSON.
    if not r.stdout.strip():
        raise RuntimeError(f"ctc check {path} --order {order} failed: {r.stderr.strip()}")
    c = json.loads(r.stdout)
    return {
        "compressor": f"ctc_d{order}", "settings": f"--order {order} --reduce none",
        "version": f"ctc {c['git_rev']}", "n_bytes": c["n_bytes"], "out_bytes": c["real_bytes"],
        "whole_file_bpb": _bpb(c["real_bytes"], c["n_bytes"]),
        "roundtrip_ok": c["roundtrip_ok"], "deterministic_ok": "", "mem_not_binding": "",
        "size_ok": c["size_ok"], "git_rev": c["git_rev"],
    }


def reference_files() -> list[CorpusFile]:
    """The 24 distinct corpus files: all 25 but `ptt5`."""
    return [f for f in corpus_files() if f.name != DUPLICATE]


# ---------------------------------------------------------------- aggregation


def _true(v) -> bool:
    return v is True or v == "True"


def aggregate(rows: Iterable[Mapping]) -> dict[tuple[str, str], dict]:
    """Total bits over total bytes per (compressor, kind), as the report aggregates.

    Rows may come from the CSV (strings) or from the runner (numbers).
    """
    acc: dict[tuple[str, str], dict] = {}
    for r in rows:
        a = acc.setdefault((r["compressor"], r["kind"]), {"files": set(), "n_bytes": 0, "out_bytes": 0})
        if r["file"] in a["files"]:
            raise ValueError(f"{r['file']} appears twice for {r['compressor']}")
        a["files"].add(r["file"])
        a["n_bytes"] += int(r["n_bytes"])
        a["out_bytes"] += int(r["out_bytes"])
    return {k: {"n_files": len(a["files"]), "n_bytes": a["n_bytes"], "out_bytes": a["out_bytes"],
                "bpb": _bpb(a["out_bytes"], a["n_bytes"])} for k, a in acc.items()}


def smaller_counts(rows: Iterable[Mapping], base: str) -> dict[tuple[str, str], tuple[int, int]]:
    """For each other compressor and kind: (files where `base` is strictly smaller, files)."""
    rows = list(rows)
    size = {(r["compressor"], r["file"]): int(r["out_bytes"]) for r in rows}
    kind = {r["file"]: r["kind"] for r in rows}
    out: dict[tuple[str, str], tuple[int, int]] = {}
    for comp in sorted({r["compressor"] for r in rows} - {base}):
        for k in sorted(set(kind.values())):
            files = sorted(f for f in kind if kind[f] == k and (comp, f) in size and (base, f) in size)
            out[(comp, k)] = (sum(size[(base, f)] < size[(comp, f)] for f in files), len(files))
    return out


def numbers_text(rows: list[Mapping], source: str) -> str:
    """The numbers the report quotes, from the CSV's rows."""
    agg = aggregate(rows)
    revs = sorted({r["git_rev"] for r in rows})
    comps = [c for c in COMPRESSORS if any(r["compressor"] == c for r in rows)]
    lines = [
        "Post-freeze (2026-12-08): a sanity reference for the test bed, not a result.",
        f"Written by harness.reference from {source} (git_rev {', '.join(revs)}).",
        "WHOLE-FILE bits per byte: compressed size x 8 / file size, each format's header included.",
        "This is NOT held-out bpb; no other number in the report is on this scale.",
        "Aggregates are total bits over total bytes; ptt5 is left out (it equals pic).",
        "",
    ]
    for kind in ("text", "binary"):
        cells = [agg[(c, kind)] for c in comps if (c, kind) in agg]
        if not cells:
            continue
        lines.append(f"whole-file bpb, {kind} ({cells[0]['n_files']} files, {cells[0]['n_bytes']:,} bytes)")
        for c in comps:
            if (c, kind) in agg:
                a = agg[(c, kind)]
                lines.append(f"  {c:<8} {a['bpb']:.3f}   ({a['out_bytes']:,} bytes out)")
        lines.append("")
    for base in [c for c in CTC_NAMES if c in comps]:
        lines.append(f"files where {base} is smaller than the other compressor")
        for (comp, kind), (k, n) in smaller_counts(rows, base).items():
            lines.append(f"  vs {comp:<8} {kind:<6} {k} of {n}")
        lines.append("")
    rt = sum(_true(r["roundtrip_ok"]) for r in rows)
    det = [r for r in rows if r["deterministic_ok"] != ""]
    mem = [r for r in rows if r["mem_not_binding"] != ""]
    size = [r for r in rows if r["size_ok"] != ""]
    lines += [
        "checks",
        f"  round trip ok        {rt} of {len(rows)} rows",
        f"  same bytes twice     {sum(_true(r['deterministic_ok']) for r in det)} of {len(det)} reference rows",
        f"  PPMd memory unbound  {sum(_true(r['mem_not_binding']) for r in mem)} of {len(mem)} PPMd rows"
        f" (same bytes at {PPMD_CHECK_MEM >> 20} MB as at {PPMD_MEM >> 20} MB)",
        f"  ctc size check ok    {sum(_true(r['size_ok']) for r in size)} of {len(size)} ctc rows",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- runner


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--allow-dirty", action="store_true",
                    help="run on uncommitted code (rows are then marked -dirty)")
    args = ap.parse_args()
    subprocess.run(["cargo", "build", "--release", "--quiet", "--manifest-path",
                    str(REPO_ROOT / "ctc" / "Cargo.toml")], check=True)
    dirty = bool(_git("status", "--porcelain", "--", "ctc", "harness", "scripts", "configs"))
    if dirty and not args.allow_dirty:
        print("reference: working tree has uncommitted changes; commit first", file=sys.stderr)
        return 1
    try:
        import pyppmd  # noqa: F401
    except ImportError:
        print("reference: pyppmd is missing; install harness/requirements.txt", file=sys.stderr)
        return 1
    head = _git("rev-parse", "--short=12", "HEAD")
    rev = head + ("-dirty" if dirty else "")
    files = reference_files()

    # ctc in parallel subprocesses; the references one at a time in process
    # (xz -9e alone needs about 700 MB, and the machine is shared).
    with ThreadPoolExecutor(max_workers=4) as pool:
        ctc_rows = list(pool.map(lambda j: measure_ctc(j[0].relpath, j[1]),
                                 [(f, d) for f in files for d in CTC_ORDERS]))
    if not dirty and {r["git_rev"] for r in ctc_rows} != {head}:
        print(f"reference: binary reports {sorted({r['git_rev'] for r in ctc_rows})}, HEAD is {head}",
              file=sys.stderr)
        return 1
    by_file = {}
    for f, r in zip([f for f in files for _ in CTC_ORDERS], ctc_rows):
        by_file.setdefault(f.name, []).append(r)

    rows = []
    for f in files:
        data = f.path().read_bytes()
        file_rows = by_file[f.name] + [dict(measure_reference(ref, data), git_rev=rev)
                                       for ref in REFERENCES]
        for r in file_rows:
            rows.append({"file": f.name, "corpus": f.corpus, "kind": f.kind, **r})
        print(f"reference: {f.name:<13} " + "  ".join(
            f"{r['compressor']} {r['whole_file_bpb']:.3f}" for r in file_rows), flush=True)

    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    with open(OUT, newline="") as fh:
        written = list(csv.DictReader(fh))
    NUMBERS.write_text(numbers_text(written, str(OUT.relative_to(REPO_ROOT))))

    bad = [r for r in written if not (
        _true(r["roundtrip_ok"])
        and r["deterministic_ok"] in ("", "True")
        and r["mem_not_binding"] in ("", "True")
        and r["size_ok"] in ("", "True"))]
    print(f"reference: wrote {len(written)} rows to {OUT.relative_to(REPO_ROOT)} and "
          f"{NUMBERS.relative_to(REPO_ROOT)}; {len(bad)} failed a check")
    for r in bad:
        print(f"  FAILED {r['file']} {r['compressor']}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
