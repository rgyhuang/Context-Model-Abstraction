"""Grid runner: config loading, job expansion, CSV round trip (no ctc runs)."""

import csv
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pytest

from harness import grid
from harness.corpus import FILES, CorpusFile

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


@pytest.mark.skipif(not (ROOT / "results" / "m3_d5.csv").is_file(), reason="results CSV not present")
def test_written_rows_do_not_depend_on_finishing_order(tmp_path):
    """Workers finish in any order; the CSV, and so every float sum over it, must not change."""
    rows = grid.read_rows(ROOT / "results" / "m3_d5.csv")
    shuffled = [rows[i] for i in np.random.default_rng(11).permutation(len(rows))]
    grid.write_rows(tmp_path / "a.csv", rows)
    grid.write_rows(tmp_path / "b.csv", shuffled)
    assert (tmp_path / "a.csv").read_bytes() == (tmp_path / "b.csv").read_bytes()


def partial_plan(files=()):
    return grid.Plan(
        name="partial", orders=[3], split=0.5, seeds=[0, 1], fractions=[0.5, 0.25], files=list(files),
        baselines=[{"method": "none-frozen"}],
        groupings=[
            {"clustering": "agglomerative", "distance": "hindsight", "bucket_L": 1},
            {"clustering": "agglomerative", "distance": "hindsight", "bucket_L": 1, "min_count": 3},
            {"clustering": "kmeans", "distance": "emd_tree", "bucket_L": 1, "min_count": 3},
            {"clustering": "lossless", "min_count": 3},
        ],
    )


def test_min_count_jobs_are_partial_and_sized_from_the_survivors(tmp_path):
    plan = partial_plan()
    f = FILES[0]
    jobs = grid.expand_jobs(plan, f, 3, n_ctx=1000, n_distinct=200, survivors={3: 40})
    keys = [j.key() for j in jobs]
    assert len(keys) == len(set(keys))

    plain = [j for j in jobs if j.method == "group"]
    assert sorted(j.k for j in plain) == [50, 100] and all(j.min_count == 1 for j in plain)
    assert ".tsv" in grid.spec_of(plain[0], tmp_path) and "+partial" not in grid.spec_of(plain[0], tmp_path)
    assert "_m3" not in str(grid._group_path(tmp_path, plain[0]))

    partial = [j for j in jobs if j.method == "group+partial"]
    assert all(j.min_count == 3 and j.k_of == "n_distinct" for j in partial)
    assert sorted({j.k for j in partial}) == [10, 20]  # fractions of the survivors' 40 points
    for j in partial:
        assert grid.spec_of(j, tmp_path).endswith("+partial")
        assert "_L1_m3_" in str(grid._group_path(tmp_path, j))
    assert sum(j.clustering == "kmeans" for j in partial) == 4  # 2 sizes x 2 seeds

    loss = [j for j in jobs if j.clustering == "lossless"]
    assert [j.method for j in loss] == ["lossless+partial"]
    assert grid.spec_of(loss[0], tmp_path).endswith("+partial")


def test_grow_and_partial_method_name(tmp_path):
    plan = partial_plan()
    plan.groupings = [{"clustering": "agglomerative", "distance": "hindsight", "min_count": 2, "grow": True}]
    jobs = grid.expand_jobs(plan, FILES[0], 3, n_ctx=100, n_distinct=20, survivors={2: 10})
    assert {j.method for j in jobs if j.clustering} == {"group+grow+partial"}
    assert grid.spec_of(jobs[-1], tmp_path).endswith("+grow+partial")


def test_row_key_defaults_for_older_rows():
    base = {"file": "x", "order": "5", "split": "0.5", "method": "none", "distance": "",
            "clustering": "", "bucket_L": "0", "k": "0", "alpha": "", "seed": "0"}
    m, v = grid.KEY.index("min_count"), grid.KEY.index("mem_variant")
    assert grid.row_key(base)[m] == 1 and grid.row_key(base)[v] == ""
    assert grid.row_key({**base, "min_count": "3"})[m] == 3
    assert grid.row_key({**base, "mem_variant": "ctx4"})[v] == "ctx4"
    assert len(grid.row_key(base)) == len(grid.KEY)


MEMORY_TOML = """
name = "mem"
work = "elsewhere"
files = ["progc"]
orders = [3]
seeds = [0]
fractions = [0.5]
mem_map_factor = 1.23
[[memory]]
tag = "default"
[[memory]]
tag = "ctx4"
mem_ctx_bytes = 4
[[memory]]
tag = "static"
mem_static_frozen = true
[[baseline]]
method = "none-frozen"
[[baseline]]
method = "prune-count"
values = [2]
[[grouping]]
clustering = "agglomerative"
distance = "hindsight"
[[grouping]]
clustering = "kmeans"
distance = "emd_succ"
bucket_L = 1
"""


