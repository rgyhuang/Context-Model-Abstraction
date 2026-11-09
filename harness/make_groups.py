"""Write a group file from a `ctc counts` TSV (the group:FILE input of ctc).

Usage:
  .venv/bin/python -m harness.make_groups COUNTS.tsv GROUPS.tsv \
      --clustering kmeans --distance emd_byte --k 1000 [--bucket-l 0] [--seed 0] \
      [--alpha A] [--min-count M]
  --clustering: lossless | kmeans | agglomerative | pairwise
  --distance:   kl | hindsight | adaptive | emd_byte | emd_tree | ochs_l2 | l1 | l2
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
from harness.distances import DEFAULT_ALPHA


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
    a = ap.parse_args()
    c = load_counts(a.counts)
    cfg = GroupingConfig(
        clustering=a.clustering,
        distance=a.distance,
        k=a.k,
        bucket_L=a.bucket_l,
        alpha=a.alpha,
        seed=a.seed,
        min_count=a.min_count,
    )
    labels = group_contexts(c.contexts, c.counts, cfg)
    kept = np.flatnonzero(labels >= 0)
    write_groups(a.groups, [c.contexts[i] for i in kept], labels[kept])
    print(
        f"{c.n_ctx} contexts, {kept.size} listed -> {len(set(labels[kept].tolist()))} groups, "
        f"grouping hindsight loss {hindsight_loss(c.counts, labels):.1f} bits"
    )


if __name__ == "__main__":
    main()
