"""Where grouping's lead on kennedy.xls comes from (post-freeze, 2026-11-30).

kennedy.xls is the one file where grouping clearly beats pruning (results.md,
RQ1). This script takes that result apart byte by byte, in the spirit of
Johanson et al. (2013): judge an abstraction by how it plays in the real game
(here the second half of the file), not by a proxy computed on the first half.

The file is an old Excel (BIFF2) record stream, almost entirely 13-byte cell
records (INTEGER and BOOLERR): type, length, row, column, format, value,
stored row by row. `parse_biff2` labels every byte with its record and field.
Then, for each order D in (5, 4) and each method's best point in the
committed `results/m4_kennedy.csv`, it runs `ctc eval --costs-out` and sums
the second half's bits by field.

The groupings are rebuilt from `ctc counts` with the same code and settings
the grid used, and the script stops unless each one gives the committed
`heldout_bpb` exactly. If the grid's cached group file is still in
`work/grid/m4_kennedy/groups/`, it must also be byte-identical.

The column byte gets its own breakdown. Its order-D context holds the row
number, and within a row every column occurs once, so a table for one row
learns exactly what will not come next. A second-half column byte whose
context the first half saw elsewhere (an "aliased" context) can share a table
through a grouping. `sweep` follows that table across the agglomerative k
sweep. "Column counts" are the first-half occurrences of a table's members
that preceded a column byte.

Writes results/post_kennedy_fields.csv, post_kennedy_columns.csv,
post_kennedy_sweep.csv and post_kennedy_numbers.txt.

Usage: .venv/bin/python -m harness.anatomy [--allow-dirty]
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import math
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from harness import clustering as cl
from harness.corpus import REPO_ROOT
from harness.counts import Counts, load_counts, write_groups

CTC = REPO_ROOT / "ctc" / "target" / "release" / "ctc"
FILE = REPO_ROOT / "data" / "canterbury" / "kennedy.xls"
SWEEP_CSV = REPO_ROOT / "results" / "m4_kennedy.csv"
GRID_GROUPS = REPO_ROOT / "work" / "grid" / "m4_kennedy" / "groups"
WORK = REPO_ROOT / "work" / "anatomy"
OUT = REPO_ROOT / "results"
ORDERS = (5, 4)
SPLIT = 0.5
NO_ALPHA = 0.5  # the grid's placeholder for non-adaptive costs (grid.NO_ALPHA)

CELL_TYPES = {0x0002: "INTEGER", 0x0005: "BOOLERR"}
CELL_LENGTH = 9
CELL_FIELDS = ("type", "type", "length", "length", "row", "row", "column_lo", "column_hi",
               "format", "format", "format", "value", "value")
COLUMN_OFFSET = CELL_FIELDS.index("column_lo")

# Each method's best point in m4_kennedy.csv: (label, filter on the CSV row).
METHODS = (
    ("grouping", {"method": "group", "clustering": "agglomerative", "distance": "hindsight",
                  "bucket_L": "1"}),
    ("pre-pass L=1", {"method": "lossless", "bucket_L": "1"}),
    ("pruning", {"method": "prune-greedy"}),
    ("frozen", {"method": "none-frozen"}),
    ("full", {"method": "none"}),
)


@dataclass
class Layout:
    """Per-byte labels of a BIFF2 record stream."""

    record: np.ndarray  # record name per byte: INTEGER, BOOLERR, other, or none
    field: np.ndarray  # field name per byte
    cells: list[tuple[int, int, int]]  # (record start, row, column) of each complete cell
    row: np.ndarray  # row number per byte of a complete cell record, -1 elsewhere


def parse_biff2(data: bytes) -> Layout:
    """Label each byte with its record and field.

    A BIFF2 record is a 2-byte type, a 2-byte length and that many bytes of
    data. INTEGER (0x0002) and BOOLERR (0x0005) cells with 9 data bytes get
    the fields of `CELL_FIELDS`; any other record is type, length and data.
    Bytes after the last complete header are record "none", field "trailing".
    """
    n = len(data)
    record = np.full(n, "none", dtype=object)
    field = np.full(n, "trailing", dtype=object)
    cells: list[tuple[int, int, int]] = []
    rows = np.full(n, -1, dtype=np.int64)
    pos = 0
    while pos + 4 <= n:
        rtype, length = struct.unpack_from("<HH", data, pos)
        end = min(pos + 4 + length, n)
        if rtype in CELL_TYPES and length == CELL_LENGTH:
            record[pos:end] = CELL_TYPES[rtype]
            field[pos:end] = CELL_FIELDS[: end - pos]
            if end - pos == 4 + length:
                row, col = struct.unpack_from("<HH", data, pos + 4)
                cells.append((pos, row, col))
                rows[pos:end] = row
        else:
            record[pos:end] = "other"
            field[pos:pos + 2] = "type"
            field[pos + 2:pos + 4] = "length"
            field[pos + 4:end] = "data"
        pos += 4 + length
    return Layout(record, field, cells, rows)


def column_role_counts(data: bytes, layout: Layout, order: int, split_pos: int) -> dict[bytes, int]:
    """How often each order-D context preceded a column byte in the first half."""
    out: collections.Counter[bytes] = collections.Counter()
    for start, _, _ in layout.cells:
        i = start + COLUMN_OFFSET
        if order <= i < split_pos:
            out[data[i - order:i]] += 1
    return dict(out)


def suffix_columns(data: bytes, layout: Layout, order: int, split_pos: int,
                   prefix: set[bytes]) -> tuple[np.ndarray, np.ndarray]:
    """Second-half column-byte positions, and whether the first half saw each one's context."""
    pos = np.array([s + COLUMN_OFFSET for s, _, _ in layout.cells if s + COLUMN_OFFSET >= split_pos],
                   dtype=np.int64)
    seen = np.array([data[i - order:i] in prefix for i in pos], dtype=bool)
    return pos, seen


