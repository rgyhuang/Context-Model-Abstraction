# ctc/ — the Rust crate

The `ctc` binary and library: the context model, range coder, evaluation and compressed-file format. It computes every number the project reports. Python only produces groupings and runs grids. The model, protocol and memory model are specified in the root `CLAUDE.md`, and changing them needs Roy's approval. This file covers how the crate implements them.

## Module map

| File | Role |
|---|---|
| `src/model.rs` | Witten–Bell blend over orders 0..D (`Model`) with each table's escape count (`Table::escape`), the coder's floor (`floored`, `FLOOR`), context keys (`order_mask`, `key_bytes`, `bytes_key`), the deterministic hasher (`KeyHasher`, `KeyMap`) and sorted snapshots |
| `src/coder.rs` | `Encoder` and `Decoder` (LZMA-style carry propagation, 32-bit range) and `CumFreq::from_probs`, the quantizer |
| `src/codec.rs` | File header, the `compress` and `decompress` loops, and the size checks (`size_ok` against eval, `coder_ok` against the quantized length) |
| `src/eval.rs` | `evaluate`: ideal code length split into prefix and suffix at `split_pos = floor(split·n)`; `n_ctx`. With `EvalOptions::record_costs` it also keeps each byte's cost and `Model::top_use()` (`EvalResult::costs`, written by `ctc eval --costs-out`), a diagnostic that changes no other field |
| `src/counts.rs` | Order-D prefix counts (`prefix_snapshot`, `to_tsv`, `count_prefix_contexts`) |
| `src/reduce.rs` | `ReduceSpec` and `Reducer`: builds each memory-saving method at the split from prefix counts, computes `hindsight_loss_bits` and `n_distinct`, parses group files, and encodes the method in the file header |
| `src/memory.rs` | `MemoryModel`: the memory model, and the only place memory is computed. `report()` gives the total and the breakdown (`lower_bytes`, `top_ctx_bytes`, `top_table_bytes`). `static_frozen` (off by default, `--mem-static-frozen`) is the symmetric-layout sensitivity option: a frozen ungrouped order-D level pays the static map a grouping pays |
| `src/main.rs` | CLI (`counts`, `eval`, `compress`, `decompress`, `check`), argument parsing and the JSON writer |
| `src/lib.rs` | Module list and `GIT_REV` |
| `build.rs` | Sets `CTC_GIT_REV` from `git rev-parse`, adding `-dirty` if any file under `ctc/` is modified or untracked |
| `tests/roundtrip.rs` | Edge inputs, low-entropy inputs, determinism, no leakage from the suffix, `depth:d` = order d, split extremes, unsupported specs refused |
| `tests/corpus.rs` | All 25 corpus files at D = 5 with every method, in parallel threads, checking the round trip and both size checks (about 40 s), plus `heldout_bpb` of unshared specs pinned to `results/m1_check.csv`. It fails, rather than skips, if `data/` is missing |
| `tests/reduce.rs` | The identities the root CLAUDE.md requires (identity group and `random:k` at k = n_ctx reproduce `none-frozen`, a collision-free `hash:K` reproduces `none`), hindsight loss against brute force, memory (including the symmetric layout), group-file validation, the escape count by hand, `+partial`, the calibration run |
| `tests/common/mod.rs` | The shared round-trip check used by the three test files |


## Per-byte data flow

Encoder and decoder run this same sequence:

1. `model.prepare()` looks up, or creates, the table of every existing order. The order-d context exists only when position t ≥ d. Below order D a context always gets a table. Order D follows the current `TopMode`: `Grow` creates one, `Frozen` looks up only and backs off when missing, and `Hashed` uses slot `mix64(key) % K`. The table indices are stored in `cur[0..=D]`.
2. `model.distribution(&mut dist)` returns the 256-way blend p. `model.prob(x)` gives the same value for a single byte, bit for bit. `eval` uses `prob` alone.
3. `floored(p) = (1 − 2⁻⁸)·p + 2⁻¹⁶` is the model's prediction p′. `eval` and `compress`'s `ideal_bits` charge −log2 p′(x).
4. `CumFreq::from_probs(&dist)` quantizes p to freq(x) = 1 + round(p·(2¹⁶ − 256)), so the frequencies are p′ in integer form. The most probable symbol absorbs the rounding difference, and its interval is placed last so it also gets the coder's leftover range.
5. The encoder encodes `interval(x)`, or the decoder finds the symbol from `target()` and calls `consume`.
6. `model.update(x)` counts x in every existing order and shifts it into the history.

## Invariants (each enforced by a test; keep it that way)

- **Encoder and decoder compute bit-identical floats.** They share one code path. That path uses only + − × ÷ and truncation, never `log` or `exp`, and has no parallel or reordered float reductions.
- **`Model::prob(x)` equals `distribution()[x]` bit for bit.** `compress`'s `ideal_bits` equals `evaluate(..).total_bits()` bit for bit.
- **The quantizer is the floored model.** Every frequency except the absorbing symbol's is within 0.5 of floored(p)·2¹⁶ (`quantize_matches_floored_model`). If the floor or the quantizer changes, change both together.
- **The 256 probabilities sum to 1 within 1e-9,** before and after the floor, and no byte costs more than 16 bits.
- **The size checks are two-sided:** the real size is within 1% + 16 bytes of both eval's ideal length and the quantized length.
- **No leakage.** Prefix bits, prefix counts and `n_ctx` do not change when the suffix is cut or altered.
- **Output never depends on hash-map order.** The hasher is unseeded, but anything written out still goes through `snapshot`, which sorts by key.

