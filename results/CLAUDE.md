# results/ — committed result files

Every file here was produced by a committed script on a clean tree, and it records the commit that produced it. "Never report a number that committed code didn't produce" (root CLAUDE.md) applies to everything in this directory.

## Files

| File | Produced by | Contents |
|---|---|---|
| `m1_check.csv` | `.venv/bin/python -m harness.m1_check` | 275 rows at commit `f0b22e8df2f9`: 25 files × (D = 5: `none`, `depth:0..4`; D = 4: `none`, `depth:0..3`), split 0.5, seed 0. Each row has the round trip and size checks plus `heldout_bpb` |
| `m2_calibration.csv` | `.venv/bin/python -m harness.calibrate` | Per-pair comparison at commit `73ee2b531ff1`: the adaptive merge cost (α = 1/2, 1/16, 1/256) and hindsight cost against the exact Witten–Bell change in prefix bits, for 3 files × D ∈ {4, 5} × 2 strata |
| `m2_calibration_summary.csv` | same script | Spearman correlation and sign agreement per stratum, file, order and cost |
| `m1_enwik7_check.txt` | `/usr/bin/time -l ctc/target/release/ctc check data/enwik8/enwik7 --order 5 --json` | Timing and peak memory for enwik7, at commit `15ab783cf691`. That commit predates the floored model, so the bit counts are stale. The timing still holds |
| `m3_d5.csv`, `m3_d4.csv`, `m3_d5_dist.csv` | `.venv/bin/python -m harness.grid configs/NAME.toml` | The M3 grids with the escape-count blend and the `+partial` control, at commit `2de940178142` (4,250, 4,225 and 600 rows) |
| `m3_d5_wb.csv`, `m3_d4_wb.csv` | the same, at commit `af0e620e` | The first M3 grids, with stock Witten–Bell in shared tables. Kept for the before/after; stale for grouping, `random:` and `hash:` rows |

From M3, the grid writes `results/NAME.csv` for `configs/NAME.toml`, and `harness.plot` writes its plots next to it. The grid's columns, including the `mem_*` memory-model constants, are listed under "Evaluation protocol" in the root CLAUDE.md.

## Rules

- **Never edit a result file by hand.** To change a number, fix the code, commit, and rerun the script. Don't patch or merge rows by hand, and don't append rows from a different commit to an existing file.
- **Commit the results file alongside the progress-log entry that cites it,** and leave the code that produced it in an earlier commit. Each row's `git_rev` must be that earlier commit, never `-dirty`.
- **A file that predates a model or protocol change is stale.** Say so wherever it is cited, as `docs/progress.md` does for `m1_enwik7_check.txt`, or regenerate it.
- **Averages** are over the 24 distinct files (leave out `ptt5`, which equals `pic`), with text and binary reported separately. Seed-dependent methods keep one row per seed.
- **When citing a number** in `docs/`, link the file and give the commit.
