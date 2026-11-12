"""Clustering: objectives, determinism, bucketing, agreement with ctc."""

import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import scipy.sparse as sp

from harness import clustering as c
from harness.clustering import GroupingConfig, group_contexts, hindsight_loss
from harness.counts import load_counts, load_groups, write_counts, write_groups
from harness.distances import FEATURE_DISTANCES, MergeCost, order1_matrix, successor_emd

ROOT = Path(__file__).resolve().parents[2]
BINARY = ROOT / "ctc" / "target" / "release" / "ctc"


def random_matrix(seed, n=120, support=6, high=9, alphabet=256):
    rng = np.random.default_rng(seed)
    rows, cols, vals = [], [], []
    for i in range(n):
        idx = rng.choice(alphabet, size=rng.integers(1, support + 1), replace=False)
        for x in sorted(idx.tolist()):
            rows.append(i)
            cols.append(x)
            vals.append(int(rng.integers(1, high)))
    return sp.csr_matrix((vals, (rows, cols)), shape=(n, 256), dtype=np.int64)


def contexts_of(n, length=3):
    return [i.to_bytes(length, "big") for i in range(n)]


def brute_hindsight(m, labels):
    A = m.toarray().astype(float)
    def nh(row):
        n = row[row > 0]
        t = n.sum()
        return float(-(n * np.log2(n / t)).sum()) if t else 0.0
    separate = sum(nh(r) for r in A)
    pooled = sum(nh(A[labels == g].sum(axis=0)) for g in np.unique(labels))
    return pooled - separate


def test_hindsight_loss_matches_brute_force():
    m = random_matrix(0)
    labels = np.random.default_rng(1).integers(0, 9, size=m.shape[0])
    assert hindsight_loss(m, labels) == pytest.approx(brute_hindsight(m, labels), abs=1e-8)
    assert hindsight_loss(m, np.arange(m.shape[0])) == pytest.approx(0.0, abs=1e-9)


def test_lossless_prepass_merges_identical_distributions():
    rows = [
        {1: 1, 2: 2},
        {1: 2, 2: 4},  # same p as row 0
        {1: 2, 2: 3},
        {9: 1},
        {9: 5},  # same p as row 3
    ]
    n = len(rows)
    r, col, v = zip(*[(i, x, c_) for i, row in enumerate(rows) for x, c_ in row.items()])
    m = sp.csr_matrix((v, (r, col)), shape=(n, 256), dtype=np.int64)
    p = c.lossless_prepass(m)
    assert p.n == 3
    assert p.members.tolist() == [0, 0, 1, 2, 2]
    assert p.counts.toarray()[0, 1:3].tolist() == [3, 6]
    assert hindsight_loss(m, p.members) == pytest.approx(0.0, abs=1e-9)


@pytest.mark.parametrize("seed", range(4))
def test_lossless_prepass_loses_nothing_on_random_counts(seed):
    m = random_matrix(seed, n=400, support=2, high=3, alphabet=6)
    p = c.lossless_prepass(m)
    assert p.n < m.shape[0]
    assert hindsight_loss(m, p.members) == pytest.approx(0.0, abs=1e-6)


def test_prepass_respects_buckets():
    m = sp.csr_matrix(([1, 1], ([0, 1], [5, 5])), shape=(2, 256), dtype=np.int64)
    assert c.lossless_prepass(m, np.array([0, 1])).n == 2
    assert c.lossless_prepass(m, np.array([0, 0])).n == 1


def test_bucket_ids_use_last_bytes():
    ctx = [b"abc", b"xbc", b"xbd", b"zzz"]
    assert c.bucket_ids(ctx, 0).tolist() == [0, 0, 0, 0]
    assert c.bucket_ids(ctx, 1).tolist() == [0, 0, 1, 2]
    assert c.bucket_ids(ctx, 2).tolist() == [0, 0, 1, 2]
    assert c.bucket_ids(ctx, 3).tolist() == [0, 1, 2, 3]
    with pytest.raises(ValueError):
        c.bucket_ids(ctx, 4)


def test_allocate_k():
    assert c.allocate_k([100, 50, 50], 8) == [4, 2, 2]
    a = c.allocate_k([1000, 1, 1, 1], 10)
    assert a[1:] == [1, 1, 1] and sum(a) == 10
    assert sum(c.allocate_k([5, 5, 5], 2)) == 3  # at least one per bucket
    assert c.allocate_k([2, 3], 100) == [2, 3]  # never more than the contexts