def first_half_occurrences(data: bytes, layout: Layout, order: int, split_pos: int,
                           contexts: list[bytes]) -> dict[bytes, collections.Counter]:
    """For each context, the (field, row) of the byte that followed it, over the first half."""
    want = set(contexts)
    out: dict[bytes, collections.Counter] = {x: collections.Counter() for x in contexts}
    for i in range(order, split_pos):
        ctx = data[i - order:i]
        if ctx in want:
            out[ctx][(str(layout.field[i]), int(layout.row[i]))] += 1
    return out


def describe_occurrences(occ: dict[bytes, collections.Counter]) -> list[str]:
    """Group contexts by the fields that followed them in the first half."""
    kinds: collections.Counter[tuple] = collections.Counter()
    for ctx in sorted(occ):
        fields = collections.Counter()
        for (fld, _), k in occ[ctx].items():
            fields[fld] += k
        kinds[tuple(sorted(fields.items()))] += 1
    out = []
    for kind, n in sorted(kinds.items(), key=lambda e: (-e[1], e[0])):
        desc = ", ".join(f"{k} x {fld}" for fld, k in kind)
        out.append(f"{n} context(s) followed in the first half by: {desc}")
    all_rows = collections.Counter()
    for ctx in occ:
        for (fld, row), k in occ[ctx].items():
            all_rows[(fld, row)] += k
    by_field: dict[str, set[int]] = collections.defaultdict(set)
    for fld, row in all_rows:
        by_field[fld].add(row)
    out.append("rows of those first-half occurrences: " + "; ".join(
        f"{fld} in rows {sorted(r)}" for fld, r in sorted(by_field.items())))
    return out


@dataclass
class TableStats:
    label: int  # the table holding most aliased contexts
    aliased_in_table: float  # share of the distinct aliased contexts that it holds
    members: int
    counts: int  # N_g at the split
    distinct: int
    top_share: float  # share of its most common next byte
    escape: int  # e_g = sum of the members' distinct counts
    column_counts: int  # first-half counts of its members that preceded a column byte
    column_contexts: int  # members that preceded a column byte in the first half


