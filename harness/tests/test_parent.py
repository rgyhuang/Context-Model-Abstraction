"""The merge cost measured against the parent (post-freeze, 2026-11-30)."""

from __future__ import annotations

import math
import random

import numpy as np
import pytest
import scipy.sparse as sp

from harness import clustering as c
from harness import reference_model as ref
from harness.counts import Counts
from harness.distances import ParentMergeCost, blend_predictions
from harness.tests.test_clustering import naive_greedy, random_matrix

TEXT = (b"the cat sat on the mat; the rat sat on the hat. "
        b"a cat and a rat ate the fat bat that sat on the mat. ") * 3


def counts_of(table: dict[bytes, dict[int, int]]) -> Counts:
    contexts = sorted(table)
    rows, cols, vals = [], [], []
    for i, ctx in enumerate(contexts):
        for x, n in sorted(table[ctx].items()):
            rows.append(i)
            cols.append(x)
            vals.append(n)
    m = sp.csr_matrix((vals, (rows, cols)), shape=(len(contexts), 256), dtype=np.int64)
    return Counts(contexts, m)


@pytest.mark.parametrize("top", [0, 1, 3])
def test_blend_predictions_match_the_reference_model(top):
    checked = 0
    for t in range(top + 1, len(TEXT), 7):
        levels = [counts_of(tab) for tab in ref.count_tables(TEXT, t, top)]
        index, P = blend_predictions(levels)
        ctx = TEXT[t - top:t]
        if ctx not in index:
            continue
        want = ref.blend(TEXT, t, top)
        assert np.allclose(P[index[ctx]], want, rtol=1e-12, atol=0)
        checked += 1
    assert checked > 5
    assert np.allclose(P.sum(axis=1), 1.0)


def sequential_bits(counts: dict[int, int], q: np.ndarray, e: float, rng: random.Random) -> float:
    """Code the counts one symbol at a time, in a random order, from an empty table."""
    seq = [x for x, n in counts.items() for _ in range(n)]
    rng.shuffle(seq)
    seen: dict[int, int] = {}
    bits = 0.0
    for t, x in enumerate(seq):
        bits -= math.log2((seen.get(x, 0) + e * q[x]) / (t + e))
        seen[x] = seen.get(x, 0) + 1
    return bits


def parent_row(counts: dict[int, int], q: np.ndarray, e: float) -> np.ndarray:
    r = np.zeros(ParentMergeCost.width)
    for x, n in counts.items():
        r[x] = n
    r[256:512] = sum(counts.values()) * q
    r[512] = e
    return r


def test_code_length_is_the_sequential_cost_in_any_order():
    rng = random.Random(3)
    nprng = np.random.default_rng(3)
    cost = ParentMergeCost()
    for _ in range(20):
        q = nprng.dirichlet(np.full(256, 0.3))
        q = 0.9 * q + 0.1 / 256
        syms = nprng.choice(256, size=int(nprng.integers(1, 6)), replace=False)
        counts = {int(x): int(nprng.integers(1, 7)) for x in syms}
        e = float(nprng.integers(1, 9))
        want = sequential_bits(counts, q, e, rng)
        assert cost.code_length(parent_row(counts, q, e))[0] == pytest.approx(want, rel=1e-10)
        assert sequential_bits(counts, q, e, rng) == pytest.approx(want, rel=1e-10)


def test_a_context_seen_once_costs_what_its_parent_charges():
    q = np.full(256, 1 / 512)
    q[65] = 0.5 + 1 / 512
    assert ParentMergeCost().code_length(parent_row({65: 1}, q, 1.0))[0] == pytest.approx(-math.log2(q[65]))


def test_merging_two_contexts_that_agree_saves_bits_and_disagreeing_costs():
    q = np.full(256, 1 / 256)
    cost = ParentMergeCost()
    same = cost.pair(parent_row({10: 1}, q, 1), parent_row({10: 1}, q, 1))
    differ = cost.pair(parent_row({10: 1}, q, 1), parent_row({11: 1}, q, 1))
    # By hand: together, -log2(q (2q + 1) / 3) against -2 log2 q; and -log2(2 q^2 / 3).
    assert same == pytest.approx(-math.log2((2 / 256 + 1) / 3 / (1 / 256)))
    assert differ == pytest.approx(math.log2(1.5))
    assert same < 0 < differ