@pytest.mark.parametrize("seed", range(6))
def test_kl_kmeans_objective_is_monotone_and_equals_hindsight_loss(seed):
    m = random_matrix(seed, n=200, alphabet=30)
    trace: list[list[float]] = []
    labels = c.kmeans_kl(m, 12, np.random.default_rng(seed), restarts=3, trace=trace)
    assert len(trace) == 3
    for objs in trace:
        for before, after in zip(objs, objs[1:]):
            assert after <= before + 1e-7
    assert min(t[-1] for t in trace) == pytest.approx(hindsight_loss(m, labels), abs=1e-9)
    assert hindsight_loss(m, labels) == pytest.approx(brute_hindsight(m, labels), abs=1e-7)
    assert len(np.unique(labels)) == 12


@pytest.mark.parametrize("name", list(FEATURE_DISTANCES))
def test_feature_kmeans_returns_k_groups_and_is_deterministic(name):
    m = random_matrix(2, n=150, alphabet=30)
    cfg = GroupingConfig("kmeans", name, k=10, seed=5)
    a = group_contexts(contexts_of(150), m, cfg)
    b = group_contexts(contexts_of(150), m, cfg)
    assert (a == b).all()
    assert len(np.unique(a)) == 10


def test_weights_pull_feature_centroids():
    # Heavy points must dominate the weighted mean.
    F = np.array([[0.0], [1.0], [10.0]])
    labels = c.kmeans_features(F, np.array([1.0, 1000.0, 1.0]), 1, "l2", np.random.default_rng(0))
    assert labels.tolist() == [0, 0, 0]


def naive_greedy(A, cost):
    """Greedy merging with no restriction, recomputing every pair each step."""
    clusters = {i: A[i].copy() for i in range(A.shape[0])}
    out = []
    while len(clusters) > 1:
        keys = sorted(clusters)
        best = None
        for x, i in enumerate(keys):
            for j in keys[x + 1 :]:
                v = cost.pair(clusters[i], clusters[j])
                if best is None or v < best[0] - 1e-12:
                    best = (v, i, j)
        v, i, j = best
        out.append((i, j, v))
        clusters[i] = clusters[i] + clusters.pop(j)
    return out


@pytest.mark.parametrize("kind", ["hindsight", "adaptive"])
def test_greedy_cell_matches_naive_greedy(kind):
    A = random_matrix(3, n=25, alphabet=12).toarray()
    cost = MergeCost(kind)
    fast = c._greedy_cell(A, np.arange(25), cost)
    naive = naive_greedy(A, cost)
    assert [(a, b) for _, a, b in fast] == [(a, b) for a, b, _ in naive]
    for (v, _, _), (_, _, w) in zip(fast, naive):
        assert v == pytest.approx(w, abs=1e-7)


