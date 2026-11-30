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
