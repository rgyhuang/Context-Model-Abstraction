"""Distances between the next-byte distributions of two order-D contexts.

Each distance is the counterpart of one used to cluster information sets in
imperfect-information games:

- ``emd_byte`` and ``emd_tree``: distribution-aware abstraction with the Earth
  Mover's Distance (Johanson et al. 2013; Ganzfried & Sandholm 2014). With a
  0/1 ground metric EMD is just total variation, so a ground metric is needed;
  both of these have a closed form, so the cost is O(256).
- ``ochs_l2``: opponent cluster hand strength with L2 (Johanson et al. 2013),
  here the distribution's mass on the byte classes.
- merge cost in bits: the counterpart of Kroer & Sandholm's (2016)
  bound-minimizing distance, the increase in the objective if two clusters
  merge. ``hindsight`` is the agglomerative-IB cost (Slonim & Tishby 1999);
  ``adaptive`` is the code-length criterion of context quantization
  (Forchhammer & Wu 2007).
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


def entropy_bits(n: np.ndarray) -> np.ndarray:
    """N H(p) in bits for count vectors along the last axis."""
    n = np.asarray(n, float)
    total = n.sum(axis=-1)
    return (xlogy(total, total) - xlogy(n, n).sum(axis=-1)) / LN2


# The adaptive merge cost's default alpha (Roy, 2026-11-09). At alpha = 1/2 (KT)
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
