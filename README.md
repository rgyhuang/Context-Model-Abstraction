# Information abstraction for memory-bounded context-model compression

Roy Huang's final project for CMU 15-888 Computational Game Solving (Fall 2026).

A PPM-style compressor keeps next-byte counts for every context (the last few bytes) it has seen, so its memory grows with the input. Poker solvers face the same blow-up and handle it with *information abstraction*: they cluster similar information sets so that each cluster shares one strategy. This project applies that idea to compression. Contexts with similar next-byte statistics share one count table. The project then measures memory against bits per byte, comparing the result with the usual remedies: shorter contexts, pruning and hashing.

Research questions:

1. At equal memory, does grouping contexts beat depth limits, pruning and hashing?
2. Which distance and clustering method group best: poker's Earth Mover's Distance, the merge cost in bits, or simple baselines?
3. With no memory limit, can grouping improve compression of small files, where most contexts are seen too rarely to learn from?

The compressor is a test bed for abstraction methods, not a competitor to PPMd or PAQ.

## Status

Milestones M1, M2 and M3 (P0) are done. They cover the context model, the range coder, the command-line tool, the memory model, every baseline, grouping from a file, the Python distances and clustering, and the grid and plots on Calgary and Canterbury at D = 5 and D = 4. All 25 corpus files round-trip under every method, and each compressed size is within 1% + 16 bytes of the model's ideal code length. M4 is done except online regrouping in the encoder, which was not built: memory-model sensitivity, a fine k sweep on kennedy.xls, an EMD with a learned ground distance, and enwik7. Results were frozen on 2026-11-13: [`docs/results.md`](docs/results.md) has one paragraph per research question, [`docs/presentation-outline.md`](docs/presentation-outline.md) the talk, and `python -m harness.slides` rebuilds the talk's figures and every quoted number in `results/slides/`. Two rounds of post-freeze work followed and are labelled as such wherever cited. On 2026-11-30: where the kennedy.xls result comes from, a merge cost measured against the parent, the recall sweep and the memory breakdown (`results/post_*`). On 2026-12-05: a check of RQ3's reading in a game with an opponent, Leduc hold'em solved with CFR+ in abstractions built by the project's clustering code (`results/game_rq3.csv`, `results/game/`), and [`docs/formal-section.md`](docs/formal-section.md), which states coding as a zero-sum game against nature. The running log, with open questions, decisions and results, is [`docs/progress.md`](docs/progress.md). The full plan and milestones are in [`CLAUDE.md`](CLAUDE.md).

## Repository layout

```
CLAUDE.md            Full project spec: model, evaluation protocol, memory model,
                     methods, milestones and ground rules. Also the instructions
                     for AI agents working in the repo.
README.md            This file.
ctc/                 Rust crate and command-line tool `ctc`: the model, range coder,
                     evaluation and compressed-file format. Computes every reported metric.
  src/model.rs       Witten–Bell context model over orders 0..D, with the coder's floor
  src/coder.rs       Range coder and probability quantization
  src/codec.rs       Compressed-file format, compress and decompress loops, size checks
  src/eval.rs        Ideal code length with a prefix/suffix split (heldout_bpb)
  src/counts.rs      Order-D prefix counts exported as TSV for the Python clustering
  src/reduce.rs      Memory-saving methods (the --reduce SPEC), built at the split
  src/memory.rs      The memory model, the only place memory is computed
  src/main.rs        CLI: counts, eval, compress, decompress, check
  build.rs           Embeds the git revision in the binary for result provenance
  tests/             Corpus round trips, edge cases, determinism, no-leakage tests
harness/             Python side: corpus list, file loaders, reference model, experiment scripts
  corpus.py          The 25 evaluation files and which are binary
  counts.py          Loaders and writers for the counts TSV and group files
  reference_model.py Independent Python implementation of the model, for cross-checking ctc
  distances.py       EMD (byte order, class tree), OCHS-style L2, merge costs, L1, L2
  clustering.py      Lossless pre-pass, k-means, agglomerative, pairwise, bucketing
  make_groups.py     Command line: counts TSV in, group file out
  grid.py            TOML config in, results/NAME.csv out
  plot.py            Plots and rank correlations from a grid CSV
  calibrate.py       Checks the adaptive merge cost against the real model
  m1_check.py        Produces results/m1_check.csv
  slides.py          The talk's figures and quoted numbers, in results/slides/
  anatomy.py         Post-freeze: where the kennedy.xls result comes from (results/post_kennedy_*)
  post_freeze.py     Post-freeze figures and numbers, in results/post_freeze/
  reference.py       Post-freeze sanity table: ctc beside bzip2, xz, gzip and PPMd (whole file)
  leduc.py           Leduc hold'em with R ranks: CFR+ in an abstraction, exact best response
  game_rq3.py        The game-side check of RQ3: results/game_rq3.csv and results/game/
  tests/             pytest suite (loaders, distances, clustering, reference model vs. ctc,
                     the Leduc solver vs. OpenSpiel, the formal section's identities)
scripts/
  get_data.sh        Downloads and verifies the corpora into data/
  data_manifest.sha256  SHA-256 of every corpus file
configs/             Grid configurations
data/                Corpora, downloaded by scripts/get_data.sh (not committed)
results/             Result CSVs and plots, each produced by a committed script
docs/
  proposal.tex       The approved project proposal
  results.md         The frozen results, one paragraph per research question
  formal-section.md  Coding as a zero-sum game against nature; what an abstraction costs
  writeup.tex, .pdf  The final report (draft of 2026-12-05); build: cd docs && latexmk -pdf writeup.tex
  progress.md        Running log: open questions, decisions, results, AI-use log
```

