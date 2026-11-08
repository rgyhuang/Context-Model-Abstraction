"""The closed forms of every distance, against independent calculations."""

import math

import numpy as np
import ot
import pytest

from harness import distances as d
from harness.distances import MergeCost


def random_counts(rng, size=256, support=20, high=30):
    n = np.zeros(size, dtype=np.int64)
    idx = rng.choice(size, size=rng.integers(1, support + 1), replace=False)
    n[idx] = rng.integers(1, high, size=idx.size)
    return n


def H_bits(n):
    p = n[n > 0] / n.sum()
    return float(-(p * np.log2(p)).sum())


def KL_bits(p, q):
    mask = p > 0
    return float((p[mask] * np.log2(p[mask] / q[mask])).sum())


@pytest.mark.parametrize("seed", range(30))
def test_hindsight_cost_equals_entropy_difference_and_js(seed):
    rng = np.random.default_rng(seed)
    a, b = random_counts(rng), random_counts(rng)
    g = a + b
    na, nb, ng = a.sum(), b.sum(), g.sum()
    cost = MergeCost("hindsight").pair(a, b)
    entropy_diff = ng * H_bits(g) - na * H_bits(a) - nb * H_bits(b)
    # N_g × weighted Jensen–Shannon divergence.
    pg = g / ng
    js = (na / ng) * KL_bits(a / na, pg) + (nb / ng) * KL_bits(b / nb, pg)
    assert cost == pytest.approx(entropy_diff, abs=1e-8)
    assert cost == pytest.approx(ng * js, abs=1e-8)
    assert cost >= -1e-9
    assert d.entropy_bits(a) == pytest.approx(na * H_bits(a), abs=1e-9)


def sequential_code_length(n, alpha):
    """-log2 of the adaptive coding probability, one symbol at a time."""
    seq = []
    for x, c in enumerate(n):
        seq += [x] * int(c)
    counts = np.zeros(len(n))
    bits = 0.0
    for x in seq:
        bits -= math.log2((counts[x] + alpha) / (counts.sum() + alpha * len(n)))
        counts[x] += 1
    return bits


@pytest.mark.parametrize("seed", range(15))
@pytest.mark.parametrize("alpha", [0.5, 0.05, 1.0])
def test_adaptive_cost_equals_sequential_product(seed, alpha):
    rng = np.random.default_rng(seed)
    a, b = random_counts(rng, high=12), random_counts(rng, high=12)
    L = lambda n: sequential_code_length(n, alpha)  # noqa: E731
    assert d.dirichlet_code_length(a, alpha) == pytest.approx(L(a), abs=1e-7)
    want = L(a + b) - L(a) - L(b)
    assert MergeCost("adaptive", alpha).pair(a, b) == pytest.approx(want, abs=1e-7)


def test_adaptive_cost_can_be_negative():
    a = np.zeros(256, dtype=np.int64)
    a[65] = 1
    assert MergeCost("adaptive", 0.5).pair(a, a) < 0


@pytest.mark.parametrize("kind,alpha", [("hindsight", 0.5), ("adaptive", 0.5), ("adaptive", 0.1)])
def test_row_matches_pairs(kind, alpha):
    rng = np.random.default_rng(1)
    A = np.array([random_counts(rng) for _ in range(12)])
    cost = MergeCost(kind, alpha)
    row = cost.row(A[0], A)
    for j in range(12):
        assert row[j] == pytest.approx(cost.pair(A[0], A[j]), abs=1e-9)


def random_p(rng, n=256, support=40):
    x = random_counts(rng, n, support).astype(float)
    return x / x.sum()


@pytest.mark.parametrize("seed", range(25))
def test_byte_order_emd_matches_pot(seed):
    rng = np.random.default_rng(seed)
    p, q = random_p(rng), random_p(rng)
    positions = np.arange(256.0)
    M = np.abs(positions[:, None] - positions[None, :])
    assert d.emd_byte(p, q) == pytest.approx(ot.emd2(p, q, M), abs=1e-6)


def tree_path_length(a, b):
    """Edges between two bytes in the class tree, derived from its definition."""
    if a == b:
        return 0
    if d.is_letter(a) and d.is_letter(b):
        return 2 if (a | 0x20) == (b | 0x20) else 4
    if d.byte_class(a) == d.byte_class(b):
        return 2
    return (3 if d.is_letter(a) else 2) + (3 if d.is_letter(b) else 2)


def tree_metric():
    return np.array([[tree_path_length(a, b) for b in range(256)] for a in range(256)], float)


@pytest.mark.parametrize("seed", range(25))
def test_tree_emd_matches_pot(seed):
    rng = np.random.default_rng(seed)
    p, q = random_p(rng), random_p(rng)
    assert d.emd_tree(p, q) == pytest.approx(ot.emd2(p, q, tree_metric()), abs=1e-6)


def test_tree_shape_and_weights_are_recorded():
    assert d.TREE_SUBTREES.shape == (256 + 26 + 6, 256)
    assert (d.TREE_EDGE_WEIGHTS == 1.0).all()
    assert d.CLASS_MEMBERS.sum(axis=1).tolist() == [52, 10, 6, 32, 28, 128]
    assert d.byte_class(ord("A")) == d.LETTER
    assert d.byte_class(ord("z")) == d.LETTER
    assert d.byte_class(ord(" ")) == d.WHITESPACE
    assert d.byte_class(ord("\n")) == d.WHITESPACE
    assert d.byte_class(ord("7")) == d.DIGIT
    assert d.byte_class(ord("!")) == d.PUNCTUATION
    assert d.byte_class(0x00) == d.CONTROL
    assert d.byte_class(0x7F) == d.CONTROL
    assert d.byte_class(0x80) == d.HIGH


def test_ochs_is_l2_over_class_mass():
    p = np.zeros(256)
    q = np.zeros(256)
    p[ord("a")] = 1.0  # all mass on letters
    q[ord("a")] = 0.5
    q[ord("1")] = 0.5  # half letters, half digits
    assert d.ochs_l2(p, q) == pytest.approx(math.sqrt(0.5**2 + 0.5**2))
    # Same class masses: distance zero even though the bytes differ.
    r = np.zeros(256)
    r[ord("b")] = 1.0
    assert d.ochs_l2(p, r) == 0.0


def test_l1_l2_and_identity():
    rng = np.random.default_rng(3)
    p, q = random_p(rng), random_p(rng)
    assert d.l1(p, q) == pytest.approx(np.abs(p - q).sum())
    assert d.l2(p, q) == pytest.approx(np.sqrt(((p - q) ** 2).sum()))
    for f in d.FEATURE_DISTANCES.values():
        assert f(p, p) == 0.0
        assert f(p, q) == pytest.approx(f(q, p))
