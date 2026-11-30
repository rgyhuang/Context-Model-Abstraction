"""harness.anatomy and `ctc eval --costs-out`."""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
from pathlib import Path

import numpy as np
import pytest
import scipy.sparse as sp

from harness import anatomy
from harness.counts import Counts

ROOT = Path(__file__).resolve().parents[2]
BINARY = ROOT / "ctc" / "target" / "release" / "ctc"


def cell(rtype: int, row: int, col: int, value: int = 0) -> bytes:
    return struct.pack("<HHHH", rtype, 9, row, col) + b"\x00\x03\x03" + struct.pack("<H", value)


def test_parse_biff2_labels_cells_other_records_and_a_trailing_header():
    data = (struct.pack("<HH", 0x0009, 4) + b"\x02\x00\x10\x00"
            + cell(0x0002, 7, 1, 513) + cell(0x0005, 7, 2) + b"\x0a\x00\x00")
    lay = anatomy.parse_biff2(data)
    assert lay.cells == [(8, 7, 1), (21, 7, 2)]
    assert list(lay.record[:8]) == ["other"] * 8
    assert list(lay.field[:8]) == ["type"] * 2 + ["length"] * 2 + ["data"] * 4
    assert list(lay.record[8:21]) == ["INTEGER"] * 13
    assert list(lay.field[8:21]) == list(anatomy.CELL_FIELDS)
    assert data[8 + anatomy.COLUMN_OFFSET] == 1
    assert list(lay.record[21:34]) == ["BOOLERR"] * 13
    assert list(lay.record[34:]) == ["none"] * 3 and list(lay.field[34:]) == ["trailing"] * 3
    assert set(lay.row[:8]) == {-1} and set(lay.row[8:34]) == {7} and set(lay.row[34:]) == {-1}


def test_a_truncated_cell_is_labelled_but_not_listed():
    data = cell(0x0005, 1, 0) + cell(0x0005, 1, 1)[:9]
    lay = anatomy.parse_biff2(data)
    assert lay.cells == [(0, 1, 0)]
    assert list(lay.field[13:]) == list(anatomy.CELL_FIELDS[:9])


def test_column_roles_and_aliased_suffix_columns():
    data = b"".join(cell(0x0005, 3, c) for c in range(4))
    lay = anatomy.parse_biff2(data)
    order, split = 3, 26  # the split falls after the second cell's column byte
    roles = anatomy.column_role_counts(data, lay, order, split)
    ctx = data[6 - order:6]  # length and row: the same before every column byte of row 3
    assert roles == {ctx: 2}
    pos, seen = anatomy.suffix_columns(data, lay, order, split, {ctx})
    assert pos.tolist() == [32, 45] and seen.tolist() == [True, True]
    pos, seen = anatomy.suffix_columns(data, lay, order, split, set())
    assert seen.tolist() == [False, False]


def test_first_half_occurrences_name_the_following_field_and_row():
    # Row 9's length-and-row bytes followed by column 5 read like row 5's column context.
    data = cell(0x0005, 9, 5) + cell(0x0005, 5, 0) + cell(0x0005, 5, 1)
    lay = anatomy.parse_biff2(data)
    order = 5
    alias = data[13 + 1:13 + 6]  # the context of row 5's first column byte
    assert data[3:8] == alias  # the same five bytes inside row 9's record
    occ = anatomy.first_half_occurrences(data, lay, order, 26, [alias])
    assert occ[alias] == {("format", 9): 1, ("column_lo", 5): 1}
    lines = anatomy.describe_occurrences(occ)
    assert lines[0] == "1 context(s) followed in the first half by: 1 x column_lo, 1 x format"
    assert lines[1] == "rows of those first-half occurrences: column_lo in rows [5]; format in rows [9]"


def test_alias_table_pools_the_right_members():
    contexts = [b"aa", b"ba", b"ca", b"da"]
    rows = [[(0, 1)], [(0, 2), (1, 1)], [(5, 3)], [(7, 1), (8, 1)]]
    m = sp.lil_matrix((4, 256), dtype=np.int64)
    for i, syms in enumerate(rows):
        for x, n in syms:
            m[i, x] = n
    c = Counts(contexts, m.tocsr())
    labels = np.array([0, 0, 1, 0])
    s = anatomy.alias_table(c, labels, [b"aa", b"ca", b"da"], {b"ba": 3, b"zz": 9})
    assert s.label == 0 and math.isclose(s.aliased_in_table, 2 / 3)
    assert (s.members, s.counts, s.distinct, s.escape) == (3, 6, 4, 5)
    assert math.isclose(s.top_share, 3 / 6)
    assert (s.column_counts, s.column_contexts) == (3, 1)


def test_sweep_runs_merge_consecutive_identical_tables():
    base = {"aliased_in_table": 1.0, "members": 5, "counts": 9, "distinct": 2, "top_share": 0.5,
            "column_counts": 4, "column_contexts": 1}
    sweep = [dict(base, k=10, n_groups=10, heldout_bpb_m4="2.0"),
             dict(base, k=20, n_groups=20, heldout_bpb_m4="1.9"),
             dict(base, k=30, n_groups=30, heldout_bpb_m4="1.8", members=6)]
    out = anatomy.sweep_runs(sweep)
    assert len(out) == 2
    assert out[0].startswith("k 10-20 (10-20 tables), bpb 1.900-2.000")
    assert out[1].startswith("k 30-30")


@pytest.fixture(scope="module")
def ctc():
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
    subprocess.run([cargo, "build", "--release", "--manifest-path", str(ROOT / "ctc" / "Cargo.toml")],
                   check=True, capture_output=True)
    return BINARY


@pytest.mark.parametrize("spec", ["none", "none-frozen", "prune-count:2", "hash:16", "depth:1"])
def test_costs_out_adds_up_and_reads_back(ctc, tmp_path, spec):
    data = b"".join(cell(0x0005 if c % 3 else 0x0002, r, c, r * c)
                    for r in range(6) for c in range(20))
    f = tmp_path / "cells.bin"
    f.write_bytes(data)
    out = tmp_path / "costs.tsv"
    order = 3
    j = json.loads(subprocess.run(
        [str(ctc), "eval", str(f), "--order", str(order), "--reduce", spec, "--json",
         "--costs-out", str(out)], check=True, capture_output=True, text=True).stdout)
    bits, top = anatomy.read_costs(out)
    split = j["split_pos"]
    assert len(bits) == len(data) == j["n_bytes"]
    assert math.isclose(math.fsum(bits[:split]), j["prefix_bits"], rel_tol=1e-12)
    assert math.isclose(math.fsum(bits[split:]), j["suffix_bits"], rel_tol=1e-12)
    assert set(top) <= {"absent", "own", "group", "slot"}
    assert set(top[:order]) == {"absent"}
    assert np.all(bits > 0) and np.all(bits <= 16)
    if spec == "depth:1":
        assert set(top) == {"absent"}
    elif spec.startswith("hash"):
        assert "slot" in set(top[split:])
    else:
        assert "own" in set(top[split:])


def test_read_costs_refuses_another_format(tmp_path):
    p = tmp_path / "x.tsv"
    p.write_text("bits\n1.0\n")
    with pytest.raises(ValueError, match="unexpected header"):
        anatomy.read_costs(p)
