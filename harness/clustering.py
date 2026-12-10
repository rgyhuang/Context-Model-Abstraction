"""Clustering order-D contexts into groups that share one count table.

Each algorithm is one used to build information abstractions in games, and
every one weights a context by its count N_s, so the objective is bits:

- ``lossless_prepass``: GameShrink's merge of strategically identical
  information sets (Gilpin & Sandholm 2007). Lossless only on the data seen so
  far: two contexts with identical prefix statistics can differ later.
- ``kmeans_kl`` and ``kmeans_features``: k-means with k-means++ seeding and
  restarts (Johanson et al. 2013; Ganzfried & Sandholm 2014), with
  count-weighted element-wise mean centroids.
- ``agglomerate``: greedy merging by merge cost (Slonim & Tishby 1999; Brown
  et al. 1992); one run yields every k. With ``distance="parent"``
  (post-freeze, 2026-11-30) the cost is measured against each context's
  parent (``distances.ParentMergeCost``; the per-point data is
  ``parent_state``), and ``drop_mask`` lets a group fall back to its members'
  parents when its table does not pay for itself: each information set
  either shares a table or reverts to the next-coarser abstraction.
- ``pairwise_cluster``: Brown, Ganzfried & Sandholm 2015, Algorithm 3, for
  costs without centroids.
- Bucketing L: their hierarchical abstraction, a recall knob: only contexts
  sharing their last L bytes may share a group.
- ``min_count``: prune the rarely reached information sets, abstract the rest
  (the control of CLAUDE.md's ``group:FILE+partial``); thin tables never pool.
- ``emd_succ`` (k-means only): EMD with a ground distance taken from the
  successors, one step of potential-aware abstraction (Ganzfried & Sandholm
  2014); see ``harness.distances``.

Deterministic given a seed: every RNG is seeded, ties go to the lowest index,
and nothing depends on set iteration order.
"""

from __future__ import annotations

import heapq
from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np
import scipy.sparse as sp

from harness.distances import (DATA_DISTANCES, DEFAULT_ALPHA, FEATURE_DISTANCES, FeatureDistance, MergeCost,
                               ParentMergeCost)

_KL_NAMES = ("kl", "hindsight")


@dataclass
class Points:
    """Weighted points to cluster: the output of the lossless pre-pass."""

    counts: sp.csr_matrix  # pooled counts, shape (n_points, 256)
    members: np.ndarray  # context index -> point index
    buckets: np.ndarray  # point index -> bucket id

    @property
    def n(self) -> int:
        return self.counts.shape[0]

    @property
    def weights(self) -> np.ndarray:
        return np.asarray(self.counts.sum(axis=1), dtype=np.int64).ravel()


def bucket_ids(contexts: Sequence[bytes], L: int) -> np.ndarray:
    """Bucket of each context: its last L bytes, numbered in sorted order."""
    if L < 0:
        raise ValueError("L must be >= 0")
    if L == 0 or not contexts:
        return np.zeros(len(contexts), dtype=np.int64)
    if len(contexts[0]) < L:
        raise ValueError(f"L = {L} exceeds the context length {len(contexts[0])}")
    tails = [c[len(c) - L :] for c in contexts]
    index = {t: i for i, t in enumerate(sorted(set(tails)))}
    return np.fromiter((index[t] for t in tails), dtype=np.int64, count=len(tails))