def tiny_state(seed=0, n=40, order=3):
    """Contexts, counts and parent predictions over a small alphabet, plus the pre-pass."""
    rng = np.random.default_rng(seed)
    m = random_matrix(seed, n=n, support=4, high=5, alphabet=8)
    contexts = sorted({bytes(rng.integers(0, 4, size=order).tolist()) for _ in range(4 * n)})[:n]
    assert len(contexts) == n
    parents = sorted({ctx[1:] for ctx in contexts})
    index = {p: i for i, p in enumerate(parents)}
    P = rng.dirichlet(np.full(256, 0.5), size=len(parents)) * 0.9 + 0.1 / 256
    points = c.lossless_prepass(m, c.bucket_ids(contexts, 1))
    return contexts, m, index, P, points


def test_parent_state_by_brute_force():
    contexts, m, index, P, points = tiny_state()
    st = c.parent_state(contexts, m, points, index, P)
    A = m.toarray()
    for p in range(points.n):
        members = np.flatnonzero(points.members == p)
        Q = sum(A[s].sum() * P[index[contexts[s][1:]]] for s in members)
        esc = sum((A[s] > 0).sum() for s in members)
        bits = sum(-A[s][x] * math.log2(P[index[contexts[s][1:]]][x])
                   for s in members for x in np.flatnonzero(A[s]))
        assert np.allclose(st.Q[p], Q)
        assert st.escape[p] == esc
        assert st.drop_bits[p] == pytest.approx(bits)
    rows = st.rows(points)
    assert rows.shape == (points.n, ParentMergeCost.width)
    assert np.array_equal(rows[:, :256], points.counts.toarray())


def test_greedy_cell_with_the_parent_cost_matches_naive_greedy():
    contexts, m, index, P, points = tiny_state(seed=1, n=25)
    rows = c.parent_state(contexts, m, points, index, P).rows(points)
    cost = ParentMergeCost()
    fast = c._greedy_cell(rows, np.arange(points.n), cost)
    naive = naive_greedy(rows, cost)
    assert [(a, b) for _, a, b in fast] == [(a, b) for a, b, _ in naive]
    for (v, _, _), (_, _, w) in zip(fast, naive):
        assert v == pytest.approx(w, abs=1e-7)


def test_parent_agglomeration_yields_every_k_and_needs_its_state():
    contexts, m, index, P, points = tiny_state(seed=2, n=60)
    with pytest.raises(ValueError, match="parent_state"):
        c.agglomerate(points, "parent")
    tree = c.agglomerate(points, "parent", parent=c.parent_state(contexts, m, points, index, P))
    for k in (points.n, points.n // 2, tree.n_final):
        assert len(np.unique(tree.labels(k))) == k
    # Buckets never mix.
    lab = tree.labels(tree.n_final)
    for g in np.unique(lab):
        assert len(np.unique(points.buckets[lab == g])) == 1


def test_drop_mask_keeps_a_table_only_when_it_pays():
    q = np.full(256, 1e-6)
    q[7], q[8] = 0.6, 0.4 - 254e-6
    P = np.vstack([q, q])
    index = {b"a": 0, b"b": 1}
    # 0, 1: seen once (a tie: dropped). 2: a 3:2 mix the parent already predicts (dropped).
    # 3: one symbol five times (kept: a table that has seen only x beats any q(x) < 1).
    contexts = [b"aa", b"ba", b"cb", b"db"]
    m = sp.csr_matrix(([1, 1, 3, 2, 5], ([0, 1, 2, 2, 3], [7, 7, 7, 8, 7])), shape=(4, 256),
                      dtype=np.int64)
    points = c.Points(counts=m, members=np.arange(4), buckets=np.zeros(4, dtype=np.int64))
    st = c.parent_state(contexts, m, points, index, P)
    assert c.drop_mask(points, st, np.arange(4)).tolist() == [True, True, True, False]
    # The mix: 4.86 bits under the parent against 5.89 to learn the table one symbol at a time.
    assert st.drop_bits[2] == pytest.approx(-3 * math.log2(0.6) - 2 * math.log2(q[8]))
    keep = ParentMergeCost().code_length(st.rows(points)[2])[0]
    assert keep == pytest.approx(sequential_bits({7: 3, 8: 2}, q, 2.0, random.Random(0)), rel=1e-10)
    assert keep > st.drop_bits[2] + 1
    # Pooling the two once-seen contexts makes a table that pays: 1.18 against 1.47 bits.
    assert c.drop_mask(points, st, np.array([0, 0, 1, 2])).tolist() == [False, False, True, False]
