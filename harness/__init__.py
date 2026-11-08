"""Python harness: corpus list, groupings, grid runner. See harness/CLAUDE.md."""

import os

# Reproducible float sums: pin BLAS threads before numpy is first imported.
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_var, "1")