def test_agglomeration_yields_every_k_and_respects_cells():
    m = random_matrix(4, n=100, alphabet=10)
    points = c.lossless_prepass(m)
    tree = c.agglomerate(points, "hindsight")
    for k in (points.n, points.n // 2, 10, 3, 1):
        labels = tree.labels(k)
        assert len(np.unique(labels)) == k
    # The first merges stay inside one most-frequent-byte cell.
    top = points.counts.toarray().argmax(axis=1)
    for _, a, b in tree.merges[: points.n // 3]:
        assert top[a] == top[b]
    # Merges only ever coarsen: k-1 groups are unions of k groups.
    for k in (20, 5):
        fine, coarse = tree.labels(k), tree.labels(k - 1)
        for g in np.unique(fine):
            assert len(np.unique(coarse[fine == g])) == 1


def test_agglomeration_keeps_buckets_apart():
    m = random_matrix(5, n=120, alphabet=10)
    contexts = contexts_of(120)
    buckets = c.bucket_ids(contexts, 2)
    points = c.lossless_prepass(m, buckets)
    tree = c.agglomerate(points, "hindsight")
    labels = tree.labels(1)
    assert tree.n_final == len(np.unique(buckets))
    assert len(np.unique(labels)) == tree.n_final
    for g in np.unique(labels):
        assert len(np.unique(points.buckets[labels == g])) == 1


def test_no_gain_stop_saves_bits_only():
    m = random_matrix(6, n=200, support=2, high=3, alphabet=20)
    points = c.lossless_prepass(m)
    tree = c.agglomerate(points, "adaptive", alpha=0.5)
    labels = tree.labels_no_gain()
    steps = points.n - len(np.unique(labels))
    assert steps > 0
    assert all(v < 0 for v, _, _ in tree.merges[:steps])
    if steps < len(tree.merges):
        assert tree.merges[steps][0] >= 0


def test_oversized_cell_is_presplit():
    m = random_matrix(7, n=300, support=3, high=4, alphabet=4)
    points = c.lossless_prepass(m)
    parts = c._split_cell(np.arange(points.n), points.counts, np.random.default_rng(0), 5)
    assert all(p.size <= 5 for p in parts)
    assert sorted(i for p in parts for i in p.tolist()) == list(range(points.n))


def naive_algorithm3(D, labels, k, iters):
    """Brown et al. 2015, Algorithm 3, as written (with explicit loops)."""
    n = D.shape[0]
    for _ in range(iters):
        new = np.empty(n, dtype=np.int64)
        for i in range(n):
            dist = np.zeros(k)
            for j in range(n):
                if j != i:
                    dist[labels[j]] += D[i, j]
            present = np.bincount(labels, minlength=k) > 0
            dist[~present] = np.inf
            new[i] = int(np.argmin(dist))
        if (new == labels).all():
            break
        labels = new
    return labels


def test_pairwise_matches_algorithm_3():
    rng = np.random.default_rng(8)
    pts = rng.random((60, 5))
    D = np.sqrt(((pts[:, None] - pts[None, :]) ** 2).sum(axis=2))
    labels = c.pairwise_cluster(D, 7, np.random.default_rng(1), max_iter=0)
    # max_iter = 0 returns the k-means++ assignment (densely relabeled).
    k = int(labels.max()) + 1
    want = naive_algorithm3(D, labels.copy(), k, 40)
    got = c.pairwise_cluster(D, 7, np.random.default_rng(1), max_iter=40)
    assert len(np.unique(got)) == len(np.unique(want))
    # Same partition up to the dense relabeling.
    pairs = {(int(a), int(b)) for a, b in zip(got, want)}
    assert len(pairs) == len(np.unique(got))


@pytest.mark.parametrize(
    "dist", ["adaptive", "hindsight", "emd_byte", "l1"]
)
def test_pairwise_runs_on_points_and_buckets(dist):
    m = random_matrix(9, n=150, alphabet=30)
    cfg = GroupingConfig("pairwise", dist, k=8, bucket_L=1, seed=2)
    contexts = contexts_of(150)
    labels = group_contexts(contexts, m, cfg)
    buckets = c.bucket_ids(contexts, 1)
    for g in np.unique(labels):
        assert len(np.unique(buckets[labels == g])) == 1
    # Above top_m, the remaining points still get a group.
    labels2 = group_contexts(contexts, m, GroupingConfig("pairwise", dist, k=8, top_m=40, seed=2))
    assert labels2.shape == (150,)


def test_bucketed_kmeans_never_crosses_buckets():
    m = random_matrix(10, n=300, alphabet=30)
    contexts = contexts_of(300)
    cfg = GroupingConfig("kmeans", "kl", k=20, bucket_L=1, seed=3)
    labels = group_contexts(contexts, m, cfg)
    buckets = c.bucket_ids(contexts, 1)
    for g in np.unique(labels):
        assert len(np.unique(buckets[labels == g])) == 1


def test_same_seed_gives_identical_group_files(tmp_path):
    m = random_matrix(11, n=200, alphabet=30)
    contexts = contexts_of(200)
    for cfg in (
        GroupingConfig("kmeans", "kl", k=15, seed=4),
        GroupingConfig("kmeans", "emd_tree", k=15, seed=4),
        GroupingConfig("agglomerative", "hindsight", k=15, seed=4),
        GroupingConfig("agglomerative", "adaptive", k=0, seed=4),
        GroupingConfig("pairwise", "adaptive", k=15, seed=4),
    ):
        a = tmp_path / "a.tsv"
        b = tmp_path / "b.tsv"
        write_groups(a, contexts, group_contexts(contexts, m, cfg))
        write_groups(b, contexts, group_contexts(contexts, m, cfg))
        assert a.read_bytes() == b.read_bytes(), cfg


@pytest.mark.parametrize(
    "recipe",
    [
        ("kmeans", "emd_tree", 12, 1),
        ("agglomerative", "hindsight", 12, 1),
        ("agglomerative", "adaptive", 0, 0),
        ("pairwise", "adaptive", 12, 2),
    ],
    ids=lambda r: f"{r[0]}-{r[1]}-k{r[2]}-L{r[3]}",
)
def test_group_files_identical_across_processes(tmp_path, recipe):
    """Python randomizes the hash of bytes/str per process (CLAUDE.md, Gotchas):
    the same recipe under two PYTHONHASHSEEDs must write the same file."""
    clustering, distance, k, L = recipe
    m = random_matrix(13, n=150, alphabet=40)
    contexts = contexts_of(150)
    counts_tsv = tmp_path / "counts.tsv"
    write_counts(counts_tsv, contexts, m)
    outs = []
    for hashseed in ("1", "2"):
        out = tmp_path / f"groups_{hashseed}.tsv"
        env = {**os.environ, "PYTHONHASHSEED": hashseed}
        subprocess.run(
            [sys.executable, "-m", "harness.make_groups", str(counts_tsv), str(out),
             "--clustering", clustering, "--distance", distance, "--k", str(k),
             "--bucket-l", str(L), "--seed", "0"],
            cwd=ROOT, env=env, check=True, capture_output=True, timeout=300,
        )
        outs.append(out.read_bytes())
    assert outs[0] == outs[1]
    assert outs[0].count(b"\n") == 150


def test_adaptive_cost_defaults_to_alpha_1_over_256():
    assert GroupingConfig("agglomerative", "adaptive").alpha == 1 / 256
    assert MergeCost("adaptive").alpha == 1 / 256


MIN_COUNT_RECIPES = [
    GroupingConfig("lossless"),
    GroupingConfig("kmeans", "kl", k=8, bucket_L=1, seed=1),
    GroupingConfig("kmeans", "emd_tree", k=8, seed=1),
    GroupingConfig("agglomerative", "hindsight", k=8, bucket_L=1),
    GroupingConfig("pairwise", "adaptive", k=8, seed=1),
]


@pytest.mark.parametrize("cfg", MIN_COUNT_RECIPES, ids=lambda r: f"{r.clustering}-{r.distance}")
def test_min_count_leaves_the_rare_contexts_out(cfg):
    m = random_matrix(14, n=150, support=3, high=3, alphabet=30)
    contexts = contexts_of(150)
    totals = np.asarray(m.sum(axis=1)).ravel()
    assert (totals < 4).any() and (totals >= 4).any()
    labels = group_contexts(contexts, m, replace(cfg, min_count=4))
    assert np.array_equal(labels >= 0, totals >= 4)
    # The survivors are clustered exactly as if the others had never existed.
    kept = np.flatnonzero(totals >= 4)
    alone = group_contexts([contexts[i] for i in kept], m[kept], cfg)
    assert np.array_equal(labels[kept], alone)


def test_min_count_above_every_count_leaves_nothing():
    m = random_matrix(15, n=20)
    labels = group_contexts(contexts_of(20), m, GroupingConfig("lossless", min_count=10**6))
    assert (labels == -1).all()
    assert hindsight_loss(m, labels) == 0.0


def test_make_groups_min_count_writes_exactly_the_survivors(tmp_path):
    m = random_matrix(16, n=150, support=3, high=3, alphabet=30)
    contexts = contexts_of(150)
    counts_tsv = tmp_path / "counts.tsv"
    write_counts(counts_tsv, contexts, m)
    out = tmp_path / "groups.tsv"
    subprocess.run(
        [sys.executable, "-m", "harness.make_groups", str(counts_tsv), str(out),
         "--clustering", "kmeans", "--distance", "kl", "--k", "8", "--seed", "0", "--min-count", "4"],
        cwd=ROOT, check=True, capture_output=True, timeout=300,
    )
    listed, _ = load_groups(out)
    totals = np.asarray(m.sum(axis=1)).ravel()
    assert listed == sorted(c for c, n in zip(contexts, totals) if n >= 4)


def order1_of(m):
    """Stand-in order-1 counts for a random matrix: rows indexed by context byte."""
    C = np.zeros((256, 256), dtype=np.int64)
    C[: m.shape[0]] = m.toarray()
    return C


def test_successor_emd_kmeans_groups_and_is_deterministic():
    m = random_matrix(2, n=150, alphabet=30)
    succ = {"emd_succ": successor_emd(order1_of(m))}
    cfg = GroupingConfig("kmeans", "emd_succ", k=10, seed=5, bucket_L=1)
    a = group_contexts(contexts_of(150), m, cfg, succ)
    b = group_contexts(contexts_of(150), m, cfg, succ)
    assert (a == b).all()
    assert len(np.unique(a)) >= 10
    # With min_count the survivors are clustered with the same distance.
    rare = group_contexts(contexts_of(150), m, replace(cfg, min_count=20, bucket_L=0), succ)
    assert (rare == -1).any() and (rare >= 0).any()
    # It is built from data, so it must be handed in; and it is k-means only.
    with pytest.raises(ValueError, match="order-1"):
        group_contexts(contexts_of(150), m, cfg)
    with pytest.raises(ValueError, match="kmeans only"):
        group_contexts(contexts_of(150), m, GroupingConfig("pairwise", "emd_succ", k=5), succ)


def test_make_groups_emd_succ_is_identical_across_processes(tmp_path):
    m = random_matrix(13, n=150, alphabet=40)
    contexts = contexts_of(150)
    counts_tsv, order1_tsv = tmp_path / "counts.tsv", tmp_path / "counts1.tsv"
    write_counts(counts_tsv, contexts, m)
    write_counts(order1_tsv, [bytes([i]) for i in range(40)], random_matrix(14, n=40, alphabet=40))
    outs = []
    for hashseed in ("1", "2"):
        out = tmp_path / f"groups_{hashseed}.tsv"
        subprocess.run(
            [sys.executable, "-m", "harness.make_groups", str(counts_tsv), str(out),
             "--clustering", "kmeans", "--distance", "emd_succ", "--k", "12", "--bucket-l", "1",
             "--order1-counts", str(order1_tsv)],
            cwd=ROOT, env={**os.environ, "PYTHONHASHSEED": hashseed}, check=True,
            capture_output=True, timeout=300,
        )
        outs.append(out.read_bytes())
    assert outs[0] == outs[1] and outs[0].count(b"\n") == 150
    missing = subprocess.run(
        [sys.executable, "-m", "harness.make_groups", str(counts_tsv), str(tmp_path / "x.tsv"),
         "--clustering", "kmeans", "--distance", "emd_succ", "--k", "12"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert missing.returncode != 0 and "--order1-counts" in missing.stderr


def test_unknown_or_invalid_recipes_are_refused():
    m = random_matrix(12, n=20)
    ctx = contexts_of(20)
    with pytest.raises(ValueError):
        group_contexts(ctx, m, GroupingConfig("kmeans", "no_such_distance", k=3))
    with pytest.raises(ValueError):
        group_contexts(ctx, m, GroupingConfig("nope"))
    with pytest.raises(ValueError):
        group_contexts(ctx, m, GroupingConfig("kmeans", "adaptive", k=3))
    with pytest.raises(ValueError):
        group_contexts(ctx, m, GroupingConfig("agglomerative", "emd_byte", k=3))


# ---------- agreement with the ctc binary ----------


@pytest.fixture(scope="module")
def ctc_binary():
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
    subprocess.run(
        [cargo, "build", "--release", "--manifest-path", str(ROOT / "ctc" / "Cargo.toml")],
        check=True,
        capture_output=True,
    )
    return BINARY


TEXT = (
    b"the rain in spain stays mainly in the plain; the plain in spain is mainly rain. "
    b"she sells sea shells by the sea shore, and the shells she sells are sea shells. "
) * 12


def counts_and_eval(binary, tmp_path, order, reduce_spec, data=TEXT):
    f = tmp_path / "input.bin"
    f.write_bytes(data)
    tsv = tmp_path / "counts.tsv"
    subprocess.run(
        [str(binary), "counts", str(f), "--order", str(order), "--split", "0.5", "-o", str(tsv)],
        check=True,
        capture_output=True,
    )
    return f, load_counts(tsv)


def ctc_eval(binary, f, order, spec):
    out = subprocess.run(
        [str(binary), "eval", str(f), "--order", str(order), "--split", "0.5", "--reduce", spec, "--json"],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(out.stdout)


@pytest.mark.parametrize(
    "cfg",
    [
        GroupingConfig("kmeans", "kl", k=9, seed=1),
        GroupingConfig("kmeans", "emd_byte", k=9, seed=1),
        GroupingConfig("agglomerative", "hindsight", k=9),
        GroupingConfig("pairwise", "adaptive", k=9, seed=1),
        GroupingConfig("lossless"),
    ],
)
def test_python_hindsight_loss_equals_ctc(ctc_binary, tmp_path, cfg):
    f, cnt = counts_and_eval(ctc_binary, tmp_path, 3, "none")
    labels = group_contexts(cnt.contexts, cnt.counts, cfg)
    groups = tmp_path / "groups.tsv"
    write_groups(groups, cnt.contexts, labels)
    out = ctc_eval(ctc_binary, f, 3, f"group:{groups}")
    assert out["hindsight_loss_bits"] == pytest.approx(hindsight_loss(cnt.counts, labels), abs=1e-6)
    assert out["n_groups"] == len(np.unique(labels))
    assert out["n_ctx"] == cnt.n_ctx


def test_emd_succ_grouping_from_ctc_counts_agrees_with_ctc(ctc_binary, tmp_path):
    """The whole path: order-1 counts from ctc give the ground distance, the
    grouping is a valid group file for the same prefix, and the losses agree."""
    f, cnt = counts_and_eval(ctc_binary, tmp_path, 3, "none")
    tsv1 = tmp_path / "counts1.tsv"
    subprocess.run(
        [str(ctc_binary), "counts", str(f), "--order", "1", "--split", "0.5", "-o", str(tsv1)],
        check=True, capture_output=True,
    )
    c1 = load_counts(tsv1)
    C = order1_matrix(c1.contexts, c1.counts)
    # The prefix's next bytes at order 3 all occur as next bytes at order 1.
    assert not (np.asarray(cnt.counts.sum(axis=0)).ravel() > 0)[C.sum(axis=0) == 0].any()
    cfg = GroupingConfig("kmeans", "emd_succ", k=9, seed=1)
    labels = group_contexts(cnt.contexts, cnt.counts, cfg, {"emd_succ": successor_emd(C)})
    groups = tmp_path / "groups.tsv"
    write_groups(groups, cnt.contexts, labels)
    out = ctc_eval(ctc_binary, f, 3, f"group:{groups}")
    assert out["hindsight_loss_bits"] == pytest.approx(hindsight_loss(cnt.counts, labels), abs=1e-6)
    assert out["n_groups"] == len(np.unique(labels)) == 9


@pytest.mark.parametrize("cfg", MIN_COUNT_RECIPES, ids=lambda r: f"{r.clustering}-{r.distance}")
def test_python_partial_hindsight_equals_ctc(ctc_binary, tmp_path, cfg):
    """Pruning part (Python, from the order D-1 counts) + grouping part = ctc's."""
    noise = np.random.default_rng(1).integers(97, 112, 1500).astype(np.uint8).tobytes()
    data = noise + TEXT
    f, cnt = counts_and_eval(ctc_binary, tmp_path, 3, "none", data=data)
    parent_tsv = tmp_path / "parent.tsv"
    subprocess.run(
        [str(ctc_binary), "counts", str(f), "--order", "2", "--split", "0.5", "-o", str(parent_tsv)],
        check=True, capture_output=True,
    )
    parent = load_counts(parent_tsv)
    labels = group_contexts(cnt.contexts, cnt.counts, replace(cfg, min_count=3))
    assert (labels < 0).any() and (labels >= 0).any()
    kept = np.flatnonzero(labels >= 0)
    groups = tmp_path / "groups.tsv"
    write_groups(groups, [cnt.contexts[i] for i in kept], labels[kept])
    out = ctc_eval(ctc_binary, f, 3, f"group:{groups}+partial")
    pruning = c.pruning_loss(cnt.contexts, cnt.counts, parent.contexts, parent.counts, labels < 0)
    assert pruning > 0
    assert out["hindsight_loss_bits"] == pytest.approx(pruning + hindsight_loss(cnt.counts, labels), abs=1e-6)
    assert out["n_groups"] == len(np.unique(labels[kept]))
    assert out["n_ctx"] == cnt.n_ctx


def test_lossless_group_file_has_zero_loss_in_ctc(ctc_binary, tmp_path):
    f, cnt = counts_and_eval(ctc_binary, tmp_path, 3, "none")
    labels = group_contexts(cnt.contexts, cnt.counts, GroupingConfig("lossless"))
    groups = tmp_path / "lossless.tsv"
    write_groups(groups, cnt.contexts, labels)
    out = ctc_eval(ctc_binary, f, 3, f"group:{groups}")
    assert abs(out["hindsight_loss_bits"]) < 1e-6
    # ctc's own count of distinct distributions is the pre-pass size.
    assert out["n_distinct"] == len(np.unique(labels))
    assert out["n_groups"] == out["n_distinct"]
