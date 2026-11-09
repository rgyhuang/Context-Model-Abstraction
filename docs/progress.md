# Progress log

## Open questions for Roy

1. **α for the adaptive merge cost: the grid answers this.** α = 1/256 is better than α = 1/2 at every k on text (e.g. 2.269 vs 2.338 at k = n_distinct/2) and equal or better on binary, and the no-gain stop at α = 1/2 collapses text to a quarter as many groups as α = 1/256 for 0.08 bpb worse. Unless you object, α = 1/256 becomes the default in CLAUDE.md and α = 1/2 is reported as the KT reference.
2. **The memory floor (orders 0..4) is 47% of `none`'s memory on text and 58% on binary**, and every grouping curve lives in the 1–2.5 MB just above it. It compresses the x-axis but does not dominate it; the `top_memory` plots show the same curves on a log axis above the floor. I'd leave "grouping orders below D" at P2.

## Resolved 2026-11-09

**The pooled-table blend → both fixes, (c1) as the model amendment and (b) as the control.** Roy approved changing how the model reads a *shared* table: the escape count e_g = Σ members' u_s replaces u_g (CLAUDE.md, Model), which restores the parent's weight to what the members had separately and leaves every unshared table bit-identical. The method-level control, `group:FILE+partial` with `--min-count m` (prune the rare contexts, group the survivors), runs alongside. The first M3 grids are kept as `results/m3_d5_wb.csv` and `m3_d4_wb.csv` (stock Witten–Bell) so the before/after is itself a result: the learner's share of the grouping-vs-pruning gap. The task brief for the implementing agent is [`docs/handoff-2026-11-09.md`](handoff-2026-11-09.md). The original question, for the record:

> Grouping loses to pruning on text because of how the model blends a shared table, not because of the distances. The M3 grid puts every grouping curve 0.15–0.2 bpb above `prune-greedy` at equal memory on text, and the *lossless* pre-pass alone, which loses exactly 0 bits in hindsight, costs +0.17 bpb. The pre-pass pools thousands of once-seen contexts with the same next byte into one table with N_g in the hundreds and u_g = 1, so the Witten–Bell weight u_g/(N_g + u_g) of the informative order-4 parent drops to under 1%, where separate N = 1 tables would each give the parent half the weight. Options: (a) report as is; (b) prune rare contexts first and group only the survivors; (c) blend a shared table with the parent using a weight that reflects how many contexts it pools.

## Resolved 2026-11-02 (afternoon session)

The three questions from the morning session were answered by Roy as follows and implemented (commits `2cdd286`–`f0b22e8`):

1. **Size check / coder floor → option (b), the floor is part of the model.** The prediction is now p′(x) = (1 − 2⁻⁸)·p(x) + 2⁻¹⁶, which is the quantizer written as a probability, and `eval` charges −log2 p′. The size check is two-sided again. Reason: the gap between `eval` and the real size was method-dependent (it grows with model confidence: mean bytes below the floor per file were 434 at `depth:2`, 908 at `depth:3`, 1411 at `depth:4`, 2031 at `none`), and 1–3.6% is larger than the differences between methods we expect to measure. Confirmed by the rerun: with the floor charged, the `depth:4`-vs-`none` gap at D = 5 shrank from 1.1% to 0.4% on text and reversed sign on binary (table below). The quantizer was also changed from truncation to rounding (`freq = 1 + round(p·(2¹⁶−256))`), which is unbiased against p′; with truncation `kennedy.xls` still missed the 1% bound (+1.09%). Real vs ideal is now +0.03% to +0.14% on every file over 50 KB; the small files' remainder is the ~10-byte header.
2. **Order → run both D = 5 (primary) and D = 4 (secondary), pre-registered before any grouping result exists.** At D = 5, `depth:D−1` is the point to beat and RQ1 coincides with RQ3; at D = 4 `none` beats `depth:3` by ~6% on text, giving RQ1 its classic trade-off and better-populated contexts for RQ2. Recorded in CLAUDE.md (Evaluation protocol, M3). `m1_check` now records both orders.
3. **Renamed `claude.md` → `CLAUDE.md`** (`git mv`). The root LaTeX build artifacts were deleted (already gitignored).

## Status (2026-11-08, evening)

