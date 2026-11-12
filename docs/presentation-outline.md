# Presentation outline

15-888 project talk, **Mon Nov 23, 2026** (lecture 24, third of three talks). 20 minutes, then 7 minutes of Q&A and feedback. Write-up due Dec 10.

Drafted 2026-11-12 from `docs/progress.md` and the committed CSVs at `2de940178142`. Numbers marked *(ad hoc)* were tallied from those CSVs by a throwaway script in the review session and are not yet produced by committed code: reproduce them in `harness/plot.py` before they go on a slide. **[MISSING]** marks a result that does not exist yet.

## Who is in the room

The instructors and about ten classmates. They know game abstraction in detail (lectures 14 and 15) and mostly do not know data compression. So spend the explaining time on the compressor, go quickly over the abstraction algorithms, and be exact about how one maps to the other. You are the third talk of the lecture, so the 20 minutes will be enforced.

## The one-sentence version

Both abstraction lectures end with "future research: applying these techniques to other domains". This is one such domain: I ported the course's abstraction toolkit to a compressor's memory problem, and found that similarity-based grouping beats blind sharing by a wide margin but loses to plain pruning on text, and that most of that loss came from the learner run inside the abstraction, not from the abstraction.

## Slides (14, about 19:45)

### 1. Title (0:15)
- Game-style abstraction for memory-bounded context-model compression. Name, course, date.

### 2. The question and the answer (0:45)
- Quote the closing slide of lectures 14 and 15: "Future research: applying these techniques to other domains."
- Poker solvers cannot store a strategy per information set, so they cluster information sets. A compressor cannot store statistics per context, so it truncates, prunes or hashes. Nobody clusters.
- Give the answer now (the one-sentence version above), so the rest of the talk is evidence.

### 3. Compression in two minutes, and its memory problem (2:00)
- A context model predicts the next byte from the last D bytes. One count table per context seen. Worked example: after `th`, the table says `e` is likely.
- A byte predicted with probability p costs −log2 p bits (arithmetic coding, one line). Better prediction means a smaller file. The metric is bits per byte (bpb).
- The number of contexts grows with the input. Standard fixes: shorter contexts (`depth`), drop rare contexts (`prune`), let contexts collide (`hash`). None merges two contexts because they are similar.
- Visual: a small context trie with count tables at the leaves, then the same trie with two leaves pointing at one shared table.

### 4. The mapping (2:00)
One table, game on the left, compressor on the right.

| Game solving | Compressor |
|---|---|
| Nature's moves | The source's next byte |
| Information set | Context (the last D bytes), an imperfect-recall set of histories |
| Strategy at an information set | Predicted next-byte distribution |
| Payoff | log2 of the probability given to the byte that arrives |
| Lossless abstraction, GameShrink | Merge contexts with identical next-byte distributions |
| Lossy abstraction, k-means on histograms (L1/L2 2007, EMD 2013–14) | k-means on next-byte histograms |
| Hierarchical abstraction, public then private (Brown et al. 2015) | Only contexts sharing their last L bytes may merge |
| Abstraction with error bounds (Kroer & Sandholm) | Merge cost in bits |
| A regret minimizer at each information set (CFR) | An adaptive estimator at each count table |

- Say the two differences out loud. There is no opponent, and the player's predictions do not change what nature does, so the game decomposes by information set: solving it is easy and storing it is the whole problem. And there is only one pass over finite data, so the "solver" is an online learner that never converges.

