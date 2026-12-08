# docs/ — proposal, progress log, results write-up

| File | Status |
|---|---|
| `proposal.tex` | The approved proposal (Oct 9, 2026). Treat it as read-only: it is the record of what was proposed. Plan changes go in the root `CLAUDE.md` and `progress.md` |
| `progress.md` | The running log. Read it at the start of every session and update it at the end (root CLAUDE.md) |
| `results.md` | One paragraph per research question, written 2026-11-13 at the results freeze. Its numbers are in `results/slides/numbers.txt` |
| `writeup.tex`, `writeup.pdf` | The final report, due Dec 10: a full draft in the third person (no "I"), awaiting Roy's pass (`progress.md`, open questions 9 and 10). Build with `cd docs && latexmk -pdf writeup.tex`. Every result in it must be in a committed results file; its Appendix A says which. Its 43 references were each checked against a primary page on 2026-12-08: before adding one, open its publisher, arXiv or proceedings page and cite only what that page supports. Figures are included from `results/` by relative path |
| `formal-section.md` | Written 2026-12-05 for the write-up: coding as a zero-sum game against nature, and the decomposition of an abstraction's cost. Its statements are checked in `harness/tests/test_formal.py`; change the two together |
| `presentation-outline.md` | The Nov 23 talk, slide by slide: the title, the text for the slide, the figure in `results/slides/`, and what to say. Its numbers are in `results/slides/numbers.txt`; the few that are not say where they come from |

The draft deck and the script with background notes are not files here: they are private claude.ai artifacts, linked at the top of `presentation-outline.md` and under "Status (2026-11-16)" in `progress.md`. To change one, read it through its link and update it in place; don't create a second copy.

## Keeping `progress.md`

The root CLAUDE.md sets its sections. In practice:

- **Open questions for Roy go at the top,** batched, and nothing blocks on them. Each question says what it blocks, gives a recommendation, and says which default is in force meanwhile.
- **When Roy answers,** move the question to a dated "Resolved" section with the answer, the reason, and the commits that implemented it. Don't delete it.
- **Status** says which milestone is done and what comes next, with absolute dates.
- **Decisions** each come with their reason. Update a decision in place when it changes, and say when and why.
- **Results** link the CSV in `results/` and give its commit. Flag anything stale.
- **The AI-use log** gets one entry per session: the date, the tool and model, whether subagents were used, and what was built or changed. The course allows AI tools only if their use is declared, so this log is required.

## Writing `results.md` (M5)

- Every number must come from a committed CSV in `results/`; cite the file and the commit.
- Report text and binary files separately, and average over the 24 distinct files.
- Results for D = 5 (primary) and D = 4 (secondary) both go in.
- Name the game-abstraction idea behind each method, as the instructors asked.
- Say where the lossless pre-pass is lossless only on data seen so far.
- State whether hindsight loss and `heldout_bpb` rank the methods the same way.
