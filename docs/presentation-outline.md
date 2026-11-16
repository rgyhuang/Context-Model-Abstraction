# Presentation outline

15-888 project talk, **Mon Nov 23, 2026** (lecture 24, third of three talks). 20 minutes, then 7 minutes of Q&A and feedback. Write-up due Dec 10.

- **Figures** are in `results/slides/`, one PNG per figure with a CSV of exactly what it draws. Regenerate them with `.venv/bin/python -m harness.slides`.
- **Numbers** below all come from `results/slides/numbers.txt`, which that command writes with the results file and commit behind each one. Two exceptions are marked where they occur.
- **bpb** is held-out bits per byte: the second half of each file, coded by a model built from the first half. Lower is better. Memory is the modeled layout, in MB.
- **Draft deck and script (2026-11-16).** The deck built from this outline is at <https://claude.ai/artifact/6adXdNq7LwERp2roCpMfmu>, and the script with background notes at <https://claude.ai/artifact/1vRsrQsJGJrVKHDrVFZDc5> (both private to Roy's account). The deck keeps this outline's slide order and numbers; its titles are shortened to one line, and backup slides are numbered 18 to 26.

## Who is in the room

The instructors and about ten classmates. They know game abstraction in detail (lectures 14 and 15) and mostly do not know data compression. Spend the explaining time on the compressor, go quickly over the abstraction algorithms, and be exact about how one maps to the other. You are the third talk of the lecture, so the 20 minutes will be enforced.

## The talk in four sentences

Both abstraction lectures end with "future research: applying these techniques to other domains", and this is one. I ported the course's abstraction toolkit to a compressor's memory problem. Grouping contexts by similarity is far better than sharing blindly, yet on text it loses to plain pruning by 0.03–0.05 bits per byte at equal memory, and that holds at both orders, under every memory layout tried, and on a file ten times the size of the largest in the corpus. Most of the first, much larger deficit was the learner run inside the abstraction and not the abstraction, and on one file grouping beats everything.

## Timing

| # | Slide | Time | Figure |
|---|---|---|---|
| 1 | Title | 0:15 | |
| 2 | One idea, one answer | 1:00 | |
| 3 | A context model, and why its memory grows | 2:00 | diagram to draw |
| 4 | The mapping | 1:45 | table |
| 5 | What sharing a table costs; three questions | 1:15 | |
| 6 | What was ported | 0:45 | table |
| 7 | Setup | 1:15 | `memory_breakdown.png` |
| 8 | Similarity matters | 0:45 | `rq1_blind_sharing.png` |
| 9 | On text, pruning still wins | 1:45 | `rq1_text.png` |
| 10 | Why: mostly the learner | 1:45 | `learner_before_after.png` |
| 11 | The distances tie, with a learned ground metric too | 1:30 | `rq2_distances.png`, `byte_tree_book1.png` |
| 12 | Does the exact loss predict the real one? | 0:45 | `hindsight_vs_heldout.png` |
| 13 | Coarser can beat finer | 1:30 | `rq3_per_file.png` |
| 14 | Where grouping wins: one file, robustly | 1:15 | `kennedy_sweep.png` |
| 15 | How far the conclusions go | 1:15 | `memory_sensitivity.png` or `enwik7.png` |
| 16 | Takeaways; AI use | 1:00 | |
| | **Total** | **19:45** | |

If you run long, move slide 12 to backup (saves 0:45) and cut slide 6 to 0:30.

---

## 1. Title (0:15)

**On the slide**
- Information Abstraction for Memory-Bounded Context-Model Compression
- Roy Huang · 15-888 Computational Game Solving · November 23, 2026

## 2. One idea, one answer (1:00)

**Title:** Poker solvers cluster information sets. Compressors never cluster contexts. What if they did?

**On the slide**
- Lectures 14 and 15 both end: "Future research: applying these techniques to other domains."
- A poker solver cannot store a strategy per information set, so it clusters similar ones.
- A compressor cannot store statistics per context, so it truncates, prunes or hashes. It never merges two contexts because they are alike.
- Answer: grouping by similarity beats blind sharing by a wide margin, loses to pruning on text by 0.03–0.05 bits per byte, and wins clearly on one file. Most of the first deficit was the learner, not the abstraction.

**Say.** Give the answer here so the rest is evidence. The talk has three parts: what a context model is, how the abstraction toolkit maps onto it, and what happened.