**M3 P0 is done at D = 5 and D = 4.** `harness/grid.py` (TOML config → `results/NAME.csv`), `harness/plot.py` (memory-vs-bpb per file kind, per-file panels, hindsight-vs-heldout), and the configs `configs/m3_d5.toml`, `m3_d4.toml`, `m3_d5_dist.toml` exist and are tested. The D = 5 grid is 3,625 rows (25 files × 145 points) and took 16 minutes on 12 cores, the D = 4 grid 3,600 rows in 8; book1's EMD k-means is the long pole. Results and the RQ summary are below.

**Next, in order:** (0) the escape-count amendment and the `+partial` control per `docs/handoff-2026-11-09.md`, then the reruns; (1) done; (2) `m3_d5_dist` (emd_byte, l1, l2 k-means and pairwise/emd_tree, 1 seed) for the full RQ2 cross; (3) whichever of options (b)/(c) in question 1 Roy picks; (4) M4: the memory-constant sensitivity plots (`--mem-ctx-bytes 4|16`, `--mem-map-factor 1.23`), an L sweep for the merge-cost methods, enwik7 for `prune-greedy`, `agglomerative/hindsight L=1` and `kmeans/emd_tree L=1`; online grouping only if time allows. Freeze Nov 13.

**Review of M2 (this session).** The M2 code was reviewed against CLAUDE.md and the papers; it is correct and the tests cover CLAUDE.md's list. Two small fixes landed (`9ea23de`): `calibrate.py` seeded its RNG with the file name's *length* (seven groups of corpus files share one), and the group-file determinism test ran in one process, so it could not catch Python's per-process hash randomization; it now runs `make_groups` under two `PYTHONHASHSEED`s. Also verified by hand: the interleaving of per-cell greedy merges is exactly the global greedy order; the KL k-means refill step is monotone; the merge-cost decomposition onto common support.

**M2 is done** (two days past its Nov 6 date). Every baseline, `group:FILE` with `+grow`, the memory model, the distances, the clustering methods and the calibration check are implemented and tested. All 25 corpus files round-trip under every method and pass both two-sided size checks (`ctc/tests/corpus.rs`).

**What's left unverified.** Slonim & Tishby's paper couldn't be downloaded (the connection timed out). The agglomerative criterion comes from CLAUDE.md and is pinned by the required identity test (hindsight cost = entropy difference = N_g × weighted JS).

## Decisions (with reasons)

### M3 (2026-11-08)

- **Grouping sizes are fractions of `n_distinct`, baseline sizes of `n_ctx`.** CLAUDE.md's sweep is k from n/2 to n/64 with n = `n_ctx`, but no clustering can have more groups than the points the lossless pre-pass leaves, and the pre-pass leaves 4–15% of contexts on text and 0.5% on kennedy.xls (123,444 → 594), so fractions of `n_ctx` would all land on the pre-pass. The CSV's `k_of` column says which base a row's `k_frac` uses; `n_groups` is always the real table count.
- **Aggregation over files is by sum.** A point's memory and bits are summed over the kind's distinct files (`ptt5` dropped), so "equal memory" means one setting applied to the whole set, and `heldout_bpb` = total suffix bits / total suffix bytes. Points missing on any file are dropped from the aggregate. Seeded methods: mean over 3 seeds with a min–max band. `results/plots/NAME_agg.csv` holds the aggregated points.
- **Agglomerative runs once per (file, distance, α, L) and every k is read off the tree**, including the no-gain stop; its clustering time is shared equally among the rows it yields (`cluster_s`).
- **The grid's Python hindsight loss must equal `ctc eval`'s or the run aborts** (`hindsight_py_bits`); it did on all 2,000 grouping rows.
- **`k` holds the spec's own parameter** (d, m, the number dropped for `prune-greedy`, K, k), so a row's `spec` is reconstructible; plots use `memory_bytes`, never `k`.
- **The D = 5 grid's methods.** Baselines; the pre-pass frozen and `+grow`; agglomerative hindsight at L = 0 and L = 1; agglomerative adaptive at α ∈ {1/2, 1/256}, L = 0, every k plus the no-gain stop, frozen and `+grow`; k-means with KL, class-tree EMD and OCHS-L2 at L = 1 (3 seeds × 3 restarts); pairwise/adaptive (Algorithm 3) at L = 2. Byte-order EMD, L1 and L2 k-means and pairwise/emd_tree are in `m3_d5_dist` with one seed because they cost 1–2 minutes per point on book1.
- **`work/` is gitignored.** Counts and group files are reproducible from the CSV's config, seed and `git_rev`; the determinism test guarantees it.

