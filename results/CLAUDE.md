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
| `m4_mem_d5.csv`, `m4_mem_d4.csv` | the same, at commit `70fe5c1cd666` | Memory-model sensitivity (6,500 and 6,375 rows): every row once per `mem_variant` (`default`, `ctx4`, `ctx16`, `map1.23`, `static`). Bits are identical across variants; only the memory columns differ. `static` is the symmetric layout (`--mem-static-frozen`) |
| `m4_kennedy.csv` | the same, at `70fe5c1cd666` | kennedy.xls only, D = 5 and D = 4 in one file (225 rows): a fine k sweep of agglomerative grouping at L = 1 and L = 0, k-means in the same buckets, the pre-pass at L = 0, 1, 2, and finer baselines |
| `m4_fine_d5.csv`, `m4_fine_d4.csv` | the same, at `70fe5c1cd666` | The k range M3 skipped, from n_distinct/2 up to the pre-pass, and the pre-pass at L = 0, 1, 2 (575 rows each). `k_frac` is of the flat n_distinct, so it can exceed 1 at L = 1 |
| `m4_dist_d5.csv`, `m4_dist_d4.csv` | the same, at `70fe5c1cd666` | k-means with `emd_succ`, 3 seeds (450 rows); at D = 4 also byte-order EMD, L1 and L2, one seed (900 rows) |
| `m4_enwik7.csv` | the same, at commit `c5aa2b215560` | The first 10^7 bytes of enwik8 at D = 5 and D = 4 (73 rows): baselines, the pre-pass and agglomerative grouping, with and without `+partial`. One run; an earlier partial file from `70fe5c1` was deleted, not appended to |
| `post_kennedy_fields.csv`, `post_kennedy_columns.csv`, `post_kennedy_sweep.csv`, `post_kennedy_numbers.txt` | `.venv/bin/python -m harness.anatomy` | **Post-freeze** (2026-11-30). Where grouping's lead on kennedy.xls comes from, at D = 5 and D = 4: second-half bits by record and field per method (each method's best point in `m4_kennedy.csv`, reproduced exactly); the column byte split by whether its context was seen in the first half; the table that serves those contexts at every k of the agglomerative sweep; the quoted numbers |
| `post_parent_d5.csv`, `post_parent_d4.csv` | `.venv/bin/python -m harness.grid configs/NAME.toml` | **Post-freeze** (2026-11-30), at commit `06352864a6a0` (1,425 rows each). The merge cost measured against the parent (`agglomerative/parent L=1`), with and without the drop rule (`group+drop`), its no-gain stop and `+grow`; the headline grouping (`agglomerative/hindsight L=1`) and the baselines rerun in the same commit, identical to the frozen rows |
| `post_recall_d5.csv`, `post_recall_d4.csv` | `.venv/bin/python -m harness.grid configs/NAME.toml` | **Post-freeze** (2026-11-30), at commit `69e4354c86d4` (2,550 rows each). The recall sweep: the pre-pass, the headline grouping and the parent-cost drop variant at L = 0, 1, 2, with the baselines; every row an earlier grid also has is identical to it |
| `post_freeze/*.png`, `post_freeze/*.csv`, `post_freeze/numbers.txt` | `.venv/bin/python -m harness.post_freeze` | **Post-freeze** figures, the table behind each, and every quoted number with its results file and commit |
| `game_rq3.csv` | `.venv/bin/python -m harness.game_rq3 run` | **Post-freeze** (2026-12-05), commit `668b8209ced3`: 2,850 CFR+ solves of Leduc hold'em at 3 and 8 ranks, one row each. `kind` is `true` (true chance, 8,000 iterations), `sampled` (T sampled deals, 20 seeds, 2,000 iterations) or `check` (T = 1,000 rerun with 4,000). `br_p0` and `br_p1` are exact best-response values in the full game, in chips; `eps_p0` and `eps_p1` each seat's exploitability; `exploitability` their mean. The protocol was committed with the code, before the run |
| `game/numbers.txt`, `game/*.png`, `game/*.csv` | `.venv/bin/python -m harness.game_rq3 report` | **Post-freeze** numbers and figures for the game-side check, in mb/h (1 chip = 500), from `game_rq3.csv` only. `waugh_table1.csv` sets the 3-rank results beside Waugh et al.'s (2009) Table 1 |
| `slides/*.png`, `slides/*.csv`, `slides/numbers.txt` | `.venv/bin/python -m harness.slides` | The talk's figures, the table behind each, and every number `docs/presentation-outline.md` and `docs/results.md` quote, with the results file and commit it came from. Derived from the CSVs above; rerun it after any of them changes |

From M3, the grid writes `results/NAME.csv` for `configs/NAME.toml`, and `harness.plot` writes its plots next to it. `harness.plot` reads one order and one memory variant per file, so it was not run on the `m4_*` files; `harness.slides` draws those. The grid's columns, including the `mem_*` memory-model constants, are listed under "Evaluation protocol" in the root CLAUDE.md.

## Rules

- **Never edit a result file by hand.** To change a number, fix the code, commit, and rerun the script. Don't patch or merge rows by hand, and don't append rows from a different commit to an existing file.
- **Commit the results file alongside the progress-log entry that cites it,** and leave the code that produced it in an earlier commit. Each row's `git_rev` must be that earlier commit, never `-dirty`.
- **A file that predates a model or protocol change is stale.** Say so wherever it is cited, as `docs/progress.md` does for `m1_enwik7_check.txt`, or regenerate it.
- **Averages** are over the 24 distinct files (leave out `ptt5`, which equals `pic`), with text and binary reported separately. Seed-dependent methods keep one row per seed.
- **When citing a number** in `docs/`, link the file and give the commit.