`ctc/`, `harness/`, `results/` and `docs/` each have their own `CLAUDE.md`, with working notes for AI agents in that part of the repository.

## Quick start

Requirements: a recent Rust toolchain, Python 3.12, `curl`, `tar` and `unzip`.

```sh
# Corpora: Calgary (14 files), Canterbury (11) and enwik8, verified against the manifest
scripts/get_data.sh            # add --no-enwik8 to skip the 36 MB enwik8 download

# Rust
cargo build --release --manifest-path ctc/Cargo.toml
cargo test --manifest-path ctc/Cargo.toml        # needs data/ for the corpus tests

# Python
python3 -m venv .venv && .venv/bin/pip install -r harness/requirements.txt
.venv/bin/python -m pytest harness/tests -q      # builds the ctc binary if needed
```

Using the tool, with defaults `--order 5 --split 0.5 --reduce none --seed 0`:

```sh
C=ctc/target/release/ctc
$C eval data/calgary/paper1 --order 5 --split 0.5 --reduce none --json   # metrics as JSON
$C counts data/calgary/paper1 --order 5 --split 0.5 -o paper1.tsv        # prefix counts
$C compress data/calgary/paper1 paper1.ctc --order 5 --reduce depth:3    # verifies before writing
$C decompress paper1.ctc paper1.out
$C check data/calgary/paper1 --order 4 --json   # round trip plus size checks, in memory

# Group contexts, then evaluate the grouping
.venv/bin/python -m harness.make_groups paper1.tsv paper1.groups.tsv \
    --clustering kmeans --distance emd_tree --k 500 --seed 0
$C eval data/calgary/paper1 --order 5 --split 0.5 --reduce group:paper1.groups.tsv --json

# The control: drop contexts seen fewer than 3 times, group the survivors
.venv/bin/python -m harness.make_groups paper1.tsv paper1.m3.tsv \
    --clustering kmeans --distance emd_tree --k 500 --seed 0 --min-count 3
$C eval data/calgary/paper1 --order 5 --split 0.5 --reduce group:paper1.m3.tsv+partial --json
```

Regenerate the M1 results table, which refuses to run on uncommitted code:

```sh
.venv/bin/python -m harness.m1_check
```

The game-side check of RQ3 (Leduc hold'em; about 12 minutes on 13 processes, and it also refuses a dirty tree):

```sh
.venv/bin/python -m harness.game_rq3 run       # results/game_rq3.csv
.venv/bin/python -m harness.game_rq3 report    # results/game/: numbers.txt and two figures
```

## How it fits together

- **One model for every experiment.** The model is Witten–Bell blending over orders 0..D on a uniform base, with no exclusions. A table shared by several contexts blends with an escape count (the sum of its members' distinct symbols) in place of its own distinct symbols, and costs 4 more bytes. The coder's 2^-16 probability floor is part of the model. Every method changes only which order-D statistics are kept. D = 5 is the primary order and D = 4 the secondary one, both fixed before any grouping result.
- **Offline protocol.** Each file is split at 50%. Any reduced structure is built from the prefix counts only, and the headline metric `heldout_bpb` is the cost of the suffix in bits per byte.
- **Division of labour.** `ctc` computes every reported number. The Python harness produces groupings from `ctc counts` output, passes them back to `ctc` as group files, and runs the grids.
- **Checks on every result.**
  - Every compress is decoded and compared byte for byte.
  - The real compressed size must be within 1% + 16 bytes of `eval`'s ideal length.
  - The same input, config and seed give identical bytes.
  - Every results row records the commit that produced it.

## Data

| Corpus | Files | Notes |
|---|---|---|
| Calgary | 14 | Standard set; `paper3`–`paper6` from the archive are dropped |
| Canterbury | 11 | `ptt5` is byte-identical to Calgary `pic`, so averages use 24 distinct files |
| enwik8 | 1 | 10^8 bytes; `enwik7` is its first 10^7 bytes. Used for finalists only |

Text and binary files are reported separately. The binary files are geo, obj1, obj2, pic, kennedy.xls, ptt5 and sum.

## AI use

This course allows AI tools if their use is declared. Parts of this repository were written with AI coding agents. [`docs/progress.md`](docs/progress.md) keeps a per-session log of what each agent built.
