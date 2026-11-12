"""Write a group file from a `ctc counts` TSV (the group:FILE input of ctc).

Usage:
  .venv/bin/python -m harness.make_groups COUNTS.tsv GROUPS.tsv \
      --clustering kmeans --distance emd_byte --k 1000 [--bucket-l 0] [--seed 0] \
      [--alpha A] [--min-count M] [--order1-counts COUNTS1.tsv]
  --clustering: lossless | kmeans | agglomerative | pairwise
  --distance:   kl | hindsight | adaptive | emd_byte | emd_tree | emd_succ | ochs_l2 | l1 | l2
  --order1-counts is `ctc counts --order 1` of the same prefix; emd_succ builds
  its ground distance from it (kmeans only).
  --k 0 with agglomerative stops when no merge saves bits (the RQ3 setting).
  --alpha is the adaptive cost's Dirichlet parameter (default 1/256; 1/2 is KT).
  --min-count M clusters and lists only contexts seen at least M times; evaluate
  the file with group:FILE+partial, which drops the others.
"""

from __future__ import annotations

import argparse

import numpy as np

from harness.clustering import CLUSTERINGS, GroupingConfig, group_contexts, hindsight_loss
from harness.counts import load_counts, write_groups
from harness.distances import DATA_DISTANCES, DEFAULT_ALPHA, order1_matrix, successor_emd


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("counts")
    ap.add_argument("groups")
    ap.add_argument("--clustering", required=True, choices=CLUSTERINGS)
    ap.add_argument("--distance", default="")
    ap.add_argument("--k", type=int, default=0)
    ap.add_argument("--bucket-l", type=int, default=0)
    ap.add_argument("--alpha", type=float, default=DEFAULT_ALPHA)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--min-count", type=int, default=1)
    ap.add_argument("--order1-counts", default="")
    a = ap.parse_args()
    c = load_counts(a.counts)
    distances = None
    if a.distance in DATA_DISTANCES:
        if not a.order1_counts:
            ap.error(f"--distance {a.distance} needs --order1-counts")
        c1 = load_counts(a.order1_counts)
        distances = {a.distance: successor_emd(order1_matrix(c1.contexts, c1.counts))}
    cfg = GroupingConfig(
        clustering=a.clustering,
        distance=a.distance,
        k=a.k,
        bucket_L=a.bucket_l,
        alpha=a.alpha,
        seed=a.seed,
        min_count=a.min_count,
    )
    labels = group_contexts(c.contexts, c.counts, cfg, distances)
    kept = np.flatnonzero(labels >= 0)
    write_groups(a.groups, [c.contexts[i] for i in kept], labels[kept])
    print(
        f"{c.n_ctx} contexts, {kept.size} listed -> {len(set(labels[kept].tolist()))} groups, "
        f"grouping hindsight loss {hindsight_loss(c.counts, labels):.1f} bits"
    )


if __name__ == "__main__":
    main()
