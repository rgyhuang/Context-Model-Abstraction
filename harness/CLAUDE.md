# harness/ — the Python side

The harness lists the corpus, reads and writes the files exchanged with `ctc`, keeps an independent reference model, and holds the distances and clustering that produce groupings. From M3 it will also hold the grid runner and the plots. The methods and protocol are specified in the root `CLAUDE.md`; this file covers working inside `harness/`.

## Division of labour with ctc

- **`ctc eval` computes every reported metric.** Python never computes a number that goes into a results row, with one exception: its own `hindsight_loss_bits` for a grouping, which must equal `ctc eval`'s (a required test).
- **The pipeline** is `ctc counts` (prefix only) → Python clustering → a group file → `ctc eval --reduce group:FILE.tsv` → a CSV row.
- **Clustering reads only the counts TSV.** It never reads the corpus file itself, which keeps the suffix out of it.

## Modules

| File | Role |
|---|---|
| `corpus.py` | The 25 evaluation files (`FILES`, Calgary then Canterbury, alphabetical), `BINARY_NAMES`, published sizes, `ENWIK_FILES` (enwik8 and enwik7, finalists only), and `corpus_files()`, which raises if anything is missing. `ptt5` is identical to `pic`: run it, but average over the 24 distinct files |
| `counts.py` | `load_counts(path) -> Counts` (`contexts: list[bytes]`, `counts`: CSR matrix of shape (n_ctx, 256), int64, plus `.totals()` = N_s and `.distinct()` = u_s), `write_counts`, `write_groups`, `load_groups`. Validation is strict, and every error is a `ValueError` starting `path:line:` |
| `distances.py` | Every distance in the root CLAUDE.md. `FEATURE_DISTANCES` (`emd_byte`, `emd_tree`, `ochs_l2`, `l1`, `l2`) are L1 or L2 between linear features of p, so a centroid's features are the mean of its members' features. `MergeCost("hindsight")` and `MergeCost("adaptive", alpha)` are the merge costs in bits; `row()` is the fast form |
| `clustering.py` | `lossless_prepass`, `kmeans_kl`, `kmeans_features`, `agglomerate` (returns an `Agglomeration`; `.labels(k)` gives any k, `.labels_no_gain()` is the RQ3 stop), `pairwise_cluster` (Brown et al. Algorithm 3), `bucket_ids`, `allocate_k`, `hindsight_loss`, `pruning_loss`, `min_count_mask`. `group_contexts(contexts, counts, GroupingConfig(...))` runs one recipe end to end, including the pre-pass and bucketing; with `min_count` > 1 it returns −1 for the contexts it leaves out |
| `make_groups.py` | CLI: counts TSV in, group file out, one recipe. `--min-count m` lists only contexts seen ≥ m times; pair it with `group:FILE+partial` |
| `grid.py` | `python -m harness.grid configs/NAME.toml`: the TOML grid runner, writing `results/NAME.csv`. Resumes from the rows already there. `min_count` in `[[grouping]]` makes a `+partial` row, with `k` as a fraction of the survivors' n_distinct |
| `plot.py` | `python -m harness.plot results/NAME.csv`: memory vs `heldout_bpb`, per-file panels, hindsight vs heldout. `+partial` series are named `… m≥N`, keep their parent's color and use marker X |
| `calibrate.py` | The adaptive-cost calibration: writes `results/m2_calibration.csv` and its summary |
| `reference_model.py` | An independent, stdlib-only implementation of the model in the root CLAUDE.md: `blend` (Witten–Bell p), `floored`, `distribution` (p′), `code_lengths`, `evaluate`, `prefix_counts`, `counts_tsv`, and `code_lengths_reduced` with `freeze`, `prune_count` and `grouped` (including `partial`) for the reductions, where every table blends with its escape count. Optional exact `Fraction` arithmetic |
| `m1_check.py` | Writes `results/m1_check.csv`: `ctc check` and `ctc eval` for every file, at D ∈ {4, 5}, under `none` and `depth:0..D−1` |
| `requirements.txt` | Exact pins for numpy, scipy, pandas, matplotlib, pot (imported as `ot`) and pytest |
| `tests/test_counts.py` | Loader round trips and malformed-input cases, plus the corpus list against the manifest |
| `tests/test_reference_model.py` | Hand-worked exact probabilities, internal consistency, and the `ctc eval` and `ctc counts` cross-checks |
| `tests/test_reference_reduced.py` | `ctc eval` under `none-frozen`, `prune-count` and `group:` (with and without `+grow`) against `reference_model.code_lengths_reduced`; the back-off to a context's own parent, in exact fractions; the calibration measurement |
| `tests/test_distances.py` | Merge-cost identities, the EMD closed forms against `ot.emd2`, class-tree structure |
| `tests/test_clustering.py` | Hindsight loss against brute force, pre-pass, monotone KL k-means, greedy against a naive implementation, Algorithm 3 against explicit loops, bucketing, identical group files for a seed, `min_count`, hindsight loss equal to `ctc`'s, also for `+partial` |
| `tests/test_grid.py` | Config loading, job expansion, spec strings and CSV keys, including `min_count`, and one worker run end to end |