def lossless_prepass(counts: sp.csr_matrix, buckets: np.ndarray | None = None) -> Points:
    """Merge contexts with identical next-byte distributions, per bucket.

    Loses zero hindsight bits and is distance 0 under every distance, so it
    changes no clustering; it only shrinks the input. Point order follows the
    first context of each point.
    """
    m = counts.sorted_indices()
    n = m.shape[0]
    if buckets is None:
        buckets = np.zeros(n, dtype=np.int64)
    keys: dict[tuple[int, bytes, bytes], int] = {}
    members = np.empty(n, dtype=np.int64)
    point_buckets: list[int] = []
    for i in range(n):
        lo, hi = m.indptr[i], m.indptr[i + 1]
        data = m.data[lo:hi]
        g = int(np.gcd.reduce(data)) if hi > lo else 1
        key = (int(buckets[i]), m.indices[lo:hi].tobytes(), (data // g).tobytes())
        j = keys.get(key)
        if j is None:
            j = keys[key] = len(keys)
            point_buckets.append(int(buckets[i]))
        members[i] = j
    rows = np.repeat(members, np.diff(m.indptr))
    pooled = sp.coo_matrix(
        (m.data, (rows, m.indices)), shape=(len(keys), m.shape[1]), dtype=np.int64
    ).tocsr()
    pooled.sort_indices()
    return Points(pooled, members, np.array(point_buckets, dtype=np.int64))


def _row_entropy_bits(m: sp.csr_matrix) -> np.ndarray:
    """N H(p) in bits for each row of a sparse count matrix."""
    data = np.asarray(m.data, float)
    total = np.asarray(m.sum(axis=1), float).ravel()
    per_row = np.bincount(
        np.repeat(np.arange(m.shape[0]), np.diff(m.indptr)),
        weights=data * np.log2(data),
        minlength=m.shape[0],
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        tot = np.where(total > 0, total * np.log2(total), 0.0)
    return tot - per_row


def min_count_mask(counts: sp.csr_matrix, min_count: int) -> np.ndarray:
    """Which contexts were seen at least ``min_count`` times."""
    return np.asarray(counts.sum(axis=1), dtype=np.int64).ravel() >= min_count


def pruning_loss(
    contexts: Sequence[bytes],
    counts: sp.csr_matrix,
    parent_contexts: Sequence[bytes],
    parent_counts: sp.csr_matrix,
    dropped: np.ndarray,
) -> float:
    """Bits lost by dropping contexts: Σ_s N_s KL(p_s || p_parent).

    The hindsight loss of pruning (Bartlett et al. 2010 delete the leaf whose
    removal least lowers the likelihood): a removed information set falls back
    on its ancestor. ``parent_*`` are the order D-1 counts of the same prefix.
    """
    idx = np.flatnonzero(dropped)
    if idx.size == 0:
        return 0.0
    index = {c: i for i, c in enumerate(parent_contexts)}
    rows = np.fromiter((index[contexts[i][1:]] for i in idx), dtype=np.int64, count=idx.size)
    child = counts.tocsr()[idx].sorted_indices()
    parent = parent_counts.tocsr()[rows]
    on_support = sp.csr_matrix(child.astype(bool).astype(np.int64).multiply(parent)).sorted_indices()
    if on_support.nnz != child.nnz:
        raise ValueError("a context has a next byte its parent never saw")
    n, q = np.asarray(child.data, float), np.asarray(on_support.data, float)
    per_row = np.diff(child.indptr)
    n_s = np.repeat(np.asarray(child.sum(axis=1), float).ravel(), per_row)
    n_p = np.repeat(np.asarray(parent.sum(axis=1), float).ravel(), per_row)
    return float(np.sum(n * (np.log2(n / n_s) - np.log2(q / n_p))))


def hindsight_loss(counts: sp.csr_matrix, labels: np.ndarray) -> float:
    """Bits a grouping loses on these counts: Σ_g N_g H(p_g) - Σ_s N_s H(p_s).

    Contexts labelled -1 (left out by ``min_count``) are not in the grouping.
    """
    m = counts.tocsr()
    labels = np.asarray(labels, dtype=np.int64)
    if (labels < 0).any():
        m, labels = m[labels >= 0], labels[labels >= 0]
    k = int(labels.max()) + 1 if labels.size else 0
    rows = labels[np.repeat(np.arange(m.shape[0]), np.diff(m.indptr))]
    pooled = sp.coo_matrix((m.data, (rows, m.indices)), shape=(k, m.shape[1])).tocsr()
    return float(_row_entropy_bits(pooled).sum() - _row_entropy_bits(m).sum())


def allocate_k(sizes: Sequence[int], k: int) -> list[int]:
    """Split k across buckets in proportion to their sizes, at least 1 each.

    Largest remainder; ties go to the lowest index. Never gives a bucket more
    groups than it has contexts.
    """
    sizes_a = np.asarray(sizes, dtype=np.int64)
    n = len(sizes_a)
    if n == 0:
        return []
    k = max(n, min(int(k), int(sizes_a.sum())))
    exact = sizes_a / sizes_a.sum() * k
    alloc = np.maximum(np.floor(exact).astype(np.int64), 1)
    alloc = np.minimum(alloc, sizes_a)
    # Hand out or take back the remainder, keeping 1 <= alloc <= size.
    remainder = exact - np.floor(exact)
    order = np.lexsort((np.arange(n), -remainder))
    while alloc.sum() < k:
        for i in order:
            if alloc.sum() == k:
                break
            if alloc[i] < sizes_a[i]:
                alloc[i] += 1
    order = np.lexsort((np.arange(n), remainder))
    while alloc.sum() > k:
        for i in order:
            if alloc.sum() == k:
                break
            if alloc[i] > 1:
                alloc[i] -= 1
    return [int(a) for a in alloc]


def _sample(p: np.ndarray, rng: np.random.Generator) -> int:
    """An index sampled proportionally to p (uniform if p sums to zero)."""
    total = p.sum()
    if not total > 0:
        return int(rng.integers(p.size))
    return min(int(np.searchsorted(np.cumsum(p), rng.random() * total, side="right")), p.size - 1)


def _fill_empty(labels: np.ndarray, cost: np.ndarray, k: int) -> np.ndarray:
    """Give each empty cluster the point furthest from its centroid.

    That point's cost drops to zero, so the objective does not increase.
    """
    labels = labels.copy()
    sizes = np.bincount(labels, minlength=k)
    empty = np.flatnonzero(sizes == 0)
    if empty.size == 0:
        return labels
    order = np.lexsort((np.arange(cost.size), -cost))
    pos = 0
    for g in empty:
        while pos < order.size and sizes[labels[order[pos]]] <= 1:
            pos += 1
        if pos == order.size:
            break  # every remaining cluster is a singleton; leave it empty
        i = order[pos]
        sizes[labels[i]] -= 1
        labels[i] = g
        sizes[g] = 1
        pos += 1
    return labels


def _dense(counts: sp.csr_matrix) -> np.ndarray:
    return counts.toarray().astype(np.int64)


def _kl_cost_to_centroids(
    counts: sp.csr_matrix, pooled: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Nearest centroid and the cost N_i KL(p_i || mu_g) in bits, for each point.

    A centroid with zero mass on a point's symbol is at infinite KL, which
    just rules it out; every point's own centroid covers its support.
    """
    n, k = counts.shape[0], pooled.shape[0]
    totals = pooled.sum(axis=1, keepdims=True).astype(float)
    with np.errstate(divide="ignore", invalid="ignore"):
        log_mu = np.log2(np.where(totals > 0, pooled / totals, 0.0))
    data = np.asarray(counts.data, float)
    n_i = np.asarray(counts.sum(axis=1), float).ravel()
    # Σ_x n_i(x) log2 p_i(x), the part of the cost that does not depend on g.
    self_term = np.bincount(
        np.repeat(np.arange(n), np.diff(counts.indptr)),
        weights=data * np.log2(data),
        minlength=n,
    ) - n_i * np.log2(np.maximum(n_i, 1.0))
    labels = np.empty(n, dtype=np.int64)
    cost = np.empty(n)
    batch = max(1, int(2e7 / max(k, 1) / 8))
    for lo in range(0, n, batch):
        rows = counts[lo : lo + batch]
        cross = rows @ log_mu.T  # (rows, k): Σ_x n_i(x) log2 mu_g(x)
        best = np.argmin(-cross, axis=1)  # first minimum: lowest index wins ties
        labels[lo : lo + batch] = best
        cost[lo : lo + batch] = -cross[np.arange(rows.shape[0]), best]
    return labels, cost + self_term


def _pool(counts: sp.csr_matrix, labels: np.ndarray, k: int) -> np.ndarray:
    """Dense pooled counts of each cluster."""
    rows = labels[np.repeat(np.arange(counts.shape[0]), np.diff(counts.indptr))]
    return sp.coo_matrix(
        (counts.data, (rows, counts.indices)), shape=(k, counts.shape[1]), dtype=np.int64
    ).toarray()


def _kmeanspp_merge_cost(A: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    """k-means++ seeding with the hindsight merge cost between point and seed.

    KL(p_s || seed) is infinite while seeds are single sparse points; the merge
    cost is finite and exactly the objective's increase if the point joins.
    """
    w = A.sum(axis=1).astype(float)
    cost_fn = MergeCost("hindsight")
    seeds = [_sample(w, rng)]
    best = cost_fn.row(A[seeds[0]], A)
    labels = np.zeros(A.shape[0], dtype=np.int64)
    for g in range(1, k):
        s = _sample(np.maximum(best, 0.0), rng)
        seeds.append(s)
        c = cost_fn.row(A[s], A)
        closer = c < best
        labels[closer] = g
        best[closer] = c[closer]
    return labels


def kmeans_kl(
    counts: sp.csr_matrix,
    k: int,
    rng: np.random.Generator,
    restarts: int = 3,
    max_iter: int = 50,
    trace: list[list[float]] | None = None,
) -> np.ndarray:
    """k-means with KL(p_s || mu_g) and count-weighted mean centroids.

    The objective Σ_s N_s KL(p_s || mu_g) is exactly the hindsight loss of the
    grouping, and each Lloyd step lowers it (Dhillon, Mallela & Kumar 2003).
    Seeding and the first assignment use the merge cost; the best of
    ``restarts`` runs is kept (the poker papers keep the lowest objective).
    With ``trace``, each restart's objective after every iteration is appended.
    """
    n = counts.shape[0]
    k = min(k, n)
    if k <= 0:
        return np.zeros(0, dtype=np.int64)
    A = _dense(counts)
    best_labels: np.ndarray | None = None
    best_obj = np.inf
    for _ in range(restarts):
        labels = _fill_empty(_kmeanspp_merge_cost(A, k, rng), np.ones(n), k)
        objs = [hindsight_loss(counts, labels)]
        for _ in range(max_iter):
            pooled = _pool(counts, labels, k)
            new, cost = _kl_cost_to_centroids(counts, pooled)
            new = _fill_empty(new, cost, k)
            changed = bool((new != labels).any())
            labels = new
            objs.append(hindsight_loss(counts, labels))
            if not changed:
                break
        if trace is not None:
            trace.append(objs)
        if objs[-1] < best_obj:
            best_obj, best_labels = objs[-1], labels.copy()
    assert best_labels is not None
    return best_labels


def _nearest(F: np.ndarray, C: np.ndarray, metric: str) -> tuple[np.ndarray, np.ndarray]:
    """Nearest centroid and its distance for each row of F, in batches."""
    n, k, d = F.shape[0], C.shape[0], F.shape[1]
    labels = np.empty(n, dtype=np.int64)
    dist = np.empty(n)
    batch = max(1, int(5e7 / max(k * d, 1)))
    for lo in range(0, n, batch):
        delta = F[lo : lo + batch, None, :] - C[None, :, :]
        d_batch = np.abs(delta).sum(axis=2) if metric == "l1" else np.sqrt((delta * delta).sum(axis=2))
        best = np.argmin(d_batch, axis=1)
        labels[lo : lo + batch] = best
        dist[lo : lo + batch] = d_batch[np.arange(d_batch.shape[0]), best]
    return labels, dist


def _to_centers(F: np.ndarray, c: np.ndarray, metric: str) -> np.ndarray:
    delta = F - c
    return np.abs(delta).sum(axis=1) if metric == "l1" else np.sqrt((delta * delta).sum(axis=1))


def kmeans_features(
    F: np.ndarray,
    w: np.ndarray,
    k: int,
    metric: str,
    rng: np.random.Generator,
    restarts: int = 3,
    max_iter: int = 50,
) -> np.ndarray:
    """k-means++ and Lloyd on linear features, with count-weighted centroids.

    Means rather than EMD barycenters, as in the poker papers. Keeps the
    restart with the lowest weighted sum of squared distances. Under L1-type
    distances Lloyd with means is a heuristic and need not be monotone.
    """
    n = F.shape[0]
    k = min(k, n)
    if k <= 0:
        return np.zeros(0, dtype=np.int64)
    w = np.asarray(w, float)
    best_labels: np.ndarray | None = None
    best_obj = np.inf
    for _ in range(restarts):
        seeds = [_sample(w, rng)]
        dmin = _to_centers(F, F[seeds[0]], metric)
        for _ in range(1, k):
            s = _sample(w * dmin * dmin, rng)
            seeds.append(s)
            dmin = np.minimum(dmin, _to_centers(F, F[s], metric))
        centers = F[seeds].copy()
        labels = np.full(n, -1, dtype=np.int64)
        for _ in range(max_iter):
            new, dist = _nearest(F, centers, metric)
            new = _fill_empty(new, w * dist * dist, k)
            changed = bool((new != labels).any())
            labels = new
            if not changed:
                break
            mass = np.bincount(labels, weights=w, minlength=k)
            sums = np.zeros_like(centers)
            np.add.at(sums, labels, F * w[:, None])
            nonzero = mass > 0
            centers[nonzero] = sums[nonzero] / mass[nonzero, None]
        _, dist = _nearest(F, centers, metric)
        obj = float((w * dist * dist).sum())
        if obj < best_obj:
            best_obj, best_labels = obj, labels.copy()
    assert best_labels is not None
    return best_labels


def _dense_prob(counts: sp.csr_matrix) -> np.ndarray:
    A = counts.toarray().astype(np.float64)
    return A / A.sum(axis=1, keepdims=True)


@dataclass
class Agglomeration:
    """A full greedy merge sequence over points; any k can be read off it."""

    n: int
    merges: list[tuple[float, int, int]]  # (cost, kept point, absorbed point)
    n_final: int  # clusters left after every merge (at least one per bucket)

    def labels(self, k: int) -> np.ndarray:
        """Dense cluster labels at k clusters (or as close as the merges allow)."""
        k = max(self.n_final, min(k, self.n))
        return self._cut(self.n - k)

    def labels_no_gain(self) -> np.ndarray:
        """Stop at the first merge that saves no bits (the RQ3 setting)."""
        steps = 0
        for cost, _, _ in self.merges:
            if cost >= 0:
                break
            steps += 1
        return self._cut(steps)

    def _cut(self, steps: int) -> np.ndarray:
        parent = np.arange(self.n)

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for _, a, b in self.merges[:steps]:
            parent[find(b)] = find(a)
        roots = np.array([find(i) for i in range(self.n)], dtype=np.int64)
        _, labels = np.unique(roots, return_inverse=True)
        return labels.astype(np.int64)


def _greedy_cell(A: np.ndarray, ids: np.ndarray, cost: MergeCost) -> list[tuple[float, int, int]]:
    """Greedy agglomeration inside one cell: (cost, kept id, absorbed id) in order."""
    m = A.shape[0]
    if m <= 1:
        return []
    A = A.copy()
    C = np.full((m, m), np.inf)
    for i in range(m - 1):
        c = cost.row(A[i], A[i + 1 :])
        C[i, i + 1 :] = c
        C[i + 1 :, i] = c
    nn = C.argmin(axis=1)
    nc = C[np.arange(m), nn]
    active = np.ones(m, dtype=bool)
    seq: list[tuple[float, int, int]] = []
    for _ in range(m - 1):
        # The lowest row index among the cheapest rows. Its partner is the neighbour that row
        # recorded, which on an exact tie need not be the lowest index; the run is still
        # deterministic, and the merge is still a cheapest pair.
        i = int(np.argmin(nc))
        j = int(nn[i])
        a, b = min(i, j), max(i, j)
        seq.append((float(nc[i]), int(ids[a]), int(ids[b])))
        A[a] += A[b]
        active[b] = False
        C[b, :] = np.inf
        C[:, b] = np.inf
        nc[b] = np.inf
        others = np.flatnonzero(active)
        others = others[others != a]
        if others.size == 0:
            break
        c = cost.row(A[a], A[others])
        C[a, others] = c
        C[others, a] = c
        nn[a] = int(C[a].argmin())
        nc[a] = C[a, nn[a]]
        stale = others[(nn[others] == a) | (nn[others] == b)]
        for r in stale:
            nn[r] = int(C[r].argmin())
            nc[r] = C[r, nn[r]]
        better = others[c < nc[others]]
        if better.size:
            nn[better] = a
            nc[better] = C[better, a]
    return seq


def _merge_sequences(
    sequences: list[list[tuple[float, int, int]]],
) -> list[tuple[float, int, int]]:
    """Interleave independent cells' merges, cheapest next merge first.

    Cells never interact, so taking the cheapest head at each step is exactly
    the global greedy order.
    """
    heads: list[tuple[float, int, int]] = []
    for c, seq in enumerate(sequences):
        if seq:
            heapq.heappush(heads, (seq[0][0], c, 0))
    out: list[tuple[float, int, int]] = []
    while heads:
        _, c, pos = heapq.heappop(heads)
        out.append(sequences[c][pos])
        if pos + 1 < len(sequences[c]):
            heapq.heappush(heads, (sequences[c][pos + 1][0], c, pos + 1))
    return out


@dataclass
class ParentState:
    """What ``ParentMergeCost`` needs per point, beyond its counts; all additive."""

    Q: np.ndarray  # (n_points, 256): sum over the point's contexts of N_s * the parent's prediction
    escape: np.ndarray  # (n_points,): sum of the contexts' distinct counts u_s
    drop_bits: np.ndarray  # (n_points,): bits of the point's counts under its contexts' parents

    def rows(self, points: Points, idx: np.ndarray | None = None) -> np.ndarray:
        """The points as [counts | Q | escape] rows (ParentMergeCost's layout)."""
        idx = np.arange(points.n) if idx is None else idx
        return np.hstack([_dense(points.counts[idx]), self.Q[idx], self.escape[idx, None]])


def parent_state(contexts: Sequence[bytes], counts: sp.csr_matrix, points: Points,
                 parent_index: dict[bytes, int], parent_pred: np.ndarray) -> ParentState:
    """Per-point parent data for ``agglomerate(..., distance="parent")``.

    ``parent_index`` and ``parent_pred`` are ``distances.blend_predictions`` of
    the order 0..D-1 prefix counts: each context's parent is its suffix one
    byte shorter, and its prediction is the model's blend at the split.
    """
    counts = counts.tocsr()
    rows = np.fromiter((parent_index[c[1:]] for c in contexts), dtype=np.int64, count=len(contexts))
    totals = np.asarray(counts.sum(axis=1), float).ravel()
    W = sp.csr_matrix((totals, (points.members, rows)), shape=(points.n, parent_pred.shape[0]))
    Q = np.asarray(W @ parent_pred)
    escape = np.bincount(points.members, np.diff(counts.indptr).astype(float), minlength=points.n)
    per_row = np.diff(counts.indptr)
    q = parent_pred[np.repeat(rows, per_row), counts.indices]
    bits = -counts.data * np.log2(q)
    drop = np.bincount(points.members, np.bincount(np.repeat(np.arange(len(contexts)), per_row), bits,
                                                   minlength=len(contexts)), minlength=points.n)
    return ParentState(Q=Q, escape=escape, drop_bits=drop)


def drop_mask(points: Points, state: ParentState, labels: np.ndarray) -> np.ndarray:
    """Per point: does its group fall back to the parents instead of keeping a table?

    ``labels`` are point labels. A group is dropped when coding its counts
    with its members' parents costs no more than learning its table
    (``ParentMergeCost.code_length``); on a tie it is dropped, since that also
    saves the memory. A context seen once always ties.
    """
    k = int(labels.max()) + 1
    R = np.zeros((k, ParentMergeCost.width))
    np.add.at(R, labels, state.rows(points))
    keep_bits = ParentMergeCost().code_length(R)
    drop_bits = np.bincount(labels, state.drop_bits, minlength=k)
    return (drop_bits <= keep_bits)[labels]


def agglomerate(
    points: Points,
    distance: str = "hindsight",
    alpha: float = DEFAULT_ALPHA,
    seed: int = 0,
    max_cell: int = 2000,
    parent: ParentState | None = None,
) -> Agglomeration:
    """Greedy agglomerative merging by merge cost.

    Candidate pairs are limited to the same bucket and the same most frequent
    next byte. A cell above ``max_cell`` points is pre-split with KL k-means
    first. When the cells are used up, the remaining clusters of each bucket
    merge freely, so one run yields every k down to one group per bucket.
    ``distance="parent"`` needs ``parent`` (``parent_state``).
    """
    if distance == "parent":
        if parent is None:
            raise ValueError("the parent merge cost needs parent_state(...)")
        cost = ParentMergeCost()
        A = parent.rows(points)
    elif distance in ("hindsight", "adaptive"):
        cost = MergeCost(distance, alpha)
        A = _dense(points.counts)
    else:
        raise ValueError("agglomerative clustering needs a merge cost: hindsight, adaptive or parent")
    top_byte = np.argmax(A[:, :256], axis=1)  # first maximum: the lowest byte on ties
    rng = np.random.default_rng(seed)
    cells: dict[tuple[int, int], list[int]] = {}
    for i in range(points.n):
        cells.setdefault((int(points.buckets[i]), int(top_byte[i])), []).append(i)

    parts: list[np.ndarray] = []
    for key in sorted(cells):
        parts.extend(_split_cell(np.array(cells[key]), points.counts, rng, max_cell))

    seqs = [_greedy_cell(A[p], p, cost) for p in parts]
    merges = _merge_sequences(seqs)

    # Representatives left in each bucket after the cell merges.
    absorbed = {b for _, _, b in merges}
    survivors: dict[int, list[int]] = {}
    for p in parts:
        for i in p:
            if int(i) not in absorbed:
                survivors.setdefault(int(points.buckets[i]), []).append(int(i))
    pooled = A.copy()
    for _, a, b in merges:
        pooled[a] += pooled[b]
    final_seqs = []
    for bucket in sorted(survivors):
        ids = np.array(survivors[bucket])
        final_seqs.append(_greedy_cell(pooled[ids], ids, cost))
    merges.extend(_merge_sequences(final_seqs))
    return Agglomeration(points.n, merges, n_final=len(survivors))


def _split_cell(
    idx: np.ndarray, counts: sp.csr_matrix, rng: np.random.Generator, max_cell: int
) -> list[np.ndarray]:
    """Break a too-large cell into parts of at most ``max_cell`` with KL k-means."""
    if idx.size <= max_cell:
        return [idx]
    k = int(np.ceil(idx.size / (max_cell / 2)))
    labels = kmeans_kl(counts[idx], k, rng, restarts=1, max_iter=20)
    parts: list[np.ndarray] = []
    for g in range(k):
        member = idx[labels == g]
        if member.size == idx.size:  # could not split; cut it arbitrarily
            return [member[i : i + max_cell] for i in range(0, member.size, max_cell)]
        if member.size:
            parts.extend(_split_cell(member, counts, rng, max_cell))
    return parts


def _pair_matrix(points: Points, idx: np.ndarray, distance: str, alpha: float) -> np.ndarray:
    """Pairwise distances among the points in ``idx``."""
    m = idx.size
    A = _dense(points.counts[idx])
    if distance in ("hindsight", "adaptive"):
        cost = MergeCost(distance, alpha)
        D = np.empty((m, m))
        for i in range(m):
            D[i] = cost.row(A[i], A)
        np.fill_diagonal(D, 0.0)
        return D
    fd = FEATURE_DISTANCES[distance]
    F = fd.features(A / A.sum(axis=1, keepdims=True))
    D = np.empty((m, m))
    for i in range(m):
        D[i] = _to_centers(F, F[i], fd.metric)
    return D


def pairwise_cluster(
    D: np.ndarray,
    k: int,
    rng: np.random.Generator,
    w: np.ndarray | None = None,
    max_iter: int = 50,
) -> np.ndarray:
    """Brown, Ganzfried & Sandholm 2015, Algorithm 3.

    k-means++ on the pairwise distances (which need only point-to-point
    distances), then each iteration assigns every point to the cluster with
    the smallest *sum* of distances to its current members. Weights ``w`` scale
    each member's contribution; a merge cost is already in bits, so callers
    pass no weights for one. Negative costs are clipped to 0 only for sampling.
    Empty clusters are skipped. O(M^2) per iteration.
    """
    n = D.shape[0]
    k = min(k, n)
    if k <= 0:
        return np.zeros(0, dtype=np.int64)
    wt = np.ones(n) if w is None else np.asarray(w, float)
    seeds = [_sample(wt, rng)]
    dmin = np.maximum(D[seeds[0]], 0.0)
    labels = np.zeros(n, dtype=np.int64)
    for g in range(1, k):
        s = _sample(wt * dmin * dmin, rng)
        seeds.append(s)
        d = np.maximum(D[s], 0.0)
        closer = d < dmin
        labels[closer] = g
        dmin[closer] = d[closer]
    labels[seeds] = np.arange(k)
    for _ in range(max_iter):
        one_hot = np.zeros((n, k))
        one_hot[np.arange(n), labels] = wt
        sums = D @ one_hot  # (n, k): Σ_j in g w_j d_ij
        sums[:, one_hot.sum(axis=0) == 0] = np.inf
        new = np.argmin(sums, axis=1)
        if (new == labels).all():
            break
        labels = new
    _, dense = np.unique(labels, return_inverse=True)
    return dense.astype(np.int64)


def _pairwise_bucket(
    points: Points,
    idx: np.ndarray,
    k: int,
    distance: str,
    alpha: float,
    rng: np.random.Generator,
    top_m: int,
) -> np.ndarray:
    """Algorithm 3 on the top-M points of a bucket by count; the rest join the
    cluster with the smallest sum of distances to its members."""
    uses_counts = distance in ("hindsight", "adaptive")
    w = points.weights[idx].astype(float)
    if idx.size <= top_m:
        D = _pair_matrix(points, idx, distance, alpha)
        return pairwise_cluster(D, k, rng, None if uses_counts else w)
    order = np.lexsort((np.arange(idx.size), -w))
    top, rest = order[:top_m], order[top_m:]
    D = _pair_matrix(points, idx[top], distance, alpha)
    top_labels = pairwise_cluster(D, k, rng, None if uses_counts else w[top])
    labels = np.empty(idx.size, dtype=np.int64)
    labels[top] = top_labels
    A = _dense(points.counts[idx])
    n_groups = int(top_labels.max()) + 1
    member_w = np.ones(top_m) if uses_counts else w[top]
    if uses_counts:
        cost = MergeCost(distance, alpha)
        for r in rest:
            d = cost.row(A[r], A[top])
            labels[r] = int(np.argmin(np.bincount(top_labels, weights=d * member_w, minlength=n_groups)))
    else:
        fd = FEATURE_DISTANCES[distance]
        F = fd.features(A / A.sum(axis=1, keepdims=True))
        for r in rest:
            d = _to_centers(F[top], F[r], fd.metric)
            labels[r] = int(np.argmin(np.bincount(top_labels, weights=d * member_w, minlength=n_groups)))
    return labels


CLUSTERINGS = ("lossless", "kmeans", "agglomerative", "pairwise")


@dataclass(frozen=True)
class GroupingConfig:
    """One grouping recipe, as named in the results CSV."""

    clustering: str
    distance: str = ""
    k: int = 0  # 0 for "lossless", or the no-gain stopping rule
    bucket_L: int = 0
    alpha: float = DEFAULT_ALPHA
    seed: int = 0
    restarts: int = 3
    max_iter: int = 50
    top_m: int = 2000
    min_count: int = 1  # contexts seen fewer times are left out (needs +partial)


def group_contexts(
    contexts: Sequence[bytes],
    counts: sp.csr_matrix,
    cfg: GroupingConfig,
    distances: dict[str, FeatureDistance] | None = None,
) -> np.ndarray:
    """Group ids, one per context, for this recipe. See the module docstring.

    With ``cfg.min_count`` > 1, contexts seen fewer times get id -1: they are
    removed before bucketing and the pre-pass, and ctc's ``+partial`` drops
    them. The file written from these labels lists only the others.

    ``distances`` supplies the feature distances that are built from data
    (``DATA_DISTANCES``, e.g. ``{"emd_succ": successor_emd(...)}``); k-means only.
    """
    if cfg.clustering not in CLUSTERINGS:
        raise ValueError(f"unknown clustering {cfg.clustering!r}")
    if cfg.distance in DATA_DISTANCES and cfg.clustering != "kmeans":
        raise ValueError(f"{cfg.distance} is implemented for kmeans only")
    if cfg.min_count > 1:
        kept = np.flatnonzero(min_count_mask(counts, cfg.min_count))
        labels = np.full(len(contexts), -1, dtype=np.int64)
        if kept.size:
            labels[kept] = group_contexts(
                [contexts[i] for i in kept], counts[kept], replace(cfg, min_count=1), distances
            )
        return labels
    buckets = bucket_ids(contexts, cfg.bucket_L)
    points = lossless_prepass(counts, buckets)
    if cfg.clustering == "lossless":
        return points.members.copy()

    rng = np.random.default_rng(cfg.seed)
    if cfg.clustering == "agglomerative":
        tree = agglomerate(points, cfg.distance, cfg.alpha, cfg.seed)
        labels = tree.labels_no_gain() if cfg.k == 0 else tree.labels(cfg.k)
        return labels[points.members]

    if cfg.k <= 0:
        raise ValueError(f"{cfg.clustering} needs k >= 1")
    bucket_values = np.unique(points.buckets)
    context_sizes = np.bincount(points.buckets[points.members], minlength=int(bucket_values.max()) + 1)
    alloc = allocate_k([int(context_sizes[b]) for b in bucket_values], cfg.k)
    labels = np.empty(points.n, dtype=np.int64)
    next_id = 0
    for b, k_b in zip(bucket_values, alloc):
        idx = np.flatnonzero(points.buckets == b)
        # At most one group per distinct point. The groups cut here are not passed to other
        # buckets, so k-means can build fewer than k groups.
        k_b = min(k_b, idx.size)
        sub = points.counts[idx]
        if cfg.clustering == "kmeans":
            local = _kmeans_bucket(sub, k_b, cfg, rng, distances)
        else:
            local = _pairwise_bucket(points, idx, k_b, cfg.distance, cfg.alpha, rng, cfg.top_m)
        _, local = np.unique(local, return_inverse=True)
        labels[idx] = local + next_id
        next_id += int(local.max()) + 1
    return labels[points.members]


def _feature_distance(name: str, distances: dict[str, FeatureDistance] | None) -> FeatureDistance:
    if distances and name in distances:
        return distances[name]
    if name in DATA_DISTANCES:
        raise ValueError(f"{name} is built from the prefix's order-1 counts: pass it in `distances`")
    if name not in FEATURE_DISTANCES:
        raise ValueError(f"unknown distance {name!r}")
    return FEATURE_DISTANCES[name]


def _kmeans_bucket(
    sub: sp.csr_matrix,
    k: int,
    cfg: GroupingConfig,
    rng: np.random.Generator,
    distances: dict[str, FeatureDistance] | None = None,
) -> np.ndarray:
    if cfg.distance in _KL_NAMES:
        return kmeans_kl(sub, k, rng, cfg.restarts, cfg.max_iter)
    if cfg.distance == "adaptive":
        raise ValueError("the adaptive cost has no centroid: use agglomerative or pairwise")
    fd = _feature_distance(cfg.distance, distances)
    w = np.asarray(sub.sum(axis=1), float).ravel()
    F = fd.features(_dense_prob(sub))
    return kmeans_features(F, w, k, fd.metric, rng, cfg.restarts, cfg.max_iter)
