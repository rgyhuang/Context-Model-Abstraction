# harness/ — the Python side

The harness lists the corpus, reads and writes the files exchanged with `ctc`, keeps an independent reference model, and holds the distances and clustering that produce groupings, the grid runner, the plots and the slide figures. The methods and protocol are specified in the root `CLAUDE.md`; this file covers working inside `harness/`.

## Division of labour with ctc

- **`ctc eval` computes every reported metric.** Python never computes a number that goes into a results row, with one exception: its own `hindsight_loss_bits` for a grouping, which must equal `ctc eval`'s (a required test).
- **The pipeline** is `ctc counts` (prefix only) → Python clustering → a group file → `ctc eval --reduce group:FILE.tsv` → a CSV row.
- **Clustering reads only the counts TSV.** It never reads the corpus file itself, which keeps the suffix out of it.

## Modules

| File | Role |
|---|---|
| `corpus.py` | The 25 evaluation files (`FILES`, Calgary then Canterbury, alphabetical), `BINARY_NAMES`, published sizes, `ENWIK_FILES` (enwik8 and enwik7, finalists only), and `corpus_files()`, which raises if anything is missing. `ptt5` is identical to `pic`: run it, but average over the 24 distinct files |
| `counts.py` | `load_counts(path) -> Counts` (`contexts: list[bytes]`, `counts`: CSR matrix of shape (n_ctx, 256), int64, plus `.totals()` = N_s and `.distinct()` = u_s), `write_counts`, `write_groups`, `load_groups`. Validation is strict, and every error is a `ValueError` starting `path:line:` |
| `distances.py` | Every distance in the root CLAUDE.md. `FEATURE_DISTANCES` (`emd_byte`, `emd_tree`, `ochs_l2`, `l1`, `l2`) are L1 or L2 between linear features of p, so a centroid's features are the mean of its members' features. `MergeCost("hindsight")` and `MergeCost("adaptive", alpha)` are the merge costs in bits; `row()` is the fast form. `emd_succ` is the one distance built from data (`DATA_DISTANCES`): `successor_emd(order1_matrix(...))` takes the prefix's order-1 counts, turns the model's order-1 prediction after each byte into an average-linkage byte tree (`successor_tree`, a `ByteTree`), and returns the tree EMD as a `FeatureDistance`. It is one step of potential-aware abstraction, not the full algorithm. Post-freeze (2026-11-30): `ParentMergeCost` (distance `parent`) is the adaptive cost measured against the parent, on rows [counts | Σ N_s q_s | escape] that add under a merge, and `blend_predictions(levels)` gives the parents' predictions q from the order 0..D−1 counts |
| `clustering.py` | `lossless_prepass`, `kmeans_kl`, `kmeans_features`, `agglomerate` (returns an `Agglomeration`; `.labels(k)` gives any k, `.labels_no_gain()` is the RQ3 stop), `pairwise_cluster` (Brown et al. Algorithm 3), `bucket_ids`, `allocate_k`, `hindsight_loss`, `pruning_loss`, `min_count_mask`. `group_contexts(contexts, counts, GroupingConfig(...), distances=None)` runs one recipe end to end, including the pre-pass and bucketing; with `min_count` > 1 it returns −1 for the contexts it leaves out. `distances` hands in the data-built feature distances (`{"emd_succ": ...}`), which only k-means accepts. Post-freeze: `parent_state` (per-point `ParentState`) feeds `agglomerate(..., distance="parent", parent=state)`, and `drop_mask` marks the groups whose table does not pay for itself against the parents |
| `make_groups.py` | CLI: counts TSV in, group file out, one recipe. `--min-count m` lists only contexts seen ≥ m times; pair it with `group:FILE+partial`. `--distance emd_succ` needs `--order1-counts` (`ctc counts --order 1` of the same prefix) |
| `grid.py` | `python -m harness.grid configs/NAME.toml`: the TOML grid runner, writing `results/NAME.csv`. Resumes from the rows already there. `min_count` in `[[grouping]]` makes a `+partial` row, with `k` as a fraction of the survivors' n_distinct. `[[memory]]` tables (a `tag` plus `mem_ctx_bytes`, `mem_map_factor` or `mem_static_frozen`) evaluate every row once per variant and record the tag in `mem_variant`; `work = "OTHER"` reuses another config's counts and group files (never run two grids on one work directory at once); `distance = "emd_succ"` makes the worker take order-1 counts too; `distance = "parent"` (agglomerative) makes it take the order 0..D−1 counts, and `drop = true` with it writes `+partial` files (method `group+drop`) |
| `plot.py` | `python -m harness.plot results/NAME.csv`: memory vs `heldout_bpb`, per-file panels, hindsight vs heldout. `+partial` series are named `… m≥N`, keep their parent's color and use marker X. It expects one order and one memory variant per CSV, so it refuses the `m4_mem_*` files and cannot read `m4_kennedy` or `m4_enwik7`; those are drawn by `slides.py` |
| `slides.py` | `python -m harness.slides`: the talk's figures and `numbers.txt` in `results/slides/`, from the committed CSVs only. Each figure has a CSV of exactly what it draws, and `numbers.txt` gives every number `docs/presentation-outline.md` quotes with its results file and commit. It aggregates through `plot.prepare`, `plot.aggregate` and `plot.seed_summary`, so its numbers are the plots' numbers. Colors are fixed per method across figures (blue grouping, orange pruning, aqua prune-then-group) |
| `anatomy.py` | `python -m harness.anatomy`: post-freeze (2026-11-30) breakdown of the kennedy.xls result. Parses the file's BIFF2 records (`parse_biff2`), rebuilds the agglomerative L = 1 groupings and the L = 1 pre-pass of `m4_kennedy` (and stops unless each reproduces the committed `heldout_bpb`, and any cached grid file is byte-identical), runs `ctc eval --costs-out` for each method's best point, and writes `results/post_kennedy_*` (bits by record field, the column byte split by whether its context was seen in the first half, the table serving those contexts along the k sweep, and `numbers.txt`). Kennedy-specific by design |
| `post_freeze.py` | `python -m harness.post_freeze`: figures and `numbers.txt` for the post-freeze follow-ups in `results/post_freeze/`, from the committed CSVs only, with `slides.py`'s helpers and colors (violet: the parent cost; aqua: groups that may fall back to the parent). Item 2: `post_parent_d5`/`d4`, the parent cost with and without `drop`, against the headline grouping and pruning, and a check that the rerun baselines and hindsight rows equal the frozen grids'. Item 3: `post_recall_d5`/`d4`, the headline grouping and the drop variant at L = 0, 1, 2 (blues light to dark for L). Item 4: memory by part (orders below D, order-D keys, order-D tables) for each method's reported point, from the item-2 grids. `reproduction` checks every rerun row that an earlier grid also has |
| `calibrate.py` | The adaptive-cost calibration: writes `results/m2_calibration.csv` and its summary |
| `reference_model.py` | An independent, stdlib-only implementation of the model in the root CLAUDE.md: `blend` (Witten–Bell p), `floored`, `distribution` (p′), `code_lengths`, `evaluate`, `prefix_counts`, `counts_tsv`, and `code_lengths_reduced` with `freeze`, `prune_count` and `grouped` (including `partial`) for the reductions, where every table blends with its escape count. Optional exact `Fraction` arithmetic |
| `m1_check.py` | Writes `results/m1_check.csv`: `ctc check` and `ctc eval` for every file, at D ∈ {4, 5}, under `none` and `depth:0..D−1` |
| `requirements.txt` | Exact pins for numpy, scipy, pandas, matplotlib, pot (imported as `ot`) and pytest |
| `tests/test_counts.py` | Loader round trips and malformed-input cases, plus the corpus list against the manifest |
| `tests/test_reference_model.py` | Hand-worked exact probabilities, internal consistency, and the `ctc eval` and `ctc counts` cross-checks |
| `tests/test_reference_reduced.py` | `ctc eval` under `none-frozen`, `prune-count` and `group:` (with and without `+grow`) against `reference_model.code_lengths_reduced`; the back-off to a context's own parent, in exact fractions; the calibration measurement |
| `tests/test_distances.py` | Merge-cost identities, the EMD closed forms against `ot.emd2`, class-tree structure, and `emd_succ`: the order-1 blend by hand, the tree against scipy's average-linkage cophenetic distances, its EMD against `ot.emd2` |
| `tests/test_clustering.py` | Hindsight loss against brute force, pre-pass, monotone KL k-means, greedy against a naive implementation, Algorithm 3 against explicit loops, bucketing, identical group files for a seed, `min_count`, hindsight loss equal to `ctc`'s, also for `+partial` |
| `tests/test_slides.py` | The slide aggregation against the committed aggregate file, memory variants changing memory and not bits, and one full run of `slides.main` (skipped when the results CSVs are absent) |
| `tests/test_anatomy.py` | The BIFF2 labels on synthetic records, column roles and aliased columns, the alias-table statistics by hand, the sweep summary, and `ctc eval --costs-out` adding up to `prefix_bits` and `suffix_bits` under five specs |
| `tests/test_parent.py` | The parent predictions against the reference model's blend, the parent cost against the sequential product in any order and by hand, `parent_state` by brute force, the greedy against the naive one, buckets kept apart, and the drop rule by hand |
| `tests/test_post_freeze.py` | The equal-memory gap by hand, and one full run of `post_freeze.main` (skipped when the CSVs are absent) |
| `tests/test_grid.py` | Config loading, job expansion, spec strings and CSV keys, including `min_count` and memory variants, and worker runs end to end (the `+partial` control; memory variants with `emd_succ`; the parent cost with and without `drop`) |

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