## The reference model is a cross-check; keep it independent

- It was written from the spec without reading `ctc/src/`. Change it only when the spec in the root CLAUDE.md changes, working from the spec text rather than from the Rust code. The escape count and `partial` were added 2026-11-09 by an agent that had the Rust open, so for those two the independent check is the hand-worked fractions in `tests/test_reference_reduced.py`, not the separate authorship.
- If it disagrees with `ctc`, find out which one deviates from the spec before touching either.
- The tests compare `prefix_bits` and `suffix_bits` to a relative tolerance of 1e-9. In practice they agree to about 1e-14. Don't loosen the tolerance to make a test pass.

## Rules for new code here

- **Cost of the k-means variants.** `kmeans_features` costs about n_points × k × 256 per iteration, so it is the slow one. For large k use bucketing (`bucket_L` ≥ 1) or take k from `agglomerate`, which yields every k in one run. `kmeans_kl` is much cheaper because it exploits sparsity.
- **Name the game-abstraction idea** in each method's docstring, e.g. "distribution-aware EMD (Johanson et al. 2013)". The course asked us to stay close to the abstraction literature.
- **Deterministic.**
  - Sort before anything order-dependent, because Python's `set` and `dict` iteration over bytes and str changes with hash randomization.
  - Seed every RNG from the config seed.
  - Break ties (argmin, heap order) by lowest index.
  - Pin BLAS threads with `OMP_NUM_THREADS=1` so float sums reproduce.
  - The same counts, config and seed must give a byte-identical group file.
- **Provenance.**
  - Any script that writes to `results/` refuses to run on a dirty tree, which `m1_check.py` checks over `ctc`, `harness`, `scripts` and `configs`.
  - It takes `git_rev` from the binary's own JSON output and checks it equals HEAD.
  - Every row records the git commit, config and seed.
- **Scale.** Never form an n × n matrix over contexts. See the "Scale" note in the root CLAUDE.md.
- **Run as modules from the repository root:** `.venv/bin/python -m harness.NAME`. The modules import each other as `harness.x`.
- **Dependencies.** Add a dependency only with an exact pin in `requirements.txt`.

## Tests

- Run `.venv/bin/python -m pytest harness/tests -q` from the repository root.
- A session fixture builds the release binary with cargo. A failed build or a failing `ctc` command shows up as a test failure, not a skip.
- Tests that need `data/` skip when a file is missing, so run `scripts/get_data.sh` first for full coverage.
- The required tests are listed in the root CLAUDE.md under "Tests". Keep them passing: merge-cost identities, the EMD closed forms against `ot.emd2`, the monotone k-means objective, and hindsight loss that matches `ctc`.
