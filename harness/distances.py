"""Distances between the next-byte distributions of two order-D contexts.

Each distance is the counterpart of one used to cluster information sets in
imperfect-information games:

- ``emd_byte`` and ``emd_tree``: distribution-aware abstraction with the Earth
  Mover's Distance (Johanson et al. 2013; Ganzfried & Sandholm 2014). With a
  0/1 ground metric EMD is just total variation, so a ground metric is needed;
  both of these have a closed form, so the cost is O(256).
- ``emd_succ``: EMD whose ground distance comes from the game, not from a
  hand-made tree. In potential-aware abstraction the histogram is over
  non-ordinal next-round states and the ground distance between two of them is
  the distance between their next-round cluster means (Ganzfried & Sandholm
  2014). Here the next-round state after byte b is summarized by the model's
  own order-1 prediction after b, the ground distance between two bytes is the
  L1 distance between those predictions, and an average-linkage tree over the
  bytes turns it into a tree metric so the closed form still applies. One
  step of the potential-aware idea, not the full bottom-up algorithm: the
  successor is abstracted to its last byte, and nothing is iterated. Built
  from the prefix's order-1 counts (``successor_emd``).
- ``ochs_l2``: opponent cluster hand strength with L2 (Johanson et al. 2013),
  here the distribution's mass on the byte classes.
- merge cost in bits: the counterpart of Kroer & Sandholm's (2016)
  bound-minimizing distance, the increase in the objective if two clusters
  merge. ``hindsight`` is the agglomerative-IB cost (Slonim & Tishby 1999);
  ``adaptive`` is the code-length criterion of context quantization
  (Forchhammer & Wu 2007). ``parent`` (post-freeze, 2026-11-30) is the
  adaptive cost measured against the parent: a table's prior is the
  prediction it backs off to, so a merge is judged by what the shared table
  adds over the members' parents (``ParentMergeCost``).
- ``l1`` and ``l2``: plain baselines.

The feature distances are linear in p, so a count-weighted element-wise mean of
points has the mean's features, and k-means can run directly in feature space.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from scipy.special import gammaln, xlogy

N_SYMBOLS = 256
LN2 = np.log(2.0)

LETTER, DIGIT, WHITESPACE, PUNCTUATION, CONTROL, HIGH = range(6)
CLASS_NAMES = ("letter", "digit", "whitespace", "punctuation", "control", "high")
N_CLASSES = len(CLASS_NAMES)

# Edge weights of the class tree (CLAUDE.md: default 1; record them).
TREE_WEIGHTS = {"byte": 1.0, "pair": 1.0, "class": 1.0}


def is_letter(b: int) -> bool:
    return 0x41 <= b <= 0x5A or 0x61 <= b <= 0x7A


def byte_class(b: int) -> int:
    """The class of a byte: letter, digit, whitespace, punctuation, control or high."""
    if is_letter(b):
        return LETTER
    if 0x30 <= b <= 0x39:
        return DIGIT
    if b in (0x20, 0x09, 0x0A, 0x0B, 0x0C, 0x0D):
        return WHITESPACE
    if 0x21 <= b <= 0x7E:
        return PUNCTUATION
    return CONTROL if b < 0x80 else HIGH


def _build_tree() -> tuple[np.ndarray, np.ndarray]:
    """Edges of the class tree as (subtree membership, edge weight).

    The tree is byte -> case pair (a/A; other bytes are their own node) ->
    class -> root. Row e of the membership matrix marks the bytes below edge e.
    """
    rows: list[np.ndarray] = []
    weights: list[float] = []

    def add(members: list[int], w: float) -> None:
        row = np.zeros(N_SYMBOLS, dtype=bool)
        row[members] = True
        rows.append(row)
        weights.append(w)

    for b in range(N_SYMBOLS):  # byte -> its case pair, or directly -> its class
        add([b], TREE_WEIGHTS["byte"])
    for upper in range(0x41, 0x5B):  # case pair -> the letter class
        add([upper, upper + 0x20], TREE_WEIGHTS["pair"])
    for c in range(N_CLASSES):  # class -> root
        add([b for b in range(N_SYMBOLS) if byte_class(b) == c], TREE_WEIGHTS["class"])
    return np.array(rows), np.array(weights)


TREE_SUBTREES, TREE_EDGE_WEIGHTS = _build_tree()
CLASS_MEMBERS = TREE_SUBTREES[-N_CLASSES:]


def cdf_features(p: np.ndarray) -> np.ndarray:
    """L1 between these vectors is the byte-order EMD."""
    return np.cumsum(p, axis=-1)


def tree_features(p: np.ndarray) -> np.ndarray:
    """L1 between these vectors is the class-tree EMD: w_e * P(subtree below e)."""
    return (TREE_EDGE_WEIGHTS * (TREE_SUBTREES @ p.T).T)


def class_features(p: np.ndarray) -> np.ndarray:
    """OCHS-style features: the mass on each class node."""
    return (CLASS_MEMBERS @ p.T).T


def _identity(p: np.ndarray) -> np.ndarray:
    return p


@dataclass(frozen=True)
class FeatureDistance:
    """A distance computed as L1 or L2 between linear features of p."""

    name: str
    metric: str  # "l1" or "l2"
    features: Callable[[np.ndarray], np.ndarray]

    def __call__(self, p: np.ndarray, q: np.ndarray) -> float:
        d = self.features(np.asarray(p, float)) - self.features(np.asarray(q, float))
        return float(np.abs(d).sum() if self.metric == "l1" else np.sqrt((d * d).sum()))


emd_byte = FeatureDistance("emd_byte", "l1", cdf_features)
emd_tree = FeatureDistance("emd_tree", "l1", tree_features)
ochs_l2 = FeatureDistance("ochs_l2", "l2", class_features)
l1 = FeatureDistance("l1", "l1", _identity)
l2 = FeatureDistance("l2", "l2", _identity)

FEATURE_DISTANCES = {d.name: d for d in (emd_byte, emd_tree, ochs_l2, l1, l2)}

# Feature distances that are built from data (the prefix's order-1 counts), so
# they have no fixed entry above: see ``successor_emd``.
DATA_DISTANCES = ("emd_succ",)


def successor_distributions(order1_counts) -> tuple[np.ndarray, np.ndarray]:
    """What the model predicts after each byte, from the prefix's order-1 counts.

    Row b of the result is the Witten-Bell blend of the order-1 table of
    context b with order 0 and the uniform base (CLAUDE.md, Model), with the
    order-0 counts taken as the column sums of the order-1 counts. A byte that
    was never a context gets the order-0 prediction. Also returns which bytes
    occur as a next byte: only those can carry mass in a context's table.

    ``order1_counts`` is a (256, 256) array, row = context byte.
    """
    C = np.asarray(order1_counts, dtype=float)
    if C.shape != (N_SYMBOLS, N_SYMBOLS):
        raise ValueError(f"order-1 counts must be 256 x 256, got {C.shape}")
    n0 = C.sum(axis=0)
    N0, u0 = n0.sum(), float((n0 > 0).sum())
    p0 = (n0 + u0 / N_SYMBOLS) / (N0 + u0) if N0 > 0 else np.full(N_SYMBOLS, 1.0 / N_SYMBOLS)
    N = C.sum(axis=1, keepdims=True)
    u = (C > 0).sum(axis=1, keepdims=True).astype(float)
    with np.errstate(divide="ignore", invalid="ignore"):
        Q = np.where(N > 0, (C + u * p0) / (N + u), p0)
    return Q, n0 > 0


@dataclass(frozen=True)
class ByteTree:
    """A rooted tree whose leaves are bytes, stored as its edges.

    Row e of ``subtrees`` marks the bytes below edge e and ``weights[e]`` is
    its length. EMD under the tree's path metric is the sum over edges of
    w_e |P(subtree) - Q(subtree)|, so it is an L1 distance between ``features``.
    A byte outside every subtree is not in the tree.
    """

    subtrees: np.ndarray  # (n_edges, 256) bool
    weights: np.ndarray  # (n_edges,) float, all > 0

    def features(self, p: np.ndarray) -> np.ndarray:
        return self.weights * (self.subtrees @ np.asarray(p, float).T).T

    def path_metric(self) -> np.ndarray:
        """Path length between every two bytes: the edges that separate them."""
        s = self.subtrees.astype(float)
        above = self.weights @ s  # total edge length above each byte
        return above[:, None] + above[None, :] - 2.0 * (s.T * self.weights) @ s


def average_linkage_tree(points: np.ndarray, leaves: np.ndarray) -> ByteTree:
    """An average-linkage (UPGMA) tree over ``leaves``, with L1 between rows.

    ``points[i]`` belongs to byte ``leaves[i]``. Two leaves end up at path
    distance 2 x the height at which their clusters merged, which is the
    average L1 distance between the two clusters, so the tree metric is the
    ultrametric closest in that sense to the pairwise L1 distances. Ties go to
    the lowest pair of indices. Zero-length edges (identical rows) are left
    out: they separate nothing.
    """
    m = len(leaves)
    D = np.abs(points[:, None, :] - points[None, :, :]).sum(axis=2)
    np.fill_diagonal(D, np.inf)
    members = [np.array([int(b)]) for b in leaves]
    size = np.ones(m)
    height = np.zeros(m)
    rows: list[np.ndarray] = []
    weights: list[float] = []

    def edge(c: int, up: float) -> None:
        if up > height[c]:
            row = np.zeros(N_SYMBOLS, dtype=bool)
            row[members[c]] = True
            rows.append(row)
            weights.append(up - height[c])

    for _ in range(m - 1):
        flat = int(np.argmin(D))  # first minimum: the lowest (i, j)
        i, j = divmod(flat, m)
        i, j = min(i, j), max(i, j)
        h = max(D[i, j] / 2.0, height[i], height[j])
        edge(i, h)
        edge(j, h)
        merged = (size[i] * D[i] + size[j] * D[j]) / (size[i] + size[j])
        D[i], D[:, i] = merged, merged
        D[i, i] = np.inf
        D[j], D[:, j] = np.inf, np.inf
        members[i] = np.concatenate([members[i], members[j]])
        size[i] += size[j]
        height[i] = h
    return ByteTree(
        np.array(rows, dtype=bool).reshape(len(rows), N_SYMBOLS), np.array(weights, dtype=float)
    )


def successor_tree(order1_counts) -> ByteTree:
    """The byte tree behind ``emd_succ``: bytes that the model treats alike
    afterwards are close. See the module docstring."""
    Q, active = successor_distributions(order1_counts)
    leaves = np.flatnonzero(active)
    return average_linkage_tree(Q[leaves], leaves)


def successor_emd(order1_counts) -> FeatureDistance:
    """``emd_succ`` for one prefix, as a feature distance k-means can use."""
    return FeatureDistance("emd_succ", "l1", successor_tree(order1_counts).features)


def order1_matrix(contexts, counts) -> np.ndarray:
    """The (256, 256) array ``successor_emd`` takes, from order-1 ``Counts`` fields."""
    C = np.zeros((N_SYMBOLS, N_SYMBOLS), dtype=np.int64)
    if len(contexts):
        if any(len(c) != 1 for c in contexts):
            raise ValueError("emd_succ needs order-1 counts")
        C[[c[0] for c in contexts]] = counts.toarray()
    return C


def entropy_bits(n: np.ndarray) -> np.ndarray:
    """N H(p) in bits for count vectors along the last axis."""
    n = np.asarray(n, float)
    total = n.sum(axis=-1)
    return (xlogy(total, total) - xlogy(n, n).sum(axis=-1)) / LN2


# The adaptive merge cost's default alpha (chosen after the M2 calibration and
# the first M3 grid; docs/writeup.tex, "Grouping methods"). At alpha = 1/2 (KT)
# the cost overstates what merging rare contexts saves: it ranks real merges in
# the wrong direction in the M2 calibration, and is worse at every k in the
# M3 grid. alpha = 1/2 stays in the configs as the KT reference.
DEFAULT_ALPHA = 1.0 / 256


def dirichlet_code_length(n: np.ndarray, alpha: float = DEFAULT_ALPHA) -> float:
    """The Dirichlet-multinomial code length of count vector n, in bits.

    The cost of coding the counts' sequence adaptively with estimator
    (n_x + alpha) / (N + 256 alpha); alpha = 1/2 is the KT estimator.
    """
    n = np.asarray(n, float)
    a = N_SYMBOLS * alpha
    bits = gammaln(n.sum() + a) - gammaln(a) - (gammaln(n + alpha) - gammaln(alpha)).sum()
    return float(bits / LN2)


class MergeCost:
    """The bits a merge of two count vectors costs, in closed form.

    Both costs have the form F(N_a + N_b) - F(N_a) - F(N_b) minus the sum over
    x of f(a_x + b_x) - f(a_x) - f(b_x), with f(0) = 0, so only symbols in both
    supports contribute. ``hindsight`` uses F = f = n log2 n, and is >= 0.
    ``adaptive`` uses the Dirichlet-multinomial code length, and can be negative.
    """

    def __init__(self, kind: str, alpha: float = DEFAULT_ALPHA):
        if kind not in ("hindsight", "adaptive"):
            raise ValueError(f"unknown merge cost {kind!r}")
        if kind == "adaptive" and alpha <= 0:
            raise ValueError("alpha must be positive")
        self.kind = kind
        self.alpha = float(alpha)

    def f(self, n: np.ndarray) -> np.ndarray:
        n = np.asarray(n, float)
        if self.kind == "hindsight":
            return xlogy(n, n) / LN2
        return (gammaln(n + self.alpha) - gammaln(self.alpha)) / LN2

    def F(self, n: np.ndarray) -> np.ndarray:
        n = np.asarray(n, float)
        if self.kind == "hindsight":
            return xlogy(n, n) / LN2
        a = N_SYMBOLS * self.alpha
        return (gammaln(n + a) - gammaln(a)) / LN2

    def row(self, a: np.ndarray, B: np.ndarray) -> np.ndarray:
        """The cost of merging count vector ``a`` with each row of matrix ``B``."""
        support = np.flatnonzero(a)
        ax = a[support].astype(float)
        bx = B[:, support].astype(float)
        common = (self.f(ax + bx) - self.f(ax) - self.f(bx)).sum(axis=1)
        na, nb = float(a.sum()), B.sum(axis=1).astype(float)
        return self.F(na + nb) - self.F(na) - self.F(nb) - common

    def pair(self, a: np.ndarray, b: np.ndarray) -> float:
        return float(self.row(np.asarray(a), np.asarray(b)[None, :])[0])


# ---- the merge cost measured against the parent (post-freeze, 2026-11-30) ----

def blend_predictions(levels) -> tuple[dict[bytes, int], np.ndarray]:
    """The model's prediction at the split for every context of the top level.

    ``levels[d]`` is the order-d prefix ``Counts`` (``ctc counts --order d``),
    d = 0..top. Each order blends on top of the next lower one with Witten-Bell,
    p_c(x) = (n_c(x) + u_c p_parent(x)) / (N_c + u_c), down to the uniform
    order -1, as the model's unshared tables do (escape count = distinct
    symbols). Returns (context -> row, the p of each top-level context as a
    dense (n, 256) matrix), before the coder's floor.
    """
    index: dict[bytes, int] = {b"": 0}
    P = np.full((1, N_SYMBOLS), 1.0 / N_SYMBOLS)
    for d, c in enumerate(levels):
        if c.n_ctx and c.order != d:
            raise ValueError(f"levels[{d}] holds order-{c.order} contexts")
        dense = c.counts.toarray().astype(float)
        u = c.distinct().astype(float)
        n = dense.sum(axis=1)
        rows = np.fromiter((index[ctx[1:]] if d else 0 for ctx in c.contexts), dtype=np.int64,
                           count=c.n_ctx)
        P = (dense + u[:, None] * P[rows]) / (n + u)[:, None]
        index = {ctx: i for i, ctx in enumerate(c.contexts)}
    return index, P


class ParentMergeCost:
    """The adaptive merge cost measured against the parent, in bits.

    A grouped context reads its group's table and backs off to its own parent,
    with p(x) = (n_g(x) + e_g q(x)) / (N_g + e_g) (CLAUDE.md, Model). The
    ``adaptive`` cost scores a table against a uniform prior, which the model
    never uses; this one scores it against the prediction it backs off to, so
    a merge is judged by what the shared table adds over the members' parents
    (the parent is the next-coarser abstraction, as in Kroer & Sandholm's
    bound, where refining is judged against what it refines).

    A point is a row [n (256) | Q (256) | e]: its pooled counts, the sum over
    its contexts of N_s times the parent's prediction, and its escape count
    e = sum of u_s. All three add under a merge. A table's code length is the
    Dirichlet-multinomial with concentration e and prior mean q = Q / N, which
    is the sequential cost of (n(x) + e q(x)) / (N + e) from an empty table.
    Two approximations to the model: the escape count is held at its final
    value, and the members' parents are replaced by their count-weighted mean.
    A context seen once costs exactly -log2 q(x), what dropping it costs.
    The cost can be negative.
    """

    kind = "parent"
    width = 2 * N_SYMBOLS + 1

    @staticmethod
    def _log_prob(n: np.ndarray, Q: np.ndarray, e: np.ndarray) -> np.ndarray:
        """Natural-log Dirichlet-multinomial probability of each row's counts."""
        N = n.sum(axis=1)
        r, x = np.nonzero(n > 0)
        t = e[r] * Q[r, x] / N[r]
        terms = gammaln(n[r, x] + t) - gammaln(t)
        return gammaln(e) - gammaln(N + e) + np.bincount(r, terms, minlength=n.shape[0])

    def code_length(self, R: np.ndarray) -> np.ndarray:
        """Bits to code each row's counts from an empty table (rows as in the class doc)."""
        R = np.atleast_2d(np.asarray(R, float))
        S = N_SYMBOLS
        return -self._log_prob(R[:, :S], R[:, S:2 * S], R[:, 2 * S]) / LN2

    def row(self, a: np.ndarray, B: np.ndarray) -> np.ndarray:
        """The cost of merging point ``a`` with each row of ``B``."""
        a = np.asarray(a, float)
        B = np.atleast_2d(np.asarray(B, float))
        M = B + a
        return self.code_length(M) - self.code_length(a[None, :])[0] - self.code_length(B)

    def pair(self, a: np.ndarray, b: np.ndarray) -> float:
        return float(self.row(np.asarray(a), np.asarray(b)[None, :])[0])