def test_memory_variants_and_shared_work_load_and_expand(tmp_path):
    cfg = tmp_path / "mem.toml"
    cfg.write_text(MEMORY_TOML)
    plan = grid.load_plan(cfg)
    assert plan.work == "elsewhere"
    assert plan.mem_args == ["--mem-map-factor", "1.23"]
    assert plan.memory == {"default": [], "ctx4": ["--mem-ctx-bytes", "4"],
                           "static": ["--mem-static-frozen"]}
    jobs = grid.expand_jobs(plan, plan.files[0], 3, n_ctx=100, n_distinct=20)
    keys = [j.key() for j in jobs]
    assert len(keys) == len(set(keys)) == 3 * 4
    assert sorted({j.mem_variant for j in jobs}) == ["ctx4", "default", "static"]
    # The variants of one grouping share its group file.
    paths = {grid._group_path(tmp_path, j) for j in jobs if j.clustering == "kmeans"}
    assert len(paths) == 1
    cfg.write_text(MEMORY_TOML.replace('tag = "ctx4"', 'tag = "default"'))
    with pytest.raises(ValueError, match="tag"):
        grid.load_plan(cfg)


def test_m4_configs_parse():
    for path in sorted((ROOT / "configs").glob("m4_*.toml")):
        plan = grid.load_plan(path)
        assert plan.name == path.stem and plan.split == 0.5, path.name
        assert plan.files and (plan.baselines or plan.groupings), path.name


def test_hindsight_tolerance_scales_with_the_prefix():
    # Small files keep the old bound almost unchanged; a 5 MB prefix allows the
    # rounding noise seen on enwik7 and still rejects a one-bit disagreement.
    assert grid.hindsight_tolerance(0.0, 50_000) == pytest.approx(1e-6 + 4e-6)
    assert grid.hindsight_tolerance(2e6, 50_000) == pytest.approx(2.0, rel=1e-3)
    enwik7 = grid.hindsight_tolerance(1.7e-6, 5_000_000)
    assert 1.7e-6 < enwik7 < 1e-3


def test_adaptive_grouping_without_alpha_uses_the_default():
    plan = partial_plan()
    plan.groupings = [{"clustering": "agglomerative", "distance": "adaptive"}]
    jobs = [j for j in grid.expand_jobs(plan, FILES[0], 3, n_ctx=100, n_distinct=20) if j.clustering]
    assert {j.alpha for j in jobs} == {1 / 256}


def test_memory_variants_and_emd_succ_run_end_to_end(tmp_path):
    """Through the worker: each variant re-evaluates the same rows, so the bits
    agree and only the memory differs; emd_succ gets its order-1 counts."""
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
    subprocess.run([cargo, "build", "--release", "--manifest-path", str(ROOT / "ctc" / "Cargo.toml")],
                   check=True, capture_output=True)
    noise = np.random.default_rng(3).integers(97, 112, 2000).astype(np.uint8).tobytes()
    data = tmp_path / "t.bin"
    data.write_bytes(noise + b"the quick brown fox and the lazy dog. " * 40)
    f = CorpusFile(corpus="t", name="t", relpath=str(data), kind="text", size=data.stat().st_size)
    cfg = tmp_path / "mem.toml"
    cfg.write_text(MEMORY_TOML.replace("mem_map_factor = 1.23\n", ""))
    plan = grid.load_plan(cfg)
    plan_dict = {k: v for k, v in asdict(plan).items() if k != "files"}
    work = tmp_path / "work"
    rows = grid._file_order_worker((plan_dict, asdict(f), 3, str(work), set()))
    assert len(rows) == 3 * 4
    by = {}
    for r in rows:
        by.setdefault((r["method"], r["clustering"], r["distance"]), {})[r["mem_variant"]] = r
    for point, variants in by.items():
        assert set(variants) == {"default", "ctx4", "static"}, point
        assert len({v["suffix_bits"] for v in variants.values()}) == 1, point
        d, c4, st = variants["default"], variants["ctx4"], variants["static"]
        assert (d["mem_ctx_bytes"], c4["mem_ctx_bytes"]) == (8, 4)
        assert (d["mem_static_frozen"], st["mem_static_frozen"]) == (False, True)
        assert c4["memory_lower_bytes"] < d["memory_lower_bytes"] == st["memory_lower_bytes"]
        if point[1]:  # a grouping's map is already static
            assert st["memory_bytes"] == d["memory_bytes"]
            assert d["hindsight_py_bits"] != ""
        else:  # frozen ungrouped contexts: 8 bytes each against a static map
            assert st["memory_top_ctx_bytes"] < d["memory_top_ctx_bytes"]
            assert st["memory_top_table_bytes"] == d["memory_top_table_bytes"]
    assert (work / "counts" / "t_D1_s0.5.tsv").is_file()  # the ground distance's input
    assert len(list((work / "groups").glob("*emd_succ*"))) == 1