## 3. A context model, and why its memory grows (2:00)

**Title:** A context model keeps one count table per context it has seen

**On the slide**
- Predict the next byte from the last D bytes (here D = 5). One table of next-byte counts per context.
- From the first half of *book1* (Hardy, 769 KB):
  - after `of th`: `e` 429 times out of 483
  - after `n the`: space 534 of 678 · after `f the`: space 368 of 465 · after `o the`: space 241 of 282
- A byte predicted with probability p costs −log2 p bits. p = 0.89 costs 0.17 bits; p = 1/256 costs 8.
- The first half of book1 has 87,402 distinct order-5 contexts; 54% were seen once.
- Standard fixes: shorter contexts (depth limit), drop rare contexts (prune), let contexts collide (hash).

**Diagram to draw.** Left: three leaves of a context trie, `n the`, `f the`, `o the`, each with its own small bar chart (space, newline, other). Right: the same three leaves pointing at one shared table. Caption: "different branches, same statistics".

**Say.** An arithmetic coder turns each prediction into bits, so better prediction is a smaller file, and that is all the compression you need to know. Every new context costs memory, so memory grows with the input. The three contexts on the slide sit in different branches of the trie and predict almost the same thing; none of the standard fixes can make them share.

**Source.** The book1 counts are from `ctc counts data/calgary/book1 --order 5 --split 0.5` (read off in the 2026-11-13 session; not in `numbers.txt`). The 87,402 is that file's `n_ctx` in `m3_d5.csv`.

## 4. The mapping (1:45)

**Title:** A context model is a one-player game against nature, and its contexts are information sets

**On the slide**

| Game solving | Compressor |
|---|---|
| Nature's moves | The source's next byte |
| Information set | Context: all histories ending in the same D bytes (imperfect recall) |
| Strategy at an information set | Predicted next-byte distribution |
| Payoff | log2 of the probability given to the byte that arrives |
| Lossless abstraction (GameShrink) | Merge contexts with identical next-byte distributions |
| Lossy abstraction: k-means on histograms, L1/L2 (2007), EMD (2013–14) | k-means on next-byte histograms |
| Hierarchical abstraction: public first, then private (Brown et al. 2015) | Only contexts sharing their last L bytes may merge |
| Abstraction with error bounds (Kroer & Sandholm) | Merge cost in bits |
| A regret minimizer at each information set (CFR) | An adaptive estimator at each count table |

- Two differences: no opponent, and one pass over finite data.

**Say.** Read three rows, not nine: information set, lossy abstraction, the regret minimizer. Then the differences. With no opponent, and predictions that do not change what nature does, the game decomposes by information set, so solving it is easy and storing it is the whole problem. With one pass over finite data, the "solver" is an online learner that never converges. Both differences matter later.

## 5. What sharing a table costs; three questions (1:15)

**Title:** Abstraction trades approximation error for regret

