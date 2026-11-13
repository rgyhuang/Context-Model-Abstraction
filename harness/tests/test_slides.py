"""Slide figures: the aggregation they share with harness.plot, and one end-to-end run."""

from pathlib import Path

import pandas as pd
import pytest

from harness import slides

ROOT = Path(__file__).resolve().parents[2]
NEEDED = ["m3_d5", "m3_d4", "m3_d5_wb", "m3_d4_wb", "m3_d5_dist", "m4_dist_d5", "m4_dist_d4",
          "m4_fine_d5", "m4_fine_d4", "m4_mem_d5", "m4_mem_d4", "m4_kennedy"]
have_results = all((ROOT / "results" / f"{n}.csv").is_file() for n in NEEDED)
needs_results = pytest.mark.skipif(not have_results, reason="results CSVs not present")


def test_numbers_render_sections_in_order():
    n = slides.Numbers()
    n.section("First")
    n.add("a = 1")
    n.section("Second")
    n.add("b = 2")
    text = n.render()
    assert text.index("First") < text.index("a = 1") < text.index("Second") < text.index("b = 2")


@needs_results
def test_summary_is_the_committed_aggregate():
    """Slides aggregate exactly as harness.plot did for the committed tables."""
    s = slides.summary("m3_d5")
    old = pd.read_csv(ROOT / "results" / "plots" / "m3_d5_agg.csv", dtype={"point": str})
    m = s.merge(old, on=["kind", "series", "point"], suffixes=("", "_old"))
    assert len(m) == len(old) == len(s)
    assert (m["heldout_bpb"] - m["heldout_bpb_old"]).abs().max() < 1e-12
    assert (m["memory_bytes"] - m["memory_bytes_old"]).abs().max() < 1e-6


@needs_results
def test_memory_variants_change_memory_and_not_bits():
    base = slides.summary("m4_mem_d5", variant="default")
    for tag, _ in slides.MEM_VARIANTS[1:]:
        v = slides.summary("m4_mem_d5", variant=tag)
        m = base.merge(v, on=["kind", "series", "point"], suffixes=("", "_v"))
        assert len(m) == len(base)
        assert (m["heldout_bpb"] - m["heldout_bpb_v"]).abs().max() == 0
        assert (m["memory_bytes"] != m["memory_bytes_v"]).any(), tag
    # The default variant repeats the M3 grid's numbers for the rows they share.
    m3 = slides.summary("m3_d5")
    both = base.merge(m3, on=["kind", "series", "point"], suffixes=("", "_m3"))
    seed_free = both[both["n_seeds_m3"] == 1]
    assert len(seed_free) > 50
    assert (seed_free["heldout_bpb"] - seed_free["heldout_bpb_m3"]).abs().max() < 1e-12
    assert (seed_free["memory_bytes"] - seed_free["memory_bytes_m3"]).abs().max() < 1e-6


@needs_results
def test_grouping_curve_joins_the_two_grids_without_repeats():
    for order in (5, 4):
        g = slides.grouping_curve(order, "text")
        assert g["n_groups"].is_unique and g["memory_bytes"].is_monotonic_increasing
        assert set(g["source"]) == {f"m3_d{order}", f"m4_fine_d{order}"}


@needs_results
def test_every_figure_and_the_numbers_file_are_written(tmp_path, monkeypatch):
    if not (ROOT / "work" / "grid" / "m3_d5" / "counts" / "book1_D1_s0.5.tsv").is_file():
        pytest.skip("order-1 counts of book1 not cached")
    monkeypatch.setattr("sys.argv", ["slides", "--out", str(tmp_path)])
    assert slides.main() == 0
    pngs = sorted(p.stem for p in tmp_path.glob("*.png"))
    assert {"rq1_text", "rq1_blind_sharing", "learner_before_after", "rq2_distances", "byte_tree_book1",
            "hindsight_vs_heldout", "rq3_per_file", "kennedy_sweep", "binary_per_file", "memory_sensitivity",
            "memory_breakdown"} <= set(pngs)
    for name in pngs:  # each figure has its table
        assert len(pd.read_csv(tmp_path / f"{name}.csv")) > 0, name
    text = (tmp_path / "numbers.txt").read_text()
    assert "RQ1" in text and "kennedy.xls" in text and ".csv @ " in text