def test_partial_jobs_run_end_to_end(tmp_path):
    """A full (file, order) through the worker: the Python and ctc hindsight
    losses must agree on every row or the worker raises."""
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
    subprocess.run([cargo, "build", "--release", "--manifest-path", str(ROOT / "ctc" / "Cargo.toml")],
                   check=True, capture_output=True)
    noise = np.random.default_rng(3).integers(97, 112, 2000).astype(np.uint8).tobytes()
    data = tmp_path / "t.bin"
    data.write_bytes(noise + b"the quick brown fox and the lazy dog. " * 40)
    f = CorpusFile(corpus="t", name="t", relpath=str(data), kind="text", size=data.stat().st_size)
    plan = partial_plan()
    plan_dict = {k: v for k, v in asdict(plan).items() if k != "files"}
    args = (plan_dict, asdict(f), 3, str(tmp_path / "work"), set())
    rows = grid._file_order_worker(args)
    by_method = {}
    for r in rows:
        by_method.setdefault(r["method"], []).append(r)
    assert set(by_method) == {"none-frozen", "group", "group+partial", "lossless+partial"}
    for r in by_method["group+partial"] + by_method["lossless+partial"]:
        assert r["min_count"] == 3 and r["spec"].endswith("+partial")
        assert r["hindsight_py_bits"] != ""
    assert all(r["mem_shared_extra"] == 4 for r in rows)
    assert all(r["min_count"] == 1 for r in by_method["group"])
    # A second run finds the group files in place and re-derives the same losses.
    again = grid._file_order_worker(args)
    assert [r["hindsight_py_bits"] for r in again] == pytest.approx([r["hindsight_py_bits"] for r in rows], abs=1e-6)


def parent_plan():
    plan = partial_plan()
    plan.groupings = [
        {"clustering": "agglomerative", "distance": "parent", "bucket_L": 1, "fractions": [0.5, 3.0]},
        {"clustering": "agglomerative", "distance": "parent", "bucket_L": 1, "fractions": [0.5, 3.0],
         "drop": True},
        {"clustering": "agglomerative", "distance": "parent", "bucket_L": 1, "k": 0, "drop": True},
    ]
    return plan


def test_parent_and_drop_jobs_expand_to_partial_specs(tmp_path):
    jobs = grid.expand_jobs(parent_plan(), FILES[0], 3, n_ctx=100, n_distinct=20)
    assert len({j.key() for j in jobs}) == len(jobs)
    drop = [j for j in jobs if j.drop]
    assert {j.method for j in drop} == {"group+drop"} and sorted(j.k for j in drop) == [0, 10, 60]
    for j in drop:
        assert grid.spec_of(j, tmp_path).endswith("+partial") and "_drop_" in str(grid._group_path(tmp_path, j))
    plain = [j for j in jobs if j.clustering and not j.drop]
    assert {j.method for j in plain} == {"group"} and "+partial" not in grid.spec_of(plain[0], tmp_path)
    bad = partial_plan()
    bad.groupings = [{"clustering": "agglomerative", "distance": "hindsight", "drop": True}]
    with pytest.raises(ValueError, match="drop"):
        grid.expand_jobs(bad, FILES[0], 3, n_ctx=100, n_distinct=20)
    bad.groupings = [{"clustering": "kmeans", "distance": "parent"}]
    with pytest.raises(ValueError, match="agglomerative"):
        grid.expand_jobs(bad, FILES[0], 3, n_ctx=100, n_distinct=20)


def test_parent_jobs_run_end_to_end(tmp_path):
    """The parent cost and the drop rule through the worker; the Python and
    ctc hindsight losses (with the pruning part for dropped contexts) must agree."""
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
    subprocess.run([cargo, "build", "--release", "--manifest-path", str(ROOT / "ctc" / "Cargo.toml")],
                   check=True, capture_output=True)
    noise = np.random.default_rng(4).integers(97, 112, 2000).astype(np.uint8).tobytes()
    data = tmp_path / "t.bin"
    data.write_bytes(noise + b"the quick brown fox and the lazy dog. " * 40)
    f = CorpusFile(corpus="t", name="t", relpath=str(data), kind="text", size=data.stat().st_size)
    plan = parent_plan()
    plan_dict = {k: v for k, v in asdict(plan).items() if k != "files"}
    args = (plan_dict, asdict(f), 3, str(tmp_path / "work"), set())
    rows = grid._file_order_worker(args)
    drop = [r for r in rows if r["method"] == "group+drop"]
    assert len(drop) == 3 and all(r["spec"].endswith("+partial") and r["hindsight_py_bits"] != "" for r in drop)
    plain = [r for r in rows if r["method"] == "group"]
    # Dropping only ever removes order-3 memory, and at the same k it saves some here.
    for r in plain:
        d = next(x for x in drop if x["k"] == r["k"])
        assert d["memory_bytes"] < r["memory_bytes"]
    for d in range(3):
        assert (tmp_path / "work" / "counts" / f"t_D{d}_s0.5.tsv").is_file()
    again = grid._file_order_worker(args)
    assert [r["hindsight_py_bits"] for r in again] == pytest.approx([r["hindsight_py_bits"] for r in rows], abs=1e-6)
    assert [r["heldout_bpb"] for r in again] == [r["heldout_bpb"] for r in rows]