### M2 (2026-11-08)

- **The reduced structure is built once, at the split; before it every method runs the full model.** That follows CLAUDE.md, and it means `prefix_bits` is the same across methods, so `heldout_bpb` differences come only from the reduction (`depth:d` aside, which is shallower from the start).
- **`random:k` is balanced: a seeded shuffle of the sorted contexts, then position mod k.** CLAUDE.md's test needs k = n_ctx to reproduce `none-frozen`, so `random:k` has to be a bijection there. Independent uniform draws would not be.
- **A group file applied at the split must list exactly the prefix's contexts, or `ctc` refuses it.** A listed context the prefix never saw would mean the clustering read the suffix, so this doubles as a leakage guard.
- **Bits per grouped context use the actual number of groups** (⌈log2 n_groups⌉), not the k requested. `hash:K` charges all K tables even if a slot is never used.
- **`n_groups` is the number of order-D count tables held after the build:** the groups, K for `hash:K`, the surviving contexts for pruning and `none-frozen`, and 0 for `depth:d` with d < D. `memory_bytes` is the total; `memory_lower_bytes` is orders below D, which is the floor to mark on the plots.
- **`--mem-ctx-bytes` and `--mem-map-factor`** let the pre-freeze sensitivity plots change the constants without changing the memory code.
- **`--apply-at-start`** applies a group file from the first byte. CLAUDE.md's calibration needs "the exact Witten–Bell bits lost when only that pair is merged" on the prefix, and the structure normally appears only at the split.
- **Compressed format v2** stores the split, the spec's parameters, the seed for `random:`, and a 32-bit hash of the group file. A group file is side information: the decoder must be handed the same file and refuses a different one.
- **`prune-greedy` ranks by KL, so a file it compressed is guaranteed to decode only with the same binary** (libm logs). Other methods keep logs out of the coding path.
- **Class tree.** A letter byte has an edge to its case pair, and the pair has an edge to the letter class; every other byte has one edge to its class; each class has an edge to the root. All weights are 1. So a↔A is 2, a↔b is 4, 0↔1 is 2, and a letter to a non-letter is 5. Whitespace is space, tab, LF, VT, FF and CR; control is the other bytes below 0x20 plus 0x7F.
- **k-means++ sampling** is ∝ N_s · d² for feature distances. For KL it is ∝ the hindsight merge cost, which is already in bits and already squared-like (KL is a Bregman divergence). The best of 3 restarts is the lowest weighted within-cluster sum of squares (Ganzfried & Sandholm) for feature distances and the lowest hindsight loss for KL.
- **Empty clusters are refilled with the point furthest from its centroid.** That point's cost falls to zero, so the KL objective stays monotone (tested).
- **Agglomeration runs each cell independently, then interleaves the merge lists cheapest-next-first.** Cells don't interact, so this is exactly the global greedy order, and far cheaper than one big priority queue. When the cells are used up, the remaining clusters in each bucket merge freely, so one run reaches every k down to one group per bucket. The no-gain stop never crosses into that phase unless every cell merged at a saving.
- **Algorithm 3 skips empty clusters.** An empty cluster's sum of distances is 0, which would otherwise attract every point. Member weights apply to feature distances only, because a merge cost is already in bits.
- **The lossless pre-pass runs inside each bucket,** so a grouping at L ≥ 1 can never mix buckets. `harness/__init__.py` pins BLAS threads, as CLAUDE.md asks.
- **The reference model now covers `none-frozen`, `prune-count` and `group:`,** so the new `eval` semantics have the same independent check as the base model. It was written from the spec text in CLAUDE.md.

### M1 and earlier

