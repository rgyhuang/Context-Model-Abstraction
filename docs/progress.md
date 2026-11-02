# Progress log

## Open questions for Roy

1. **The size check can only hold in one direction. Please decide before the M3 grid (Nov 7).**
   - On 23 of the 24 distinct files the real compressed size is *below* `eval`'s ideal length: median −1.4%, worst −3.6% (sum).
   - 17 of 25 files fail a two-sided reading of "within 1% + 16 bytes".
   - Cause: every frequency is ≥ 1 out of 2^16, so the coder never charges more than 16 bits for a byte. The Witten–Bell blend without exclusions gives 0.5–2.8% of bytes (median 0.9%) a probability below 2^-16, so each of those bytes costs the model more than 16 bits.
   - The coder itself is faithful. The real size is within +0.007% to +0.98% (median +0.05%) of the code length of the quantized frequencies.
   - **Default I took:** the CLAUDE.md check is one-sided (real ≤ eval + 1% + 16 B). It is paired with a two-sided check of real size against the quantized code length. Both pass on all 25 files for `none` and `depth:0..4`.
   - **Alternative (a model change, so your call):** put the coder's floor into the model, p'(x) = (1 − 2^-8)·p(x) + 2^-16. Then `eval` and real size agree to about 0.1%. This would lower `eval`'s bpb by about the current gap (median 1.4%, up to 3.6%) and charge surprising bytes less. Methods that produce many surprises (pruning, hash collisions) would look relatively better than they do now. If rankings come out close, this choice matters, and changing it after the grid means rerunning everything.
2. **At D = 5 the unbounded model is not the best unbounded baseline.** `depth:4` beats `none` on mean `heldout_bpb`: text 2.094 vs 2.118, binary 2.851 vs 2.867. 16 of the 24 files do best below order 5 (table below). This is context dilution, the RQ3 effect. It means `depth:4` is below and to the left of `none` on the RQ1 plots. Keep D = 5 (my default, as specified), or run the grid at D = 4 or D = 6?
3. **The instructions file is lowercase `claude.md`.** macOS finds it, but on a case-sensitive file system (Linux, Claude Code on the web) Claude Code looks for `CLAUDE.md` and would miss it. Rename it? I left it alone.

## Status (2026-11-02)

**M1 is done.** The model, range coder, `eval`, `compress`/`decompress` with `none` and `depth:d`, and `counts` output are implemented. All 25 files round-trip, and the size checks run on every file and are recorded in `results/m1_check.csv`.

**Next: M2, due Fri Nov 6.**
- `memory.rs` (the memory model) and the `memory_bytes` and `hindsight_loss_bits` columns in `eval`.
- The baselines `none-frozen`, `prune-count`, `prune-greedy`, `hash` and `random`.
- `group:FILE` with `+grow`. The grouped context backs off to its own parent, per CLAUDE.md.
- The header encoding for those specs. `reduce.rs` already parses them and refuses them with a "planned for M2" message.
- The Python distances and clustering, with tests, and the adaptive-cost calibration check.

## Decisions (with reasons)

- **Start of file.** The order-d context of position t exists only when t ≥ d. A missing context is skipped, which is the same as N_s = 0. This needs no padding byte, which would be an invented context.
- **Context keys.** The last d bytes are packed into a u64, most recent byte in the low bits, up to D = 8. Numeric key order then equals the byte order of the context read oldest first. Every file sorts that way, and nothing that is written out depends on hash-map order.
- **Split.** `split_pos = floor(split · n)` in float64. The prefix is t < split_pos.
- **`n_ctx`.** The number of distinct order-D contexts (D = `--order`) followed by at least one byte in the prefix. This is the n of CLAUDE.md's k sweep, and it means the same for every spec, `depth:d` included.
- **Quantization.**
  - freq(x) = 1 + ⌊p(x)·(2^16 − 256)⌋. The rounding remainder goes to the first most probable symbol, so the total is exactly 2^16.
  - That symbol's interval is placed last, so the range coder's truncation leftover goes to it.
  - Without that, long constant runs failed the coder check, because the leftover went to a symbol that was never coded.
  - Only + − × ÷ and floor are in the coding path. Logs appear only in diagnostics.
- **Coder.**
  - LZMA-style carry propagation with a 32-bit range. The always-zero first byte is dropped.
  - The header is about 7–10 bytes: magic, version, D, spec and the length as a LEB128 varint.
  - An empty input is the header alone.
- **Size check.** One-sided against `eval`, plus a two-sided check against the quantized length (question 1).
- **Low-entropy inputs.** CLAUDE.md exempts degenerate inputs from the check. The 200 KB all-zero and all-0xFF tests, and a paragraph repeated 40 times, check the round trip and real ≤ 1.01·(ideal + n·0.0056 bits) + 16 B.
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

Everything below is from [`results/m1_check.csv`](../results/m1_check.csv), commit `15ab783cf691`, D = 5, split 0.5, seed 0. The file covers 25 files × {`none`, `depth:0..4`}. Every row round-trips and passes both size checks.

Mean `heldout_bpb` over the 24 distinct files, a sanity check rather than an experiment:

| reduce | text (18 files) | binary (6 distinct files) |
|---|---|---|
| none (order 5) | 2.118 | 2.867 |
| depth:4 | 2.094 | 2.851 |
| depth:3 | 2.209 | 2.858 |
| depth:2 | 2.662 | 2.945 |
| depth:1 | 3.565 | 3.503 |
| depth:0 | 4.917 | 4.773 |

- The independent Python reference (`harness/reference_model.py`) agrees with `ctc eval` to a relative error of 6e-15. For example, both give paper1 a `heldout_bpb` of 2.2551.
- On enwik7 (10^7 bytes), `ctc check` (eval, compress, verify, decompress) takes 26 s with 241 MB peak memory. Extrapolating linearly, which is an estimate and not a measurement, full enwik8 would take about 4–5 minutes and a few GB. Raw output is in [`results/m1_enwik7_check.txt`](../results/m1_enwik7_check.txt), commit `15ab783cf691`.

## AI-use log

- **2026-11-02.** Claude Code (Claude Opus 5.5) built M1 with two Claude Opus subagents.
  - **Lead agent:** wrote the Rust crate `ctc/` (model, coder, eval, codec, counts, CLI, build script, unit and integration tests), `harness/m1_check.py` and this log. It also updated the CLI list in `claude.md`.
  - **Subagent 1:** wrote `scripts/get_data.sh`, `scripts/data_manifest.sha256`, `harness/corpus.py`, `harness/counts.py`, `harness/tests/test_counts.py` and `harness/requirements.txt`.
  - **Subagent 2:** wrote `harness/reference_model.py` and `harness/tests/test_reference_model.py`, working only from the spec without reading the Rust source, as an independent check.
  - The lead agent reviewed both subagents' files before committing them.