def alias_table(c: Counts, labels: np.ndarray, aliased_ctx: list[bytes],
                column_roles: dict[bytes, int]) -> TableStats:
    """The shared table that serves most aliased second-half column bytes."""
    index = {ctx: i for i, ctx in enumerate(c.contexts)}
    rows = np.array([index[x] for x in aliased_ctx], dtype=np.int64)
    by_label = collections.Counter(labels[rows].tolist())
    label, served = min(by_label.items(), key=lambda e: (-e[1], e[0]))
    members = np.flatnonzero(labels == label)
    pooled = np.asarray(c.counts[members].sum(axis=0)).ravel()
    return TableStats(
        label=int(label),
        aliased_in_table=served / len(rows),
        members=int(members.size),
        counts=int(pooled.sum()),
        distinct=int((pooled > 0).sum()),
        top_share=float(pooled.max() / pooled.sum()),
        escape=int(c.distinct()[members].sum()),
        column_counts=int(sum(column_roles.get(c.contexts[i], 0) for i in members)),
        column_contexts=int(sum(c.contexts[i] in column_roles for i in members)),
    )


def read_costs(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """`ctc eval --costs-out`: (bits per byte, order-D use per byte)."""
    with open(path) as f:
        header = f.readline().rstrip("\n")
        if header != "bits\ttop":
            raise ValueError(f"{path}: unexpected header {header!r}")
        bits, top = [], []
        for line in f:
            b, t = line.rstrip("\n").split("\t")
            bits.append(float(b))
            top.append(t)
    return np.array(bits), np.array(top, dtype=object)


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


def _ctc(*args: str) -> dict:
    r = subprocess.run([str(CTC), *args], cwd=REPO_ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ctc {' '.join(args)} failed: {r.stderr.strip()[:500]}")
    return json.loads(r.stdout) if r.stdout.strip() else {}


def best_rows(order: int) -> dict[str, dict]:
    """Each method's best committed row at this order (lowest heldout_bpb, then lowest k)."""
    with open(SWEEP_CSV) as f:
        rows = [r for r in csv.DictReader(f) if int(r["order"]) == order]
    out = {}
    for label, want in METHODS:
        match = [r for r in rows if all(r[k] == v for k, v in want.items())]
        if not match:
            raise RuntimeError(f"no {label} row at D={order} in {SWEEP_CSV}")
        out[label] = min(match, key=lambda r: (float(r["heldout_bpb"]), int(r["k"])))
    return out


def sweep_rows(order: int) -> list[dict]:
    with open(SWEEP_CSV) as f:
        rows = [r for r in csv.DictReader(f) if int(r["order"]) == order]
    want = METHODS[0][1]
    return sorted((r for r in rows if all(r[k] == v for k, v in want.items())),
                  key=lambda r: int(r["k"]))


def _check_cache(path: Path, name: str) -> str:
    cached = GRID_GROUPS / name
    if not cached.is_file():
        return "absent"
    if cached.read_bytes() != path.read_bytes():
        raise RuntimeError(f"{path} differs from the grid's {cached}")
    return "identical"


def run_order(data: bytes, layout: Layout, order: int, head: str, strict: bool) -> dict:
    """Everything for one order: per-byte costs, field sums, the k sweep.

    With ``strict`` (a clean tree), the binary's git_rev must equal ``head``.
    """
    n = len(data)
    sp = math.floor(SPLIT * n)
    WORK.mkdir(parents=True, exist_ok=True)
    counts_path = WORK / f"kennedy.xls_D{order}_s{SPLIT}.tsv"
    _ctc("counts", str(FILE), "--order", str(order), "--split", str(SPLIT), "-o", str(counts_path))
    c = load_counts(counts_path)
    prefix = set(c.contexts)
    roles = column_role_counts(data, layout, order, sp)
    col_pos, col_seen = suffix_columns(data, layout, order, sp, prefix)
    aliased_ctx = sorted({data[i - order:i] for i in col_pos[col_seen]})

    # The groupings, rebuilt as the grid built them.
    buckets = cl.bucket_ids(c.contexts, 1)
    points = cl.lossless_prepass(c.counts, buckets)
    tree = cl.agglomerate(points, "hindsight", NO_ALPHA, seed=0)
    tag = f"kennedy.xls_D{order}_s{SPLIT}"
    caches = []

    def group_file(name: str, labels: np.ndarray) -> Path:
        p = WORK / name
        write_groups(p, c.contexts, labels)
        caches.append(_check_cache(p, name))
        return p

    sweep = []
    for r in sweep_rows(order):
        k = int(r["k"])
        labels = tree.labels(k)[points.members]
        group_file(f"{tag}_agglomerative_hindsight_L1_k{k}_seed0.tsv", labels)
        s = alias_table(c, labels, aliased_ctx, roles)
        sweep.append({"order": order, "k": k, "n_groups": int(r["n_groups"]),
                      "heldout_bpb_m4": r["heldout_bpb"], **vars(s), "git_rev": head})
    pre = points.members.copy()
    pre_path = group_file(f"{tag}_lossless_none_L1_k0_seed0.tsv", pre)
    s = alias_table(c, pre, aliased_ctx, roles)
    sweep.append({"order": order, "k": 0, "n_groups": int(pre.max()) + 1, "heldout_bpb_m4": "",
                  **vars(s), "git_rev": head})

    # Per-byte costs of each method's best point.
    costs = {}
    for label, row in best_rows(order).items():
        spec = row["spec"]
        if spec.startswith("group:"):
            spec = "group:" + str(WORK / Path(spec.split(":", 1)[1]).name)
            if label == "pre-pass L=1" and Path(spec[6:]) != pre_path:
                raise RuntimeError(f"unexpected pre-pass file {spec}")
        out = WORK / f"costs_D{order}_{label.replace(' ', '_').replace('=', '')}.tsv"
        j = _ctc("eval", str(FILE), "--order", str(order), "--split", str(SPLIT), "--reduce", spec,
                 "--json", "--costs-out", str(out))
        if not math.isclose(j["heldout_bpb"], float(row["heldout_bpb"]), rel_tol=1e-12):
            raise RuntimeError(f"{label} D={order}: {j['heldout_bpb']} != committed {row['heldout_bpb']}")
        if strict and j["git_rev"] != head:
            raise RuntimeError(f"binary reports {j['git_rev']}, HEAD is {head}")
        bits, top = read_costs(out)
        if len(bits) != n or not math.isclose(math.fsum(bits[sp:]), j["suffix_bits"], rel_tol=1e-9):
            raise RuntimeError(f"{out} does not add up to suffix_bits")
        costs[label] = (row["spec"], bits, top)

    fields = []
    keys = list(zip(layout.record[sp:], layout.field[sp:]))
    groups: dict[tuple[str, str], list[int]] = collections.defaultdict(list)
    for i, key in enumerate(keys):
        groups[key].append(sp + i)
    for label, (spec, bits, _) in costs.items():
        for (rec, fld) in sorted(groups):
            idx = np.array(groups[(rec, fld)])
            fields.append({"order": order, "method": label, "spec": spec, "record": rec, "field": fld,
                           "n_bytes": idx.size, "bits": math.fsum(bits[idx]), "git_rev": head})

    columns = []
    other = np.setdiff1d(np.arange(sp, n), col_pos)
    for label, (spec, bits, top) in costs.items():
        for part, idx in (("column_lo, context seen in the first half", col_pos[col_seen]),
                          ("column_lo, context new", col_pos[~col_seen]),
                          ("every other second-half byte", other)):
            uses = collections.Counter(top[idx].tolist())
            columns.append({"order": order, "method": label, "spec": spec, "part": part,
                            "n_bytes": idx.size, "bits": math.fsum(bits[idx]),
                            "top_group": uses["group"], "top_own": uses["own"],
                            "top_absent": uses["absent"], "git_rev": head})
    return {"sp": sp, "roles": roles, "sweep": sweep, "fields": fields, "columns": columns, "costs": costs,
            "col_pos": col_pos, "col_seen": col_seen, "aliased_ctx": aliased_ctx,
            "caches": collections.Counter(caches), "prefix": prefix,
            "first_half": first_half_occurrences(data, layout, order, sp, aliased_ctx)}


def _write_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _entropy_bits(values: list[int]) -> float:
    cnt = collections.Counter(values)
    total = sum(cnt.values())
    return -sum(v / total * math.log2(v / total) for v in cnt.values())


def sweep_runs(sweep: list[dict]) -> list[str]:
    """Consecutive k whose aliased-column table is the same, one line per run."""
    key = ("aliased_in_table", "members", "counts", "distinct", "column_counts", "column_contexts")
    runs: list[list[dict]] = []
    for w in sweep:
        if runs and all(runs[-1][-1][f] == w[f] for f in key):
            runs[-1].append(w)
        else:
            runs.append([w])
    out = []
    for run in runs:
        a, b = run[0], run[-1]
        bpb = [float(w["heldout_bpb_m4"]) for w in run]
        out.append(f"k {a['k']}-{b['k']} ({a['n_groups']}-{b['n_groups']} tables), bpb {min(bpb):.3f}-{max(bpb):.3f}: "
                   f"{a['aliased_in_table']:.0%} of the aliased contexts in one table of {a['members']:,} contexts, "
                   f"N_g {a['counts']:,}, {a['distinct']} distinct, top byte {a['top_share']:.1%}, "
                   f"column counts {a['column_counts']:,} from {a['column_contexts']} column contexts")
    return out


def numbers(data: bytes, layout: Layout, results: dict[int, dict], head: str) -> list[str]:
    n = len(data)
    sp = results[ORDERS[0]]["sp"]
    cell_bytes = int(sum((layout.record == name).sum() for name in CELL_TYPES.values()))
    cells = layout.cells
    steps = collections.Counter((b[2] - a[2], b[1] - a[1]) for a, b in zip(cells, cells[1:]))
    pre_rows = {r for s, r, _ in cells if s + COLUMN_OFFSET < sp}
    suf = [(s, r, col) for s, r, col in cells if s + COLUMN_OFFSET >= sp]
    lines = [
        f"Written by harness.anatomy at {head}. bpb = bits per byte of the second half;",
        "bytes = bits / 8. Every method is its best point in results/m4_kennedy.csv",
        "(70fe5c1cd666), reproduced exactly; per-byte costs from ctc eval --costs-out.",
        "",
        "The file",
        "--------",
        f"{n:,} bytes; {len(cells):,} cell records cover {cell_bytes / n:.1%} of them",
        f"rows {min(r for _, r, _ in cells)}-{max(r for _, r, _ in cells)}; first half rows "
        f"{min(pre_rows)}-{max(pre_rows)}, second half rows {min(r for _, r, _ in suf)}-"
        f"{max(r for _, r, _ in suf)}; columns 0-{max(col for *_, col in cells)}",
        f"consecutive cells one column apart in the same row: {steps[(1, 0)] / (len(cells) - 1):.1%}",
        f"second-half column_lo bytes: {len(suf):,}; their empirical entropy (order 0, "
        f"in hindsight on the second half itself): {_entropy_bits([col & 0xFF for *_, col in suf]):.2f} bits",
    ]
    for order in ORDERS:
        r = results[order]
        bits = {k: v[1] for k, v in r["costs"].items()}
        seen, pos = r["col_seen"], r["col_pos"]
        ali = pos[seen]
        rest = np.setdiff1d(np.arange(sp, n), ali)
        lead = (math.fsum(bits["pruning"][sp:]) - math.fsum(bits["grouping"][sp:])) / 8
        gain = (math.fsum(bits["pruning"][ali]) - math.fsum(bits["grouping"][ali])) / 8
        best = next(s for s in r["sweep"] if s["k"] == int(best_rows(order)["grouping"]["k"]))
        lines += [
            "",
            f"D={order}",
            "-----",
            "best points: " + ", ".join(f"{k} {v[0]}" for k, v in r["costs"].items()),
            "bpb: " + ", ".join(f"{k} {bits[k][sp:].mean():.4f}" for k in bits),
            f"grouping's lead over pruning on the second half: {lead:,.0f} bytes",
            f"second-half column_lo bytes whose context the first half saw: {ali.size:,} "
            f"({ali.size / (n - sp):.1%} of the second half), {len(r['aliased_ctx'])} distinct contexts",
            f"  on them pruning minus grouping: {gain:,.0f} bytes; on every other byte: {lead - gain:,.0f} bytes",
            "  bits per byte on them: " + ", ".join(f"{k} {bits[k][ali].mean():.2f}" for k in bits),
            "  bits per byte on every other second-half byte: "
            + ", ".join(f"{k} {bits[k][rest].mean():.4f}" for k in bits),
            "  second-half column_lo bytes with a new context, bits per byte: "
            + ", ".join(f"{k} {bits[k][pos[~seen]].mean():.2f}" for k in bits),
            f"first-half column bytes: {sum(r['roles'].values()):,}, after {len(r['roles'])} distinct contexts",
            f"the table serving them at the best k ({best['k']}): {best['aliased_in_table']:.0%} of those contexts, "
            f"{best['members']:,} contexts, N_g {best['counts']:,}, {best['distinct']} distinct next bytes, "
            f"top byte {best['top_share']:.1%}, escape {best['escape']:,}, column counts {best['column_counts']:,} "
            f"from {best['column_contexts']} column contexts",
        ]
        lines.append("the aliased contexts, by what followed them in the first half:")
        lines += [f"  {x}" for x in describe_occurrences(r["first_half"])]
        lines.append("the table serving them along the k sweep (runs of k with the same table):")
        lines += [f"  {x}" for x in sweep_runs([w for w in r["sweep"] if w["k"]])]
        pre = r["sweep"][-1]
        lines.append(
            f"the pre-pass L=1 table serving them: {pre['aliased_in_table']:.0%} of the aliased contexts, {pre['members']:,} "
            f"contexts, N_g {pre['counts']:,}, {pre['distinct']} distinct, column counts {pre['column_counts']:,}")
        lines.append("group files against the grid's cache: " + ", ".join(
            f"{k} {v}" for k, v in sorted(r["caches"].items())))
    return lines


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--allow-dirty", action="store_true")
    args = ap.parse_args()
    dirty = bool(_git("status", "--porcelain", "--", "ctc", "harness", "scripts", "configs"))
    if dirty and not args.allow_dirty:
        print("anatomy: the tree is dirty; commit first (or --allow-dirty for a dry run)", file=sys.stderr)
        return 1
    head = _git("rev-parse", "--short=12", "HEAD") + ("-dirty" if dirty else "")
    data = FILE.read_bytes()
    layout = parse_biff2(data)
    results = {order: run_order(data, layout, order, head, strict=not dirty) for order in ORDERS}
    stem = "post_kennedy" if not dirty else "dryrun_kennedy"
    out = OUT if not dirty else WORK
    _write_csv(out / f"{stem}_fields.csv", [x for o in ORDERS for x in results[o]["fields"]])
    _write_csv(out / f"{stem}_columns.csv", [x for o in ORDERS for x in results[o]["columns"]])
    _write_csv(out / f"{stem}_sweep.csv", [x for o in ORDERS for x in results[o]["sweep"]])
    (out / f"{stem}_numbers.txt").write_text("\n".join(numbers(data, layout, results, head)) + "\n")
    print(f"anatomy: wrote {out}/{stem}_*")
    return 0


if __name__ == "__main__":
    sys.exit(main())