- **The coder's floor is part of the model (2026-11-02, Roy's call; see Resolved above).** `Model::prob`/`distribution` return the Witten–Bell blend p; `model::floored` maps it to p′ = (1 − 2⁻⁸)p + 2⁻¹⁶; `eval` and `compress`'s `ideal_bits` charge −log2 p′; the coder quantizes p with `freq = 1 + round(p·(2¹⁶−256))`, the most probable symbol absorbing the ±128 rounding difference. The Python reference model has the same split (`blend` vs `distribution`/`code_lengths`) with hand-worked exact fractions. Compressed bytes changed only through the rounding; the floor itself changes only what `eval` reports.
- **Two orders, D = 5 and D = 4 (2026-11-02, Roy's call).** Fixed before any grouping result; see CLAUDE.md.
- **Start of file.** The order-d context of position t exists only when t ≥ d. A missing context is skipped, which is the same as N_s = 0. This needs no padding byte, which would be an invented context.
- **Context keys.** The last d bytes are packed into a u64, most recent byte in the low bits, up to D = 8. Numeric key order then equals the byte order of the context read oldest first. Every file sorts that way, and nothing that is written out depends on hash-map order.
- **Split.** `split_pos = floor(split · n)` in float64. The prefix is t < split_pos.
- **`n_ctx`.** The number of distinct order-D contexts (D = `--order`) followed by at least one byte in the prefix. This is the n of CLAUDE.md's k sweep, and it means the same for every spec, `depth:d` included.
- **Quantization.**
  - freq(x) = 1 + round(p(x)·(2^16 − 256)), with p the blend; the first most probable symbol absorbs the difference to 2^16 (at most ±128; its own frequency is at least 256). Rounding replaced truncation on 2026-11-02 (commit `25e2a7f`): truncation lost up to a bit on every byte near the floor and left the real size 0.2–1.4% over the floored ideal.
  - That symbol's interval is placed last, so the range coder's truncation leftover goes to it.
  - Without that, long constant runs failed the coder check, because the leftover went to a symbol that was never coded.
  - Only + − × ÷ and truncation to integer are in the coding path. Logs appear only in diagnostics.
- **Coder.**
  - LZMA-style carry propagation with a 32-bit range. The always-zero first byte is dropped.
  - The header is about 7–10 bytes: magic, version, D, spec and the length as a LEB128 varint.
  - An empty input is the header alone.
- **Size check.** Two-sided against `eval` (1% + 16 B), plus a two-sided check against the quantized length. Both hold on every corpus row at D = 4 and D = 5.
- **Low-entropy inputs.** The 200 KB all-zero and all-0xFF tests, and a paragraph repeated 40 times, pass the ordinary two-sided check, since the floor's ~0.0056 bpb is charged by `eval` and the coder alike; the test also asserts that the floor is what is paid.
- **Lossless rule.** `compress` decodes its output in memory and compares it before writing; `--no-verify` skips this. There is also a `ctc check` subcommand that runs the full round trip and the size checks.
- **Provenance.**
  - `build.rs` embeds the commit hash in the binary as `git_rev`. It adds "-dirty" when any file in `ctc/` is modified or untracked.
  - `harness/m1_check.py` refuses to run on a dirty tree, and checks that every row's git_rev equals HEAD.
- **Tests run optimized.** The `test` profile uses opt-level 3 with debug assertions and overflow checks on, so the corpus round trips take about 6 s.
- **No external Rust crates.** That means a hand-written hasher (the murmur3 finalizer), argument parser and JSON writer.
- **Data.**
  - The script extracts only the expected archive members and checks sizes and SHA-256 against `scripts/data_manifest.sha256` (committed).
  - `data/enwik8/enwik7` is the first 10^7 bytes of enwik8, built locally.
  - `ptt5` is identical to `pic`, so averages below are over the 24 distinct files, per CLAUDE.md.
- **Proposal.** `proposal.tex` moved to `docs/` per CLAUDE.md. The two PDFs stay at the root.
- **Git.** The repo was initialized this session. M1 work is on branch `m1`, on top of an initial commit on `main` that holds only the proposal and CLAUDE.md. Merge `m1` into `main` when you're happy with it.

## Results so far

### M3: the D = 5 grid (2026-11-08, stock Witten–Bell)

These are the stock-Witten–Bell results (u_g in a shared table), kept for the before/after; they predate the escape-count amendment and are stale for grouping, `random:` and `hash:` rows.

From [`results/m3_d5_wb.csv`](../results/m3_d5_wb.csv) (3,625 rows, commit `af0e620e`), aggregated in [`results/plots/m3_d5_wb_agg.csv`](../results/plots/m3_d5_wb_agg.csv); plots: [text](../results/plots/m3_d5_wb_memory_text.png), [binary](../results/plots/m3_d5_wb_memory_binary.png), the same [above the floor on a log axis](../results/plots/m3_d5_wb_top_memory_text.png), [per file](../results/plots/m3_d5_wb_files.png), and hindsight vs heldout for [text](../results/plots/m3_d5_wb_hindsight_text.png) and [binary](../results/plots/m3_d5_wb_hindsight_binary.png). All numbers: D = 5, split 0.5, memory and bits summed over the kind's distinct files; `heldout_bpb` = total suffix bits / total suffix bytes. Memory in MB of the modeled layout; the floor (orders 0..4) is 11.69 MB on text and 11.40 MB on binary.

**Text, 18 files.** Each method at its best point (and the memory it needs there):

| method | memory | heldout_bpb |
|---|---|---|
| prune-greedy, 12.5% of contexts kept | 13.28 | **2.053** |
| prune-count:10 | 12.74 | 2.072 |
| depth:4 (the floor) | 11.69 | 2.078 |
| none | 24.85 | 2.079 |
| none-frozen | 20.79 | 2.084 |
| k-means, class-tree EMD, L=1, k = n_distinct/2 | 13.88 | 2.199 |
| agglomerative, hindsight cost, L=1, same k | 13.91 | 2.212 |
| k-means, KL, L=1, same k | 13.84 | 2.220 |
| random, k = n_ctx/2 (236k tables) | 17.27 | 2.239 |
| lossless pre-pass alone (hindsight loss 0) | 14.54 | 2.255 |
| agglomerative, adaptive α=1/256, L=0, same k | 13.65 | 2.269 |
| agglomerative, hindsight, L=0 | 13.99 | 2.277 |
| adaptive α=1/256 no-gain stop, +grow (RQ3) | 17.20 | 2.295 |
| agglomerative, adaptive α=1/2, L=0 | 13.65 | 2.338 |
| k-means, OCHS-L2, L=1 | 13.75 | 2.420 |
| pairwise/adaptive (Alg. 3), L=2 | 13.51 | 2.441 |
| hash, K = n_ctx/2 | 16.73 | 2.536 |

**Binary, 6 distinct files (kennedy.xls's 515 KB suffix is 54% of the bytes).**

| method | memory | heldout_bpb |
|---|---|---|
| agglomerative, hindsight, L=1, k = n_distinct/2 | 12.19 | **1.839** |
| prune-greedy, 6% kept | 11.72 | 1.841 |
| prune-count:20 | 11.62 | 1.844 |
| none-frozen | 16.10 | 1.856 |
| random, k = n_ctx/2 | 14.01 | 1.867 |
| none | 19.82 | 1.872 |
| depth:3 / depth:4 | 5.09 / 11.40 | 1.877 / 1.881 |
| lossless pre-pass alone | 12.21 | 1.945 |
| agglomerative, hindsight or adaptive α=1/256, L=0 | 12.12 | 1.948 |
| k-means, EMD or KL, L=1 | 12.20 | 1.96 |

**RQ1 (equal memory: grouping vs depth, pruning, hashing).** On text, no. Every grouping curve lies 0.15–0.20 bpb above `prune-greedy` and `prune-count` across the whole memory range, and above the floor point `depth:4`. Pruning is nearly flat in memory (2.05–2.08 from 12 to 17 MB) because at D = 5 the order-5 level adds almost nothing on these files (M1's finding). Grouping does beat the similarity-blind reductions by a wide margin: at ~13.9 MB, grouping is at 2.2 where `random` would need 17.3 MB for 2.24 and `hash` is at 2.5–3.6; at equal table counts (≈ 7.5k tables) the gap to `random` is about 1 bpb (2.28 vs 3.24). On binary, grouping ties pruning and beats the unbounded model, but that is one file: on kennedy.xls `agglomerative/hindsight L=1` with 297 groups gives 1.884 bpb against 2.001 for `none`, 1.961 for `none-frozen` and 1.945 for `prune-greedy`, at 57% of `none`'s memory, and the real compressed file is 244,987 bytes against 252,563 (verified by regenerating the grouping and round-tripping). On the other five binary files grouping is 0.01–0.05 bpb worse than `none`.

**Why grouping loses on text.** The lossless pre-pass is the whole story: it has hindsight loss exactly 0 and costs +0.17 bpb over `none-frozen`, and every clustering starts from it. It pools every once-seen context with the same next byte into one table whose N_g is in the hundreds with u_g = 1, so the Witten–Bell blend gives the context's own order-4 parent weight u_g/(N_g + u_g) < 1%, where N = 1 tables would give it 50%. The pooled table then predicts its one byte with near certainty and pays 16 bits whenever the parent would have known better. Recall helps for the same reason, where it can: the same agglomerative algorithm at L = 1 (pool only within the same last byte) is 0.06 bpb better than at L = 0 for k ≥ n_distinct/4 on text (2.212 vs 2.277 at k = n_distinct/2), but for small k every L = 1 method is pinned at one table per bucket (28k tables on text) and is worse than L = 0 (2.79 vs 2.46 at k = n_distinct/64). See open question 1.

**RQ2 (which distance and clustering).** Among groupings at the same k and recall (L = 1, k-means): class-tree EMD 2.199 < KL 2.220 ≪ OCHS-L2 2.420 on text; on binary EMD ≈ KL (1.961 vs 1.963) and OCHS 2.075. Agglomerative with the hindsight cost at L = 1 (2.212) sits between EMD and KL k-means and is 50× cheaper (one run per file yields every k). At L = 0 the adaptive cost at α = 1/256 (2.269) edges the hindsight cost (2.277), and α = 1/2 is clearly worse (2.338), matching the M2 calibration. Pairwise clustering (Algorithm 3) at L = 2 is the worst grouping (2.441): its bucket floor pins n_groups ≥ 28k and its top-M assignment loses the rest. The poker-style distance (EMD over a byte-class ground metric) is therefore the best single distance here, by a small margin over the exact objective; but the choice of recall (L) and of what gets pooled moves the curves more than the choice of distance does.

**RQ3 (no memory limit: can grouping help small files?).** On text, no: the adaptive no-gain stop with `+grow` is 2.295 (α = 1/256) and 2.375 (α = 1/2) against 2.079 for `none`; `+grow` changes the frozen result by under 0.01 bpb. On kennedy.xls, yes, as above, and there the frozen grouping beats its `+grow` version (1.884 vs 1.925): adding the order-5 contexts seen later makes it worse, the abstraction pathology of Waugh et al. in miniature. A finer abstraction need not do better.

**Hindsight vs heldout.** Across all method points, Spearman ρ between hindsight loss (bits per prefix byte) and the excess over `none-frozen` is +0.91 on text and +0.87 on binary; within k-means it is +1.00 and within agglomerative +0.87/+0.89. So hindsight ranks groupings almost perfectly *within* a family. It fails in two systematic ways: (1) a constant offset, the pre-pass penalty of +0.17 bpb at hindsight 0, which it cannot see because it uses the batch per-table optimum and not the adaptive blend; (2) the sign flips for pruning (ρ = −0.94 for `prune-count`): dropping more contexts loses more hindsight bits yet lowers `heldout_bpb`, because the parent generalizes better than the leaf. This is the compression analog of Johanson et al.'s finding that abstract-game equilibria and CFR-BR can rank abstractions differently.

**Other checks.** At L ≥ 1, every method with k below the number of buckets returns one table per bucket (28k on text at L = 1); the binary table shows all L = 1 methods at an identical 2.270 for k ≤ n_distinct/16. That configuration is CLAUDE.md's "depth:D−1 with the order-D level kept as an alias" and is 0.4 bpb worse than real `depth:4`, as predicted (the blend counts the parent twice). `hash` is 0.3 bpb worse than `random` at the same table count because it has no membership test, so suffix contexts pollute the slots.

### M3: the D = 4 grid (2026-11-08, stock Witten–Bell)

These are the stock-Witten–Bell results (u_g in a shared table), kept for the before/after; they predate the escape-count amendment and are stale for grouping, `random:` and `hash:` rows.

From [`results/m3_d4_wb.csv`](../results/m3_d4_wb.csv) (3,600 rows, commit `af0e620e`), aggregated in [`m3_d4_wb_agg.csv`](../results/plots/m3_d4_wb_agg.csv); plots [text](../results/plots/m3_d4_wb_memory_text.png), [binary](../results/plots/m3_d4_wb_memory_binary.png), [per file](../results/plots/m3_d4_wb_files.png), [hindsight](../results/plots/m3_d4_wb_hindsight_text.png). The floor (orders 0..3) is 4.28 MB on text and 5.09 MB on binary.

At D = 4 the order-4 level carries real information (`none` 2.078 vs `depth:3` 2.265 on text), so RQ1 has its intended trade-off, and the ranking changes in one way: **grouping now beats the floor point.** k-means with class-tree EMD at L = 1 reaches 2.192 at 5.9 MB and agglomerative/hindsight at L = 1 2.197, against `depth:3` at 2.265 (4.28 MB); the pre-pass alone is 2.208 at 6.5 MB. Pruning still wins at equal memory, by about 0.1 bpb instead of 0.15–0.2: `prune-greedy` runs from 2.19 at 4.46 MB to 2.09 at 7.4 MB, and `prune-count` from 2.18 to 2.11, so at the 5.9 MB where grouping is best, pruning is at about 2.10. Same picture otherwise: EMD < KL ≪ OCHS; agglomerative at L = 1 ≈ k-means at L = 1; α = 1/256 beats α = 1/2 (2.240 vs 2.371); `random` and `hash` far behind; the adaptive no-gain stop with `+grow` (2.266) does not approach `none` (RQ3: no). On binary `prune-greedy` (1.853) edges agglomerative/hindsight L = 1 (1.857); kennedy.xls again favours grouping, 1.891 vs 2.014 for `none`, the same 6% as at D = 5. Hindsight vs heldout: ρ = +0.95 on text across all points, and pruning's sign is now positive (+1.00), as expected when the dropped level is informative; the pre-pass offset remains (+0.11 bpb at hindsight 0).

### Adaptive-cost calibration (M2)

From [`results/m2_calibration_summary.csv`](../results/m2_calibration_summary.csv), per-pair data in [`m2_calibration.csv`](../results/m2_calibration.csv), commit `73ee2b531ff1`, seed 0, split 0.5. Files paper2, progc and obj2 at D = 5 and D = 4, 100 pairs per file and order in each stratum. Each pair shares the same most frequent next byte. Each row compares a proxy with the exact change in prefix bits under Witten–Bell when only that pair shares a table from the first byte.

Spearman correlation between the proxy and the true change in bits, mean over the 6 file × order combinations (min, max in parentheses):

| Proxy | Pairs a clustering must decide (both seen ≥ 3 times, different p) | All candidate pairs |
|---|---|---|
| Adaptive, α = 1/2 (KT) | −0.14 (−0.29, −0.06) | −0.08 (−0.37, +0.22) |
| Adaptive, α = 1/16 | +0.04 (−0.06, +0.14) | −0.07 (−0.35, +0.21) |
| Adaptive, α = 1/256 | +0.31 (+0.08, +0.54) | −0.01 (−0.35, +0.16) |
| Hindsight merge cost | +0.24 (+0.05, +0.52) | +0.02 (−0.16, +0.14) |

- **On contexts seen once, no proxy ranks merges well.** They are most of the uniform sample, and the true change depends on what the parent already predicts, which none of these costs can see. The true change runs from about −15 to +4 bits while the KT proxy for two singletons is the constant −1.57.
- **Merging usually helps these rare contexts.** The true change is negative on 94% of all candidate pairs and 65% of the decision pairs, which is the RQ3 effect.
- **α = 1/2 overstates the saving** (−7.6 bits predicted against −2.5 real on decision pairs) and ranks in the wrong direction. See question 1 above.

### M1

Everything below is from [`results/m1_check.csv`](../results/m1_check.csv), commit `f0b22e8df2f9` (floored model, rounding quantizer), split 0.5, seed 0. The file covers 25 files × {D = 5: `none`, `depth:0..4`; D = 4: `none`, `depth:0..3`} = 275 rows. Every row round-trips and passes both two-sided size checks; real vs ideal is −0.015% to +0.14% on every row from a file over 50 KB (the small files' remainder is the ~10-byte header).

Mean `heldout_bpb` over the 24 distinct files, a sanity check rather than an experiment (`depth:d` at D = 5 and `none` at D = d are the same model, so the D = 4 table is the lower part of the D = 5 one):

| reduce | text (18 files) | binary (6 distinct files) |
|---|---|---|
| none (order 5) | 2.076 | 2.806 |
| depth:4 = none (order 4) | 2.067 | 2.807 |
| depth:3 | 2.195 | 2.828 |
| depth:2 | 2.657 | 2.930 |
| depth:1 | 3.566 | 3.500 |
| depth:0 | 4.921 | 4.773 |

- At D = 5 the best order per file is 4 on 9 files, 5 on 9, 3 on 4 and 2 on 2; `depth:4` beats `none` on 11/18 text and 3/6 binary files. Before the floor was charged (commit `15ab783cf691`) the same comparison read 16/18 and 5/6 with text means 2.094 vs 2.118: the uncapped `eval` was over-charging the more confident model, which is why Q1 above mattered. At D = 4, `none` beats `depth:3` on 16/18 text files (2.067 vs 2.195) and 2/6 binary files.
- The independent Python reference (`harness/reference_model.py`) agrees with `ctc eval` to a relative error of 7e-15 (first 30 KB of paper1, D = 5). On the whole of paper1 at D = 5 both give `heldout_bpb` 2.2097.
- On enwik7 (10^7 bytes), `ctc check` (eval, compress, verify, decompress) takes 26 s with 241 MB peak memory. Extrapolating linearly, which is an estimate and not a measurement, full enwik8 would take about 4–5 minutes and a few GB. Raw output is in [`results/m1_enwik7_check.txt`](../results/m1_enwik7_check.txt), commit `15ab783cf691`; it predates the floor, so its bit counts are stale but its timing is not.

## AI-use log

- **2026-11-08, evening.** GitHub Copilot in VS Code (Claude), one agent, no subagents. Reviewed the M2 commits (`deef07c`–`bf61a01`) against CLAUDE.md and the papers, checking the merge-cost algebra, the tree-metric EMD closed form, the KL k-means and agglomeration arguments by hand, and cross-process determinism under two `PYTHONHASHSEED`s; fixed the two small issues found (`9ea23de`). Wrote `harness/grid.py`, `harness/plot.py`, `harness/tests/test_grid.py` and the four configs; ran the D = 5 grid and plots; reproduced the kennedy.xls result from scratch; wrote the M3 results, RQ summary, decisions and open questions above.
- **2026-11-08.** Claude Code (Claude Opus 5.5), one agent, no subagents. Built M2: `ctc/src/memory.rs`, the top-order modes in `model.rs`, `reduce.rs` (every baseline, `group:FILE`, `+grow`, hindsight loss), `eval` and the v2 file format; `harness/distances.py`, `clustering.py`, `make_groups.py`, `calibrate.py`; the reduction support in `reference_model.py`; the new Rust and Python tests; and this log's entries. Read Brown et al. 2015, Johanson et al. 2013, Ganzfried & Sandholm 2014, Bartlett et al. 2010 and Dhillon et al. 2003 before implementing. Updated the CLI list in `CLAUDE.md` and the `README.md` and per-directory notes.
- **2026-11-02, evening.** Claude Code (Claude Opus 5.5), one agent, no subagents. Wrote the root `README.md` (project summary, repository outline, quick start; every command in it was run first), plus agent notes in `ctc/CLAUDE.md`, `harness/CLAUDE.md`, `results/CLAUDE.md` and `docs/CLAUDE.md`, and this log entry. No code changed.
- **2026-11-02, afternoon.** GitHub Copilot in VS Code (Claude), one agent, no subagents. Reviewed the morning's three open questions against `results/m1_check.csv` and the Rust source, explained why each mattered, and, on Roy's go-ahead, implemented the resolutions: `model::floored` and the floored `eval`/`ideal_bits`, the rounding quantizer and its invariant test, the two-sided size check, the reference model's `blend`/`distribution` split with new hand-worked fractions, the D = 4 rows in `m1_check`, the CLAUDE.md Model/Evaluation/M3 edits, the `CLAUDE.md` rename, and this log entry. Also, in the morning, revised `CLAUDE.md` after reading the Johanson 2013, Ganzfried & Sandholm 2014, Brown et al. 2015 and Bartlett et al. 2010 papers and Mahoney's DCE (corpus file counts, `ptt5` = `pic`, class-tree metric, grouped-context back-off, α knob and calibration for the adaptive cost, k-means seeding without smoothing, `+grow`, memory floor, scale notes, references).
- **2026-11-02, morning.** Claude Code (Claude Opus 5.5) built M1 with two Claude Opus subagents.
  - **Lead agent:** wrote the Rust crate `ctc/` (model, coder, eval, codec, counts, CLI, build script, unit and integration tests), `harness/m1_check.py` and this log. It also updated the CLI list in `claude.md`.
  - **Subagent 1:** wrote `scripts/get_data.sh`, `scripts/data_manifest.sha256`, `harness/corpus.py`, `harness/counts.py`, `harness/tests/test_counts.py` and `harness/requirements.txt`.
  - **Subagent 2:** wrote `harness/reference_model.py` and `harness/tests/test_reference_model.py`, working only from the spec without reading the Rust source, as an independent check.
  - The lead agent reviewed both subagents' files before committing them.
