# CLAUDE.md

Roy Huang's final project for CMU 15-888 Computational Game Solving (Fall 2026): **game-style abstraction for memory-bounded context-model compression**.
- Approved proposal: `docs/proposal.tex`. Running log: `docs/progress.md` (create it if missing).
- At the start of every session: read `docs/progress.md`, run the tests, then continue with the first unfinished milestone.

## The project in brief
- A PPM-style compressor keeps next-byte counts for every context (the last d bytes) it has seen, so memory grows with the input.
- Poker solvers shrink games with *information abstraction*: they cluster similar information sets so each cluster shares one strategy.
- We cluster order-D contexts with similar next-byte statistics so each group shares one count table, and measure memory against bits per byte (bpb).
- RQ1: at equal memory, does grouping beat depth limits, pruning and hashing?
- RQ2: which distance and clustering method group best (poker's EMD vs. merge cost in bits vs. simple baselines)?
- RQ3: with no memory limit, can grouping improve compression of small files, where contexts are seen too rarely to learn from? (The game analog: a finer abstraction need not do better, Waugh et al. 2009.)
- Non-goal: competing with PPMd or PAQ. The compressor is a test bed for abstraction methods.
- Game-side check (added 2026-12-05 on Roy's go-ahead, post-freeze): RQ3's reading, that coarser-beats-finer is an estimation effect and not the equilibrium-selection pathology, is tested in Leduc hold'em with CFR+ and exact best response (`harness/leduc.py`, `harness/game_rq3.py`). `docs/formal-section.md` states coding as a zero-sum game against nature and what an abstraction costs in it. Protocol, predictions and results: `docs/progress.md`, "Pre-registered 2026-12-05" and "Post-freeze 5".

## Deadlines
- **Fri Nov 13, 2026: results freeze.** All numbers and plots final; nothing new after this. *Lifted 2026-11-30 by Roy for four follow-ups only* (`docs/progress.md`, "Resolved 2026-11-30"); the frozen record is commit `4f8caba`, and post-freeze numbers go in new results files and are labelled as such.
- Mon Nov 16: course final exam.
- **Mon Nov 23: Roy's presentation** (lecture 24, third of three talks): 20 minutes, then 7 for Q&A and feedback. Outline: `docs/presentation-outline.md`.
- **Thu Dec 10: write-up due.** It must declare AI use explicitly (course policy). Dates from the course page, checked 2026-11-12.
- Batch questions for Roy at the top of `docs/progress.md`; don't block on answers.

## Ground rules
- **Stay close to the course** (instructor request). Every method is a version of a game-abstraction idea (see Methods); name that idea in docstrings and results. Don't spend time tuning the compressor.
- The instructors also asked for several distances besides EMD and several clustering methods.
- **No leakage.** Anything used to code byte t may depend only on bytes before t. Offline, clustering sees only the prefix.
- **Deterministic.** The same input, config and seed give identical groupings and compressed bytes (see Gotchas).
- **Lossless.** Every compress is followed by decompress and a byte-for-byte compare.
- One model for all experiments (see Model). Ask Roy before changing it, the research questions, the evaluation protocol or the memory model. For anything else, pick a sensible default, record it in `docs/progress.md`, and keep going.
- Never report a number that committed code didn't produce. Every results row records git commit, config and seed.
- Small, working commits; tests pass before each one. Never commit `data/`.

## Layout (create what's missing)
```
ctc/             Rust crate: model, range coder, baselines, eval, online grouping
  src/model.rs   Witten–Bell model over orders 0..D
  src/coder.rs   range coder
  src/reduce.rs  memory-saving methods (baselines and grouping)
  src/memory.rs  the memory model (the only place memory is computed)
harness/         Python: distances, clustering, grid runner, plots, the Leduc solver; tests in harness/tests/
configs/         grid configs
scripts/         get_data.sh
data/            corpora (gitignored)
results/         CSVs (committed) and plots
docs/            proposal.tex, progress.md, results.md, formal-section.md, writeup.tex (the report)
```
`proposal.tex` and its LaTeX build files are currently at the repo root: move `proposal.tex` into `docs/` and gitignore `*.aux *.log *.fls *.fdb_latexmk *.synctex.gz *.out`.

## Commands
- Rust: `cargo build --release --manifest-path ctc/Cargo.toml` and `cargo test --manifest-path ctc/Cargo.toml`. Run `cargo fmt` and `cargo clippy` before committing.
- Python: `python3 -m venv .venv && .venv/bin/pip install -r harness/requirements.txt` (numpy, scipy, pandas, matplotlib, pot, open_spiel, pyppmd, pytest). Tests: `.venv/bin/python -m pytest harness/tests -q`
- Data: `scripts/get_data.sh` downloads into `data/`:
  - Calgary corpus: https://corpus.canterbury.ac.nz/resources/calgary.tar.gz. The tarball holds 18 files; delete `paper3`–`paper6` to get the standard 14 (bib book1 book2 geo news obj1 obj2 paper1 paper2 pic progc progl progp trans).
  - Canterbury corpus, 11 files: https://corpus.canterbury.ac.nz/resources/cantrbry.tar.gz (alice29.txt asyoulik.txt cp.html fields.c grammar.lsp kennedy.xls lcet10.txt plrabn12.txt ptt5 sum xargs.1). `ptt5` is byte-identical to Calgary's `pic`: run it, but average over the 24 distinct files.
  - enwik8, 10^8 bytes: https://mattmahoney.net/dc/enwik8.zip
  - If downloads are blocked, ask Roy to copy the files into `data/`.
- CLI (keep this list in sync with the code; defaults `--order 5 --split 0.5 --reduce none --seed 0`):
  - `ctc counts FILE --order D --split 0.5 -o counts.tsv`: order-D counts from the prefix (TSV, one line per context: its bytes in hex, oldest first, then `SS:count` fields with SS the next byte in hex; contexts and symbols sorted)
  - `ctc eval FILE --order D --split 0.5 --reduce SPEC --seed S --json`: ideal code length and all metrics, no coder. `--mem-ctx-bytes N` and `--mem-map-factor F` change the memory-model constants for the sensitivity plots, and `--mem-static-frozen` turns on the symmetric layout (see Memory model); `--apply-at-start` applies a `group:` file from the first byte (calibration only); `--costs-out COSTS.tsv` writes every byte's cost in bits and what order D contributed to it (`absent`, `own`, `group`, `slot`), a diagnostic outside the coding path whose suffix lines sum to `suffix_bits`
  - `ctc compress IN OUT --order D --split 0.5 --reduce SPEC --seed S`: decodes its output in memory and compares before writing (`--no-verify` skips that; `--json` prints the sizes as JSON)
  - `ctc decompress IN OUT --order D --reduce SPEC`: reads D, SPEC, the split and the seed from the header and checks D and SPEC if given. A `group:` file is side information: pass the same `--reduce group:FILE.tsv` (checked against a hash in the header)
  - `ctc check FILE --order D --split 0.5 --reduce SPEC --seed S --json`: in-memory round trip plus the size checks (real vs `eval`, real vs the quantized code length)
  - SPEC: `none`, `none-frozen`, `depth:d`, `prune-count:m`, `prune-greedy:n`, `hash:K`, `random:k`, `group:FILE.tsv` (lines: context hex, group id; applied at the split, the file must list exactly the prefix's order-D contexts). Suffix `+grow` (e.g. `group:FILE.tsv+grow`, also valid on `random:k`) lets order-D contexts first seen after the split get their own tables, as in `none`; this is the RQ3 comparison against `none`. Suffix `+partial` (`group:` only, combines with `+grow`; see Model) lets the file omit prefix contexts, which are dropped; a dropped context seen again after the split counts as new under `+grow`, since a pruned context leaves no record.
- Grid: `.venv/bin/python -m harness.grid configs/NAME.toml` writes `results/NAME.csv`. Plots: `.venv/bin/python -m harness.plot results/NAME.csv`
- Slides: `.venv/bin/python -m harness.slides` writes the talk's figures and `numbers.txt` into `results/slides/` from the committed CSVs. A number quoted in `docs/presentation-outline.md` or `docs/results.md` should be in that file
- Reference (post-freeze, a sanity check only): `.venv/bin/python -m harness.reference` writes `results/post_reference.csv` and `results/post_reference_numbers.txt`, the **whole-file** size of `ctc --reduce none` at D = 5 and 4 next to bzip2, xz, gzip and PPMd on the 24 distinct files (it refuses a dirty tree). Not held-out bpb; keep it out of the results
- Game: `.venv/bin/python -m harness.game_rq3 run` writes `results/game_rq3.csv` (2,850 CFR+ solves, about 12 minutes on 13 processes; it refuses a dirty tree), and `.venv/bin/python -m harness.game_rq3 report` writes the figures and `numbers.txt` into `results/game/` from that CSV

## Model (the same for every experiment)
- Bytes; orders 0..D (default D = 5) on top of an order −1 uniform base (1/256).
- Witten–Bell interpolation (PPM method C blending, no exclusions). For context s with counts n_s(x), total N_s, u_s distinct symbols and parent s' (s without its oldest byte): p_s(x) = (n_s(x) + u_s·p_s'(x)) / (N_s + u_s). If N_s = 0, p_s = p_s'.
- Predict, code, then update the counts of every order.
- **The coder's floor is part of the model.** The prediction is p′(x) = (1 − 2⁻⁸)·p(x) + 2⁻¹⁶, where p is the blend above. This is the coder's quantizer, freq(x) = 1 + round(p(x)·(2¹⁶ − 256)) out of 2¹⁶ with the most probable symbol absorbing the difference, written as a probability. So no byte costs more than 16 bits, the 256 values still sum to 1, and `eval` charges what the coder pays. Decided 2026-11-02 after M1 showed that without it real files came out 1–3.6% *smaller* than `eval` (0.5–2.8% of bytes had p < 2⁻¹⁶), by an amount that grows with model confidence and so would have biased the method comparison; see `docs/progress.md`.
- `eval` sums −log2 p′(x_t), which needs only the coded byte's probability. `compress` quantizes the full 256-way blend as above. On every corpus file the real size must be within 1% + 16 bytes of `eval`, two-sided (measured: +0.03% to +0.14% on files over 50 KB; the rest is the ~10-byte header). Degenerate inputs (all-zero, all-0xFF) pass the same check, since the floor's ~0.0056 bpb is charged by both sides.
- Only order-D contexts are reduced. A grouped context s reads and updates its group's shared table but backs off to its own parent s' (order D−1). **Shared tables use an escape count e_g in place of u_g** (approved by Roy 2026-11-09; see `docs/handoff-2026-11-09.md`): p_s(x) = (n_g(x) + e_g·p_s'(x)) / (N_g + e_g), where e_g starts at Σ over the group's members of u_s (the number of times a symbol was novel *in its own context* in the prefix) and increments after the split whenever the group table gains a symbol. For an unshared table e_g = u_s, so `none`, `none-frozen`, `depth:d` and pruning are unchanged to the bit. A `hash:K` slot and a `random:k` group work the same way. Reason: Witten–Bell's u/(N+u) is an estimate of the novelty rate that assumes the N events come from one source; a table assembled by *selecting* contexts on their observed symbol (the lossless pre-pass pools the 7,720 book1 contexts that were only ever followed by a space, 5,514 of them seen once, into one table with u_g = 1, N_g = 12,918) violates that and gives the context's informative parent weight 1/12,919 instead of 1/2, which cost every grouping method +0.17 bpb at zero hindsight loss in the first M3 grid (`results/m3_d5_wb.csv`). Σ u_s is the novelty count the data actually showed.
- **`group:FILE.tsv+partial`** (the method-level control, same decision): contexts in the prefix but absent from the file are dropped as in `prune-count` (back off to order D−1, memory 0, hindsight loss N_s·KL(p_s ‖ p_parent)); listed contexts are grouped. Without `+partial` the file must still list exactly the prefix's contexts (the leakage guard). The harness produces such files with `--min-count m`: it clusters only contexts seen ≥ m times.
- At the split, the reduced structure is built from prefix counts only, then frozen: no new order-D contexts are added (except in `none`, `depth:d` and `+grow`), existing tables keep updating, and an order-D context missing from the structure backs off to order D−1. CTW's reference implementation does the same when its tree is full: "no new contexts are added but the counts and weights continue to be updated" (Mahoney, DCE §4.2).
- `hash:K` has no membership test, so every order-D context, including ones first seen after the split, uses its slot. Real PAQ/ZPAQ tables add an 8-bit checksum and replace low-count entries; ours is the plain direct-mapped version. Add `hash:K+check` only if time allows.

## Evaluation protocol (offline)
- Split each file at 50%. Primary metric: `heldout_bpb` = bits for the suffix / suffix bytes.
- `memory_bytes` is the modeled memory after the last byte of the file. That is its peak after the split: from the split on memory never shrinks, and frozen tables still gain symbols during the suffix. A reducing method can hold more just before the split, when every method still runs the full model.
- `hindsight_loss_bits`: the exact bits a reduction loses on the prefix counts under the best per-table predictor, i.e. the empirical distribution. Grouping or hashing: Σ_g N_g H(p_g) − Σ_s N_s H(p_s). Pruning and `depth:d`: Σ over dropped order-D contexts s of N_s·KL(p_s ‖ p_a), where a is the nearest retained ancestor (the parent for pruning, the order-d suffix for `depth:d`). `none` and `none-frozen`: 0. This measures the abstraction with the learner taken out, as CFR-BR does in Johanson et al. 2013 (the best strategy representable in the abstraction, not the one CFR happens to learn); `heldout_bpb` is the real-game result. Report whether the two rank methods the same way.
- Calibration of the adaptive merge cost (M2): on ~100 sampled context pairs from a real file, compare the adaptive cost with the exact Witten–Bell bits lost when only that pair is merged (`ctc eval` with a two-line group file, prefix only). Record the rank correlation in `docs/progress.md`; it tells us whether the KT proxy is trustworthy for RQ3.
- `ctc eval` computes every reported metric. Python only produces groupings and runs the grid. The Python harness also computes `hindsight_loss_bits` for its own groupings, and the two must agree (test).
- Sweep memory: k on a log grid from n/2 down to n/64, with n the number of order-D contexts at the split (or every k from one agglomerative run), plus the lossless pre-pass point, plus K, m, n and d for the baselines. Orders 0..D−1 cost the same in every method and set a floor on the memory axis that only `depth:d` with d < D−1 goes below; mark that floor on the plots, and compare grouping with `depth:d` at equal total memory.
- Seed-dependent methods (k-means++, `random:k`) run with 3 seeds; plot the mean with a min–max band and keep every seed's row in the CSV.
- Run the grid on all 25 Calgary and Canterbury files (24 distinct; `ptt5` = `pic`); run enwik8 (or its first 10^7 bytes) only for finalists. Report text and binary files separately (binary: geo, obj1, obj2, pic, kennedy.xls, ptt5, sum).
- **Two orders, pre-registered 2026-11-02 (before any grouping result): D = 5 is primary, D = 4 is the secondary run.** M1 showed that at D = 5 `depth:4` beats `none` on 14 of 24 files (text mean 2.067 vs 2.076 bpb with the floor charged; 16 of 24 and 2.094 vs 2.118 before it): the order-5 level is roughly neutral on these small files (context dilution, the RQ3 effect), so at D = 5 RQ1 and RQ3 coincide, grouping must beat `depth:D−1`, and most order-5 contexts are singletons whose distances are noise. At D = 4 `none` beats `depth:3` by ~6% on text (2.067 vs 2.195), giving RQ1 its classic memory-vs-bpb trade-off and better-populated contexts for RQ2. Report both; do not pick the order after seeing grouping results. On every plot mark `depth:D−1` as the point to beat.
- CSV columns: file, method, distance, clustering, bucket_L, k, alpha, order, split, heldout_bpb, hindsight_loss_bits, memory_bytes, n_ctx, n_distinct, n_groups, mem_ctx_bytes, mem_table_base, mem_table_per_sym, mem_group_bits, seed, git_rev, runtime_s. (`n_distinct` = distinct next-byte distributions after the lossless pre-pass; the `mem_*` columns are the memory-model constants. The grid also writes `mem_map_factor`, `mem_shared_extra`, `mem_static_frozen` and, for a config with `[[memory]]` variants, the variant's tag in `mem_variant`.)

## Memory model (defaults)
Memory is modeled, not measured. Implement with ordinary maps, but charge this compact layout:
- A count table with m distinct symbols: 4 + 4m bytes. A stored ungrouped context: 8 bytes plus its table. A shared table (group, `random:` group or `hash:` slot) costs 4 bytes more for its escape counter e_g.
- A grouped context: 8 + ⌈log2 k⌉ bits (an 8-bit check plus the group id in a static function that stores no keys), plus one table per group. This is the information-theoretic size; ribbon retrieval (BuRR, Dillinger et al. 2022) gets within ~1% of it, a classic Bloomier filter needs ~1.23×. The implementation uses an exact map, so the check byte's 1/256 false-positive rate on unseen contexts is not simulated.
- `hash:K`: K tables and nothing per context. A pruned context: 0. Orders below D cost the same in every method.
- Write the constants into each CSV (the `mem_*` columns). Before the freeze, redo the main plot with 4 and 16 bytes of per-context overhead and with the 1.23× map factor.
- **Symmetric layout, a sensitivity option only** (`--mem-static-frozen`, added 2026-11-12 on Roy's go-ahead; the defaults above are unchanged). The default gives the compact static map to grouped contexts alone, although a frozen ungrouped level (`none-frozen`, pruning) is just as static after the split. With the option on, those contexts are charged 8 + ⌈log2 n⌉ bits each for n stored contexts instead of 8 bytes. Orders below D and `none` keep growing, so they always pay the 8 bytes. The grid runs it as the `static` memory variant (`configs/m4_mem_*.toml`).

## Methods
Baselines: `none` (unbounded), `none-frozen`, `depth:d`, `prune-count:m` (drop contexts seen fewer than m times), `prune-greedy:n` (drop the n contexts with the smallest N_s·KL(p_s ‖ p_parent); Bartlett et al. 2010 delete the leaf context whose removal least lowers the likelihood of the data so far, and every order-D context is a leaf here), `hash:K` (direct hashing) and `random:k` (random groups with the same map cost, the control for RQ2).

Distances between order-D contexts s and t (p = empirical next-byte distribution, N = count). All clustering weights a context by N_s, so the objective is bits, not contexts:
- **EMD, distribution-aware** (Johanson et al. 2013; Ganzfried & Sandholm 2014). With a 0/1 ground metric it is just total variation, so use one of:
  - byte order: Σ_i |CDF_p(i) − CDF_q(i)| (the 1-D closed form the poker papers use on equity histograms)
  - a class tree: byte → case pair (`a`/`A`; other bytes are their own node) → class {letter, digit, whitespace, punctuation, control, high (≥ 0x80)} → root. EMD under a tree metric is Σ over edges of w_e·|P(subtree) − Q(subtree)|. Default edge weights 1; record them. Both cost O(256).
  - `emd_succ`, a ground distance from the game instead of a hand-made tree (added 2026-11-12): the next-round state after next byte b is summarized by the model's order-1 prediction after b (from the prefix), the ground distance between two bytes is the L1 distance between those predictions, and an average-linkage tree over the bytes makes it a tree metric so the closed form above applies. This is one step of the potential-aware idea (Ganzfried & Sandholm 2014: ground distance between next-round cluster means), not the P2 algorithm: the successor is abstracted to its last byte and nothing is iterated. k-means only.
- **OCHS-style + L2** (Johanson et al. 2013): p's mass on the tree's class nodes (a short vector, like OCHS's 8 opponent clusters), compared with L2.
- **Merge cost in bits**, the counterpart of Kroer & Sandholm's (2016) bound-minimizing distance (there, the increase in the bound is the clustering distance).
  - Hindsight: N_g H(p_g) − N_s H(p_s) − N_t H(p_t) ≥ 0, which equals N_g × weighted Jensen–Shannon divergence (Slonim & Tishby 1999).
  - Adaptive: L(n_s + n_t) − L(n_s) − L(n_t), where L is the Dirichlet-multinomial code length over 256 symbols via lgamma (α = 1/2 is KT; Forchhammer & Wu 2007 merge contexts by this criterion). It can be negative. KT over 256 symbols pays far more for a sparse table than Witten–Bell with back-off does, so it overstates the gain from merging rare contexts: α is a config knob, default 1/256 (Roy, 2026-11-09, after the M2 calibration and the M3 grid), with α = 1/2 kept in the grid as the KT reference.
- **Merge cost against the parent** (post-freeze, 2026-11-30, item 2; agglomerative only, `distance = "parent"`): the adaptive cost with the parent's prediction as the prior, so a merge is judged by what the shared table adds over the members' parents. A table's cost is the Dirichlet-multinomial code length with concentration e_g and prior mean the count-weighted mean of its members' parent predictions (the model's blend at the split); a context seen once costs −log2 q(x), what dropping it costs. With `drop = true` a group whose table does not pay for itself by that measure falls back to its members' parents (`+partial`).
- **L1 and L2** on p as plain baselines.

Clustering (deterministic given a seed):
- **Lossless pre-pass** first, for every method (the GameShrink analog, Gilpin & Sandholm 2007): merge contexts with identical p, which loses zero hindsight bits, is distance 0 under every distance above and negative under the adaptive cost, so it changes no clustering and shrinks the input from n contexts to `n_distinct` weighted points (all contexts seen once with the same next byte collapse into one point). Report the pre-pass alone as a method. Expect it to pool thousands of rare contexts into one table whose large N_g and u_g drown out the informative parent in the Witten–Bell blend; that is a property of the abstraction, not a bug, and is the first place to look when the hindsight ranking and `heldout_bpb` disagree.
- **k-means with k-means++ seeding**, as in the poker papers (Johanson et al. and Ganzfried & Sandholm both use k-means++ with restarts, keeping the lowest-objective run). Centroids are count-weighted element-wise means for every distance, as in those papers (no EMD barycenters). With KL(p_s ‖ μ_g) the objective is exactly the hindsight loss and each Lloyd step lowers it (Dhillon et al. 2003). KL(p_s ‖ seed) is infinite for most points while seeds are single sparse points, so do the k-means++ sampling and the first assignment with the hindsight merge cost between the point and the seed (finite, and exactly the objective's increase if the point joins it). After the first centroid update every point's own centroid covers its support, so plain KL is finite there and an infinite KL elsewhere just rules that cluster out; no smoothing needed. Pick the best of 3 restarts per seed.
- **Greedy agglomerative merging** by merge cost (Slonim & Tishby 1999; Brown et al. 1992). One run yields every k. The adaptive cost with "stop when no merge saves bits" is the RQ3 setting. Limit candidate pairs to the same bucket and the same most frequent next byte; if a cell still has more than ~2000 points, pre-split it with k-means (hindsight cost) and agglomerate within the parts.
- **Pairwise-distance clustering** (Brown, Ganzfried & Sandholm 2015, Algorithm 3: k-means++ on pairwise distances, then assign each point to the cluster with the smallest *sum* of distances to its members; they note k-medoids as the alternative), for costs without centroids. It is O(M²) per iteration, so use it only within buckets or on the top-M points by count.
- **Bucketing L**, a recall knob (Brown et al. 2015 cluster public boards first, then hands within each public cluster): only contexts that share their last L bytes may share a group. L = 0 is flat (imperfect recall); L = D−1 allows siblings only, and merging every sibling set is `depth:D−1` with the order-D level kept as an alias (a cheap sanity check, not an identity: the blend then counts the parent twice). k-means splits k across buckets in proportion to the number of contexts in each, at least 1 per bucket.
- **Scale.** At D = 5 a 1 MB file has 10^5–10^6 order-D contexts; after the pre-pass, far fewer. k-means++ seeding is O(n_distinct·k), so for k above a few thousand use L ≥ 1 (independent small problems per bucket) or take k from the agglomerative run instead. Never form an n × n matrix.
- **P2 only: potential-aware EMD** (Ganzfried & Sandholm 2014). Build a histogram over the groups of each context's successors (the context shifted by each next byte, weighted by p_s), with ground distance between group centroids. A sliding window has no last round, so iterate instead of working backward. Use their greedy EMD approximation (their Algorithm 2).

## Milestones
- **M1, by Wed Nov 4:** model, range coder, `eval`, and `compress`/`decompress` with `none` and `depth`; round-trip on all 25 files; size check against `eval`; `counts` output.
- **M2, by Fri Nov 6:** memory model, all baselines, `group:FILE` (with `+grow`), and the Python distances and clustering above (except P2), with tests; the adaptive-cost calibration check.
- **M3, by Sun Nov 8 (P0, enough to present):** the grid on Calgary and Canterbury at D = 5 and D = 4 (3 seeds where seeds matter); memory-vs-`heldout_bpb` plots (text and binary files) with all baselines and at least 3 distances × 2 clustering methods; the hindsight-vs-heldout ranking comparison; an RQ1–RQ3 summary in `docs/progress.md`.
- **M4, by Wed Nov 11 (P1):** online grouping in `ctc` for the best 1–2 combinations (regroup at fixed offsets from past data only, verified decode, whole-file bpb from real sizes; realistically only the merge-cost methods, whose arithmetic is easy to make identical in encoder and decoder); enwik8 runs; an L sweep; the memory-constant check.
- **M5, Thu–Fri Nov 12–13:** final plots and tables, plus `docs/results.md` with one paragraph per RQ. Then freeze.
- **P2, only if ahead:** potential-aware EMD; grouping orders below D.

## Gotchas
- Rust's `HashMap` iteration order changes between runs. Anything that affects grouping or coding must iterate in sorted order or use a `BTreeMap`.
- No parallel float reductions or reordered arithmetic in code that the encoder and decoder share. The model's probabilities need only +, −, ×, ÷, which IEEE 754 fixes exactly; keep `log`/`exp` (whose results vary by libm) out of the coding path. Online grouping (M4) needs logs for merge costs, so it is only guaranteed to round-trip with the same binary on both sides; say so.
- Python's set iteration order for bytes and str changes between runs (hash randomization), so sort before anything order-dependent. Seed every RNG. Break ties (argmin, heap order) by lowest index, and pin BLAS threads (`OMP_NUM_THREADS=1`) in the harness so sums are reproducible.
- KL to a centroid is infinite where the centroid has a zero. That is fine for assignment (it rules the cluster out) once centroids are means of their members; seed and first-assign with the merge cost instead.
- The lossless pre-pass is lossless only on data seen so far; say so in results.
- Results that look too good usually mean leakage (suffix data reached the clustering) or a memory-model bug. Results that look too good for the adaptive merge cost usually mean α is too generous to merging; check the calibration.

## Tests (must pass before every commit)
- Round-trip on every corpus file, plus empty, 1-byte, all-zero, all-0xFF and random inputs.
- The 256 probabilities sum to 1 (±1e-9), before and after the floor; no byte costs more than 16 bits; on every corpus file the real size is within tolerance of `eval`, two-sided, and the quantizer's frequencies are the floored probabilities rounded to 1/2¹⁶.
- On random small counts, the hindsight merge cost equals both the entropy difference and N_g × weighted JS, and the adaptive cost equals the sequential Dirichlet-multinomial product for the configured α.
- The EMD closed forms (byte order and class tree) match POT's `ot.emd2` on random small cases with the same ground metric.
- The KL k-means objective never increases and equals the final grouping's hindsight loss; the Python hindsight loss of a grouping equals `ctc eval`'s `hindsight_loss_bits` for the same group file.
- The lossless pre-pass has hindsight loss exactly 0; `group:` with an identity grouping and `random:k` with k = n_ctx reproduce `none-frozen`'s `heldout_bpb`; on a small input, `hash:K` with K large enough for no collisions reproduces `none`'s.
- The same seed twice gives identical grouping files and compressed bytes.
- The game-side check: Leduc payoffs worked by hand; the value and exploitability of arbitrary strategy profiles equal OpenSpiel's `leduc_poker`; the entries of Waugh et al.'s Table 1 with an unabstracted opponent are reproduced within 0.5 mb/h; best-representable exploitability never rises along a refinement chain; an abstraction with imperfect recall is refused; the same seed gives the same sampled deals and the same CSV row.
- The formal section: the one-table game's value by brute force (NML equalizes regret and every Dirichlet coder does worse on some sequence), the cost of an abstraction equals hindsight loss plus regret with the coder run byte by byte, and the adaptive merge cost equals the hindsight cost minus the regret saved.

## `docs/progress.md`
Update it at the end of every session with:
- open questions for Roy, at the top
- what's done, what's next, and decisions with their reasons
- results so far, linking CSVs and plots
- an AI-use log of what the agent built or wrote (the course allows AI tools if their use is declared)

## References (read the relevant one before implementing its method)
Game abstraction:
- Ganzfried & Sandholm 2014 (potential-aware EMD, k-means++, element-wise means, greedy EMD): https://www.cs.cmu.edu/~sandholm/potential-aware_imperfect-recall.aaai14.pdf
- Johanson et al. 2013 (distribution-aware EMD, OCHS, imperfect recall, CFR-BR evaluation): https://poker.cs.ualberta.ca/publications/AAMAS13-abstraction.pdf
- Brown, Ganzfried & Sandholm 2015 (hierarchical abstraction, Algorithm 3): https://www.cs.cmu.edu/~sandholm/hierarchical.aamas15.pdf
- Kroer & Sandholm 2016 (bound-minimizing abstraction as clustering): https://arxiv.org/abs/1409.3302
- Johanson, Waugh, Bowling & Zinkevich 2011 (strategies overfit an abstract game: full-game exploitability rises while abstract-game exploitability falls): https://www.ijcai.org/Proceedings/11/Papers/054.pdf
- Waugh et al. 2009 (abstraction pathologies; the Leduc card abstractions and Table 1 that the game-side check reproduces): https://poker.cs.ualberta.ca/publications/AAMAS09-abstraction.pdf
- Southey et al. 2005 (Leduc hold'em): https://arxiv.org/abs/1207.1411
- Tammelin 2014 (CFR+): https://arxiv.org/abs/1407.5042
- Gilpin & Sandholm 2007 (GameShrink, lossless abstraction): https://doi.org/10.1145/1284320.1284324

Clustering and compression:
- Dhillon, Mallela & Kumar 2003 (KL k-means = information loss): https://www.jmlr.org/papers/v3/dhillon03a.html
- Slonim & Tishby 1999 (agglomerative IB, merge cost = weighted JS): https://proceedings.neurips.cc/paper_files/paper/1999/file/be3e9d3f7d70537357c67bb3f4086846-Paper.pdf
- Brown et al. 1992 (class-based n-grams, greedy merging with restricted candidates): https://aclanthology.org/J92-4003/
- Forchhammer & Wu 2007 (context quantization by minimum adaptive code length, the direct precedent for the adaptive merge cost): https://doi.org/10.1109/ISIT.2007.4557234
- Bartlett, Pfau & Wood 2010 (random and greedy leaf deletion): https://icml.cc/Conferences/2010/papers/549.pdf
- Dillinger, Hübschle-Schneider, Sanders & Walzer 2022 (ribbon retrieval; justifies the per-context map cost): https://arxiv.org/abs/2109.01892
- Mahoney, *Data Compression Explained* (PPM, CTW, hashing, coders): https://mattmahoney.net/dc/dce.html
- Prior art found by the 2026-12-08 source audit (see `docs/progress.md` and the report's Related work): Jääskinen et al. 2014 and Xiong et al. 2016 (sparse Markov chains: a partition of fixed-order contexts into classes with one distribution each): https://doi.org/10.1111/sjos.12053, https://doi.org/10.1214/15-BA949; García & González-López 2017 (partition Markov models): https://doi.org/10.3390/e19040160; Stolcke 1998 (relative-entropy pruning of back-off models): https://arxiv.org/abs/cs/0006025; Hutter 2013 (Dirichlet estimators for sparse large alphabets): https://proceedings.mlr.press/v30/Hutter13.html
- Xie & Barron 2000 (minimax regret under log loss, the value of the one-table game in `docs/formal-section.md`; Shtarkov 1987 is the original): https://doi.org/10.1109/18.825803