**On the slide**
- code length = (best per-context predictor in hindsight) + (bits lost by sharing tables) + (the learner's regret, table by table)
- The middle term is exact and cheap: for each group, N × the Jensen–Shannon divergence of its members.
- Fewer tables: more of the middle term, less of the last.
- Lecture 15 (Kroer & Sandholm, NeurIPS 2018): ε′ = ε + mapping error + refinement error.
- RQ1 At equal memory, does grouping beat depth limits, pruning and hashing?
- RQ2 Which distance and which clustering?
- RQ3 With no memory limit, can a coarser abstraction compress better?

**Say.** In lecture 15's decomposition the abstraction error is in general not computable before solving. Here it is, from counts, because there is no opponent. The last term is the ε of the abstract-game solver: how far the learner is from the best strategy the abstraction can represent. Slide 10 turns on that term.

**Note for you.** The identity is exact for a learner that works table by table (the adaptive merge cost is the hindsight merge cost plus the change in the Dirichlet estimator's regret). The compressor's learner also blends each table with its parent, so present this as the framing, not as a theorem about the implemented model.

## 6. What was ported (0:45)

**Title:** Eight distances, four ways to cluster, and a recall knob

**On the slide**

| | k-means++ | agglomerative | pairwise (Alg. 3) |
|---|---|---|---|
| Bits lost by the merge (KL / Jensen–Shannon) | ✓ | ✓ | |
| Bits lost, counting what the learner saves (adaptive) | | ✓ | ✓ |
| EMD, hand-made byte-class tree | ✓ | | ✓ |
| EMD, tree learned from successors | ✓ | | |
| EMD, byte order | ✓ | | |
| L1, L2 | ✓ | | |
| Class mass + L2 (in the spirit of OCHS) | ✓ | | |

- First, for every method: the lossless pre-pass (GameShrink).
- Recall: contexts must share their last L bytes to merge, L = 0, 1, 2.
- Baselines: unbounded, depth limit, prune by count, prune greedily by bits lost (Bartlett et al. 2010), hash, random groups.

**Say.** Do not walk through it. One sentence: every row is a method from the two abstraction lectures or their readings, and random groups are the control that tells similarity apart from sharing as such.

## 7. Setup (1:15)

**Title:** One compressor, one split, modeled memory

**On the slide**
- One model for everything: Witten–Bell blend over orders 0..D, range coder, every output decoded and compared.
- Split each file in half. Build the abstraction from the first half only. Report bits per byte on the second half.
- 24 distinct Calgary and Canterbury files (18 text, 6 binary), plus the first 10 MB of enwik8.
- D = 5 is primary and D = 4 secondary, fixed before any grouping result existed.
- Memory is modeled: 8 bytes per stored context, 4 + 4m bytes per table of m symbols, 8 + ⌈log2 k⌉ bits per grouped context.
- Only the top order is reduced. Orders below it are a floor that every method pays.

**Figure.** `memory_breakdown.png`: the unbounded order-5 model on the 18 text files is 24.8 MB, of which orders 0–4 are 11.7 MB (47%), order-5 keys 5.8 MB (23%) and order-5 tables 7.4 MB (30%). Binary: 19.8 MB, 57% / 20% / 22%.

**Say.** Two things to say plainly. Grouped contexts are charged a compact static map and stored contexts are not, which favours grouping; slide 15 removes that advantage. And building the abstraction used the full first-half model, as poker abstractions are built offline before solving.

## 8. Similarity matters (0:45)

**Title:** Sharing tables by similarity is far better than sharing them blindly

**Figure.** `rq1_blind_sharing.png` (text, D = 5).

**On the slide**
- Grouping by similarity: 2.10 bpb at 14.0 MB.
- Random groups: 2.89 at 13.8 MB, and 2.24 only at 18.2 MB.
- Hash: 3.13 at 12.9 MB, 2.52 at 17.7 MB.

**Say.** Random groups pay the same map cost as grouping, so the gap is the similarity. That part of the idea works. Note that the hash is the plain kind, without the check bits real compressors use.

## 9. On text, pruning still wins (1:45)

**Title:** At equal memory, pruning beats grouping on text by 0.03–0.05 bits per byte

**Figure.** `rq1_text.png` (D = 5 left, D = 4 right).

**On the slide**
- D = 5: pruning 2.053–2.059 bpb from 12.0 to 14.5 MB. Grouping 2.094–2.099 from 14.0 to 15.4 MB. Pruning rare contexts first, then grouping: 2.084 at 13.1 MB.
- D = 5: no grouping gets under the depth limit, 2.078 at the 11.7 MB floor. The unbounded model is 2.079 at 24.8 MB.
- D = 4: grouping beats the depth limit (2.12–2.14 at 6.1–7.2 MB against 2.265 at 4.3 MB) and still trails pruning (2.099 at 6.1 MB, 2.091 at 7.4 MB).
- Within grouping, less is better: every merge past the bucketed lossless pre-pass costs bits, and the same contexts unshared (2.084) beat every grouping.

**Say.** At D = 5 the order-5 level is close to worthless on these small files: the best thing to do with it is drop seven eighths of it. At D = 4 the level carries information, the classic trade-off appears, and the ranking is the same. The gap at equal memory is 0.044 and 0.042 for grouping and 0.031 and 0.026 for prune-then-group, at D = 5 and D = 4. If asked about an optimum: the flat variant with the adaptive cost has a shallow one (2.095 against 2.105 for its own pre-pass) and still trails the bucketed pre-pass.

## 10. Why: mostly the learner (1:45)

**Title:** A grouping that loses zero bits in hindsight cost 0.17 bits per byte. The learner was misreading pooled tables.

**Figure.** `learner_before_after.png`.

**On the slide**
- The lossless pre-pass merges only contexts with identical statistics, so it loses nothing in hindsight. It still cost +0.171 bpb.
- book1: 7,720 contexts that were only ever followed by a space become one table with 12,918 counts and one symbol. The blend then gives the context's own parent a weight of 1/12,919.
- Fix: a shared table keeps the novelty its members showed (7,720 here, a weight of 37%).
- After: the pre-pass costs +0.021. Grouping's gap to pruning went from +0.146 to +0.039.
- So 88% and 73% of those gaps were the learner (71% and 52% at D = 4).

**Say.** This is the ε term of slide 5. Witten–Bell's escape estimate assumes the counts in a table come from one source. A table built by selecting contexts on what they saw violates that, and the estimate becomes confident for no reason. Disclose it in these words: I made this change after the first grid; it touches only shared tables; the baselines are bit-identical before and after; both grids are reported. What remains after the fix: a pooled context can no longer adapt to its own later statistics, and pruning's criterion compares a context with its parent, which is what the blend falls back on, while every grouping distance compares contexts with each other.

**Source.** The pooled-table figures (7,720, 12,918) are from book1's order-5 prefix counts, as on slide 3. The rest is `numbers.txt`, "Learner against abstraction".

## 11. The distances tie, with a learned ground metric too (1:30)

**Title:** L2, L1 and both tree EMDs tie; the ground metric buys nothing

**Figures.** `rq2_distances.png` (main). `byte_tree_book1.png` as a second build or a corner inset.

**On the slide**
- k-means, same buckets, k = n_distinct/2, text, D = 5: L2 2.088 · EMD on a learned tree 2.091 · EMD on a hand-made tree 2.092 · L1 2.093 · KL 2.101 · EMD in byte order 2.121 · class mass 2.221.
- The same four lead at k = n_distinct/8 (2.140–2.149) and at D = 4 (2.139–2.142). Across seeds the EMDs move by 0.001.
- Learned tree: the ground distance between two next bytes is the distance between what the model predicts after each. It finds digits, vowels and sentence ends by itself.
- Recall matters more: at small k, flat merging gets 2.147 where bucketed k-means is stuck at 2.287.

**Say.** In poker the histogram bins are ordered by equity, so a ground metric is natural. Bytes are not ordered, and lecture 14's answer for non-ordinal next-round states is to take the ground distance from the next round. The learned tree does one step of that: it is built from the first half's order-1 statistics, and its tree distances correlate 0.80 with the distances they approximate. It ties with the hand-made tree and with plain L1 and L2. My reading: under log loss, confusing `a` with `A` costs exactly what confusing `a` with `z` costs, so a ground metric can only help by predicting unseen data, and it does not. Byte order is a deliberately bad metric and the six-number class summary throws away too much. Scope the claim: this is one step with successors abstracted to their last byte, not the full bottom-up potential-aware algorithm.

## 12. Does the exact loss predict the real one? (0:45)

**Title:** Bits lost in hindsight rank groupings almost perfectly, and rank pruning backwards

**Figure.** `hindsight_vs_heldout.png` (text, D = 5).

**On the slide**
- Rank correlation between bits lost in hindsight and held-out excess: +0.93 over all 91 method points; +1.00 within k-means; +0.90 within agglomerative.
- Pruning by count: −0.94. Dropping more loses more in hindsight and compresses better.
- At D = 4, where the level is informative, pruning's sign is positive (+1.00).

**Say.** This is the parallel of Johanson et al. evaluating an abstraction by the best strategy it can represent, not by what the solver finds in it. Here the first is computable exactly and it is a good guide within a family of abstractions and a bad one across families. Say that the hindsight loss is measured on the same half the abstraction was fit to.

## 13. Coarser can beat finer (1:30)

**Title:** With no memory limit, dropping or pruning order 5 beats keeping it on most files. Grouping does on a third.

**Figure.** `rq3_per_file.png` (D = 5, 24 files).

**On the slide**
- Against the full order-5 model: the depth limit wins on 14 of 24 files, pruning (one setting for all) on 20, grouping that merges while it saves bits on 8.
- Grouping's gains are on small files: xargs.1 0.062 bpb, asyoulik.txt 0.032, geo 0.016. In aggregate it loses, 2.104 against 2.079.
- On 10 MB of enwik8 nothing beats the full model: 2.020 against 2.025 for pruning's best and 2.155 for the depth limit.
- Not the abstraction pathology of lecture 15: there is no opponent here. What is non-monotone is learning from finite data.

**Say.** Be exact about the analogy. Lecture 15's pathology comes from equilibrium selection against an opponent's best response. In this game the best strategy an abstraction can represent can only improve with refinement: the hindsight loss is monotone. What a finer abstraction costs is estimation, each table sees less data, and the enwik result shows the effect disappearing as data grows. Same shape as the pathology, different cause.

## 14. Where grouping wins: one file, robustly (1:15)

**Title:** On kennedy.xls, bucketed grouping beats every baseline across a fourfold range of table counts

**Figure.** `kennedy_sweep.png`. Keep `binary_per_file.png` ready as the next build.

**On the slide**
- kennedy.xls (1 MB spreadsheet), D = 5: unbounded 2.001 bpb at 9.2 MB · pruning's best 1.945 · best depth limit 1.967.
- Grouping within last-byte buckets: 1.890–1.900 from 261 to 1,069 shared tables, at 5.2 MB (57% of the unbounded model's memory). The real file is 245,436 bytes against 252,563.
- Coarser beats finer inside grouping too: the lossless pre-pass gets 1.915; merging further, at a cost of about 0.2 bits per byte in hindsight, gets 1.890.
- Recall is what does it: without buckets, 1.998. One table per bucket, 2.307.
- One file. On the other five binary files grouping trails pruning, 1.752 against 1.724.

**Say.** The binary aggregate, 1.826 against 1.841, is this file: it is 53% of the binary bytes, and per file grouping is ahead on 1 of 6. But on this file the result is not a lucky setting. It holds over a wide plateau, at both orders, and it beats pruning's best at any memory, so it does not depend on the memory constants. I have not worked out what the groups are.

**Source.** The byte sizes are `ctc check` at commit `2de940178142`, from `docs/progress.md` ("Real files"). The hindsight loss on the plateau is 0.20–0.26 bits per prefix byte (`numbers.txt`).

## 15. How far the conclusions go (1:15)

**Title:** The ranking survives the memory model and a file ten times larger

**Figure.** `memory_sensitivity.png` (2 × 5 small multiples) or `enwik7.png`. Pick one for the slide and keep the other in backup.

**On the slide**
- Five memory layouts: default; 4 or 16 bytes per stored context; a 23% larger group map; and a symmetric layout that gives pruned models the same compact map as grouped ones. Pruning's lead over grouping at equal memory is 0.03–0.05 bpb in all of them, at both orders (0.02–0.03 over prune-then-group).
- enwik7 (10 MB), D = 5: depth limit 2.155 · grouping 2.068 at 14.8 MB · prune-then-group 2.059 at 13.6 MB · pruning 2.029 at 13.5 MB. The same picture, with order 5 now clearly worth having.
- Not done: regrouping online inside the encoder, as the proposal planned. The abstraction is built once, at the midpoint.
- Memory is a model, not a measurement. The hash baseline has no check bits. One simple compressor, orders up to 5.

**Say.** The symmetric layout is the one a careful listener will ask for, so say it by name. Then say what the project did not do. The proposal argued that online regrouping is one of the two things that make compression an interesting testbed; it is not built, and everything here is the offline version.

## 16. Takeaways; AI use (1:00)

**Title:** What a game solver might take from this

**On the slide**
- The toolkit transfers. Every algorithm ran on a non-game domain, with an abstraction error that is exact and cheap to compute.
- An abstraction is only as good as the learner run inside it. Most of the first deficit was the learner misreading pooled tables.
- Recall structure mattered more than the distance: buckets decided the one clear win, and the distances tied.
- The compressor's back-off chain is already a hierarchy of coarser-recall abstractions. Falling back to it (pruning) is hard to beat by sharing sideways.
- Coarser can beat finer with finite data and no opponent.
- AI use: Claude (through Claude Code and GitHub Copilot) wrote the code, ran the experiments and drafted the analysis and this outline, under my direction; the log is in the repository. I chose the questions, the model and the protocol, and approved each change to them.

**Say.** End on the second and fourth bullets. Adjust the AI sentence to what you actually did and checked; the course requires the declaration to be explicit.

---

## Backup slides

1. **Memory sensitivity**, `memory_sensitivity.png`. Per variant, grouping's best point against pruning interpolated at the same memory: gap +0.041 to +0.045 at D = 5 and +0.033 to +0.046 at D = 4; for prune-then-group +0.030 to +0.031 and +0.020 to +0.033.
2. **enwik7**, `enwik7.png`. D = 4: depth limit 2.515, grouping 2.206 at 5.5 MB, prune-then-group 2.199 at 5.0 MB, pruning 2.172 at 5.5 MB, unbounded 2.155 at 11.0 MB. Only agglomerative grouping was run; k-means would take hours at this size.
3. **Binary, file by file**, `binary_per_file.png`. Grouping minus pruning at D = 5: kennedy.xls −0.053, pic +0.006, obj2 +0.076, geo +0.025, sum +0.028, obj1 +0.034.
4. **Distances at D = 4**, `rq2_distances_d4.png`. L2 2.139, hand-made tree 2.140, L1 2.141, learned tree 2.142, KL 2.152, byte order 2.190, class mass 2.414.
5. **The learned byte tree**, `byte_tree_book1.png`, if it is not on slide 11. 79 next bytes, 154 edges.
6. **The escape count.** p(x) = (n_g(x) + e_g · p_parent(x)) / (N_g + e_g), with e_g the sum of the members' distinct-symbol counts. Unshared tables are unchanged to the bit.
7. **The adaptive merge cost and α.** α = 1/256 beats KT's α = 1/2 by 0.052 bpb at D = 5 and 0.109 at D = 4 on text. On single pairs, no merge cost ranks real merges well (rank correlation at best +0.31; that calibration predates the escape count).
8. **The pre-pass by recall level** (text, D = 5): L = 0 2.105 at 14.8 MB, L = 1 2.094 at 15.4 MB, L = 2 2.086 at 16.5 MB; the same contexts unshared, 2.084 at 20.8 MB.
9. **Correctness.** Round trip on every file and method; real size within 1% + 16 bytes of the ideal; the same seed gives identical bytes; an independent Python reference model; a guard that refuses a grouping that saw the second half. 58 Rust and 455 Python tests.
10. **The class tree and the EMD closed forms**, each checked against POT's exact solver.

## Questions to expect

- **Is this a game?** A one-player game against nature with imperfect recall. No equilibrium and no exploitability. What carries over is the abstraction machinery and the error decomposition, and the absence of an opponent is what makes the error exact.
- **Is your non-monotonicity the abstraction pathology?** No. See slide 13: no opponent, the representable optimum is monotone, and the effect vanishes with more data.
- **Why not potential-aware EMD?** One step of it was run (slide 11): the ground distance comes from what follows each byte. It tied. The full bottom-up algorithm, where the next round is itself abstracted and the ground distance is between its cluster means, was not run.
- **Your memory numbers favour grouping.** By default, yes, and grouping still loses on text. Under the symmetric layout the gap is the same size (slide 15). The kennedy.xls result beats pruning's best at any memory.
- **You changed the model after seeing results.** Once, for shared tables only, with both versions reported and the baselines bit-identical. The two orders were fixed in advance. The α default and the prune-then-group control were also chosen after the first grid, and both alternatives are in the results.
- **Why does pruning win?** Its criterion compares a context with its parent, which is what the blend falls back on. The grouping distances compare contexts with each other and never see the parent. A merge cost measured against the parent is the natural next experiment; it was not run, so this is a hypothesis.
- **Is kennedy.xls cherry-picked?** It is reported as one file, with the other five binary files shown beside it. It was in the corpus before any result existed, and the fine sweep was run to check that the first result was not a single lucky setting.
- **Would a stronger compressor change this?** Unknown. A stronger back-off or mixing scheme probably leaves grouping less room.
- **Does the decoder need the grouping as side information?** It can rebuild it from the decoded first half, because the clustering reads nothing else and is deterministic. The implementation passes it as a file and checks a hash.
- **Why agglomerative as the headline grouping and not k-means with EMD?** On text they are within 0.007 bpb of each other (2.099 and 2.092 at k = n_distinct/2). Agglomerative yields every k in one run, so it is the one with the full curve and the enwik result.
- **What did the AI do?** Have `docs/progress.md` open at the AI-use log.

## Before the talk

1. Go over the draft deck (link at the top). It is built from the figures above, and the slide 3 diagram is drawn from book1's counts.
2. One timed run-through. The cuts if you run long are under the timing table.
3. Rewrite the AI-use sentence on slide 16 in your own words.
4. Decide whether slide 15 shows the sensitivity grid or the enwik curves.
