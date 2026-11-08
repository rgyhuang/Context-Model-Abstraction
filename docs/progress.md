# Progress log

## Open questions for Roy

1. **Which α should the adaptive merge cost use for RQ3? Please decide before the RQ3 runs in M3.** The calibration CLAUDE.md asks for ([summary](../results/m2_calibration_summary.csv)) shows the default α = 1/2 (KT) is not trustworthy for ranking merges. On pairs a clustering actually has to decide, its rank correlation with the true Witten–Bell change in bits averages −0.14 across 3 files × 2 orders, and it overstates the average saving (−7.6 bits predicted, −2.5 real). α = 1/256 averages +0.31 and the hindsight cost +0.24. **Recommendation:** run the RQ3 "stop when no merge saves bits" setting at α = 1/256 as primary, and report α = 1/2 alongside it, fixed now before any RQ3 result exists. CLAUDE.md's default is unchanged until you decide: the code takes α as a parameter, default 1/2.
2. **(Low priority, decide after the M3 plots.)** Only order-D contexts are reduced, so every grouping curve starts at `none` and can go left only as far as the cost of orders 0..D−1, where `depth:D−1` sits. If the M3 plots show that floor dominating the memory axis, promote "grouping orders below D" from P2 to P1?

## Resolved 2026-11-02 (afternoon session)

The three questions from the morning session were answered by Roy as follows and implemented (commits `2cdd286`–`f0b22e8`):

1. **Size check / coder floor → option (b), the floor is part of the model.** The prediction is now p′(x) = (1 − 2⁻⁸)·p(x) + 2⁻¹⁶, which is the quantizer written as a probability, and `eval` charges −log2 p′. The size check is two-sided again. Reason: the gap between `eval` and the real size was method-dependent (it grows with model confidence: mean bytes below the floor per file were 434 at `depth:2`, 908 at `depth:3`, 1411 at `depth:4`, 2031 at `none`), and 1–3.6% is larger than the differences between methods we expect to measure. Confirmed by the rerun: with the floor charged, the `depth:4`-vs-`none` gap at D = 5 shrank from 1.1% to 0.4% on text and reversed sign on binary (table below). The quantizer was also changed from truncation to rounding (`freq = 1 + round(p·(2¹⁶−256))`), which is unbiased against p′; with truncation `kennedy.xls` still missed the 1% bound (+1.09%). Real vs ideal is now +0.03% to +0.14% on every file over 50 KB; the small files' remainder is the ~10-byte header.
2. **Order → run both D = 5 (primary) and D = 4 (secondary), pre-registered before any grouping result exists.** At D = 5, `depth:D−1` is the point to beat and RQ1 coincides with RQ3; at D = 4 `none` beats `depth:3` by ~6% on text, giving RQ1 its classic trade-off and better-populated contexts for RQ2. Recorded in CLAUDE.md (Evaluation protocol, M3). `m1_check` now records both orders.
3. **Renamed `claude.md` → `CLAUDE.md`** (`git mv`). The root LaTeX build artifacts were deleted (already gitignored).

## Status (2026-11-08)

**M2 is done** (two days past its Nov 6 date). Every baseline, `group:FILE` with `+grow`, the memory model, the distances, the clustering methods and the calibration check are implemented and tested. All 25 corpus files round-trip under every method and pass both two-sided size checks (`ctc/tests/corpus.rs`).

**Next: M3, due today (Nov 8), on the grid and plots.** `harness/grid.py` and `harness/plot.py` don't exist yet. Results freeze Nov 13.

**M3 planning note (timing only, not a results row: a scratch script calling the clustering code at commit `bcd6ef8`).** On book1 at D = 5, with 13,912 points after the pre-pass, L = 0, one restart and k = 1,365 (n/64): `agglomerate` took 1.5 s and yields every k, KL k-means 2.5 s, OCHS 1.4 s, L1 and L2 about 2 minutes each, and both EMDs about 3.5 minutes each. The cost grows with k and with the 3 restarts and 3 seeds, so flat k-means with EMD, L1 or L2 won't fit the full grid. Use L ≥ 1 for those, or cap k, as the Scale note in CLAUDE.md anticipates.

**What's left unverified.** Slonim & Tishby's paper couldn't be downloaded (the connection timed out). The agglomerative criterion comes from CLAUDE.md and is pinned by the required identity test (hindsight cost = entropy difference = N_g × weighted JS).

## Decisions (with reasons)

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

- **2026-11-08.** Claude Code (Claude Opus 5.5), one agent, no subagents. Built M2: `ctc/src/memory.rs`, the top-order modes in `model.rs`, `reduce.rs` (every baseline, `group:FILE`, `+grow`, hindsight loss), `eval` and the v2 file format; `harness/distances.py`, `clustering.py`, `make_groups.py`, `calibrate.py`; the reduction support in `reference_model.py`; the new Rust and Python tests; and this log's entries. Read Brown et al. 2015, Johanson et al. 2013, Ganzfried & Sandholm 2014, Bartlett et al. 2010 and Dhillon et al. 2003 before implementing. Updated the CLI list in `CLAUDE.md` and the `README.md` and per-directory notes.
- **2026-11-02, evening.** Claude Code (Claude Opus 5.5), one agent, no subagents. Wrote the root `README.md` (project summary, repository outline, quick start; every command in it was run first), plus agent notes in `ctc/CLAUDE.md`, `harness/CLAUDE.md`, `results/CLAUDE.md` and `docs/CLAUDE.md`, and this log entry. No code changed.
- **2026-11-02, afternoon.** GitHub Copilot in VS Code (Claude), one agent, no subagents. Reviewed the morning's three open questions against `results/m1_check.csv` and the Rust source, explained why each mattered, and, on Roy's go-ahead, implemented the resolutions: `model::floored` and the floored `eval`/`ideal_bits`, the rounding quantizer and its invariant test, the two-sided size check, the reference model's `blend`/`distribution` split with new hand-worked fractions, the D = 4 rows in `m1_check`, the CLAUDE.md Model/Evaluation/M3 edits, the `CLAUDE.md` rename, and this log entry. Also, in the morning, revised `CLAUDE.md` after reading the Johanson 2013, Ganzfried & Sandholm 2014, Brown et al. 2015 and Bartlett et al. 2010 papers and Mahoney's DCE (corpus file counts, `ptt5` = `pic`, class-tree metric, grouped-context back-off, α knob and calibration for the adaptive cost, k-means seeding without smoothing, `+grow`, memory floor, scale notes, references).
- **2026-11-02, morning.** Claude Code (Claude Opus 5.5) built M1 with two Claude Opus subagents.
  - **Lead agent:** wrote the Rust crate `ctc/` (model, coder, eval, codec, counts, CLI, build script, unit and integration tests), `harness/m1_check.py` and this log. It also updated the CLI list in `claude.md`.
  - **Subagent 1:** wrote `scripts/get_data.sh`, `scripts/data_manifest.sha256`, `harness/corpus.py`, `harness/counts.py`, `harness/tests/test_counts.py` and `harness/requirements.txt`.
  - **Subagent 2:** wrote `harness/reference_model.py` and `harness/tests/test_reference_model.py`, working only from the spec without reading the Rust source, as an independent check.
  - The lead agent reviewed both subagents' files before committing them.