### 5. Abstraction trades approximation error for regret; three questions (1:45)
- Code length = (best per-context predictor in hindsight) + (bits lost by sharing tables) + (the learner's regret, summed over tables).
- The middle term is exactly computable from counts: it is N × Jensen–Shannon divergence of the merged contexts. In lecture 15's terms this is an abstraction error that is computable ex ante, which that lecture lists as open for general games. The last term is the ε of the abstract-game solver in ε′ = ε + mappingError + refinementError.
- Fewer tables means more approximation error and less regret. That trade-off is the project.
- RQ1: at equal memory, does grouping beat depth limits, pruning and hashing? RQ2: which distance and which clustering? RQ3: with no memory limit, can a coarser abstraction compress better?
- Note for you: the identity is definitional for the Dirichlet estimator (adaptive merge cost = hindsight merge cost + change in regret) and both halves are already tested. The real learner is Witten–Bell with back-off, so present it as the framing, not as a theorem about the implemented model.

### 6. What was ported (1:15)
- Distances: EMD on a byte-class tree and in byte order (Johanson et al. 2013; Ganzfried & Sandholm 2014), class-mass features with L2 (in the spirit of OCHS), merge cost in bits in two forms (hindsight and adaptive), KL, L1, L2.
- Clustering: lossless pre-pass (GameShrink), k-means++ with mean centroids and restarts, greedy agglomerative merging, pairwise clustering (Brown, Ganzfried & Sandholm 2015, Algorithm 3), bucketing by the last L bytes.
- Baselines: `none`, `depth`, `prune-count`, `prune-greedy` (Bartlett et al. 2010), `hash`, and `random` groups as the control.
- One slide, a grid of distances × clustering with the cells that were run filled in. Do not walk through it.

### 7. Setup (1:15)
- One compressor for everything: Witten–Bell blend over orders 0..D, range coder, every output decoded and compared.
- Split each file in half. Build the abstraction from the first half only; report bits per byte on the second half.
- Memory is modeled, not measured; show the constants (8 bytes per stored context, 4 + 4m per table, 8 + ⌈log2 k⌉ bits per grouped context). Say that grouped contexts get a compact static map and stored contexts do not, and that this favours grouping.
- 24 distinct Calgary and Canterbury files, text and binary reported separately. D = 5 primary and D = 4 secondary, fixed before any grouping result existed.
- Memory at the end of the file, including what the suffix adds. Building the abstraction used the full first-half model, as poker abstractions are built offline.

### 8. RQ1 on text: grouping beats blind sharing and loses to pruning (2:15)
- Figure: memory vs bpb, text, D = 5 and D = 4 side by side, **at most six series**: `none`, `depth:D−1`, `prune-greedy`, `random`, `hash`, best grouping. The current plots have 23 series and are not usable on a slide.
- Similarity matters: at about 14 MB grouping is at 2.09; `random` needs 18.2 MB to reach 2.24 and `hash` at 17.7 MB is 2.52.
- D = 5: `prune-greedy` 2.053 at 13.3 MB; best grouping 2.092 at 14.0 MB (2.080 at 13.0 MB when rare contexts are pruned first). Nothing beats `depth:4`, 2.078 at the 11.7 MB floor.
- D = 4: grouping beats the depth limit (2.14 at 6.0 MB against `depth:3` 2.265 at 4.3 MB) and stays 0.02–0.04 behind `prune-greedy`.
- Every grouping method is best at its largest k, so within the range tested more abstraction is always worse on text.
- *(ad hoc)* Per file, the best grouping beats the best pruning on 1 of 18 text files at D = 5 (xargs.1, 4 KB) and 0 of 18 at D = 4.

### 9. Why: mostly the learner, not the abstraction (2:00)
- The lossless pre-pass loses exactly 0 bits in hindsight, yet cost +0.17 bpb. It pools thousands of once-seen contexts that share a next byte; the pooled table looks certain, so the blend stops listening to the context's own parent (weight 1/2 falls to under 1%).
- Fix: a shared table keeps the sum of its members' novelty counts. Before and after on text, D = 5: pre-pass penalty 0.171 → 0.021 bpb; k-means/EMD's gap to pruning 0.146 → 0.039. So 88% and 73% of those gaps were the learner.
- Figure: the same grouping curve before and after, with pruning unchanged.
- Disclose plainly: this change was made after the first grid, it touches only shared tables, the baselines are bit-identical before and after, and both grids are reported.
- What remains: a pooled context can no longer adapt to its own later statistics. And pruning's criterion (KL to the parent) knows about the back-off, while every grouping distance ignores it.

### 10. RQ2: the distances tie; recall matters more (1:30)
- Text, D = 5, k-means, k = n_distinct/2, L = 1: L2 2.088, class-tree EMD 2.092, L1 2.093, KL 2.101, byte-order EMD 2.121, class-mass L2 2.221. A bar chart.
- Reading: under log loss, confusing `a` with `A` costs as much as confusing `a` with `z`, so a ground metric helps only if it predicts what unseen data will look like. A hand-made class tree did not.
- Scope the claim: this is EMD with a hand-made ground metric. Lecture 14's state of the art takes the ground distance from next-round cluster means; that variant was not run. **[MISSING]**
- Recall: at small k, flat agglomerative gets 2.147 where bucketed k-means is stuck at 2.287, because one table per bucket is a floor. α for the adaptive cost: 1/256 beats KT's 1/2 by 0.05–0.11 bpb on text.

### 11. Does the exactly computable loss predict the real one? (1:00)
- Figure: hindsight loss vs held-out excess (the existing scatter, fewer series).
- Within a family, almost perfectly: Spearman +1.00 within k-means, +0.93 over all text points at D = 5.
- Across families, no: for pruning at D = 5 the sign flips (−0.94). Dropping more loses more hindsight bits and compresses better.
- The parallel is Johanson et al. 2013 evaluating an abstraction by the best strategy it can represent (CFR-BR) and by what the solver finds in it. Say that hindsight loss is measured on the same half the abstraction was fit to.

### 12. RQ3: coarser can beat finer, for a different reason than in games (1:45)
- With no memory limit, `depth:4` beats the full order-5 model on 14 of 24 files. *(ad hoc)* `prune-greedy` at its best setting beats it on 20 of 24.
- Grouping with the stop-when-no-merge-saves-bits rule: worse in aggregate (2.104 against 2.079), better on 8 of 24 files, most on the smallest (xargs.1 by 0.062 bpb).
- kennedy.xls, the one clear win for grouping: 1.891 bpb with 297 shared tables against 2.001 for the unbounded model, at 57% of its memory; the real file is 245,436 bytes against 252,563. Under the no-gain rule on the same file, letting the abstraction grow makes it worse (1.998 frozen, 2.038 grown, 2.001 unbounded).
- Be exact about the analogy. Lecture 15's pathology comes from equilibrium selection against an opponent. Here there is no opponent and the best representable strategy can only improve with refinement; what is non-monotone is learning from finite data. Same shape, different cause.
- Caveats to say: kennedy.xls is about half the binary bytes, so "grouping wins on binary" (1.826 against 1.841) is this one file; *(ad hoc)* on the other five binary files grouping is behind pruning, 1.752 against 1.724–1.727. And it is one k: with 250 tables instead of 297 the same method gives 2.307. **[MISSING]** a fine k sweep on this file.

### 13. Limitations (1:00)
- Offline protocol: the abstraction is built once at the midpoint. The proposal's online regrouping inside the encoder was not built.
- Memory is a model. **[MISSING]** the sensitivity runs (4 and 16 bytes per context, the 1.23× map factor).
- Small files, one split point, order ≤ 5, one simple compressor. **[MISSING]** enwik runs.
- `hash` is the plain version, without the check bits real compressors use.
- The EMD ground metric is hand-made (slide 10).

### 14. Takeaways, and AI use (1:00)
- The toolkit transfers: every algorithm ran unchanged in spirit on a non-game domain, with an abstraction error that is exact and cheap to compute.
- Grouping by similarity is far better than blind sharing, but the compressor's back-off chain is already a hierarchy of coarser-recall abstractions, and dropping to it is hard to beat.
- An abstraction is only as good as the learner run inside it: most of the first deficit was the learner misreading pooled tables.
- Coarser can beat finer with finite data, with no opponent involved.
- AI-use declaration, in one sentence on the slide: which tools wrote the code, ran the grids and drafted the analysis (see the AI-use log in `docs/progress.md`), and what you decided and verified yourself.

## Backup slides

1. Memory model: the constants, the breakdown of the unbounded model at D = 5 on text (*(ad hoc)* orders 0–4 47%, order-5 keys 23%, order-5 tables 30%), and the sensitivity plots **[MISSING]**.
2. The escape count: the formula, the book1 example (7,720 contexts pooled, parent weight 1/12,919), and the check that unshared tables are unchanged to the bit.
3. D = 4 binary and D = 5 binary curves.
4. Per-file table: `none`, `depth:D−1`, best pruning, best grouping.
5. Calibration of the adaptive merge cost against exact Witten–Bell bits (rank correlation at best +0.31). Note it predates the escape count.
6. Correctness: round trip on every file and method, real size within 1% + 16 bytes of the ideal, same seed gives identical bytes, the independent Python reference model, the leakage guard on group files.
7. The class tree and the EMD closed forms, checked against POT.
8. The `+partial` control (prune rare contexts, group the rest).
9. kennedy.xls: what the 297 groups are **[MISSING]**.

## Questions to expect

- **Is this a game?** A one-player game against nature with imperfect recall. No equilibrium and no exploitability; what carries over is the abstraction machinery and the error decomposition, and the absence of an opponent is what makes the error exact.
- **Is your non-monotonicity the abstraction pathology?** No. See slide 12.
- **Why not potential-aware EMD, with the ground distance from the next round?** Not run. The nearest cheap version is a byte tree learned from the prefix's order-1 statistics, which reuses the tree-EMD code.
- **Your memory numbers assume a compact map for grouped contexts only.** Yes, and that favours grouping, which still loses on text. The kennedy.xls result beats pruning's best at any memory, so it does not depend on the constants.
- **You changed the model after seeing results.** Yes, once, with both versions reported and the baselines untouched. The order (D = 5 and D = 4) was fixed in advance.
- **Why does pruning win?** Its criterion compares a context with its parent, which is what the blend falls back on. The grouping distances compare contexts with each other and ignore the parent.
- **Is kennedy.xls cherry-picked?** It is reported as one file and one setting, with the other binary files shown.
- **Would a stronger compressor change this?** Unknown. A stronger back-off or mixing scheme probably leaves grouping less room.
- **Does the decoder need the grouping as side information?** It can rebuild it from the decoded first half, since the clustering reads nothing else and is deterministic. The implementation passes it as a file and checks a hash.
- **What did the AI do?** Have the log open.

## Before the talk

1. Slide-grade plots: six series, direct labels, same colors on every slide.
2. Move the *(ad hoc)* tallies into committed code or drop them.
3. Decide which **[MISSING]** items to run (see the open questions in `docs/progress.md`).
4. One timed run-through. The cuts if you run long: slide 6 to 30 seconds, slide 11 to backup.
