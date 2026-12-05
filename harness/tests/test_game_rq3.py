"""harness.game_rq3: the plan, the derived columns, and a small run through the report."""

import csv

import pytest

from harness import game_rq3 as G

SMALL = G.Config(sizes=(3,), samples=(10, 100), seeds=(0, 1), iter_true=60, iter_sampled=40, iter_check=60,
                 check_samples=100)


def test_plan_counts_for_the_registered_protocol():
    jobs = G.plan(G.Config())
    by = {}
    for j in jobs:
        by[(j.ranks, j.kind)] = by.get((j.ranks, j.kind), 0) + 1
    # 3 ranks: 5 abstractions, every pairing. 8 ranks: 9 abstractions, each against itself and against FULL.
    assert by == {(3, "true"): 25, (3, "sampled"): 5 * 9 * 20, (3, "check"): 5 * 20,
                  (8, "true"): 9 + 16, (8, "sampled"): 9 * 9 * 20, (8, "check"): 9 * 20}
    assert all(j.abs_p0 == j.abs_p1 for j in jobs if j.kind != "true")
    assert {j.iterations for j in jobs if j.kind == "sampled"} == {2000}
    assert jobs == G.plan(G.Config())


def test_abstractions_and_chains():
    three, eight = G.abstractions(3), G.abstractions(8)
    assert list(three) == ["FULL", "J.Q.K", "JQ.K", "J.QK", "JQK"]
    assert list(eight) == ["FULL"] + [f"k={k}" for k in range(8, 0, -1)]
    assert [eight[n][0].infosets for n in eight] == [984] + [33 * k for k in range(8, 0, -1)]
    assert eight["k=4"][1] == "0,1.2,3.4,5.6,7"
    assert G.chains(3) == [["FULL", "J.Q.K", "JQ.K", "JQK"], ["FULL", "J.Q.K", "J.QK", "JQK"]]
    assert G.chains(8) == [["FULL", "k=8", "k=4", "k=2", "k=1"]]
    pairs = G.refinement_pairs(3)
    assert ("FULL", "JQK") in pairs and ("JQ.K", "J.QK") not in pairs and ("JQK", "FULL") not in pairs
    assert len(pairs) == 9  # FULL over 4, J.Q.K over 3, the two halves over JQK


def test_finish_derives_the_seat_exploitabilities():
    rows = [{"ranks": 3, "kind": "true", "abs_p0": "FULL", "abs_p1": "FULL", "br_p0": -0.08, "br_p1": 0.09},
            {"ranks": 3, "kind": "sampled", "abs_p0": "JQK", "abs_p1": "JQK", "br_p0": 0.3, "br_p1": 0.5}]
    out = G.finish(rows, "abc")
    assert out[0]["game_value"] == out[1]["game_value"] == pytest.approx(-0.085)
    assert out[1]["eps_p0"] == pytest.approx(0.5 - 0.085) and out[1]["eps_p1"] == pytest.approx(0.3 + 0.085)
    assert out[1]["exploitability"] == pytest.approx(0.5 * (out[1]["eps_p0"] + out[1]["eps_p1"]))
    assert out[0]["eps_p0"] == pytest.approx(out[0]["eps_p1"]) and out[1]["git_rev"] == "abc"


def test_a_small_run_and_its_report(tmp_path):
    path = tmp_path / "game.csv"
    assert G.run(SMALL, path, jobs=1, git_rev="test") == 0
    with open(path) as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 25 + 5 * 2 * 2 + 5 * 2 and list(rows[0]) == G.COLUMNS
    for r in rows:
        assert float(r["br_p0"]) + float(r["br_p1"]) >= -1e-12  # nobody is exploited for less than nothing
        assert float(r["exploitability"]) == pytest.approx(0.5 * (float(r["eps_p0"]) + float(r["eps_p1"])))
    # Same seed, same deals: a rerun reproduces every number.
    again = tmp_path / "again.csv"
    G.run(SMALL, again, jobs=1, git_rev="test")
    with open(again) as f:
        for a, b in zip(rows, csv.DictReader(f)):
            assert {k: v for k, v in a.items() if k != "runtime_s"} == {k: v for k, v in b.items() if k != "runtime_s"}

    out = tmp_path / "report"
    assert G.report(path, out) == 0
    text = (out / "numbers.txt").read_text()
    assert "Waugh et al. (2009), Table 1" in text and "P3 and P4" in text and "game.csv @ test" in text
    for name in ("game_samples.png", "game_samples.csv", "game_sizes.png", "game_sizes.csv", "waugh_table1.csv"):
        assert (out / name).stat().st_size > 0
