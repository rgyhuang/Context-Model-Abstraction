# Progress log

## Open questions for Roy

1. **The memory floor (orders 0..4) is 47% of `none`'s memory on text and 58% on binary**, and every grouping curve lives in the 1–2.5 MB just above it. It compresses the x-axis but does not dominate it; the `top_memory` plots show the same curves on a log axis above the floor. I'd leave "grouping orders below D" at P2.
2. **Please confirm my reading of "Make the changes and run the recommended experiments" (2026-11-12).** I took it as a yes to all three questions then open: run the experiments, add the symmetric memory layout, and use the careful wording for the pathology. The one that touches something CLAUDE.md reserves for you is the memory model. What I did there is opt-in: `--mem-static-frozen` is off by default, no existing number changed, and only the `static` rows of `m4_mem_*.csv` use it. If you did not mean to approve it, drop those rows from the talk; nothing else depends on them. Details under "Resolved 2026-11-12".
3. *(Resolved 2026-11-30, see below: the freeze is lifted for four follow-ups.)*

4. **The draft deck and script (2026-11-16) need your pass.** Three things only you can settle. (a) The AI-use sentence on slide 16 is my draft; it now has to cover the slides and the script too, and the course wants it explicit. (b) Slide 15 shows two tables (the memory layouts and enwik7); the two figures are backup slides 18 and 19. (c) The deck is a claude.ai Slides artifact, which exports to .pptx or PDF; say if you want it in another form. Defaults in force: the tables stay on slide 15 and the deck stays where it is. Links under "Status (2026-11-16)".

5. **The Google Slides deck (reviewed 2026-11-22) needs three decisions from you before the talk.** (a) It has no AI-use statement; the 2026-11-16 draft had one on its last content slide. (b) Slide 17 promises parent-aware merges, a look inside kennedy.xls, measured memory and online regrouping "before the December 10 write-up", which lifts the Nov 13 freeze; question 3's default is that none of them runs. (c) All nine backup slides and the "how far the conclusions go" slide are gone, so the memory-layout and enwik7 checks are spoken but never shown. Findings under "Status (2026-11-22)".

6. **kennedy.xls in the write-up (from the post-freeze breakdown, 2026-11-30).** The frozen `results.md` presents kennedy.xls as grouping finding similar contexts. The breakdown below shows that the whole lead comes from the column byte of 55 second-half rows, which reach a row-independent column table only through an alias. (a) I recommend the write-up use the "Post-freeze 1" paragraph in place of the kennedy.xls sentences in RQ1 and RQ3; `results.md` stays as the frozen record. (b) The finding suggests one more experiment: map an order-D context first seen after the split to a group (a translation step, as for off-tree states in game abstraction) instead of backing off. It changes the model, so it is yours to approve, and it is not on the list of four. Default in force: (a) is a writing choice for you; (b) is not run.

7. **From the 2026-12-03 audit: three choices for the write-up (due Dec 10; there is no draft in the repo).** (a) The paired per-file tests under "Status (2026-12-03)" are *ad hoc*. They make the text result stronger and one Post-freeze 3 sentence weaker, so I recommend adding them to `harness.post_freeze` so that the write-up can quote them. (b) L1, L2 and byte-order EMD k-means have one seed where the protocol says three; two more seeds would be a rerun into new files. (c) The scope paragraph: say plainly that no game is solved here, and say what the results mean for game abstraction (suggestions in the status section). Defaults in force: nothing is added or rerun, and the ad hoc numbers stay out of the write-up.

8. **The game-side check (2026-12-05): two choices for the write-up.** (a) Two of its five predictions failed at 3 ranks (no estimation advantage there: the full game is the best or level at every sample size), and one failed in part at 8. I recommend printing the table of predictions and outcomes from "Post-freeze 5" as it is; the misses are what make the 8-rank result credible. (b) It is one game family at two sizes, added five days before the deadline. I recommend a short section after RQ3 that is titled as a check of RQ3's reading and not as a fourth research question, followed by `docs/formal-section.md`. Defaults in force: `results.md` stays the frozen record, and the write-up cites "Post-freeze 5" and the formal section.

9. **The write-up draft (2026-12-05) needs your pass before Dec 10.** [`writeup.tex`](writeup.tex), built to [`writeup.pdf`](writeup.pdf): 19 pages with 5 figures and 4 tables. Four things only you can settle. (a) Section 11 (it was Section 10 before the related-work section went in) is my draft of *your* AI-use declaration. Check every clause, above all "I chose the topic and the research questions", which I inferred from the proposal carrying your name. (b) *Resolved 2026-12-08:* the report is in the third person with no "I"; the AI-use statement says "the author". (c) The course page gives no length or format, so the draft keeps the proposal's layout; tell me if there is a limit. (d) It is dated Dec 10, the due date. Defaults applied in the draft: question 6(a) (kennedy.xls is told with the Post-freeze 1 account), 7(a) (the paired tests are now committed code, "Post-freeze 6", and are quoted), 8(a) and 8(b) (the prediction table is printed with its misses, and the game is a check of RQ3, not a fourth question). Not applied: 7(b), no extra seeds were run, and the draft says which distances have one seed.

10. **From the source audit (2026-12-08): what the related-work section now concedes.** The idea of letting contexts share statistics has direct precedents that the draft did not cite, some newer than anything in its bibliography: sparse Markov chains (2014, 2016), partition Markov models (2017), PAQ's indirect context models (2004). The report now says so, and states its own contribution more narrowly (the game-abstraction toolkit, the equal-memory comparison with pruning under a blended model, and the negative result). Two results it had presented without attribution are now attributed: a small Dirichlet parameter beating KT on sparse tables (Hutter 2013) and abstract-game strategies getting more exploitable as they converge (Johanson et al. 2011). If you disagree with the narrower framing, say so; the default in force is the text as it stands. One thing I did not do: the proposal still carries the sentence "None merges two contexts because they are similar", and `docs/CLAUDE.md` treats the proposal as read-only.

