"""Grid runner: config loading, job expansion, CSV round trip (no ctc runs)."""

import csv
from pathlib import Path

import pytest

from harness import grid
from harness.corpus import FILES

ROOT = Path(__file__).resolve().parents[2]


def test_load_smoke_plan():
    plan = grid.load_plan(ROOT / "configs" / "smoke.toml")
    assert plan.name == "smoke"
    assert [f.name for f in plan.files] == ["progc", "obj1"]
    assert plan.orders == [5] and plan.seeds == [0, 1]
    assert plan.fractions == [0.25, 0.0625]


def test_main_configs_parse_and_cover_the_corpus():
    for name in ("m3_d5", "m3_d4", "m3_d5_dist"):
        plan = grid.load_plan(ROOT / "configs" / f"{name}.toml")
        assert len(plan.files) == len(FILES) == 25
        assert plan.split == 0.5


def test_frac_to_k():
    assert grid.frac_to_k(1000, 0.5) == 500
    assert grid.frac_to_k(10, 0.015625) == 1  # never below 1
    assert grid.frac_to_k(7, 0.5) == 4  # round half up


def test_expand_jobs_keys_are_unique_and_sized_right():
    plan = grid.load_plan(ROOT / "configs" / "smoke.toml")
    f = plan.files[0]
    jobs = grid.expand_jobs(plan, f, 5, n_ctx=1000, n_distinct=200)
    keys = [j.key() for j in jobs]
    assert len(keys) == len(set(keys))
    by_method = {}
    for j in jobs:
        by_method.setdefault((j.method, j.clustering, j.distance), []).append(j)
    # depth values >= order are dropped; prune-greedy's k is the number dropped.
    assert sorted(j.k for j in by_method[("depth", "", "")]) == [2, 4]
    greedy = by_method[("prune-greedy", "", "")]
    assert sorted(j.k for j in greedy) == [750, 938] and all(j.k_of == "n_ctx" for j in greedy)
    # random runs every seed; grouping sizes are fractions of n_distinct.
    assert sorted((j.k, j.seed) for j in by_method[("random", "", "")]) == [(62, 0), (62, 1), (250, 0), (250, 1)]
    kl = by_method[("group", "kmeans", "kl")]
    assert sorted((j.k, j.seed) for j in kl) == [(12, 0), (12, 1), (50, 0), (50, 1)]
    assert all(j.k_of == "n_distinct" for j in kl)
    # agglomerative/adaptive gets the no-gain stop per alpha; +grow no-gain only.
    adapt = by_method[("group", "agglomerative", "adaptive")]
    assert sorted((j.alpha, j.k) for j in adapt) == [(0.00390625, 0), (0.5, 0)]
    grown = by_method[("group+grow", "agglomerative", "adaptive")]
    assert [(j.alpha, j.k, j.grow) for j in grown] == [(0.00390625, 0, True)]
    # pairwise honours its own seeds override.
    assert [j.seed for j in by_method[("group", "pairwise", "adaptive")]] == [0, 0]


def test_spec_strings(tmp_path):
    plan = grid.load_plan(ROOT / "configs" / "smoke.toml")
    f = plan.files[0]
    jobs = {(j.method, j.clustering, j.k, j.seed, j.grow): j
            for j in grid.expand_jobs(plan, f, 5, n_ctx=1000, n_distinct=200)}
    assert grid.spec_of(jobs[("none", "", 0, 0, False)], tmp_path) == "none"
    assert grid.spec_of(jobs[("prune-greedy", "", 750, 0, False)], tmp_path) == "prune-greedy:750"
    assert grid.spec_of(jobs[("random", "", 62, 1, False)], tmp_path) == "random:62"
    g = grid.spec_of(jobs[("group+grow", "agglomerative", 0, 0, True)], tmp_path)
    assert g.startswith("group:") and g.endswith("_a0.00390625_k0_seed0.tsv+grow")
    assert grid.spec_of(jobs[("lossless", "lossless", 0, 0, False)], tmp_path).endswith("_lossless_none_L0_k0_seed0.tsv")


def test_csv_round_trip_keeps_keys(tmp_path):
    plan = grid.load_plan(ROOT / "configs" / "smoke.toml")
    jobs = grid.expand_jobs(plan, plan.files[0], 5, n_ctx=1000, n_distinct=200)
    rows = []
    for j in jobs:
        r = {c: "" for c in grid.COLUMNS}
        r.update(file=j.file, order=j.order, split=j.split, method=j.method, distance=j.distance,
                 clustering=j.clustering, bucket_L=j.bucket_L, k=j.k, seed=j.seed,
                 alpha=j.alpha if j.distance == "adaptive" else "")
        rows.append(r)
    out = tmp_path / "x.csv"
    grid.write_rows(out, rows)
    back = grid.read_rows(out)
    assert {grid.row_key(r) for r in back} == {j.key() for j in jobs}
    with open(out, newline="") as fh:
        assert next(csv.reader(fh)) == grid.COLUMNS
