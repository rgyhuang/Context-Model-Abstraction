"""harness.post_freeze: the equal-memory gap, and one full run on the committed CSVs."""

import sys

import numpy as np
import pandas as pd
import pytest

from harness import post_freeze as PF
from harness.slides import RESULTS


def test_gap_to_interpolates_in_memory_and_is_nan_outside_pruning():
    prune = pd.DataFrame({"mem_mb": [12.0, 10.0, 14.0], "heldout_bpb": [2.0, 2.2, 1.9]})
    t = pd.DataFrame({"mem_mb": [11.0, 13.0, 9.0, 15.0], "heldout_bpb": [2.2, 2.0, 2.5, 1.0]})
    gap = PF.gap_to(prune, t)
    assert gap[:2] == pytest.approx([2.2 - 2.1, 2.0 - 1.95])
    assert np.isnan(gap[2]) and np.isnan(gap[3])


def test_paired_gaps_compare_each_file_with_pruning_at_its_own_memory():
    def row(file, series, point, mem, bpb):
        return {"file": file, "kind": "text", "series": series, "point": point, "memory_bytes": mem, "heldout_bpb": bpb}

    files = pd.DataFrame([
        row("a", "prune-greedy", "0.5", 100, 2.0), row("a", "prune-greedy", "0.25", 200, 1.8),
        row("a", "g", "0.5", 150, 2.0), row("a", "g", "1.0", 150, 1.7),
        row("b", "prune-greedy", "0.5", 10, 3.0), row("b", "prune-greedy", "0.25", 20, 2.0),
        row("b", "g", "0.5", 30, 1.5), row("b", "g", "1.0", 12, 3.0),
    ])
    g = PF.paired_gaps(files, "g", "0.5")
    assert g["file"].tolist() == ["a", "b"]
    assert g["gap"].tolist() == pytest.approx([2.0 - 1.9, 1.5 - 2.0])  # b is past pruning's last point: held flat
    assert g["outside"].tolist() == [False, True]
    assert PF.paired_gaps(files, "g", "1.0")["gap"].tolist() == pytest.approx([1.7 - 1.9, 3.0 - 2.8])
    with pytest.raises(ValueError):
        PF.paired_gaps(files, "g", "2.0")


def test_paired_summary_counts_and_tests():
    p = PF.paired_summary(np.full(18, 0.03) + np.arange(18) * 1e-3)
    assert (p["n"], p["behind"]) == (18, 18)
    assert p["sign_p"] == pytest.approx(2 / 2 ** 18) and p["wilcoxon_p"] == pytest.approx(2 / 2 ** 18)
    assert p["mean"] == pytest.approx(0.0385) and p["median"] == pytest.approx(0.0385)
    q = PF.paired_summary(np.array([0.1, -0.1, 0.2, -0.2, 0.0]))
    assert (q["n"], q["behind"]) == (5, 2) and q["sign_p"] == pytest.approx(1.0)


@pytest.mark.skipif(not all((RESULTS / f"{n}.csv").is_file() for n in
                            ("post_parent_d5", "post_parent_d4", "post_recall_d5", "post_recall_d4",
                             "m3_d5", "m3_d4", "m4_fine_d5", "m4_fine_d4")),
                    reason="results CSVs absent")
def test_full_run_writes_the_figure_and_numbers(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["post_freeze", "--out", str(tmp_path)])
    assert PF.main() == 0
    text = (tmp_path / "numbers.txt").read_text()
    for fig in ("parent_text", "recall_text", "memory_breakdown_text"):
        assert (tmp_path / f"{fig}.png").is_file() and (tmp_path / f"{fig}.csv").is_file()
    assert text.count("are identical in heldout_bpb") == 4
    assert "no-gain stop" in text
    assert text.count("Paired per-file tests") == 2
    assert "D=5 text: all points +0.928 over 91, +0.932 over 88 without +grow" in text
    assert "kennedy.xls D=5, k-means L=1, k asked: tables built" in text and ", 1188: 575;" in text
    assert "pairwise/adaptive α=0.00390625 L=2 at k=0.5 n_distinct: 2.286 at 13.62 MB" in text
    assert "kmeans/l2 L=1 at k=0.5 n_distinct: 2.088 at 13.94 MB" in text
    assert "agglomerative/hindsight L=1 at k=0.03125 n_distinct: 2.284" in text
    paired = pd.read_csv(tmp_path / "paired_per_file.csv")
    assert len(paired) == 2 * len(PF.PAIRED) * 24 and set(paired["order"]) == {4, 5}