11. *(Resolved 2026-12-08, see below: the binary-file weakness is in the report's limitations, and the four commits were rewritten.)*

## Status (2026-12-10): code audit and lint pass

On Roy's request: a deep audit of the code base with linters, and cleanup of leftovers from agent sessions. No result, config or model behaviour changed (`56e4df6`). Rust tests 59, Python tests 579, before and after.

- **Linters.** `cargo fmt --check` and `cargo clippy --all-targets` were already clean. `clippy::pedantic` gives only cast-width and doc-section notes. `ruff` with a broad rule set found one unused import, one f-string without placeholders, a write-only array and a test helper with an unused argument, all fixed. The rest are intentional: `print` in command-line scripts, `E402` after `matplotlib.use`, a closure called within its own loop iteration in `slides.py`, and a fixture used to build the binary.
- **Read in full:** every file in `ctc/src`, `harness/counts.py`, `distances.py`, `clustering.py`, `grid.py` and `leduc.py`. The rest was checked by comment scan and lint. No correctness bug found. One quirk is left as it is because it cannot move a frozen number: when `kmeans_features` stops at `max_iter` without converging, it scores the restart by nearest-center distances, not by the labels it returns.
- **Leftovers removed:** code comments that named Roy as approver now point to the "Resolved" sections here; a garbled docstring in `ctc/tests/corpus.rs`; two redundant branches in `grid.expand_jobs` (same job list); doc drift in the README module list, the CLI list (`compress --json`) and `ctc/CLAUDE.md`'s test notes.
- **Kept on purpose:** `docs/handoff-2026-11-09.md` (its §6 holds the predictions that the rerun was checked against) and this log, which the course requires. The two proposal PDFs at the root are from the initial commit, not from an agent.

## Status (2026-12-08, night): the sanity table checked, open question 11 closed

Roy passed on the report of the Claude Code session that built and then re-checked the sanity table. I checked it before relying on it, and then acted on his two decisions for open question 11. Rust tests 59, Python tests 579.

**The check, done without `harness.reference`.**

- All 12 numbers of the report's Table 2 recompute from `post_reference.csv`.
- `ctc`'s compressed sizes equal the `real_bytes` of `m1_check.csv`, a run from 2026-11-02 at another commit, on all 24 files at both orders (largest difference 0 bytes).
- bzip2, xz and gzip sizes recomputed with Python's modules on book1, kennedy.xls, xargs.1 and geo equal the CSV's, and so does PPMd on kennedy.xls (127,012 bytes).
- Not rechecked: the session's claims about reproducing the 2026-12-03 ad hoc numbers with the command-line tools, and about PPMd on inputs ending in a NUL byte beyond what the test suite covers.

**11(a): the limitation is in the report** (`writeup.tex`, Section 9, "A weak test bed on binary files", and one sentence at the end of the kennedy.xls account in Section 6.3 that points to it). It says that on the six binary files together the compressor is behind every reference, gzip included, and that on kennedy.xls, the one file where grouping wins, it needs 1.96 bits per byte for the whole file against 1.61 for gzip and 0.99 for PPMd at the same order. It gives no reason, because none was tested.

- **Where the three figures come from:** the kennedy.xls rows of `post_reference.csv` at `1c4a95615e4c`: `ctc_d5` 252,563 bytes, gzip 207,041, PPMd 127,012, of 1,029,744. They are whole-file figures, like Table 2, and are not comparable with the held-out 1.890 and 1.945 of Section 6.3. The report's Appendix A names the file.
- **Left out on purpose:** that the five other binary files together put the compressor near gzip (1.978 against 1.950). That is an *ad hoc* total of mine; no committed code writes it.

**11(b): the four commits were rewritten and the script rerun** ("Resolved 2026-12-08" has the table of ids, `9175077` the rerun).

**Next:** Roy's pass over the draft (open questions 9 and 10).

## Status (2026-12-08, later): the test bed beside standard compressors

On a task brief from Roy (time box one hour): show in the report that the test bed is an ordinary compressor, with a small table beside standard ones, without changing any result. Rust tests 59, Python tests 579.

- **Code** (`2722303`, and `9dcb316`, which drops a PPMd revision label the source does not support). `harness/reference.py` and 41 tests in `harness/tests/test_reference.py`; `pyppmd==1.3.3` pinned. Its run on a clean tree, now at `1c4a956` (see "Resolved 2026-12-08" for the commit ids before the rewrite), wrote `results/post_reference.csv` and `results/post_reference_numbers.txt`. Results under "Post-freeze 7".
- **PPMd is in.** `pyppmd`'s variant I round-trips with no extra setup, including empty and 1-byte inputs. Its variant H decoder needs the output length, so it was not used. It runs at order 5, to match D = 5, with 256 MB. On every file the output is byte-identical at 64 MB, so memory does not bind.
- **The report.** In Section 4.1, Table 2 and three sentences replace the book1 sentence. The setup's list of post-freeze items names Table 2, Appendix A has a row for the new file, and the test count is 579. The table is labelled as whole-file bits per byte in its caption and in the text. 22 pages.
- **What it shows.** On text `ctc` is level with bzip2. On binary files every reference is ahead of it in total, gzip included (open question 11). PPMd is smaller on all 24 files.

**Next:** Roy's pass over the draft (open questions 9, 10 and 11).

## Status (2026-12-08): third-person voice, and an audit of the sources

On Roy's request ("Use this in a voice of a research paper, avoiding 'I'. Also, audit the sources ... Check to see if we are basing our research off outdated literature"). No code, config or results file changed. Rust tests 59, Python tests 538.

**Voice.** `writeup.tex` has no first-person pronoun left in its body (checked by a scan). Choices are in the passive or have the report as subject; the AI-use statement says "the author".

**The audit, in three parts.**

1. **The 25 references of the draft all exist and are described correctly,** with two exceptions that are fixed. Every one was matched on title, authors, year and venue against OpenAlex, Crossref, the ACL Anthology, arXiv, Math-Net.Ru or the source page itself, and page numbers were added where a database gave them.
   - *Fixed:* the draft said Proposition 1 differs from Kroer and Sandholm's results by holding with equality. Their 2018 abstract states "an exact decomposition of abstraction error ... albeit only in an ex-post sense". The report and `formal-section.md` now say Proposition 1 is the counterpart of that decomposition.
   - *Fixed:* the draft called the escape rule "the Witten–Bell rule, which is PPM's method C" and cited only Witten & Bell (1991). Method C is Moffat's (1990); Witten and Bell analyse it and propose another. Both are now cited.
   - Checked against the text of the source: the CTW quotation and the description of indirect context models and of secondary escape estimation in Mahoney's book; ribbon retrieval's "well below 1%"; Kroer & Sandholm (2016) on clustering by the increase in the bound; the pages of Brown et al. (1992) and of Shtarkov (1987).
2. **Is the literature outdated?** Old, mostly not outdated, with three real gaps.
   - *The foundations are old because they define the model.* PPM (1984) and CTW (1995) are still deployed and still benchmarked: PPMd is a method of the 7z format, and both are rows of the Large Text Compression Benchmark, whose page is dated 2026-12-07.
   - *Gap 1: the draft never said where PPM stands.* From that page's byte counts for enwik9 (10^9 bytes): ppmd J1 with 256 MB 183,964,915 bytes = 1.47 bits per byte; CTW 0.1 211,995,206 = 1.70; cmix v21 107,963,380 = 0.86; nncp v3.2 106,632,363 = 0.85; durilca'kingsize, a PPM with 13 GB, 127,376,595 = 1.02. *Added later the same day, on Roy's question of what the state of the art is:* the table's first row, ex-girlfriend 2.0 (algorithm column "Tr"), 88,983,124 bytes = 0.71, at 340,598 ns per byte (94.6 hours for the file) and 24,290 MB. These six, with that time and memory, are the only numbers in the report that are not project results.
   - *Gap 2: the closest prior art was missing, and some of it is newer than anything the draft cited.* Sparse Markov chains (Jääskinen et al. 2014; Xiong et al. 2016) and partition Markov models (García & González-López 2017) partition the contexts of a fixed-order chain into classes with one distribution each, chosen by Bayesian clustering or the BIC. PAQ's indirect context models (2004) share one prediction among contexts with the same bit history, and secondary escape estimation pools escape statistics over similar contexts. The introduction's "none of these merges two contexts because the two predict similar things" was true only of the simple rules it had just listed, and now says so.
   - *Gap 3: the estimator is dated, and this is the one place where age bears on a conclusion.* Method C is from 1990. Kneser–Ney (Chen & Goodman 1999), PPMd's secondary escape model (Shkarin 2002) and a hierarchical Pitman–Yor model (Gasthaus et al. 2010) all do better. "Pruning beats grouping" was already scoped to this model in the limitations; it now has the citations.
   - *Two results were presented without attribution.* A small Dirichlet parameter beating KT on sparse byte tables is the regime Hutter (2013) analyses. The Leduc pattern that was "not predicted" (more data, more exploitable, with both players abstracted) has a relative in Johanson et al. (2011), who report full-game exploitability rising while abstract-game exploitability falls and call it overfitting; I read the passage in the IJCAI PDF.
   - *Game side.* The abstraction methods (2007 to 2016) are the course's. What came after is now in the report: Deep CFR (2019) removes the abstraction; Pluribus (2019) still used information abstraction; Fu et al. (2024) add history back to hand abstraction, which agrees with RQ2's "recall matters more than the distance"; Fu et al. (AAAI 2026) still describe clustering as the state of practice while proposing embeddings.
3. **What changed in the report.** A new Section 2, "Related work" (four paragraphs), 18 new references (43 in all), the two corrections above, and one sentence each in the baselines, the formal section, the Leduc section and the limitations. 21 pages.

**How the search was done, and what was not verified.** Two background research agents searched the web, one per field. I then opened a primary page for every paper before citing it, and cite nothing I could not open. That check mattered: one agent gave a wrong author list for arXiv:2403.11486 (the authors are Fu, Xu, Bai, Zhao and Huang), and quoted a figure for Čermák et al. (2017) that is not in the paper's abstract, so the report quotes no figure from that paper. Not cited because I could not open them: Eggeling et al. (2013) on parsimonious Markov models (bibliographic record confirmed, abstract not reachable), and a 1999 paper on state merging in DMC whose author the agent could not confirm. Two citations rest on less than a page I read: the claim attached to Chen & Goodman (1999) is from its abstract as I know it and from the agent's extraction of the full text (the publisher's page and one mirror were unreadable); and that Pluribus used information abstraction is from the agent's quotation of the Science paper. The page numbers of Ganzfried & Sandholm (2014) could not be confirmed today and were removed.

**Next:** Roy's pass over the draft (open questions 9 and 10).

## Status (2026-12-05, evening): first full draft of the write-up

On Roy's "Start writeup", with a request for clean, human prose. No skill for paper writing is installed, so the draft was written to an explicit standard instead: short declarative sentences, a number behind every claim, no filler, failures stated plainly. Rust tests 59, Python tests 538.

- **The draft.** [`writeup.tex`](writeup.tex) and [`writeup.pdf`](writeup.pdf), about 6,100 words. Sections: introduction; the analogy, with a table of the game-abstraction idea behind each method; setup; methods; results for RQ1 (text), why pruning leads, the binary files and kennedy.xls, RQ2 and RQ3; the formal section; the Leduc check; limitations; conclusion; the AI-use statement; an appendix mapping each section to its results file. Build: `cd docs && latexmk -pdf writeup.tex`.
- **Every number in it is from a committed file,** listed in its Appendix A. Two kinds of number needed code first: the paired per-file tests ("Post-freeze 6", `0049f6a`), and random groups and hashing at D = 4, which are read from `results/plots/m3_d4_agg.csv`.
- **It follows the post-freeze results where they overrule `results.md`:** the parent-aware merge cost is reported as a tested and rejected explanation, kennedy.xls as a win that rests on an alias, and "pruning beats grouping on text" as at least 17 of 18 files per order, not only in aggregate.
- **What it does not hide:** the three choices made after first results, the failed predictions in Leduc, the single seed for three distances, selection of best points on the held-out half, and that grouping as built needs its group file as side information.

**Next:** Roy's pass (open question 9), then whatever he wants changed.

## Status (2026-12-05): a game-side check of RQ3 and a formal section, both done

On Roy's "both" (see "Resolved 2026-12-05"). His reply came on Dec 5, so the Dec 6 cut-off for figures is met with a day to spare. Rust tests 59, Python tests 536.

- **The solver** (`02f7607`). `harness/leduc.py`: limit Leduc hold'em with R ranks, CFR+ in vector form with each player in its own abstraction and any distribution over deals, exact value and best response in the full game, Waugh et al.'s pair/no-pair abstractions, and the rank partitions from `harness.clustering` run on hand-strength histograms. 36 tests: hand-worked payoffs, OpenSpiel's `leduc_poker` on arbitrary profiles, and Waugh et al.'s Table 1.
- **The experiment** (`668b820`, with the pre-registration). `harness/game_rq3.py run` gave `results/game_rq3.csv` at that commit; `report` writes `results/game/`. Results under "Post-freeze 5".
- **The formal section.** [`formal-section.md`](formal-section.md): coding as a zero-sum game against an adversarial nature, the decomposition of an abstraction's cost into hindsight loss plus regret, how the regret of the Dirichlet estimators grows, and when a merge pays. 15 tests in `harness/tests/test_formal.py`, one of which computes the equilibrium of the one-table game by brute force.

**Next:** the write-up (Dec 10). Open questions 6, 7 and 8 are choices for it. Not run: MCCFR as the finite budget, any game other than Leduc, and everything listed as not done under "Resolved 2026-11-30".

## Status (2026-12-03): audit of scope, validity and substance

On Roy's request. No code, config or results file changed. Both suites pass at `08adb2f` (Rust 59, Python 481). Numbers marked *ad hoc* came from throwaway scripts over the committed CSVs (session scratch, not committed), so by the ground rule they cannot be quoted in the write-up until committed code produces them.

**Checked independently, and it holds.**

- **Reproducibility.** Five `ctc eval` rows for book1 at D = 5 (`none`, `depth:4`, `prune-greedy:76477`, `hash:43701`, `random:43701`), rerun at HEAD, equal `m3_d5.csv` in bpb, memory and hindsight loss.
- **Aggregates.** Recomputed without `harness.slides` or `harness.post_freeze`: on text at D = 5, `depth:4` 2.078 at 11.69 MB, `none` 2.079 at 24.85, grouping 2.099 at 14.03, pruning 2.053–2.059, the drop variant 2.067 at 13.46, and the seven k-means distances of RQ2 at both orders. All match `results.md` and the post-freeze sections.
- **Leakage.** paper1 with its second half replaced by progc: the order-5 and order-1 counts and four group files (agglomerative/hindsight, k-means/`emd_tree`, k-means/`emd_succ`, agglomerative/adaptive) are byte-identical to the original's, and so are `prefix_bits` and `hindsight_loss_bits`. A group file built at split 0.6 is refused at split 0.5.
- **The test bed.** Real `ctc compress` output decodes to the input and is 2.375 bpb on book1 (bzip2 −9: 2.420), 2.488 on paper1 (2.491), 2.299 on alice29.txt (2.272) and 5.133 on geo (4.446), whole file at D = 5.

**Ad hoc: paired per-file tests.** Each is grouping's bpb minus `prune-greedy`'s, interpolated per file at the same modeled memory, over the 18 text or 6 binary files, with a sign test and a Wilcoxon signed-rank test.

- **The text result is stronger than the aggregates say.** The headline grouping at k = n_distinct/2 is worse than pruning on 18 of 18 text files at D = 5 (mean +0.070 bpb) and 18 of 18 at D = 4 (+0.086), p = 7.6e-6. At its best point, the pre-pass, it is worse on 17 of 18 (+0.029) and 18 of 18 (+0.026).
- **"The drop variant at L = 2 reaches pruning's curve" (Post-freeze 3) holds at D = 4 only.** At D = 4 it is worse on 11 of 18 files, mean +0.005, Wilcoxon p = 0.23. At D = 5 it is worse on 14 of 18, mean +0.006, p = 0.002; the aggregate tie there is the large files.
- **Binary is one file.** The headline grouping is ahead of pruning on 1 of 6 files at D = 5 (kennedy.xls) and 2 of 6 at D = 4 (kennedy.xls, and geo by 0.002); p = 0.22 and 0.69.
- **RQ2's "four distances tie" is the right reading.** L2 is ahead of class-tree EMD on 14 of 18 files at D = 5 by 0.006 (p = 0.011) and on 13 of 18 at D = 4 by 0.001 (p = 0.23), while the seeded EMDs move by 0.004–0.005 per file between seeds. L1, L2 and byte-order EMD have one seed; the M3 rerun section says so and `results.md` does not.

**What does not hold up, or is missing.**

1. **`results.md` is contradicted by the post-freeze results on two points,** and it is the document a write-up would start from. Its "untested explanation" of pruning's lead (the merge cost ignores the parent) was tested and not supported (Post-freeze 2). Its kennedy.xls sentences read as grouping finding similar contexts; the lead is 56 contexts reaching a column table through an alias (Post-freeze 1, open question 6). The README's Status also stops at the freeze.
2. **No reported result has a test or an interval.** Every headline is a byte-weighted sum in which book1, book2 and plrabn12.txt are 54% of the text. The paired tests above show the text conclusion does not depend on that.
3. **The conclusions are conditional on one estimator.** The escape count moved the pre-pass by 0.15 bpb, and pruning wins because Witten–Bell without exclusions makes rarely seen order-D tables harmful. With a stronger estimator (exclusions, PPMd's inheritance) the ranking could differ. The write-up should say this in its limits.
4. **Gaps against the proposal, unchanged:** online regrouping in the encoder (so `group:` needs its file as side information and is not a self-contained compressor), measured memory, enwik8 beyond its first 10^7 bytes, the full potential-aware EMD, and only the top order is abstracted.
5. **No formal statement anywhere.** The exact pieces are available and cheap to write down: the hindsight loss is Σ_s N_s·KL(p_s ‖ p_g), so it is the Kroer–Sandholm bound holding with equality when there is no opponent; and the adaptive merge cost is that loss minus the estimator regret a merge saves, which predicts that coarser-beats-finer fades as counts grow, as enwik7 shows.

**Scope.** In scope by method: GameShrink, EMD k-means with k-means++, OCHS, hierarchical bucketing, imperfect recall, the bound-as-distance idea and the pathology question are lectures 14 and 15, and the page asks for creativity and approves topics by proposal. At the edge by problem: there is one player and no equilibrium, regret minimizer or exploitability, so nothing is solved. I could not check the approval or the instructors' requests; the repo records them only in CLAUDE.md. Three things the write-up can say that are about games and that the data support: (i) a best-representable-strategy measure ranks abstractions within a family (+0.82 to +1.00 on text at D = 5) and misranks across families that change what the learner must estimate (−0.94 for pruning by count at D = 5); (ii) coarser-beats-finer here is a sample-budget effect, closer to a larger abstraction converging more slowly under a fixed number of MCCFR samples than to the equilibrium-selection pathology; (iii) grouping transfers poorly where the domain already has a coarser level to fall back on (the parent context), which poker's information sets do not have.

**Not checked:** the kennedy.xls breakdown was not re-derived; no grid was rerun in full; I read `memory.rs` and the `reduce.rs` build path but did not line-audit `model.rs`, `clustering.py` or `distances.py`; enwik7; whether the talk carried an AI-use statement (open question 5a).

**Next:** the write-up.

## Status (2026-11-30): post-freeze items 1–4 done

**Item 1 of 4, what the kennedy.xls groups are, is done** (results under "Post-freeze 1" below; code `c2798c1`, `d34dad0`). `ctc eval --costs-out` writes every byte's cost and what order D contributed; `harness.anatomy` parses kennedy.xls as BIFF2 records, rebuilds the `m4_kennedy` groupings and attributes the second half's bits by field.

**Item 2, a merge cost that looks at the parent, is done** (results under "Post-freeze 2"; code `0635286`, `74bb70c`). Distance `parent` for agglomerative grouping, an optional drop rule (`drop = true`), the `post_parent_d5`/`d4` grids, and `harness.post_freeze` for the figure and numbers. Rust tests 59, Python tests 481.

**Items 3 and 4, the recall sweep and where the memory goes, are done** (results under "Post-freeze 3" and "Post-freeze 4"; configs `69e4354`, code `34abd73`). The `post_recall_d5`/`d4` grids, and two more figures and their numbers in `results/post_freeze/`. Rust tests 59, Python tests 481.

**Next:** the write-up (Dec 10). Every post-freeze number is in [`results/post_freeze/numbers.txt`](../results/post_freeze/numbers.txt) or [`results/post_kennedy_numbers.txt`](../results/post_kennedy_numbers.txt). Not run: open question 6(b), and everything listed under "Resolved 2026-11-30" as not done.

## Resolved 2026-12-08

**Open question 11(a), the test bed's weakness on binary files → it goes in the report's limitations, with the kennedy.xls figures** (Roy, "limitations=full"). Wording and sources under "Status (2026-12-08, night)".

**Open question 11(b), the co-author line of four commits → rewritten** (Roy, "trailers=rewrite"). The brief I wrote for the sanity table told the agent to end its commits with the Copilot co-author line. That was my mistake: the work was done in Claude Code (Claude Opus 5.5), and the line is right only for commits made in Copilot. The four messages now end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, the line the 30 earlier Claude Code commits of that model carry, and each says what its id was before. Nothing but the messages changed: the tree at the new tip is identical to the tree at the old one, and author dates are kept.

| Before | After | Subject |
|---|---|---|
| `958ba35bf6a8` | `27223033a08b` | harness.reference: standard compressors next to ctc, as a sanity reference |
| `a50c553702ef` | `e8630c08e67f` | Post-freeze 7: the test bed beside standard compressors, as a sanity table |
| `dfb7fb83dbef` | `9dcb31680af9` | harness.reference: drop an unsupported PPMd revision from the settings |
| `8e89afb39caa` | `1c4a95615e4c` | Post-freeze 7: rerun at dfb7fb8 without the PPMd revision label; checks |

- **What still names the old ids.** The bodies of the rewritten messages (for example "rerun at dfb7fb8"), and the copies of `post_reference.csv`, its numbers file and this log inside commits `e8630c0` and `1c4a956`. I left them: changing them would mean rewriting file contents in history, not messages. The table above and the "this commit was ... before" line in each message resolve them.
- **The current files name only ids that exist.** `harness.reference` was rerun on the clean tree at `1c4a95615e4c`. Against the previous run only the `git_rev` and `version` columns differ; all 144 sizes and checks are identical.
- **The old commits** are no longer on any branch. They stay in the reflog for git's default period, under the old tip `8e89afb`.

## Resolved 2026-12-05

**A game-solving element before the write-up → yes, two additions** (Roy, "both", answered 2026-12-05 to the options put to him on 2026-12-03).

1. **A game-side check of RQ3.** CFR+ and best response for Leduc hold'em, information abstractions built with the project's clustering code, exploitability measured in the full game. It tests in a game with an opponent what `results.md` argues by analogy: that coarser-beats-finer here is an estimation effect and not the equilibrium-selection pathology of Waugh et al. (2009).
2. **A formal section** that treats coding as a zero-sum game against an adversarial nature and states the decomposition of an abstraction's cost. No new experiments.

Cut-off as proposed: if (1) has no figures by Sun Dec 6 it is dropped and the write-up starts. This adds a research question and lifts the freeze a second time. The frozen record stays commit `4f8caba`, and "How post-freeze results are kept" below applies: new files only, cited in a dated section. The protocol and the predictions are committed before any abstraction comparison is run ("Pre-registered 2026-12-05").

## Pre-registered 2026-12-05: the game-side check of RQ3

Written and committed before any result with both players abstracted, or any sampled-chance result, was looked at. Code: `harness/leduc.py`, `harness/game_rq3.py`.

**Already seen while building and testing the solver.** Convergence of the unabstracted game at 3, 6, 8 and 13 ranks. The first player's best-representable exploitability for Waugh et al.'s four abstractions at 3 ranks, which reproduces their Table 1 (55.2, 69.0, 126.3, 219.3 mb/h), and the second player's. The k-means rank partitions at 6, 8 and 13 ranks. Solver timing. The tests also run solves with both players abstracted, at 20 to 60 iterations; I did not look at their values.

**Protocol.**

- **Game.** Limit Leduc hold'em with 3 ranks (the standard game, and Waugh et al.'s) and with 8. Eight was chosen from the partitions and the timing alone: its k-means partitions at k = 8, 4, 2, 1 form a refinement chain, which 6 and 13 ranks do not give.
- **Abstractions.** FULL (the null abstraction after the lossless merge of suits) and Waugh et al.'s pair/no-pair family over a partition of the private ranks. At 3 ranks their four: J.Q.K, JQ.K, J.QK, JQK. At 8 ranks the partition for each k = 8..1 from `harness.clustering` unchanged: the lossless pre-pass, then k-means with `emd_byte` (seed 0), on each card's histogram of round-2 hand strength.
- **Three measurements,** all in the full game by exact best response, in mb/h (1 chip = 500), mean of the two seats:
  1. *Best representable:* one player abstracted, the opponent not, true chance. The counterpart of `hindsight_loss_bits`.
  2. *Abstract equilibrium:* both players in the same abstraction, true chance.
  3. *Sampled chance:* both players in the same abstraction, and the solver sees chance through T sampled deals (it solves the empirical game). The counterpart of `heldout_bpb`, with T the amount of data.
- **Settings.** T ∈ {10, 30, 100, 300, 1,000, 3,000, 10,000, 30,000, 100,000}; seeds 0–19, the same deals for every abstraction at a seed; CFR+ for 2,000 iterations on sampled games and 8,000 under true chance. Convergence check: the T = 1,000 solves rerun with 4,000 iterations. Report the mean over seeds with the min–max range, and keep every row.

**Predictions.**

- **P1 (a theorem, so a check of the code).** Best-representable exploitability never rises when the abstraction is refined (Waugh et al., Theorem 3), and is 0 for FULL.
- **P2 (the pathology).** Under true chance the abstract equilibrium is not monotone in refinement: at 3 ranks at least one refinement pair has the finer abstraction more exploitable, as in Waugh et al.'s Table 1 (JQ.K-JQ.K 272.2 against J.Q.K-J.Q.K 359.9). Their numbers come from CPLEX and ours from CFR+, and these abstract games have many equilibria, so the values need not match. No prediction at 8 ranks.
- **P3 (estimation).** At T = 10 the best abstraction is coarser than FULL at both sizes, and even the coarsest beats FULL there. The number of information sets of the best abstraction does not fall as T grows.
- **P4 (which effect fades).** FULL minus the best coarser abstraction shrinks as T grows and changes sign, within the grid at 3 ranks; I am unsure whether 100,000 deals is enough at 8. Each abstraction at T = 100,000 is near its true-chance value. Any non-monotone pair of P2 is still non-monotone at T = 100,000: more data removes the estimation effect and leaves the pathology.
- **P5 (ranking).** Best-representable exploitability ranks the abstractions as the realised exploitability does under true chance and at large T (positive rank correlation), and the opposite way at T = 10.

**What would count against the reading in `results.md`:** FULL the best at every T, or a coarse-over-fine advantage that does not shrink with T.

**What this cannot show.** Nothing about RQ1 or RQ2. It is one small game, and in a one-card game the ranks are ordered, so it says nothing about which distance to cluster with. Solving the sampled game is one model of a finite budget; a fixed number of MCCFR iterations is another and is not run.

*Correction, 2026-12-05, after the run.* The reason given above for 8 ranks is wrong. I had checked only consecutive k. The partitions at 6 and 13 ranks also contain refinement chains (k = 6, 5, 4, 2, 1 and k = 13, 12, 11, 6, 4, 3, 1), so 8 is not special in that respect; its chain k = 8, 4, 2, 1 is merely the one that halves. The size was still fixed before any abstraction result, and the analysis uses every refinement pair among the abstractions, not one chain, so no number depends on this.

## Resolved 2026-11-30

**Anything after the freeze (open question 3) → yes, four follow-ups before the Dec 10 write-up** (Roy, "yes" to the list proposed this session). In order:

1. **What the kennedy.xls groups are, and where grouping's bits go.** A per-byte cost output in `ctc eval` (a diagnostic outside the coding path) and a committed analysis script: what the largest groups contain, and grouping against pruning byte by byte on the suffix.
2. **A merge cost that looks at the parent,** the untested explanation of pruning's lead on text.
3. **Agglomerative grouping at L = 2,** which completes the L sweep.
4. **The memory breakdown** (orders below D, order-D keys, order-D tables) from committed code.

Not run, and named as not done in the write-up: online regrouping in the encoder, the full potential-aware EMD, k-means on enwik7, measured memory, grouping orders below D. `hash:K+check` and a calibration under the escape count only if the four finish early.

**How post-freeze results are kept.** The frozen record is commit `4f8caba`. Nothing in `results/` from before it is edited or rerun. New results go in new files, cited in a dated "Post-freeze" section below, each with the commit that produced it, and the write-up says which numbers are post-freeze. This also settles part (b) of open question 5: the talk's slide 17 promised parent-aware merges and a look inside kennedy.xls, and both are now on the list; measured memory and online regrouping are not.

## Resolved 2026-11-12

Roy's reply to the three questions of the 2026-11-12 review was "Make the changes and run the recommended experiments. Update the presentation outline with content so that I can make a slide-deck with it." What follows is how I read it; open question 2 asks for confirmation.

1. **Which missing results get run → all five I listed, before the freeze.** Memory sensitivity, the kennedy.xls k sweep, the per-file table and slide figures, enwik7, and EMD with a ground distance learned from the data. I also ran the range of k the M3 grid skipped and the remaining distances at D = 4. Online grouping was not built. Commits `1d3c434`–`257c27b`; results under "M4" below.
2. **A symmetric-layout row for the memory model → yes, as a sensitivity option.** `ctc eval --mem-static-frozen` charges a frozen ungrouped order-D level 8 + ⌈log2 n⌉ bits per context, the static map a grouping gets (`1d3c434`). The default is unchanged. Result: pruning's lead over grouping on text is +0.041 bpb at D = 5 and +0.046 at D = 4 under it, against +0.044 and +0.042 by default.
3. **Wording of the pathology claim → the careful wording.** The outline and `docs/results.md` say "non-monotone in refinement, from estimation rather than equilibrium selection". The dated results sections below keep their original wording as a record. The enwik7 run supports the reading: with ten times the data, nothing coarser beats the full model.

## Resolved 2026-11-09

**α for the adaptive merge cost → 1/256 is the default, and α = 1/2 stays in the grid as the KT reference** (Roy; `c776ea2` for the code, `2de9401` for CLAUDE.md). The grids support it: on the rerun α = 1/256 beats α = 1/2 by 0.052 bpb on text at D = 5 and 0.108 at D = 4, and is equal or better on binary. The original question, for the record:

> α for the adaptive merge cost: the grid answers this. α = 1/256 is better than α = 1/2 at every k on text (e.g. 2.269 vs 2.338 at k = n_distinct/2) and equal or better on binary, and the no-gain stop at α = 1/2 collapses text to a quarter as many groups as α = 1/256 for 0.08 bpb worse. Unless you object, α = 1/256 becomes the default in CLAUDE.md and α = 1/2 is reported as the KT reference.

**The pooled-table blend → both fixes, (c1) as the model amendment and (b) as the control.** Roy approved changing how the model reads a *shared* table: the escape count e_g = Σ members' u_s replaces u_g (CLAUDE.md, Model), which restores the parent's weight to what the members had separately and leaves every unshared table bit-identical. The method-level control, `group:FILE+partial` with `--min-count m` (prune the rare contexts, group the survivors), runs alongside. The first M3 grids are kept as `results/m3_d5_wb.csv` and `m3_d4_wb.csv` (stock Witten–Bell) so the before/after is itself a result: the learner's share of the grouping-vs-pruning gap. The task brief for the implementing agent is [`docs/handoff-2026-11-09.md`](handoff-2026-11-09.md); it is implemented in `c611870` (the escape count, memory, format v3), `29cd711` (`+partial`) and `c776ea2` (the harness). The original question, for the record:

> Grouping loses to pruning on text because of how the model blends a shared table, not because of the distances. The M3 grid puts every grouping curve 0.15–0.2 bpb above `prune-greedy` at equal memory on text, and the *lossless* pre-pass alone, which loses exactly 0 bits in hindsight, costs +0.17 bpb. The pre-pass pools thousands of once-seen contexts with the same next byte into one table with N_g in the hundreds and u_g = 1, so the Witten–Bell weight u_g/(N_g + u_g) of the informative order-4 parent drops to under 1%, where separate N = 1 tables would each give the parent half the weight. Options: (a) report as is; (b) prune rare contexts first and group only the survivors; (c) blend a shared table with the parent using a weight that reflects how many contexts it pools.

## Resolved 2026-11-02 (afternoon session)

The three questions from the morning session were answered by Roy as follows and implemented (commits `2cdd286`–`f0b22e8`):

1. **Size check / coder floor → option (b), the floor is part of the model.** The prediction is now p′(x) = (1 − 2⁻⁸)·p(x) + 2⁻¹⁶, which is the quantizer written as a probability, and `eval` charges −log2 p′. The size check is two-sided again. Reason: the gap between `eval` and the real size was method-dependent (it grows with model confidence: mean bytes below the floor per file were 434 at `depth:2`, 908 at `depth:3`, 1411 at `depth:4`, 2031 at `none`), and 1–3.6% is larger than the differences between methods we expect to measure. Confirmed by the rerun: with the floor charged, the `depth:4`-vs-`none` gap at D = 5 shrank from 1.1% to 0.4% on text and reversed sign on binary (table below). The quantizer was also changed from truncation to rounding (`freq = 1 + round(p·(2¹⁶−256))`), which is unbiased against p′; with truncation `kennedy.xls` still missed the 1% bound (+1.09%). Real vs ideal is now +0.03% to +0.14% on every file over 50 KB; the small files' remainder is the ~10-byte header.
2. **Order → run both D = 5 (primary) and D = 4 (secondary), pre-registered before any grouping result exists.** At D = 5, `depth:D−1` is the point to beat and RQ1 coincides with RQ3; at D = 4 `none` beats `depth:3` by ~6% on text, giving RQ1 its classic trade-off and better-populated contexts for RQ2. Recorded in CLAUDE.md (Evaluation protocol, M3). `m1_check` now records both orders.
3. **Renamed `claude.md` → `CLAUDE.md`** (`git mv`). The root LaTeX build artifacts were deleted (already gitignored).

## Status (2026-11-22): review of Roy's Google Slides deck

On Roy's request, the day before the talk. The deck is <https://docs.google.com/presentation/d/18ZISXRDYRB5eU9Y7TcRoocx8VV5y8FmibXZdGG8E8AY> (17 slides plus references, a reworked version of the 2026-11-16 draft). I read its text and speaker notes, rendered every slide from its PDF export, and checked each number against [`results/slides/numbers.txt`](../results/slides/numbers.txt). No code, config, results file or slide changed; results stay frozen. Both test suites pass (Rust 58, Python 455).

**Every figure and big number on the slides matches `numbers.txt`.** What does not hold up is wording:

- **Slide 14, "Grouping wins only on small files".** Two of its 8 wins are plrabn12.txt (482 KB) and pic (513 KB), and the figure shows it. The notes' "mostly small files" is right.
- **Slide 16, "Pruning led in every check".** True on text only; slide 15 is a check grouping wins.
- **Slides 10 and 16, "a third more memory just to get close".** Random groups at 30% more total memory (18.2 against 14.0 MB) are still 0.137 bpb behind, three times the gap slide 11 calls decisive.
- **Slide 11.** At D = 5, the primary order, every grouping point is worse than the depth limit at less memory (2.094–2.099 against 2.078 at the floor). The figure shows it; the notes instead call D = 4 "the fairer test". At D = 4 grouping beats the depth limit only with 40–70% more memory.
- **Slide 14 shows D = 5 only.** At D = 4 the counts are 6, 8 and 3 of 24, which supports the finite-data reading and belongs on the slide.
- **Slide 4 notes, "a byte the model never expected would cost a full eight".** Eight bits is a uniform guess; a confident miss costs up to 16, and slide 12 quotes 13.
- **Slide 5 notes, "None of those looks at what the contexts predict".** Greedy pruning does (N·KL to the parent). The three example contexts are also siblings, so pruning them pools them too.
- **Slide 7 notes, "about 8 bits ... this term is exact".** 8.1 bits is the merge cost of the three-bar picture (space, newline, other). On the real tables it is 25.3 bits. *Ad hoc*, from `ctc counts data/calgary/book1 --order 5 --split 0.5` and a throwaway script; neither is in `numbers.txt`.
- **Slide 15.** The plateau is fourfold at D = 5 and threefold at D = 4 (259–756). The frozen full model is 1.961, so 0.040 of the 0.111 gain over "the full model" is freezing, not grouping.
- **Slide 13.** "Both EMD variants" should be "both tree EMDs" (byte order is the third, at 2.121). "Recall matters more" has no number on the slide; the clean one is kennedy.xls, 1.890 with buckets against 1.998 without, same algorithm.
- **Dropped from the 2026-11-16 draft:** the AI-use statement, the hindsight-against-held-out slide, the "how far the conclusions go" slide and all backups; also the spoken disclosure on slide 12 and the "one step, not the full algorithm" scoping on slide 13.

**Timing.** The notes are about 2,400 words, 16 minutes at 150 words a minute against 18:45 budgeted. Slide 7 has 159 words for 0:45; slide 12 has 138 for 1:45.

**Next:** Roy's edits to the deck (open question 5), one timed run-through, then the write-up due Dec 10.

## Status (2026-11-16): draft deck, script and study guide

On Roy's request ("Create a draft of the presentation, along with a script/background info for me to get familiar with relevant concepts and project features"). No code, config or results file changed; results stay frozen. Both test suites were rerun and pass (Rust 58, Python 455).

- **Deck:** <https://claude.ai/artifact/6adXdNq7LwERp2roCpMfmu> (a private claude.ai Slides artifact on Roy's account; exports to .pptx or PDF). 26 slides: the 16 of [`presentation-outline.md`](presentation-outline.md) in the same order and numbering, a Questions slide, and nine backups (memory layouts, enwik7, binary files one by one, distances at D = 4, the learned byte tree, the escape count, the adaptive cost and α, the pre-pass by recall level, correctness). The spoken script is in each slide's speaker notes. Figures are the 13 PNGs of `results/slides/`, uploaded unchanged. Slide titles are shortened versions of the outline's so that each fits on one line.
- **Script and study guide:** <https://claude.ai/artifact/1vRsrQsJGJrVKHDrVFZDc5> (a private Claude Docs document, two tabs). *Background*: the compression ideas, the game-abstraction ideas and what each became here, what was built, the decisions made after first results, a table of the numbers, the limits, a glossary. *Script*: timing, the script slide by slide with a "behind this slide" note each, answers to expected questions, a checklist.
- **Numbers.** Everything in both is from [`results/slides/numbers.txt`](../results/slides/numbers.txt), with these exceptions, each read from committed code or an earlier section of this log: the book1 next-byte counts on slide 3 (`ctc counts data/calgary/book1 --order 5 --split 0.5`, rerun today: `of th` → `e` 429/483; `n the`, `f the`, `o the` → space 534/678, 368/465, 241/282 and newline 65, 52, 26; 46,851 of 87,402 contexts seen once); the pooled-table figures on slide 10 (7,720 contexts, 12,918 counts, as on 2026-11-13); the kennedy.xls byte sizes ("Real files" below).
- **A correction to the outline.** Its slide 9 said "nothing here beats the depth limit" at D = 5. Pruning does (2.053 against 2.078); what is true, and what `results.md` says, is that no *grouping* gets under it. Fixed in the outline; the deck and script have the correct wording.
- **Not checked:** how the deck renders in claude.ai itself. I rendered every slide locally with headless Chrome from the same HTML and CSS and fixed what that showed; the real viewer may wrap a line differently.

**Next:** Roy's pass over the deck and script (open question 4), one timed run-through, then the write-up due Dec 10.

## Status (2026-11-13): M4 run, slide figures, results frozen

**Done this round.** M4 except online grouping: memory-constant sensitivity with a fifth, symmetric variant; a fine k sweep on kennedy.xls; the k range between n_distinct/2 and the pre-pass on every file, with the pre-pass at L = 0, 1, 2; `emd_succ`, an EMD whose ground distance is learned from the prefix, at both orders with 3 seeds; byte-order EMD, L1 and L2 at D = 4; enwik7 with the baselines and agglomerative grouping. M5: `harness/slides.py` writes the talk's figures and [`results/slides/numbers.txt`](../results/slides/numbers.txt); [`presentation-outline.md`](presentation-outline.md) has the content of every slide; [`results.md`](results.md) has one paragraph per research question. Rust tests 58, Python tests 455.

**Not done, and said so in the outline and `results.md`:** online regrouping in the encoder (M4's "only if time allows"); k-means on enwik7 (hours at that size); an agglomerative run at L = 2; what the kennedy.xls groups are.

**Results are frozen.** Open question 3 lists what would come next if you reopen them.

## Status (2026-11-12): project review and presentation outline

*Partly superseded by the M4 results (2026-11-13): item 1's "one k" is wrong, since the kennedy.xls sweep shows a plateau from 261 to 1,069 tables; and the ad hoc tallies in items 1, 2 and 7 are replaced by `results/slides/numbers.txt`. The best-against-best binary tally in item 2 (4 of 6) picked a setting per file; at one setting for all files grouping is ahead on 1 of 6.*

**No code or results changed this session.** Rust tests 56 and Python tests 415 pass at `23b1131`. M4 and M5 are still open; the freeze is tomorrow.

**Dates, from the course page (checked 2026-11-12).** Roy presents **Mon Nov 23** (lecture 24, third of three): 20 minutes plus 7 for Q&A and feedback. Write-ups are due **Dec 10**. The page's AI policy requires an explicit declaration of AI use. CLAUDE.md's Deadlines are updated.

**Outline.** [`presentation-outline.md`](presentation-outline.md): 14 slides, backup slides, expected questions, and the results still missing.

**Review: what holds.**

- The code matches the spec. I read `model.rs`, `reduce.rs`, `memory.rs`, `eval.rs`, `distances.py` and `clustering.py` against CLAUDE.md and found no bug. The aggregate tables under "M3 rerun" reproduce from `results/plots/m3_d5_agg.csv` and `m3_d4_agg.csv`.
- The spec covers the proposal's three research questions and the instructors' requests (several distances, several clusterings, each tied to a course idea). The topic fits the course: lectures 14 and 15 both close with "future research: applying these techniques to other domains".
- The negative result on text is robust to the memory model, which favours grouping (question 3).

**Review: what to fix or say out loud.** Tallies marked *ad hoc* came from a throwaway script over the committed CSVs this session; no committed code produces them yet.

1. **"Grouping wins on binary" is one file at one k.** kennedy.xls is about half the binary bytes. *Ad hoc:* on the other five binary files at D = 5, `agglomerative/hindsight L=1` at k = n_distinct/2 is 1.752 bpb at 7.00 MB against `prune-greedy` at 1.724–1.727 from 6.5 to 7.1 MB. On kennedy.xls itself every smaller k in the grid is pinned at 250 tables and gives 2.307 (rows in `m3_d5.csv`).
2. ***Ad hoc* per-file view.** The best grouping point beats the best pruning point on 1 of 18 text files at D = 5 (xargs.1) and 0 of 18 at D = 4; on 4 of 6 and 3 of 6 binary files. Every grouping method's best point on text is its largest k, so there is no interior optimum in the range tested. The "best point" tables pick k on the held-out half, for every method alike.
3. **The pathology analogy is loose** (question 4).
4. **RQ2's EMD uses a hand-made ground metric.** Lecture 14 takes the ground distance for non-ordinal next-round states from next-round cluster means. The claim to make is "EMD on a hand-made class tree ties with L1 and L2", not "poker's EMD does not help". Also, L1 and L2 over next-state histograms are the metrics of the 2007 potential-aware algorithm, so they are course methods and not only plain baselines.
5. **All grouping distances ignore the parent; pruning's criterion does not.** `prune-greedy` ranks by KL to the parent, which is what the blend falls back on. The merge costs and feature distances compare contexts with each other. This is a likely reason the distances tie and pruning wins, and a parent-aware merge cost is the natural follow-up.
6. **Changes made after seeing results:** the escape count, the α default and the `+partial` control. All are logged and the before/after is kept; the talk needs the same disclosure. Only the two orders were fixed in advance.
7. **Gaps against the proposal:** online regrouping inside the encoder (the proposal called it one of the two things that make compression a useful testbed) is not built; memory is modeled where the proposal said measured; the keys/tables breakdown the proposal promised first is in the CSV columns but not reported (*ad hoc*, `none` at D = 5 on text: orders 0–4 47%, order-5 keys 23%, order-5 tables 30%); enwik has not been run; the second EMD ground metric the proposal named (distance between two bytes' successor distributions) was not tried.
8. **`hash:K` is the plain version** without check bits, so "grouping beats hashing" is against a weak form of hashing.
9. **CLAUDE.md cites Kroer & Sandholm 2016; the lecture 15 reading is Kroer & Sandholm, NeurIPS 2018,** whose ε′ = ε + mappingError + refinementError is the decomposition the outline's slide 5 leans on. Cite both.
10. **The existing plots are not slide-ready** (23 series, legend over the data).

**A framing worth using.** The adaptive merge cost is the hindsight merge cost plus the change in the Dirichlet estimator's regret, by definition. So a coarser abstraction pays approximation error and saves regret, summed over tables the way CFR sums local regrets over information sets. This ties the project to the regret lectures as well as the abstraction ones. It is exact for the Dirichlet estimator, not for Witten–Bell with back-off.

## Status (2026-11-09)

**The escape-count amendment and the `+partial` control are implemented and the M3 grids are rerun at D = 5 and D = 4,** per [`docs/handoff-2026-11-09.md`](handoff-2026-11-09.md); `m3_d5_dist` ran for the first time. Results are under "M3 rerun" below. In short: the amendment removes about three quarters of grouping's deficit against pruning on text but does not close it at D = 5; grouping now beats `depth:3` at D = 4, wins on binary at one setting, and beats `none` on 8 of 24 files with no memory limit at D = 5. Rust tests 56 and Python tests 415 pass. The D = 5 grid took 13 minutes on 12 cores, D = 4 6 minutes and `m3_d5_dist` 26 minutes.

**Next, in order, before the Nov 13 freeze:** (1) M4: the memory-constant sensitivity plots (`--mem-ctx-bytes 4|16`, `--mem-map-factor 1.23`), an L sweep for the merge-cost methods, enwik7 for `prune-greedy`, `agglomerative/hindsight L=1` and `kmeans/emd_tree L=1`; online grouping only if time allows. (2) M5: `docs/results.md`, one paragraph per RQ.

## Status (2026-11-08, evening; superseded by the section above)

**M3 P0 is done at D = 5 and D = 4.** `harness/grid.py` (TOML config → `results/NAME.csv`), `harness/plot.py` (memory-vs-bpb per file kind, per-file panels, hindsight-vs-heldout), and the configs `configs/m3_d5.toml`, `m3_d4.toml`, `m3_d5_dist.toml` exist and are tested. The D = 5 grid is 3,625 rows (25 files × 145 points) and took 16 minutes on 12 cores, the D = 4 grid 3,600 rows in 8; book1's EMD k-means is the long pole. Results and the RQ summary are below.

**Next, in order:** (0) the escape-count amendment and the `+partial` control per `docs/handoff-2026-11-09.md`, then the reruns; (1) done; (2) `m3_d5_dist` (emd_byte, l1, l2 k-means and pairwise/emd_tree, 1 seed) for the full RQ2 cross; (3) whichever of options (b)/(c) in question 1 Roy picks; (4) M4: the memory-constant sensitivity plots (`--mem-ctx-bytes 4|16`, `--mem-map-factor 1.23`), an L sweep for the merge-cost methods, enwik7 for `prune-greedy`, `agglomerative/hindsight L=1` and `kmeans/emd_tree L=1`; online grouping only if time allows. Freeze Nov 13.

**Review of M2 (this session).** The M2 code was reviewed against CLAUDE.md and the papers; it is correct and the tests cover CLAUDE.md's list. Two small fixes landed (`9ea23de`): `calibrate.py` seeded its RNG with the file name's *length* (seven groups of corpus files share one), and the group-file determinism test ran in one process, so it could not catch Python's per-process hash randomization; it now runs `make_groups` under two `PYTHONHASHSEED`s. Also verified by hand: the interleaving of per-cell greedy merges is exactly the global greedy order; the KL k-means refill step is monotone; the merge-cost decomposition onto common support.

**M2 is done** (two days past its Nov 6 date). Every baseline, `group:FILE` with `+grow`, the memory model, the distances, the clustering methods and the calibration check are implemented and tested. All 25 corpus files round-trip under every method and pass both two-sided size checks (`ctc/tests/corpus.rs`).

**What's left unverified.** Slonim & Tishby's paper couldn't be downloaded (the connection timed out). The agglomerative criterion comes from CLAUDE.md and is pinned by the required identity test (hindsight cost = entropy difference = N_g × weighted JS).

## Decisions (with reasons)

### The game-side check (2026-12-05)

- **The finite budget is a sampled game, not a number of MCCFR iterations.** The solver gets T sampled deals and solves that empirical game to convergence. This separates estimation from optimization error and is deterministic given a seed, and it is the closest counterpart of the compressor's protocol (counts from the first half, cost on the second). MCCFR iterations would mix the two errors and add a choice of sampling scheme.
- **Abstractions are Waugh et al.'s pair/no-pair family,** so the 3-rank numbers can be checked against their Table 1, and perfect recall holds, which CFR's guarantee and their Theorem 3 need. `Abstraction.build` refuses imperfect recall.
- **Rank partitions come from `harness.clustering` unchanged:** each card's histogram of round-2 hand strength in 256 ordered bins, the lossless pre-pass (which merges the two suits of a rank, the suit isomorphism), then k-means with `emd_byte`, the distribution-aware EMD these ordered histograms are made for. The merge costs and the other distances were not tried on the game.
- **8 ranks for the larger game,** fixed before any abstraction result, for a chain that halves (k = 8, 4, 2, 1) at a size that solves in seconds. The pre-registration's claim that 6 and 13 ranks give no chain was wrong (see the correction there).
- **Exploitability by seat.** Waugh et al.'s Table 1 turned out to be the first player's strategy only (the numbers match that seat and not the mean). The CSV keeps both seats; the summary uses their mean.
- **`open_spiel` is a pinned requirement,** used only by the tests, as POT is for the EMD. The tests skip if it is missing.
- **The game value is read off the converged solve of the unabstracted game** (the midpoint of the two best-response bounds, 0.01 mb/h apart), so each seat's exploitability needs no outside constant.

### Post-freeze (2026-11-30)

- **`--costs-out` is a TSV of shortest round-trip decimals,** not a binary dump: exact, readable, and about 15 MB per kennedy.xls run in `work/anatomy/` (gitignored). Summed in order, its lines give `prefix_bits` and `suffix_bits` bit for bit (Rust test).
- **`TopUse::Absent` also covers an order-D table that exists but is still empty** (a context's first visit under `none` or `+grow`), because the blend skips it. `depth:d` with d < D is always `absent`.
- **`m1_check` was not rerun after the `eval.rs` change.** The change only adds recording behind an option that is off by default; `tests/corpus.rs`, which pins every unshared spec's `heldout_bpb` to `m1_check.csv`, passes; and a rerun would rewrite a frozen results file under a new commit.
- **`harness.anatomy` rebuilds the group files** instead of reading the grid's gitignored cache, and stops unless each reproduces the committed `heldout_bpb` exactly; all 23 per order are also byte-identical to the cache.
- **Each method is compared at its best point in `m4_kennedy.csv`,** chosen on held-out bpb as in the frozen results, so the breakdown explains the numbers already reported.
- **The analysis is kennedy.xls-specific** (it parses BIFF2). It is not meant as a general tool.
- **The parent cost's two approximations** (docstring of `ParentMergeCost`): the escape count is held at its value at the split, and a shared table's prior is the count-weighted mean of its members' parent predictions, where the model blends each member with its own parent. Exact per-member costs would mean iterating over every member at every candidate merge; the mean keeps every quantity additive, so the existing greedy runs unchanged on wider rows.
- **The parents' predictions are the model's blend at the split,** computed from the order 0..D−1 prefix counts (`blend_predictions`, tested against the reference model's `blend`), so a context's own counts are inside its parent's, as in `prune-greedy`'s criterion.
- **The lossless pre-pass stays first** for the parent cost too (CLAUDE.md: for every method), although under this cost pooling identical contexts with different parents is not free.
- **The drop rule has no knob.** A group falls back to its parents when coding its first-half counts with them costs no more than learning its table from empty, ties going to the drop (a context seen once always ties). A threshold in bits per byte would trace a memory curve, but it would be one more setting picked on the held-out half.
- **Only L = 1,** the headline grouping's recall, so that the merge cost is the one thing that changes.
- **The baselines and the hindsight grouping are rerun in the same grids,** so every comparison is within one commit; `harness.post_freeze` checks that they equal the frozen rows (700 of 700 at each order).
- **The recall sweep's sizes go up to 32 times the flat n_distinct.** At L = 2 the pre-pass leaves up to 22 times as many points as the flat pre-pass (on one small binary file), and k is capped at the point count, so 32 is the L = 2 pre-pass on every file and the aggregate has a point there.
- **The D = 4 recall grid was run with my uncommitted edits stashed.** The grid refuses a dirty tree; I had edited `harness/post_freeze.py` while the D = 5 grid ran, so D = 4 refused. I stashed the edits, ran it at the same commit as D = 5 (`69e4354`), and restored them, so both CSVs come from one commit.
- **The drop variant is in the recall sweep too,** though item 3 named only the headline grouping: after item 2 it is the grouping closest to pruning, and the extra rows cost about a minute per order.
- **The memory figure draws its three parts in grays,** with values inside the bars and a legend. Every hue in these figures already stands for a method, and memory parts are not methods.

### M4 (2026-11-12 and 13)

- **The symmetric layout is a flag, not a new default.** The memory model is Roy's to change; a flag leaves every earlier number as it was and still answers "what if pruned models got the compact map too".
- **`emd_succ`: what was built.** The next-round state after next byte b is summarized by the model's own order-1 prediction after b: the Witten–Bell blend of the order-1 table with order 0 and the uniform base, from the prefix's order-1 counts (order 0 taken as their column sums, so one input file suffices). The ground distance between two bytes is the L1 distance between those predictions, which is the second candidate the proposal named. An average-linkage tree over the bytes that occur as next bytes makes it a tree metric, so the closed form and feature-space k-means apply unchanged. Unweighted linkage, ties to the lowest pair of indices, zero-length edges dropped. On book1 the tree distances correlate 0.795 with the L1 distances they approximate.
- **`emd_succ` is one step of the potential-aware idea, and the docs say so.** The successor is abstracted to its last byte and nothing is iterated; CLAUDE.md's P2 item (the bottom-up algorithm with the greedy EMD approximation) is still not done. k-means only: the pairwise code looks distances up by name, and one clustering was enough for RQ2.
- **Memory variants live in one CSV per order,** with the tag in `mem_variant` (part of the row key), and a `default` variant in the same file so every comparison is within one commit. `hash` and `random` are left out of that grid: they are far behind under every variant and added 1,500 rows per file.
- **`work = "m3_d5"` reuses the M3 counts and group files,** so the sensitivity grid is eval-only. The Python-against-`ctc` hindsight check still runs on every reused file. Grids that share a work directory must not run at once, since they would write the same temporary files.
- **Group files are built once per file, not once per job.** With memory variants, five jobs share a file; the old loop would have clustered five times.
- **Fine-sweep fractions are of the flat n_distinct, as in M3.** At L = 1 the pre-pass leaves more points than that (19,392 against 13,912 on book1 at D = 5; a scratch count, not a results row), so fractions above 1 are meaningful there, and one above the L = 1 point count is clamped to the L = 1 pre-pass.
- **The hindsight cross-check's tolerance now grows with the prefix** (`c5aa2b2`). On enwik7 the lossless pre-pass has a loss of exactly 0; `ctc` reports 1.7e-6 bits and Python 9e-10, which is rounding in a difference of two sums of about 10^7 bits, and the fixed 1e-6 bound stopped the run. The bound adds 1e-11 of 8 bits per prefix byte: 4e-4 bits on enwik7, 4e-6 on a 100 KB file. The largest disagreement in the seven corpus grids is 2.2e-8 bits.
- **`m4_enwik7.csv` comes from one run at `c5aa2b2`.** The first attempt (at `70fe5c1`) finished D = 4 and stopped at D = 5 on that check. I deleted its partial CSV and reran the whole grid after the fix, rather than append rows from a second commit.
- **enwik7 has agglomerative grouping only.** One run yields every k in about a minute; k-means costs points × k per iteration and would take hours. M4 had listed k-means/EMD there too.
- **The slides lead with agglomerative/hindsight at L = 1 as "grouping",** not k-means/EMD. It has the full curve from one table per bucket to the pre-pass and it is the method of the kennedy.xls and enwik7 results. On text the two are within 0.007 bpb at k = n_distinct/2 (2.099 and 2.092).
- **Per-file comparisons use one setting for all files:** `prune-greedy` at the keep-fraction that is best for the kind in aggregate, grouping at k = n_distinct/2. Picking the best setting per file would be choosing on the held-out half file by file.
- **`harness.plot` was not run on the M4 files.** It expects one order and one memory variant per CSV. `harness.slides` draws them, through the same aggregation, and reproduces the committed `*_agg.csv` files exactly (a test checks `m3_d5`).
- **A wording fix in CLAUDE.md.** It said the pre-pass pools "7,720 once-seen book1 contexts" into a table with N_g = 12,918. The counts say 7,720 contexts only ever followed by a space, 5,514 of them seen once.

### M3 rerun (2026-11-09)

- **The `+partial` control went into the configs before the rerun, not after.** `results/CLAUDE.md` forbids appending rows from another commit, and the brief's order (rerun, then add the control) would have mixed two commits in one CSV. Each of the three CSVs comes from one run at `2de940178142`.
- **The reference model's escape count went into the same commit as the Rust model** (`c611870`), not a later one as the brief listed, because the cross-check tests fail in between and tests must pass before every commit.
- **Cached group files were reused, after a check.** 1,224 group files regenerated by today's code on six files at both orders were byte-identical to the cached ones (scratch script, not a results row).
- **A dropped context seen again under `+grow+partial` gets a fresh table.** A pruned context costs 0 bytes and leaves no record, so the model cannot tell it from a new one. Recorded in CLAUDE.md's CLI list.
- **`--apply-at-start` refuses `+partial`,** since at the first byte there is no prefix to drop contexts from.
- **A `+partial` flag on any reduce kind other than `group:` is refused in the header,** rather than ignored.
- **`shared_table_extra` is a `MemoryModel` field and a CSV column (`mem_shared_extra`) with no CLI flag,** as the brief specified. M4's sensitivity plots vary only the two constants CLAUDE.md names; a run that varied this one would need a flag.
- **`group_contexts` labels a left-out context −1,** and `hindsight_loss` skips those, so `min_count = 1` runs the old code path unchanged.
- **Python's hindsight for a `+partial` row takes the pruning part from the order D−1 counts** (`ctc counts --order D-1`), which are the parent tables the pruning cost uses, so the grid's Python-vs-`ctc` check still covers the whole number.
- **`k` fractions for the control are of n_distinct among the survivors,** per the brief. The CSV's `n_distinct` column remains the whole prefix's, as `ctc` reports it.
- **Row names.** The lossless control's `method` is `lossless+partial`, parallel to `group+partial`. `min_count` is part of the row key; older CSVs read as 1. Non-adaptive rows keep 0.5 as a placeholder in the key (`NO_ALPHA`), so the α default does not touch them.
- **Plots.** A `+partial` series keeps its parent's color and uses marker X, so every other series has the same color as in the `_wb` plots. Within-family rank correlations count `+partial` as separate families because their loss includes pruning.
- **`m3_d5_dist` has no baselines,** so its plots show k-means and pairwise only. Its numbers enter RQ2 through `m3_d5_dist_agg.csv`.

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
- **A group file applied at the split must list exactly the prefix's contexts, or `ctc` refuses it.** A listed context the prefix never saw would mean the clustering read the suffix, so this doubles as a leakage guard. Amended 2026-11-09: with `+partial` the file may omit contexts, which are dropped, but everything it lists must still be in the prefix.
- **Bits per grouped context use the actual number of groups** (⌈log2 n_groups⌉), not the k requested. `hash:K` charges all K tables even if a slot is never used.
- **`n_groups` is the number of order-D count tables held after the build:** the groups, K for `hash:K`, the surviving contexts for pruning and `none-frozen`, and 0 for `depth:d` with d < D. `memory_bytes` is the total; `memory_lower_bytes` is orders below D, which is the floor to mark on the plots.
- **`--mem-ctx-bytes` and `--mem-map-factor`** let the pre-freeze sensitivity plots change the constants without changing the memory code.
- **`--apply-at-start`** applies a group file from the first byte. CLAUDE.md's calibration needs "the exact Witten–Bell bits lost when only that pair is merged" on the prefix, and the structure normally appears only at the split.
- **Compressed format v2** (v3 since 2026-11-09, when shared tables changed what they decode to) stores the split, the spec's parameters, the seed for `random:`, and a 32-bit hash of the group file. A group file is side information: the decoder must be handed the same file and refuses a different one.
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

### Post-freeze 7: the test bed beside standard compressors (2026-12-08)

From [`post_reference_numbers.txt`](../results/post_reference_numbers.txt), written by `harness.reference` together with [`post_reference.csv`](../results/post_reference.csv) at `1c4a95615e4c`. This is the third run. The first, at `27223033a08b`, labelled PPMd "variant I rev. 1", which pyppmd's source does not support (it says only that its code is based on PPMd var.I of 2002). The second, at `9dcb31680af9`, dropped the label. The third was made after the co-author line of four commits was rewritten ("Resolved 2026-12-08"), so that every row cites a commit that exists. The three runs differ only in that label and the revision columns: every size and check is identical. **Post-freeze, and a sanity reference, not a result. These are whole-file sizes, not held-out bpb: don't set them beside any other number in this log.** Every compressor codes the whole file from an empty model, and the size includes the format's header (the raw PPMd stream has none). 24 distinct files, total bits over total bytes. The references run through Python: bzip2 at level 9 (libbz2 1.0.8), xz at preset 9e (liblzma 5.2.3), gzip at level 9 with no name or time (zlib 1.2.12), and PPMd variant I at order 5 with 256 MB (pyppmd 1.3.3). `ctc` is `ctc check --reduce none`. All 144 rows round-trip. Every reference output is identical when compressed twice. PPMd gives the same bytes at 64 MB as at 256 MB on all 24 files. `ctc`'s size check passes on all 48 of its rows.

| whole-file bpb | ctc D = 5 | ctc D = 4 | bzip2 | xz | gzip | PPMd |
|---|---|---|---|---|---|---|
| text (18 files) | 2.248 | 2.223 | 2.258 | 2.459 | 2.895 | 2.038 |
| binary (6 files) | 1.970 | 1.975 | 1.382 | 0.923 | 1.770 | 1.325 |

- **Text.** At D = 5, `ctc` is level with bzip2 (2.248 against 2.258) and smaller on 9 of 18 files. At D = 4 it is smaller than bzip2 on 12 of 18. At D = 5 it is smaller than xz on 14 of 18 files and than gzip on 17 of 18. PPMd is smaller on all 18, at both orders.
- **Binary.** At both orders `ctc` is behind bzip2, xz and PPMd on all 6 files. It is also behind gzip in total (1.970 against 1.770), and on 4 of 6 files at D = 5; it is ahead of gzip only on geo and obj2. The largest gap is kennedy.xls: 1.962 against xz's 0.403 and gzip's 1.608. Nothing here tests why.
- **D = 5 against D = 4.** Whole-file text is lower at D = 4 (2.223 against 2.248, smaller on 13 of 18 files). This agrees with M1, where `depth:4` beat `none` at D = 5 on most files.
- **Against the ad hoc check of 2026-12-03.** Its numbers are reproduced to within 0.001 bpb. The differences come from that check truncating where this one rounds, and from the tools. Checked on 2026-12-08: rerunning `ctc compress`, `bzip2 -9`, `xz -9e` (xz 5.8.4) and `gzip -9 -c FILE` (Apple gzip 479, which stores the file name) on the four files and truncating to three decimals gives all 16 of its numbers exactly (session scratch, not committed). For example, paper1 under `ctc` is 2.48889, which truncates to 2.488. Python's liblzma 5.2.3 differs from xz 5.8.4 by a few bytes per file, and gzip without the stored name equals Python's zlib output. The expectation that `ctc` is "behind bzip2 on at least one binary file" understated it: `ctc` is behind bzip2 on all six.

### Post-freeze 6: paired per-file tests of grouping against pruning (2026-12-05)

From [`post_freeze/numbers.txt`](../results/post_freeze/numbers.txt) (the two "Paired per-file tests" sections) and [`post_freeze/paired_per_file.csv`](../results/post_freeze/paired_per_file.csv), written by `harness.post_freeze` from `post_recall_d5.csv` and `post_recall_d4.csv` (`69e4354c86d4`). **Post-freeze; no grid was rerun.** For each file, a grouping point's bpb minus `prune-greedy`'s at the same modeled memory (pruning's curve is linear between its points and flat beyond them), then a two-sided sign test and a Wilcoxon signed-rank test over the files. These replace the *ad hoc* tallies of "Status (2026-12-03)", which they match.

- **Text, the headline grouping (agglomerative, hindsight cost, L = 1).** At k = n_distinct/2 it is behind pruning on 18 of 18 files at both orders (mean gap +0.070 bpb at D = 5, +0.086 at D = 4; p = 7.6e-6 on both tests). At its best aggregate point it is behind on 17 of 18 at D = 5 (+0.029; ahead on xargs.1) and 18 of 18 at D = 4 (+0.026).
- **Text, the drop variant at L = 2,** the strongest grouping in the project. Behind on 14 of 18 files at D = 5 (mean +0.006, Wilcoxon p = 0.002) and 11 of 18 at D = 4 (+0.005, p = 0.23). So "level with pruning" (Post-freeze 3) holds at D = 4. At D = 5 it is a tie in the aggregate only, carried by book1 and plrabn12.txt.
- **Binary.** The headline grouping at k = n_distinct/2 is ahead of pruning on kennedy.xls alone at D = 5 (5 of 6 behind, p = 0.22) and on kennedy.xls and geo at D = 4 (p = 0.69). No binary comparison is significant.

### Post-freeze 5: the game-side check of RQ3, in Leduc hold'em (2026-12-05)

Files: [`game_rq3.csv`](../results/game_rq3.csv) (2,850 solves, commit `668b8209ced3`), and from `harness.game_rq3 report`: [`game/numbers.txt`](../results/game/numbers.txt), [`game/game_samples.png`](../results/game/game_samples.png), [`game/game_sizes.png`](../results/game/game_sizes.png), [`game/waugh_table1.csv`](../results/game/waugh_table1.csv). **Post-freeze.** Protocol and predictions: "Pre-registered 2026-12-05" above, committed in `668b820` before the run. Exploitability is in mb/h in the full game by exact best response (1 chip = 500 mb), the mean of the two seats unless a seat is named. T is the number of sampled deals the solver sees.

**The solver checks out against two outside references.** Value and exploitability of arbitrary strategy profiles equal OpenSpiel's `leduc_poker` to 1e-10 (tests). Of Waugh et al.'s (2009) Table 1, the five entries that do not depend on which equilibrium a solver returns are reproduced within 0.11 mb/h (published 0.0, 55.2, 69.0, 126.3, 219.3; ours 0.0, 55.2, 69.0, 126.3, 219.4). Of the ten that do, four are within 4 mb/h and six differ by 12 to 52, as expected when theirs is CPLEX's equilibrium and ours CFR+'s.

**The predictions, and what happened.**

| | 3 ranks | 8 ranks |
|---|---|---|
| **P1** best representable never rises with refinement | held: 0 of 9 refinement pairs violate it | held: 0 of 30 |
| **P2** the abstract equilibrium is not monotone (the pathology) | held: J.Q.K 322.2 is more exploitable than the coarser JQ.K 244.9 | no prediction made; 5 of 30 pairs are non-monotone |
| **P3** with few samples a coarser abstraction is the best | **failed:** FULL is the best or level at every T | held up to T = 300; two parts failed (below) |
| **P4** that advantage fades with T, the pathology does not | nothing to fade; the pathology persists | held: sign change between T = 300 and 1,000; 3 of 5 pathology pairs persist |
| **P5** best-representable misranks at T = 10, ranks well at large T | **failed:** +0.90 or more at every T | held in direction: −0.33 at T = 10, +0.88 to +0.95 from T = 1,000 |

- **P2, the pathology.** At 3 ranks the first player's J.Q.K strategy is at 363.5 and JQ.K's at 272.2; Waugh et al. have 359.9 and 272.2. At 8 ranks k=8 (114.7) is more exploitable than k=7 (107.1), k=6 (92.4), k=5 (92.4) and k=4 (103.1), and k=7 more than k=4.
- **P3 at 8 ranks.** The least exploitable abstraction is k=2 at T = 10 (520 against 905 for FULL, ahead on 18 of 20 seeds), k=4 at T = 30 (336 against 713), k=7 at T = 100 (198 against 386) and k=6 at T = 300 (136 against 211), each ahead on 20 of 20 seeds. From T = 1,000 it is FULL.
- **P3 at 3 ranks.** FULL is the best at every T. At T = 10 it is level with the abstractions: 667 against 670 for JQ.K, a coarser abstraction ahead on 10 of 20 seeds.
- **Two parts of P3 failed at both sizes.** The coarsest abstraction does not beat FULL at T = 10 (947 against 905 at 8 ranks, 770 against 667 at 3). And the size of the best abstraction is not monotone in T at 8 ranks (66, 132, 231, 198 information sets, then 984), although k=6 and k=7 are inside each other's seed range at both T.
- **P4 at 8 ranks.** FULL minus the best coarser abstraction is +384, +377, +187, +75, −8, −36, −59, −75, −82 over the grid. At T = 100,000 every abstraction is within 10.2 mb/h of its true-chance value. The three pathology pairs that persist are k=8 over k=7, k=6 and k=5. The two that do not both involve k=4 (k=8 over it by 11.6 and k=7 by 4.0 under true chance), whose mean at T = 100,000 is 8.4 above its true-chance value and inside the seed range of both.
- **P5.** At 8 ranks the rank correlation between best-representable and realised exploitability is −0.33 at T = 10, +0.30 to +0.48 for T = 30 to 300, +0.88 to +0.95 from T = 1,000 and +0.82 under true chance.
- **Not predicted: with both players abstracted, more data can make a strategy more exploitable.** At 3 ranks J.Q.K is at 278.5 at T = 1,000, 315.3 at T = 100,000 and 322.2 under true chance. At 8 ranks k=8 is at 101.9 at T = 3,000 and 114.7 under true chance. FULL's curve only falls. These are means of 20 seeds whose ranges overlap, so I report the pattern and claim no cause.
- **Convergence check.** At T = 1,000, doubling CFR+'s iterations moves the mean over seeds by at most 1.5 mb/h at 3 ranks and 0.8 at 8. A single solve moves by up to 21.0 and 7.7 (median 0.18): these abstract games have many equilibria, and the one CFR+ reaches can change.

**What it means for RQ3.**

1. **In a game with an opponent both causes exist, and at 8 ranks they come apart as predicted.** The advantage of a coarse abstraction under a small sample is large, shrinks with data and reverses; the pathology does not shrink. The compressor's coarser-beats-finer behaves like the first kind: it fades with data (enwik7), and the compressor has no second abstraction for an equilibrium to be selected against.
2. **At 3 ranks only the pathology shows, which the prediction got wrong.** *After the fact, and untested:* the 3-rank abstractions remove 31% to 77% of the information sets and cost at least 245 mb/h under true chance, so there was little estimation to save. At 8 ranks they remove 73% to 97% and cost from 92.
3. **The best-representable measure behaves as `hindsight_loss_bits` did.** At 8 ranks it ranks abstractions well when data is plentiful and badly when it is scarce. The compressor's hindsight loss ranked groupings within a family and misranked pruning at D = 5, where the top order is starved of data.

**Limits.** One game family at two sizes. With both players abstracted a value depends on the equilibrium CFR+ reaches. Solving the sampled game is one model of a finite budget; a fixed number of MCCFR iterations is another and was not run. Nothing here bears on RQ1 or RQ2, or on which distance to cluster with.

### Post-freeze 4: where the memory goes (2026-11-30)

From the item-2 grids ([`post_parent_d5.csv`](../results/post_parent_d5.csv), [`post_parent_d4.csv`](../results/post_parent_d4.csv), `06352864a6a0`), which hold every method in one commit; [`post_freeze/memory_breakdown_text.png`](../results/post_freeze/memory_breakdown_text.png). **Post-freeze.** Text; MB summed over the 18 files.

- **The unbounded model.** At D = 5, 24.85 MB = orders 0–4 11.69 (47%) + order-5 keys 5.76 (23%) + order-5 tables 7.39 (30%). At D = 4, 11.69 MB = orders 0–3 4.28 (37%) + keys 3.02 (26%) + tables 4.39 (38%).
- **At D = 5 the lower orders are most of every reduced model:** 88% of pruning's best point, 83% of grouping at k = n_distinct/2, 87% of the drop variant's best.
- **Grouping pays for keys, pruning does not.** At D = 5 pruning's best point stores 59,132 contexts: keys 0.47 + tables 1.11 MB. Grouping at k = n_distinct/2 maps all 473,049 contexts to 31,636 tables: keys 1.17 + tables 1.17 MB. Its keys alone cost three quarters of pruning's whole order-5 level. The drop variant's best is in between: keys 1.02, tables 0.75. At D = 4, where pruning's best keeps half the contexts, its keys are the larger (1.05 against 0.64 for grouping at n_distinct/2).

### Post-freeze 3: the recall sweep, L = 0, 1, 2 (2026-11-30)

Files: [`post_recall_d5.csv`](../results/post_recall_d5.csv), [`post_recall_d4.csv`](../results/post_recall_d4.csv) (2,550 rows each, `69e4354c86d4`); [`post_freeze/recall_text.png`](../results/post_freeze/recall_text.png) and `numbers.txt`. **Post-freeze.** Every row that an earlier grid also has is identical to it (1,000 of 1,000 at each order). Text, D = 5, D = 4 in parentheses. "Gap" is bpb minus pruning's at the same memory.

- **More recall helps the headline grouping, and it never finds an interior optimum.** Its best point at every L is its own pre-pass: 2.105, 2.094, 2.086 at L = 0, 1, 2 (2.129, 2.115, 2.103), at 14.8, 15.4, 16.5 MB (6.8, 7.2, 8.0). Gaps +0.047, +0.033, +0.021 (+0.033, +0.022, and at L = 2 more memory than any pruning point). At no L does bpb rise with more tables, at either order, which extends the frozen L = 1 result.
- **The drop variant at L = 2 reaches pruning's curve.** 2.081, 2.067, 2.057 at L = 0, 1, 2 (2.122, 2.109, 2.099), with gaps +0.028, +0.013, +0.002 (+0.009, +0.001, −0.001). At L = 2 it is level with pruning at both orders, within 0.002, at 13.9 MB (6.0 MB). It does not get under pruning's best, 2.053 at 13.3 MB (2.091 at 7.4).
- **Binary prefers L = 1:** the headline grouping is 1.879, 1.821, 1.866 at L = 0, 1, 2 at D = 5. That is kennedy.xls's column table (Post-freeze 1), which forms inside the bucket of contexts ending in `00`.

**For RQ1 and RQ2.** On text, the strongest grouping in the project is the drop variant at the highest recall tried, and it ties pruning, it does not beat it. Recall moves grouping by up to 0.024 bpb at D = 5, against at most 0.006 for the change of merge cost in Post-freeze 2. That supports the frozen RQ2 statement that recall matters more than the distance.

### Post-freeze 2: the merge cost measured against the parent (2026-11-30)

Files: [`post_parent_d5.csv`](../results/post_parent_d5.csv), [`post_parent_d4.csv`](../results/post_parent_d4.csv) (1,425 rows each, commit `06352864a6a0`), aggregated in [`post_freeze/numbers.txt`](../results/post_freeze/numbers.txt) and [`post_freeze/parent_text.png`](../results/post_freeze/parent_text.png) by `harness.post_freeze`. **These numbers are post-freeze.** The rerun baselines and hindsight grouping equal the frozen rows (700 of 700 at each order). Text, D = 5, with D = 4 in parentheses.

**The method.** The headline grouping (agglomerative, L = 1, the pre-pass first) with one change: a table's code length is the Dirichlet-multinomial with the members' parent prediction as the prior mean and the escape count as the concentration, so a merge is judged by what the shared table adds over the parents the blend falls back on. `+drop` also lets a group fall back to its members' parents when coding its counts with them costs no more than learning its table.

- **The merge cost was not the reason pruning leads.** At the same k the parent cost moves bpb by −0.006 to 0.000 (−0.005 to +0.001); its best point is 2.090 (2.115) against 2.094 (2.115) for the hindsight cost, and the gap to pruning at equal memory stays +0.033 (+0.022). The explanation in `results.md` ("its criterion compares a context with the parent ... the grouping distances do not") is not supported as stated.
- **Falling back to the parent is what helps.** With the drop rule the best point is 2.067 at 13.46 MB (2.109 at 5.72 MB): +0.013 (+0.001) from pruning at the same memory, against +0.033 (+0.022) without it. At D = 4 that is on pruning's curve. At D = 5 it is the first grouping under the depth limit's 2.078, with 15% more memory than the limit, and still behind pruning's 2.053 at 13.28 MB.
- **Merging adds nothing on top.** The drop variant's best point at both orders is the one with the most tables (k = 3 n_distinct, the pre-pass with no lossy merges), and fewer tables only make it worse. On text the best grouping is therefore "pool identical contexts and drop the tables that do not pay", which is a pruning rule.
- **Binary.** The two costs are within 0.002, and both lead pruning (1.820 against 1.841 at D = 5; 1.840 against 1.853 at D = 4), which is still kennedy.xls (Post-freeze 1).
- **RQ3.** The parent cost's no-gain stop with `+grow` beats `none` on 10 of 24 files at D = 5, where the frozen method (adaptive, α = 1/256, L = 0) beats it on 8, and on 3 of 24 at D = 4 (frozen: 3). On text in aggregate it is 2.085 against 2.079 (2.103 against 2.078).

**What it means.** Pruning's lead on text is not about how grouping measures similarity. On these files the best thing to do with most top-order tables is to remove them; a rule that compares each table with its parent recovers most of that, and none of the remaining merges pays.

### Post-freeze 1: where grouping's lead on kennedy.xls comes from (2026-11-30)

Files: [`post_kennedy_numbers.txt`](../results/post_kennedy_numbers.txt), [`post_kennedy_fields.csv`](../results/post_kennedy_fields.csv), [`post_kennedy_columns.csv`](../results/post_kennedy_columns.csv), [`post_kennedy_sweep.csv`](../results/post_kennedy_sweep.csv), from `harness.anatomy` at commit `d34dad0fb58f`. **These numbers are post-freeze.** Each method is its best point in [`m4_kennedy.csv`](../results/m4_kennedy.csv) (`70fe5c1cd666`), reproduced to the bit: grouping is agglomerative/hindsight at L = 1 (1,069 tables at D = 5, 756 at D = 4), pruning is `prune-greedy`. Figures are D = 5, with D = 4 in parentheses.

- **The file.** 98.9% of kennedy.xls is 78,373 BIFF2 cell records of 13 bytes (type, length, row, column, format, value), stored row by row: rows 1–172 in the first half, 172–346 in the second, columns 0–227. 99.0% of consecutive cells are one column apart. The column byte's order-5 context is the length and the row, the same for every cell of a row, and within a row each column occurs once, so what a per-row table learns never comes next. Every method pays more than 8 bits for this byte; on the second half its own entropy is 7.83 bits.
- **The whole lead is one field in 56 rows.** Grouping leads pruning by 3,514 bytes on the second half (3,667). On the 12,523 column bytes whose context the first half saw (2.4% of the second half, 56 contexts), it saves 7,018 bytes (5,932): 9.62 bits a byte against 14.10 for pruning, 14.71 for the frozen full model and 11.73 for the L = 1 pre-pass (9.58, 13.37, 14.10, 11.59). On every other byte grouping is *worse* than pruning, by 3,504 bytes (2,265): 1.698 against 1.642 bits a byte.
- **How those contexts reached a shared table: an alias.** 55 of the 56 were each seen once in the first half, all in row 9 and all followed by a format byte. In row 9 the length field `09 00` is followed by the row, `09 00`, and the column, so the five bytes before column r's format byte are exactly the five bytes before the column number of row r. The 56th is row 172's own column context, which straddles the split. So the 55 were pooled for a reason unrelated to their second-half role.
- **What the plateau is.** At every k of the plateau, 261–1,069 tables (259–756), the 56 contexts share one table with all 172 first-half column contexts (171): 40,088 contexts, 228 distinct next bytes, half of them `00`. That table is a column model that forgets the row, which is the abstraction one would design for this field, and the merge that builds it is lossy (it costs hindsight bits). Above the plateau the merge is undone, the 55 sit in a table that has only ever seen `00`, and bpb steps up to the pre-pass level, 1.915–1.919 (1.934–1.940). At one table per bucket the table takes its whole bucket and bpb is 2.307 (2.430).
- **The other second-half rows cannot use it.** Their column contexts are new, the frozen order-5 level backs them off, and every frozen method pays the same, 13.08 bits a byte (12.23).

**What this changes.** The kennedy.xls win (RQ1, and "coarser beats finer" in RQ3) is real and robust over the plateau, but it rests on 56 contexts. The clustering does build the right abstraction for the column field, but the second half reaches it only through an alias, and prefix-only measures cannot see any of this. The lossy-beats-lossless result on this file is this one merge. A frozen grouping cannot place a context first seen after the split, so it backs off. Mapping such contexts into a group, a translation step like mapping off-tree states into a game abstraction, is what would let all 175 second-half rows use the column table. That is open question 6(b), not run. Nothing here bears on text.

### M4: sensitivity, sweeps, a learned ground metric, enwik7 (2026-11-12 and 13)

Files: [`m4_mem_d5.csv`](../results/m4_mem_d5.csv) and [`m4_mem_d4.csv`](../results/m4_mem_d4.csv) (6,500 and 6,375 rows), [`m4_kennedy.csv`](../results/m4_kennedy.csv) (225), [`m4_fine_d5.csv`](../results/m4_fine_d5.csv) and [`m4_fine_d4.csv`](../results/m4_fine_d4.csv) (575 each), [`m4_dist_d5.csv`](../results/m4_dist_d5.csv) (450) and [`m4_dist_d4.csv`](../results/m4_dist_d4.csv) (900), all at commit `70fe5c1cd666`; [`m4_enwik7.csv`](../results/m4_enwik7.csv) (73) at `c5aa2b215560`. Every number below is in [`results/slides/numbers.txt`](../results/slides/numbers.txt) with its file and commit. Figures in [`results/slides/`](../results/slides/). "Grouping" is agglomerative merging by the hindsight cost at L = 1 unless another method is named; "the control" is the same after dropping contexts seen fewer than 3 times.

**Memory sensitivity (RQ1).** [`memory_sensitivity.png`](../results/slides/memory_sensitivity.png). Five layouts: default, 4 and 16 bytes per stored context, the 1.23× map, and the symmetric layout. On text, pruning's lead over grouping at the memory of grouping's best point is +0.041 to +0.045 bpb at D = 5 and +0.033 to +0.046 at D = 4; over the control, +0.030 to +0.031 and +0.020 to +0.033. The sign never changes. On binary the grouping point stays ahead of pruning's best bpb in every layout (1.826 against 1.841 at D = 5), as it must, since bits do not depend on the layout.

**kennedy.xls (RQ1, RQ3).** [`kennedy_sweep.png`](../results/slides/kennedy_sweep.png). The M3 result was one point, 1.891 bpb at 297 tables against 2.307 at 250. The sweep shows a plateau: within 0.01 bpb of the best (1.890) from 261 to 1,069 tables at D = 5, and from 259 to 756 at D = 4 (best 1.896). Against it: `none` 2.001, `none-frozen` 1.961, the best depth limit 1.967 (`depth:3`, 2.0 MB), `prune-greedy`'s best 1.945. The cliff at 250 is one table per bucket. Above about 1,100 tables the curve steps up to 1.915–1.919, the L = 1 pre-pass, so on this file a lossy grouping that loses 0.20–0.26 hindsight bits per prefix byte beats the lossless one, which loses none. Without buckets there is no gain (best 1.998). k-means with KL in the same buckets reaches 1.934–1.937 at 470–575 tables and 2.11 at 405 or fewer.

**It is still one file.** [`binary_per_file.png`](../results/slides/binary_per_file.png). At one setting for all six binary files, grouping is ahead of `prune-greedy` on kennedy.xls alone (−0.053 bpb at D = 5; the other five are +0.006 to +0.076). Summed over those five, grouping is 1.752 at 7.00 MB, `prune-greedy` 1.724 at 6.65 MB and `none` 1.728.

**No interior optimum on text (RQ1).** [`rq1_text.png`](../results/slides/rq1_text.png). From the L = 1 pre-pass down to one table per bucket, every reduction in the number of tables raises bpb, at both orders: 2.094 at 15.4 MB to 2.099 at 14.0 MB to 2.426 at 12.8 MB at D = 5. The pre-pass alone is 2.105, 2.094 and 2.086 at L = 0, 1, 2 (14.8, 15.4, 16.5 MB), against 2.084 for the same contexts unshared (20.8 MB) and 2.053 for `prune-greedy` at 13.3 MB. The flat adaptive-cost variant has a shallow optimum, 2.095 at k = 0.7 n_distinct against 2.105 for its own pre-pass, and stays behind the bucketed pre-pass.

**A learned ground metric (RQ2).** [`rq2_distances.png`](../results/slides/rq2_distances.png), [`byte_tree_book1.png`](../results/slides/byte_tree_book1.png). k-means at L = 1, k = n_distinct/2, text, D = 5: L2 2.088, `emd_succ` 2.091, class-tree EMD 2.092, L1 2.093, KL 2.101, byte-order EMD 2.121, class mass 2.221. At D = 4: L2 2.139, class tree 2.140, L1 2.141, `emd_succ` 2.142, KL 2.152, byte order 2.190, class mass 2.414. At k = n_distinct/8 `emd_succ` is 0.008 (D = 5) and 0.014 (D = 4) behind the class tree. So taking the ground distance from the data does not beat a hand-made tree or no ground metric at all. On binary all but class mass are within 0.01, except `emd_succ` at D = 4, where one of three seeds is 0.03 worse (seed range 1.958–1.991).

**enwik7 (RQ1, RQ3).** [`enwik7.png`](../results/slides/enwik7.png). At 10^7 bytes the order-5 level is clearly informative: `depth:4` 2.155 at 11.0 MB against `none` 2.020 at 27.9 MB. `prune-greedy` reaches 2.029 at 13.5 MB and 2.025 at 15.1 MB; grouping 2.068 at 14.8 MB; the control 2.059 at 13.6 MB. So pruning leads by about 0.04 over grouping and 0.03 over the control at equal memory, as on the corpus. At D = 4: `depth:3` 2.515, grouping 2.206 at 5.5 MB, the control 2.199 at 5.0 MB, `prune-greedy` 2.172 at 5.5 MB, `none` 2.155. Nothing beats `none` at either order here, where on the corpus at D = 5 `depth:4` does on 14 of 24 files and `prune-greedy` on 20: coarser-beats-finer is a small-data effect.

**Per-file tallies (RQ3), now from committed code.** [`rq3_per_file.png`](../results/slides/rq3_per_file.png). At D = 5: `depth:4` beats `none` on 14 of 24 files, `prune-greedy` keeping one eighth on 20, the no-gain adaptive grouping with `+grow` on 8. At D = 4: 6, 8 (keeping half) and 3.

**Research questions after M4.** RQ1: no on text, by 0.03–0.05 bpb at equal memory, robustly; yes on one binary file, robustly. RQ2: L1, L2 and both tree EMDs tie; KL is close; byte order and class mass are worse; recall (L) and the clustering algorithm matter more than the distance. RQ3: grouping helps 8 of 24 files with no memory limit, less than a depth limit or pruning do, and nothing coarser helps at 10 MB.

### M3 rerun: the escape count and the `+partial` control (2026-11-09)

From [`results/m3_d5.csv`](../results/m3_d5.csv) (4,250 rows), [`results/m3_d4.csv`](../results/m3_d4.csv) (4,225 rows) and [`results/m3_d5_dist.csv`](../results/m3_d5_dist.csv) (600 rows, the remaining k-means distances, one seed), all at commit `2de940178142`, split 0.5, aggregated in [`m3_d5_agg.csv`](../results/plots/m3_d5_agg.csv), [`m3_d4_agg.csv`](../results/plots/m3_d4_agg.csv) and [`m3_d5_dist_agg.csv`](../results/plots/m3_d5_dist_agg.csv). The "stock" columns are the same points in `m3_d5_wb.csv` and `m3_d4_wb.csv` (commit `af0e620e`), where a shared table blends with u_g. Plots at D = 5: [text](../results/plots/m3_d5_memory_text.png), [binary](../results/plots/m3_d5_memory_binary.png), [above the floor](../results/plots/m3_d5_top_memory_text.png), [per file](../results/plots/m3_d5_files.png), hindsight vs heldout for [text](../results/plots/m3_d5_hindsight_text.png) and [binary](../results/plots/m3_d5_hindsight_binary.png). D = 4: [text](../results/plots/m3_d4_memory_text.png), [binary](../results/plots/m3_d4_memory_binary.png), [per file](../results/plots/m3_d4_files.png), [hindsight](../results/plots/m3_d4_hindsight_text.png). Memory in MB of the modeled layout, memory and bits summed over the kind's distinct files, seeded methods averaged over seeds. The floors are as before: orders 0..4 are 11.69 MB (text) and 11.40 MB (binary), orders 0..3 are 4.28 MB and 5.09 MB. "m≥3" is the control: contexts seen fewer than 3 times are dropped and the survivors grouped.

**Text, D = 5, 18 files.** Each method at its best point.

| method | memory | heldout_bpb | stock memory | stock bpb |
|---|---|---|---|---|
| prune-greedy, 12.5% of contexts kept | 13.28 | **2.053** | 13.28 | 2.053 |
| prune-count:10 | 12.74 | 2.072 | 12.74 | 2.072 |
| depth:4 (the floor) | 11.69 | 2.078 | 11.69 | 2.078 |
| none | 24.85 | 2.079 | 24.85 | 2.079 |
| control: k-means, class-tree EMD, L=1, m≥3 | 13.04 | 2.080 | | |
| control: lossless pre-pass, m≥3 | 13.75 | 2.083 | | |
| control: agglomerative, hindsight, L=1, m≥3 | 13.12 | 2.084 | | |
| none-frozen | 20.79 | 2.084 | 20.79 | 2.084 |
| k-means, class-tree EMD, L=1, k = n_distinct/2 | 14.00 | 2.092 | 13.88 | 2.199 |
| agglomerative, adaptive α=1/256, L=0, same k | 13.77 | 2.097 | 13.65 | 2.269 |
| agglomerative, hindsight, L=1, same k | 14.03 | 2.099 | 13.91 | 2.212 |
| lossless pre-pass, +grow | 18.85 | 2.100 | 18.60 | 2.250 |
| k-means, KL, L=1, same k | 13.96 | 2.101 | 13.84 | 2.220 |
| adaptive α=1/256 no-gain stop, +grow (RQ3) | 17.24 | 2.104 | 17.20 | 2.295 |
| lossless pre-pass alone (hindsight loss 0) | 14.79 | 2.105 | 14.54 | 2.255 |
| agglomerative, hindsight, L=0, same k | 14.12 | 2.110 | 13.99 | 2.277 |
| agglomerative, adaptive α=1/2, L=0, same k | 13.78 | 2.149 | 13.65 | 2.338 |
| k-means, OCHS-L2, L=1, same k | 13.87 | 2.221 | 13.75 | 2.420 |
| random, k = n_ctx/2 | 18.22 | 2.236 | 17.27 | 2.239 |
| pairwise/adaptive (Alg. 3), L=2, same k | 13.62 | 2.286 | 13.51 | 2.441 |
| hash, K = n_ctx/2 | 17.67 | 2.523 | 16.73 | 2.536 |

**Binary, D = 5, 6 distinct files.**

| method | memory | heldout_bpb | stock memory | stock bpb |
|---|---|---|---|---|
| agglomerative, hindsight, L=1, k = n_distinct/2 | 12.21 | **1.826** | 12.19 | 1.839 |
| prune-greedy, 6.25% kept | 11.72 | 1.841 | 11.72 | 1.841 |
| prune-count:20 | 11.62 | 1.844 | 11.62 | 1.844 |
| none-frozen | 16.10 | 1.856 | 16.10 | 1.856 |
| random, k = n_ctx/2 | 14.56 | 1.867 | 14.01 | 1.867 |
| none | 19.82 | 1.872 | 19.82 | 1.872 |
| depth:3 | 5.09 | 1.877 | 5.09 | 1.877 |
| lossless pre-pass alone | 12.24 | 1.879 | 12.21 | 1.945 |
| agglomerative, adaptive α=1/256, L=0, no-gain stop | 12.10 | 1.880 | | |
| agglomerative, hindsight, L=0, k = n_distinct/2 | 12.14 | 1.880 | 12.12 | 1.948 |
| control: lossless pre-pass, m≥3 | 11.58 | 1.904 | | |
| k-means, class-tree EMD, L=1, same k | 12.22 | 1.940 | 12.20 | 1.961 |
| k-means, KL, L=1, same k | 12.21 | 1.941 | 12.19 | 1.963 |
| k-means, OCHS-L2, L=1, same k | 12.22 | 1.995 | 12.20 | 2.075 |
| hash, K = n_ctx/2 | 14.28 | 2.063 | 13.74 | 2.077 |
| control: agglomerative, hindsight, L=1, m≥3 | 11.51 | 2.111 | | |
| control: k-means, class-tree EMD, L=1, m≥3 | 11.52 | 2.112 | | |

**D = 4 (secondary), each method at its best point.**

| method | text memory | text bpb | text stock | binary memory | binary bpb | binary stock |
|---|---|---|---|---|---|---|
| none | 11.69 | 2.078 | 2.078 | 11.40 | 1.881 | 1.881 |
| prune-greedy | 7.43 | 2.091 | 2.091 | 5.76 | 1.853 | 1.853 |
| none-frozen | 9.78 | 2.097 | 2.097 | 8.77 | 1.867 | 1.867 |
| prune-count | 7.76 | 2.107 | 2.107 | 5.89 | 1.855 | 1.855 |
| lossless pre-pass, +grow | 8.68 | 2.110 | 2.190 | 8.52 | 1.911 | 1.984 |
| control: lossless pre-pass, m≥3 | 6.22 | 2.125 | | 5.34 | 1.912 | |
| lossless pre-pass alone | 6.76 | 2.129 | 2.208 | 5.89 | 1.897 | 1.970 |
| control: agglomerative, hindsight, L=1, m≥3 | 5.62 | 2.137 | | 5.25 | 2.184 | |
| control: k-means, class-tree EMD, L=1, m≥3 | 5.55 | 2.138 | | 5.26 | 2.184 | |
| k-means, class-tree EMD, L=1, k = n_distinct/2 | 6.03 | 2.140 | 2.192 | 5.82 | 1.956 | 1.977 |
| agglomerative, hindsight, L=0, same k | 6.15 | 2.142 | 2.235 | 5.77 | 1.899 | 1.975 |
| agglomerative, hindsight, L=1, same k | 6.06 | 2.142 | 2.197 | 5.81 | **1.844** | 1.857 |
| agglomerative, adaptive α=1/256, L=0, same k | 5.80 | 2.143 | 2.240 | 5.74 | 1.901 | 1.978 |
| depth:3 (the floor) | 4.28 | 2.265 | 2.265 | 5.09 | 1.877 | 1.877 |
| random, k = n_ctx/2 | 8.30 | 2.280 | 2.282 | 7.55 | 1.883 | 1.884 |
| hash, K = n_ctx/2 | 7.93 | 2.494 | 2.503 | 7.33 | 2.000 | 2.003 |

**RQ1 (equal memory).** On text at D = 5 grouping still loses to pruning, but by about a quarter of the old gap. `prune-greedy` stays at 2.053–2.059 from 12.0 to 14.5 MB. The best grouping points sit at 13.0–14.0 MB and reach 2.080–2.097, which is 0.03–0.04 above `prune-greedy` at the same memory, against 0.15–0.20 before. Below about 13 MB the grouping curves climb quickly (the k-means control is 2.136 at 12.41 MB and 2.457 at 12.06 MB). No grouping beats `depth:4` (2.078 at the 11.69 MB floor), so at D = 5 the order-5 level is still better dropped than shared on text. At D = 4, where that level carries information, grouping beats `depth:3` (2.265 at 4.28 MB) from about 5 MB and comes within about 0.02–0.04 of `prune-greedy`: the k-means control is 2.138 at 5.55 MB against `prune-greedy` at 2.117 (5.34 MB) and 2.099 (6.11 MB). It beats `prune-count` at about equal memory there (2.152 at 5.49 MB). On binary, grouping now wins at both orders, but only at one setting: `agglomerative/hindsight L=1` at k = n_distinct/2 gives 1.826 at 12.21 MB against `prune-greedy`'s 1.841–1.842 at 12.0–12.6 MB (D = 5), and 1.844 at 5.81 MB against 1.853 at 5.76 MB (D = 4). Most of that is kennedy.xls: 1.891 bpb with 297 tables against 2.001 for `none`, 1.961 for `none-frozen` and 1.945 for `prune-greedy`'s best, at 57% of `none`'s memory. At smaller k the L = 1 binary curves are far worse (2.05–2.08), and for k ≤ n_distinct/16 they are pinned at one table per bucket. Grouping beats the similarity-blind reductions as before.

**The learner's share of the gap.** The before/after isolates how much of the original deficit came from the blend. On text at D = 5 the pre-pass penalty over `none-frozen` falls from 0.171 to 0.021 bpb, and the k-means/EMD gap to `prune-greedy` from 0.146 to 0.039, so most of the deficit was the learner and not the abstraction: 88% of the pre-pass penalty and 73% of the k-means/EMD gap.

**The `+partial` control at m = 3.** On text it uses less memory than `prune-count:3` (13.04–13.75 MB against 14.91 at D = 5, 5.55–6.22 against 6.98 at D = 4) and costs slightly more: 2.080–2.084 against 2.076 at D = 5 and 2.125–2.138 against 2.115 at D = 4. At equal memory it loses to pruning harder at D = 5 (`prune-count` is 2.072–2.073 from 12.74 to 13.40 MB, the control 2.080 at 13.04 MB) and is level with or slightly better than `prune-count` at D = 4. On binary it hurts: 1.904 for the lossless version and 2.11 once the survivors are clustered, against 1.845 for `prune-count:3` at D = 5 (1.912, 2.18 and 1.855 at D = 4). The lossless control's own result says the clustering step accounts for most of that jump.

**RQ2 (which distance and clustering).** At k = n_distinct/2, L = 1, k-means on text at D = 5: L2 2.088, class-tree EMD 2.092, L1 2.093, KL 2.101, byte-order EMD 2.121, OCHS-L2 2.221 (L1, L2 and byte-order EMD are one seed from `m3_d5_dist`; at seed 0 EMD is 2.0925 and KL 2.1004, and EMD's three-seed spread is about 0.001). At k = n_distinct/8: EMD 2.140, L1 2.140, L2 2.143, KL 2.165, byte-order EMD 2.241, OCHS 2.451. On binary at n_distinct/2: L2 1.936, L1 1.939, EMD 1.940, KL 1.941, byte-order EMD 1.946, OCHS 1.995. So class-tree EMD, L1 and L2 are tied on this data, KL is close behind, and byte-order EMD and OCHS are clearly worse. The class-tree ground metric gives EMD no advantage over plain L1 or L2 on this data; the earlier ranking of EMD first (2.199 against KL's 2.220) came from a comparison without L1 and L2, and there are no stock-blend rows for L1 and L2 to say whether the blend changed that. Choice of recall matters more than distance at small k: at k = n_distinct/32 on text, agglomerative at L = 0 gives 2.147 (hindsight) and 2.149 (adaptive α=1/256) against 2.287 for k-means/EMD at L = 1, whose bucket floor binds. Pairwise clustering (Algorithm 3) is still last among the working methods at 2.286 on text, and 2.412 with class-tree EMD. α = 1/256 beats α = 1/2 at both orders, by 0.052 and 0.108 on text and by 0.009 and 0.007 on binary.

**RQ3 (no memory limit).** In aggregate, no: the adaptive no-gain stop with `+grow` (α = 1/256) is 2.104 at D = 5 and 2.153 at D = 4 on text, against 2.079 and 2.078 for `none`. Per file the answer has changed. Under the stock blend this method beat `none` on 0 of 24 files at either order. With the escape count it beats `none` on 8 of 24 at D = 5 (5 text, 3 binary): xargs.1 by 0.062 bpb, asyoulik.txt 0.032, geo 0.016, grammar.lsp 0.007, paper1 and plrabn12.txt 0.004, pic 0.002, obj1 under 0.001. At D = 4 it is 3 of 24 (geo 0.024, pic 0.002, xargs.1 under 0.001). So grouping can help some files without a memory limit, modestly, and the largest gains are on small files. The abstraction pathology of Waugh et al. survives on kennedy.xls: adding later contexts makes the no-gain grouping worse (frozen 1.998, `+grow` 2.038, `none` 2.001 at D = 5; 2.017, 2.061, 2.014 at D = 4).

**Hindsight vs heldout.** Spearman ρ between hindsight loss and the excess over `none-frozen`, over all method points: +0.93 on text and +0.76 on binary at D = 5 (stock +0.91, +0.87), +0.97 and +0.84 at D = 4 (stock +0.95, +0.79). Within k-means it is +1.00 at D = 5 and +0.99/+1.00 at D = 4; within agglomerative +0.90/+0.82 at D = 5 and +0.98/+0.82 at D = 4. The offset at hindsight 0, the pre-pass's excess over `none-frozen`, shrinks from +0.171 to +0.021 on text and from +0.089 to +0.023 on binary at D = 5, and from +0.111 to +0.032 and +0.103 to +0.030 at D = 4. The sign flip for pruning remains at D = 5 (`prune-count` ρ = −0.94): dropping more loses more hindsight bits yet lowers `heldout_bpb`. Hindsight loss therefore ranks groupings within a family almost perfectly and no longer carries a large constant offset, but still cannot rank pruning against grouping.

**Check against the handoff's §6.** Every prediction held except one.

- `none`, `none-frozen`, `depth` and `prune-*` rows are identical to the `_wb` CSVs to the last float bit (925 rows joined over both orders), as are their memory and hindsight columns.
- Hindsight loss and `prefix_bits` are unchanged on all 6,300 shared-table rows, `n_groups` is unchanged, and memory rose by exactly 4 bytes per table.
- `random` and `hash` improved (mean −0.07 and −0.14 bpb at D = 5) and stay far behind the distance-aware methods.
- Python and `ctc` hindsight agree to 2.3e-8 bits on all 6,350 grouping rows, and within k-means the rank correlation stays at or above +0.99.
- **The one that did not hold.** The brief expected the pre-pass to land "well under" `none-frozen`. It improved by 0.15 bpb, to 2.105, but stays 0.021 *above* 2.084. This is not a bug in `merge_from` or `escape`. A scratch decomposition on the reference model (paper1, progc and paper2 at D = 5, not a results row) shows pooled and frozen agreeing on a context's first visit after the split (pooled is 0.007–0.032 bits per byte *better*) and the whole loss on later visits (0.03–0.07 bits per byte worse): a pooled context can no longer adapt to its own suffix statistics. At the split a member with identical N predicts exactly what it predicted alone, so there is no mechanism that puts the pre-pass well under `none-frozen`.

**Real files.** `ctc check` at commit `2de940178142` on the grid's own group files passes the round trip and both size checks: kennedy.xls at `agglomerative/hindsight L=1` gives 245,436 bytes against 252,563 for `none`; book1 at the k-means/EMD control 226,899 against 228,244; paper2 with the pre-pass 25,190 against 25,073.

**What's stale.** `results/m2_calibration*.csv` is unaffected by construction and was not rerun: `--apply-at-start` builds groups from empty tables, where e_g = u_g. It therefore measures a merge under the stock blend, not one built at the split under the amended blend; the α decision also rests on the grid, which is current.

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

- **2026-12-10.** Claude Code (Claude Opus 5.5) in VS Code, one agent, no subagents. On Roy's request: audited the code base (read the Rust crate and the core harness modules in full, ran `cargo fmt`, `clippy` and `ruff`) and removed leftovers from agent sessions, with no change in behaviour (`56e4df6`). Wrote "Status (2026-12-10)". Did not touch `writeup.tex`, which had uncommitted edits of Roy's.
- **2026-12-08, night.** GitHub Copilot in VS Code, one agent, no subagents. Checked the Claude Code session's sanity table independently (recomputed Table 2 from the CSV, compared `ctc`'s sizes with `m1_check.csv`, recomputed a sample of reference sizes, ran both suites). Asked Roy the two parts of open question 11 and acted on his answers: rewrote the messages of four commits so that they carry the Claude Code co-author line in place of the Copilot one (messages only; a backup branch was kept until the result was verified, then deleted), reran `harness.reference` on the clean tree and re-pointed this log and `results/CLAUDE.md` (`9175077`); added the binary-file limitation and a pointer to it in `writeup.tex` and rebuilt the PDF. The wrong co-author line came from the task brief I wrote earlier that evening. Wrote "Resolved 2026-12-08" and the night status.
- **2026-12-08, later.** Claude Code (Claude Opus 5.5), one agent, no subagents. The work followed a task brief written for a subagent, which asked that this entry say a subagent did it; none was used. On that brief: ran both test suites first (Rust 59, Python 538). Installed `pyppmd` into `.venv` only and checked its API and memory behaviour with throwaway commands. Wrote `harness/reference.py` and its 41 tests, pinned `pyppmd`, and added the command to `CLAUDE.md` and `harness/CLAUDE.md` (`2722303`). Before that commit, a dry run into the session scratchpad gave the same numbers as the committed run. Ran it on a clean tree. Wrote Table 2 and its three sentences in `writeup.tex`, the appendix row and the test count. Rebuilt the PDF and rendered the page to check it; the one overfull box, 1.2 pt in the Clustering paragraph, was already there at `aabe0be`. Wrote "Post-freeze 7", the status above, open question 11 and the `results/CLAUDE.md` rows. On Roy's "Check", verified the work. Recomputed the report's table and its three sentences from the CSV without `harness.reference`. Reproduced all 16 numbers of the 2026-12-03 ad hoc check with the command-line tools and truncation. Confirmed that PPMd round-trips on inputs ending in a NUL byte, including the 5 distinct corpus files that do. Read pyppmd's source distribution, fetched into the scratchpad and not built, which names no PPMd revision. So the settings label "rev. 1" was removed (`9dcb316`) and the script rerun; every size was identical. The commits carry the Copilot co-author line, as the brief asked.
- **2026-12-08.** GitHub Copilot in VS Code, one lead agent and two background research subagents (web search only, no file access), one for the compression literature and one for the game literature. On Roy's request: rewrote `docs/writeup.tex` in the third person; verified its 25 references against bibliographic databases and source pages; had the subagents search for recent and missing work, then opened a primary page for each paper before citing it and corrected an author list one subagent had wrong; added the related-work section and 18 references; corrected two statements in the report and one in `docs/formal-section.md`; rebuilt `writeup.pdf`. Wrote the 2026-12-08 status and open question 10. No code, config or results file changed.
- **2026-12-05, evening.** GitHub Copilot in VS Code, one agent, no subagents. On Roy's "Start writeup": added the paired per-file tests to `harness.post_freeze` with two tests and reran it (`0049f6a`; only `numbers.txt` grew and `paired_per_file.csv` is new); wrote `docs/writeup.tex`, the whole first draft of the report including its AI-use statement, and built `writeup.pdf`; checked each number in it against `results/slides/numbers.txt`, `results/post_freeze/numbers.txt`, `results/post_kennedy_numbers.txt`, `results/game/numbers.txt`, `m1_check.csv` and `plots/m3_d4_agg.csv`; rendered the pages to check the layout. Wrote "Post-freeze 6", the evening status and open question 9.
- **2026-12-05.** GitHub Copilot in VS Code, one agent, no subagents. On Roy's question of whether a game-solving element could still be added, proposed three options and, on his "both", built two. Read Waugh et al. (2009) first. Wrote `harness/leduc.py` and its 36 tests (`02f7607`), `harness/game_rq3.py` and its 4 tests, and the pre-registered protocol and predictions (`668b820`); ran the 2,850 solves and the report; wrote `docs/formal-section.md` and the 15 tests of `harness/tests/test_formal.py`, after checking the regret formula numerically with a throwaway script. Added `open_spiel` to the requirements. Wrote "Resolved 2026-12-05", "Pre-registered 2026-12-05", the 2026-12-05 status, decisions and results, and open question 8, and updated `CLAUDE.md`, the README and the per-directory notes. Before the pre-registration was committed I had seen the unabstracted game converge, the best-representable numbers at 3 ranks and the rank partitions, and nothing with both players abstracted or with sampled chance.
- **2026-12-03.** GitHub Copilot in VS Code, one agent, no subagents. Audited the project's scope, validity and substance on Roy's request: read the proposal, `results.md`, this log and the course page; ran both test suites; reran five `ctc eval` rows and compared them with `m3_d5.csv`; recomputed the headline aggregates, ran paired per-file tests and an end-to-end leakage test, and compared real compressed sizes with bzip2, all with throwaway scripts (session scratch, not committed); read `memory.rs` and the build path of `reduce.rs`. Wrote the 2026-12-03 status section and open question 7. No code, config or results file changed.
- **2026-11-30.** Claude Code (Claude Opus 5.5), one agent, no subagents. Answered Roy's questions on why the model is built per file rather than shipped pretrained, and how the project relates to game solving (abstraction side, not equilibrium finding; the regret decomposition as the main tie), with suggestions for framing the write-up. Ran both test suites (all pass; Python 455). Then, on Roy's question of what could still be run before the write-up, listed the open follow-ups by cost and value and took an *ad hoc* look at the cached kennedy.xls group files with throwaway scripts in the session scratchpad (not committed). On Roy's "yes", recorded the lifted freeze (`a614a5d`, which also committed the 2026-11-22 notes), then wrote `ctc eval --costs-out` (`Model::top_use`, `EvalOptions::record_costs`) with a Rust test, and `harness.anatomy` with 12 tests (`c2798c1`, `d34dad0`). Ran it to produce the `post_kennedy_*` results, and wrote the 2026-11-30 status, decisions, results and open question 6. The scratch look first suggested that grouping learned "sparse contexts"; the committed breakdown showed that was wrong (the lead is an alias into a row-independent column table), and only the committed numbers are reported. On Roy's "Item 2", wrote the parent merge cost and the drop rule (`blend_predictions`, `ParentMergeCost`, `parent_state`, `drop_mask`, the grid's `drop` flag) with 12 tests, the `post_parent_d5`/`d4` configs (`0635286`), and `harness.post_freeze` with its tests (`74bb70c`); ran both grids and the summary; ran the data-viz palette validator for the figure's colors; wrote the Post-freeze 2 status, decisions and results. On Roy's "Yes" to items 3 and 4: wrote the `post_recall_d5`/`d4` configs (`69e4354`) and the recall and memory sections of `harness.post_freeze` (`34abd73`), ran both grids (D = 4 with my edits stashed, see Decisions) and the summary, and wrote the Post-freeze 3 and 4 status, decisions and results.
- **2026-11-22.** GitHub Copilot in VS Code, one agent, no subagents. Reviewed Roy's Google Slides deck: read the exported text and speaker notes, rendered the PDF export slide by slide, checked every number against `results/slides/numbers.txt`, reran `ctc counts` on book1 and recomputed the slide 7 merge cost with a throwaway script (not committed), and ran both test suites. Wrote the 2026-11-22 status section and open question 5. No code, config, results file or slide changed.
- **2026-11-16.** Claude Code (Claude Fable 5.2), one agent, no subagents. Drafted the 26-slide deck (layout, slide text, speaker-note script) and the two-tab script and study guide, both as private claude.ai artifacts linked under "Status (2026-11-16)". The content follows `docs/presentation-outline.md` and `results/slides/numbers.txt`; the figures are the committed PNGs. Reran `ctc counts` on book1 for the slide 3 example and both test suites. Corrected one sentence of the outline (slide 9) and wrote this section, the status above and open question 4. No code, config or results file changed.
- **2026-11-12 and 13.** Claude Code (Claude Fable 5.2), one agent, no subagents. On Roy's instruction to make the changes and run the recommended experiments: wrote `--mem-static-frozen` in `ctc` with its tests (`1d3c434`); `emd_succ`, memory variants, shared work directories and the scaled hindsight tolerance in the harness, with tests (`ff43b8a`, `c5aa2b2`); the eight `m4_*` configs (`06e0106`); `harness/slides.py` and its tests (`257c27b`). Ran the eight M4 grids and the slide figures. Rewrote `docs/presentation-outline.md` with the content of each slide, wrote `docs/results.md`, and wrote the M4 status, decisions, results and resolved questions here. Read the data-viz guidance and ran its palette validator for the figure colors.
- **2026-11-12.** Claude Code (Claude Fable 5.2), one agent, no subagents. Reviewed the project against the proposal, CLAUDE.md, the course page and the lecture 14 and 15 slides; read the Rust model, reducer, memory and eval modules and the Python distances and clustering; ran both test suites; recomputed the aggregate tables and some per-file tallies from the committed CSVs with throwaway scripts (not committed). Wrote `docs/presentation-outline.md`, the 2026-11-12 status section and open questions 2–4 above, and updated the Deadlines in `CLAUDE.md`. No code, config or results file changed.
- **2026-11-09.** Claude Code (Claude Opus 5.5), one agent, no subagents. Implemented `docs/handoff-2026-11-09.md`: the escape count (`Table::escape`), the memory charge and format v3 (`c611870`); `group:FILE+partial` (`29cd711`); `min_count` in the clustering, `make_groups`, the grid and the plots, and α = 1/256 as the default (`c776ea2`); the CLAUDE.md, `ctc/CLAUDE.md` and `harness/CLAUDE.md` updates (`2de9401`). Added the new tests in `ctc/tests/` and `harness/tests/`. Added the escape count and `partial` to `harness/reference_model.py` from the spec's formula, but having read the Rust, so for those two the independent check is the hand-worked exact fractions rather than separate authorship. Ran the three grids and plots, checked them against the brief's §6, and wrote the M3 rerun section above. Also read the data-viz guidance for the small plot change.
- **2026-11-08, evening.** GitHub Copilot in VS Code (Claude), one agent, no subagents. Reviewed the M2 commits (`deef07c`–`bf61a01`) against CLAUDE.md and the papers, checking the merge-cost algebra, the tree-metric EMD closed form, the KL k-means and agglomeration arguments by hand, and cross-process determinism under two `PYTHONHASHSEED`s; fixed the two small issues found (`9ea23de`). Wrote `harness/grid.py`, `harness/plot.py`, `harness/tests/test_grid.py` and the four configs; ran the D = 5 grid and plots; reproduced the kennedy.xls result from scratch; wrote the M3 results, RQ summary, decisions and open questions above.
- **2026-11-08.** Claude Code (Claude Opus 5.5), one agent, no subagents. Built M2: `ctc/src/memory.rs`, the top-order modes in `model.rs`, `reduce.rs` (every baseline, `group:FILE`, `+grow`, hindsight loss), `eval` and the v2 file format; `harness/distances.py`, `clustering.py`, `make_groups.py`, `calibrate.py`; the reduction support in `reference_model.py`; the new Rust and Python tests; and this log's entries. Read Brown et al. 2015, Johanson et al. 2013, Ganzfried & Sandholm 2014, Bartlett et al. 2010 and Dhillon et al. 2003 before implementing. Updated the CLI list in `CLAUDE.md` and the `README.md` and per-directory notes.
- **2026-11-02, evening.** Claude Code (Claude Opus 5.5), one agent, no subagents. Wrote the root `README.md` (project summary, repository outline, quick start; every command in it was run first), plus agent notes in `ctc/CLAUDE.md`, `harness/CLAUDE.md`, `results/CLAUDE.md` and `docs/CLAUDE.md`, and this log entry. No code changed.
- **2026-11-02, afternoon.** GitHub Copilot in VS Code (Claude), one agent, no subagents. Reviewed the morning's three open questions against `results/m1_check.csv` and the Rust source, explained why each mattered, and, on Roy's go-ahead, implemented the resolutions: `model::floored` and the floored `eval`/`ideal_bits`, the rounding quantizer and its invariant test, the two-sided size check, the reference model's `blend`/`distribution` split with new hand-worked fractions, the D = 4 rows in `m1_check`, the CLAUDE.md Model/Evaluation/M3 edits, the `CLAUDE.md` rename, and this log entry. Also, in the morning, revised `CLAUDE.md` after reading the Johanson 2013, Ganzfried & Sandholm 2014, Brown et al. 2015 and Bartlett et al. 2010 papers and Mahoney's DCE (corpus file counts, `ptt5` = `pic`, class-tree metric, grouped-context back-off, α knob and calibration for the adaptive cost, k-means seeding without smoothing, `+grow`, memory floor, scale notes, references).
- **2026-11-02, morning.** Claude Code (Claude Opus 5.5) built M1 with two Claude Opus subagents.
  - **Lead agent:** wrote the Rust crate `ctc/` (model, coder, eval, codec, counts, CLI, build script, unit and integration tests), `harness/m1_check.py` and this log. It also updated the CLI list in `claude.md`.
  - **Subagent 1:** wrote `scripts/get_data.sh`, `scripts/data_manifest.sha256`, `harness/corpus.py`, `harness/counts.py`, `harness/tests/test_counts.py` and `harness/requirements.txt`.
  - **Subagent 2:** wrote `harness/reference_model.py` and `harness/tests/test_reference_model.py`, working only from the spec without reading the Rust source, as an independent check.
  - The lead agent reviewed both subagents' files before committing them.
