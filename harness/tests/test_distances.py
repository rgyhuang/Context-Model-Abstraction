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


# ---------- emd_succ: a ground distance taken from the successors ----------


def random_order1(rng, alphabet=14, n=600):
    """Order-1 counts of a random byte string over a small alphabet."""
    data = rng.integers(40, 40 + alphabet, n)
    C = np.zeros((256, 256), dtype=np.int64)
    np.add.at(C, (data[:-1], data[1:]), 1)
    return C


def test_successor_distributions_are_the_order1_blend_by_hand():
    # Contexts a -> {a: 1, b: 1} and b -> {a: 2}; c is never a context.
    a, b, c = 97, 98, 99
    C = np.zeros((256, 256), dtype=np.int64)
    C[a, a], C[a, b], C[b, a] = 1, 1, 2
    Q, active = d.successor_distributions(C)
    assert np.flatnonzero(active).tolist() == [a, b]
    # Order 0 from the column sums {a: 3, b: 1}: N = 4, u = 2, uniform base.
    p0 = lambda n: (n + 2 / 256) / 6
    assert Q[a, a] == pytest.approx((1 + 2 * p0(3)) / 4)
    assert Q[a, b] == pytest.approx((1 + 2 * p0(1)) / 4)
    assert Q[a, c] == pytest.approx(2 * p0(0) / 4)
    assert Q[b, a] == pytest.approx((2 + p0(3)) / 3)
    assert Q[c, a] == pytest.approx(p0(3)) and Q[c, c] == pytest.approx(p0(0))
    assert Q.sum(axis=1) == pytest.approx(np.ones(256))
    # Two leaves: one merge, at half their L1 distance, so the path between
    # them is that distance.
    tree = d.successor_tree(C)
    gap = np.abs(Q[a] - Q[b]).sum()
    assert tree.weights == pytest.approx([gap / 2, gap / 2])
    assert tree.subtrees.sum(axis=1).tolist() == [1, 1]
    assert tree.path_metric()[a, b] == pytest.approx(gap)


@pytest.mark.parametrize("seed", range(10))
def test_successor_tree_is_the_average_linkage_ultrametric(seed):
    """The tree's path metric is scipy's cophenetic distance for average
    linkage over the L1 distances between the order-1 predictions."""
    from scipy.cluster.hierarchy import cophenet, linkage
    from scipy.spatial.distance import squareform

    C = random_order1(np.random.default_rng(seed))
    Q, active = d.successor_distributions(C)
    leaves = np.flatnonzero(active)
    tree = d.successor_tree(C)
    want = squareform(cophenet(linkage(Q[leaves], method="average", metric="cityblock")))
    got = tree.path_metric()[np.ix_(leaves, leaves)]
    assert got == pytest.approx(want, abs=1e-9)
    assert (tree.weights > 0).all()
    assert len(tree.weights) <= 2 * len(leaves) - 2
    # Bytes that never occur are outside the tree.
    assert not tree.subtrees[:, ~active].any()


@pytest.mark.parametrize("seed", range(15))
def test_successor_emd_matches_pot(seed):
    rng = np.random.default_rng(100 + seed)
    C = random_order1(rng)
    leaves = np.flatnonzero(C.sum(axis=0) > 0)
    fd = d.successor_emd(C)
    assert fd.name == "emd_succ" and fd.metric == "l1"
    M = d.successor_tree(C).path_metric()[np.ix_(leaves, leaves)]
    p, q = np.zeros(256), np.zeros(256)
    p[leaves], q[leaves] = rng.dirichlet(np.ones(len(leaves))), rng.dirichlet(np.ones(len(leaves)))
    assert fd(p, q) == pytest.approx(ot.emd2(p[leaves], q[leaves], np.ascontiguousarray(M)), abs=1e-9)


def test_successor_tree_edge_cases_and_determinism():
    # Bytes with identical successors are at distance zero: no edge separates them.
    C = np.zeros((256, 256), dtype=np.int64)
    C[1, 1], C[1, 2], C[2, 1], C[2, 2], C[3, 3], C[1, 3] = 2, 2, 2, 2, 5, 1
    C[2, 3] = 1
    tree = d.successor_tree(C)
    M = tree.path_metric()
    assert M[1, 2] == 0 and M[1, 3] > 0 and M[1, 3] == pytest.approx(M[2, 3])
    again = d.successor_tree(C)
    assert (tree.subtrees == again.subtrees).all() and (tree.weights == again.weights).all()
    # No data, or a single byte: an empty tree, and every distance is 0.
    for empty in (np.zeros((256, 256), dtype=np.int64), np.diag([0] * 255 + [4])):
        t = d.successor_tree(empty)
        assert t.subtrees.shape == (0, 256)
        assert t.features(np.full((3, 256), 1 / 256)).shape == (3, 0)
    with pytest.raises(ValueError):
        d.successor_distributions(np.zeros((4, 4)))


def test_order1_matrix_places_rows_by_context_byte():
    import scipy.sparse as sp

    counts = sp.csr_matrix(([3, 1, 2], ([0, 0, 1], [5, 7, 5])), shape=(2, 256), dtype=np.int64)
    C = d.order1_matrix([b"\x10", b"\x80"], counts)
    assert C.shape == (256, 256) and C.sum() == 6
    assert (C[0x10, 5], C[0x10, 7], C[0x80, 5]) == (3, 1, 2)
    assert d.order1_matrix([], sp.csr_matrix((0, 256), dtype=np.int64)).sum() == 0
    with pytest.raises(ValueError):
        d.order1_matrix([b"ab"], counts[:1])