## Conventions other code depends on

- **Context keys.** The last d bytes are packed into a u64, most recent byte in the low 8 bits, with `MAX_ORDER` = 8. Numeric key order is lexicographic order of the bytes read oldest first, which is the sort order of every TSV.
- **Counts TSV.** The context in lowercase hex, oldest byte first (empty for order 0), then tab-separated `SS:count` fields, symbols ascending, lines sorted, a newline after every line. Only (context, next byte) pairs with the next byte inside the prefix are counted. `harness/counts.py` parses this format strictly.
- **Group files** (`group:FILE.tsv`): `<context hex>\t<group id>`, as written by `harness/counts.py:write_groups`. Applied at the split, the file must list exactly the prefix's order-D contexts, or `ctc` refuses it: a listed context the prefix never saw would mean the clustering read the suffix. With `+partial` the file may omit contexts, which are dropped as in `prune-count`, but a listed context must still be in the prefix.
- **JSON keys.** The `eval` and `check` keys are read by `harness/m1_check.py` and `harness/tests/test_reference_model.py`. Add keys freely, but don't rename or remove one without updating those files. The key order is fixed.
- **`n_ctx`.** The number of distinct order-D contexts (D = `--order`) followed by a byte inside the prefix, for every spec including `depth:d`.
- **File header.**
  - Layout: `CTC`, version byte `3`, the order D, the spec (`Reducer::header_bytes`: a kind byte in the low six bits, with `0x80` for `+grow` and `0x40` for `+partial`, then parameters; `group:` stores a 32-bit hash of the group file), the split position as a LEB128 varint for specs built at the split, the input length as a LEB128 varint, then the coder bytes.
  - An empty input is the header alone.
  - Bump `VERSION` in `codec.rs` on any incompatible change.
- **CLI.** The CLI list in the root `CLAUDE.md` must match `main.rs`, including `USAGE`. Update both together.

## How the reductions work

- **Built once, at the split, from prefix state only.** `Reducer::apply` runs at `t == split_pos`, in `eval::evaluate_with` and in both `compress` and `decompress`. Before the split every method runs the same full model, so `prefix_bits` matches across methods (`depth:d` aside).
- **Sharing tables.** `maps[d]` maps a key to an index into the `tables` arena, so many keys can point to one table. A grouped context sets `cur[D]` to the shared table, and its parent stays its own `cur[D−1]`, which is the back-off rule in the root CLAUDE.md. `harness/tests/test_reference_reduced.py` checks this against hand-worked fractions.
- **The escape count.** Every table blends with `Table::escape` rather than its distinct symbols. `Table::add` raises it on a new symbol, so an unshared table has `escape == syms.len()` and is unchanged to the bit. `Table::merge_from` adds the members' counts, so a shared table starts at Σ u_s; after that only a symbol new to the group raises it. A shared table costs 4 more bytes in `memory.rs` (`shared_table_extra`).
- **`+partial`** runs `finish_prune` on the contexts the file omits, then `finish_group` on the rest, and adds the two hindsight losses. A dropped context is forgotten, so under `+grow+partial` it gets a fresh table if it returns.
- **Metrics vs coding.** `apply(model, metrics = true)` also computes `hindsight_loss_bits`, using logs. The coding paths call it with `false`, keeping logs out, with one exception: `prune-greedy`'s ranking uses logs, so a file it compressed is only guaranteed to decode with the same binary.
- **`--apply-at-start`** applies a `group:` file before the first byte, for the adaptive-cost calibration only (`harness/calibrate.py`). Nothing is built at the split in that mode, so the `n_ctx`, `n_distinct` and `n_groups` fields are 0.
- **Adding a new method:** a `ReduceSpec` variant with parse and display, a case in `Reducer::apply`, header encoding in `header_bytes`/`from_header`, memory accounting in `memory.rs` only, and a docstring naming the game-abstraction idea. If it changes the header layout, bump `VERSION` in `codec.rs`.

## Commands and gotchas

- **Commands**, run from the repository root:
  - Build: `cargo build --release --manifest-path ctc/Cargo.toml`
  - Test: `cargo test --manifest-path ctc/Cargo.toml`
  - Before committing: `cargo fmt` and `cargo clippy --all-targets`
- **Use plain `cargo test`, not `cargo test --release`.** The `test` profile is already opt-level 3 and keeps debug assertions and overflow checks on, and `--release` turns those off. The corpus test takes about 40 s.
- **No dependencies.** The crate has none: the hasher, argument parser and JSON writer are hand-written. Keep it that way unless a dependency clearly pays for itself, because builds work offline and nothing can change float behaviour underneath.
- **`git_rev` comes from the build.** Results scripts require it to equal HEAD with no `-dirty`, so commit before producing numbers and rebuild after committing. `build.rs` reruns when `.git/HEAD`, `.git/index`, `.git/refs`, `src/`, `tests/` or `Cargo.toml` change. Any modified or untracked file under `ctc/` marks the build dirty, this file included.
- **Changes to the model, the floor, the quantizer or `eval`:**
  - Run `.venv/bin/python -m pytest harness/tests -q`. The independent reference model must agree to 1e-9 relative.
  - Rerun `.venv/bin/python -m harness.m1_check` after committing. The model itself is Roy's call.
- **Speed.** A full `check` (eval, compress, verify, decompress) on enwik7 (10^7 bytes) took 26 s and 241 MB at commit `15ab783`. Tables are `Vec<(u8, u32)>` in an arena, plus one hash map per order.
