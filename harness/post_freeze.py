"""Figures and numbers for the post-freeze follow-ups (2026-11-30 on).

Usage: .venv/bin/python -m harness.post_freeze [--out results/post_freeze]

Reads committed CSVs in results/ only, like harness.slides, and writes each
figure, the table behind it, and numbers.txt (every number the docs quote,
with the results file and commit) into results/post_freeze/. These results
came after the Nov 13 freeze and are labelled post-freeze wherever cited.

Item 2, the merge cost measured against the parent: `post_parent_d5.csv` and
`post_parent_d4.csv`. Grouping by that cost, with and without the drop rule,
against the headline grouping (agglomerative, hindsight cost, L = 1) and
pruning, all from one commit.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from harness import slides as S
from harness.slides import AQUA, AXIS, BLUE, ORANGE, VIOLET, plt

HINDSIGHT = "agglomerative/hindsight L=1"
PARENT = "agglomerative/parent L=1"
DROP = PARENT + " +drop"
GROW = PARENT + " +grow"
GROUPINGS = ((HINDSIGHT, "merge cost in hindsight (the headline grouping)", BLUE, "o"),
             (PARENT, "merge cost against the parent", VIOLET, "s"),
             (DROP, "against the parent, groups may fall back to it", AQUA, "D"))


def gap_to(prune: pd.DataFrame, t: pd.DataFrame) -> np.ndarray:
    """bpb minus pruning's bpb at the same memory (linear in memory), NaN outside pruning's range."""
    p = prune.sort_values("mem_mb")
    inside = (t["mem_mb"] >= p["mem_mb"].min()) & (t["mem_mb"] <= p["mem_mb"].max())
    at = np.interp(t["mem_mb"], p["mem_mb"], p["heldout_bpb"])
    return np.where(inside, t["heldout_bpb"] - at, np.nan)


def _fmt_point(r) -> str:
    k = "no-gain stop" if pd.isna(r.point) else f"k={r.point} n_distinct"
    return f"{r.heldout_bpb:.3f} at {r.mem_mb:.2f} MB ({k}, {int(r.n_groups):,} tables)"


def reproduction(order: int) -> str:
    """Do the rerun baseline and hindsight rows equal the frozen grids' rows?"""
    new = S.raw(f"post_parent_d{order}")
    old = pd.concat([S.raw(f"m3_d{order}"), S.raw(f"m4_fine_d{order}")])
    key = ["file", "method", "distance", "clustering", "bucket_L", "k"]
    for df in (new, old):
        for c in ("distance", "clustering"):
            df[c] = df[c].astype(object).fillna("")
    old = old.drop_duplicates(key)
    pick = new["clustering"].eq("") | new["distance"].eq("hindsight")
    m = new[pick].merge(old[key + ["heldout_bpb", "memory_bytes"]], on=key, suffixes=("", "_old"))
    same = (m["heldout_bpb"] == m["heldout_bpb_old"]) & (m["memory_bytes"] == m["memory_bytes_old"])
    return (f"D={order}: {int(same.sum())} of {len(m)} rerun rows (baselines and the hindsight grouping) that "
            f"the frozen grids also have are identical in heldout_bpb and memory_bytes "
            f"({int(pick.sum()) - len(m)} rerun rows have no frozen counterpart) "
            f"{S.src(f'post_parent_d{order}', f'm3_d{order}', f'm4_fine_d{order}')}")


def parent_numbers(N: S.Numbers) -> None:
    for order in (5, 4):
        name = f"post_parent_d{order}"
        s = S.summary(name)
        N.section(f"Item 2, D={order}: the merge cost against the parent {S.src(name)}")
        for kind in ("text", "binary"):
            prune = S.line(s, kind, "prune-greedy")
            none, frozen = S.point(s, kind, "none"), S.point(s, kind, "none-frozen")
            depth = S.point(s, kind, "depth", str(order - 1))
            pb = S.best(s, kind, "prune-greedy")
            N.add(f"{kind}: none {none.heldout_bpb:.3f} at {none.mem_mb:.2f} MB; none-frozen {frozen.heldout_bpb:.3f} at "
                  f"{frozen.mem_mb:.2f}; depth:{order - 1} {depth.heldout_bpb:.3f} at {depth.mem_mb:.2f}; prune-greedy best "
                  f"{pb.heldout_bpb:.3f} at {pb.mem_mb:.2f}, curve "
                  + ", ".join(f"{r.heldout_bpb:.3f}@{r.mem_mb:.2f}" for r in prune.itertuples()))
            for series, _, _, _ in GROUPINGS:
                t = S.line(s, kind, series).copy()
                t["gap"] = gap_to(prune, t)
                b = t.loc[t["heldout_bpb"].idxmin()]
                within = t.dropna(subset=["gap"])
                g = within.loc[within["gap"].idxmin()] if len(within) else None
                N.add(f"{kind} {series}: best {_fmt_point(b)}"
                      + (f"; gap to pruning at equal memory there {b.gap:+.3f}" if not np.isnan(b.gap) else "")
                      + (f"; smallest gap {g.gap:+.3f} at {g.mem_mb:.2f} MB" if g is not None else "")
                      + (f"; at k=0.5 n_distinct {S.point(s, kind, series, '0.5').heldout_bpb:.3f} at "
                         f"{S.point(s, kind, series, '0.5').mem_mb:.2f} MB"))
            # Parent against hindsight, same k.
            h = S.line(s, kind, HINDSIGHT).set_index("point")
            p = S.line(s, kind, PARENT).set_index("point")
            both = h.index.intersection(p.index)
            d = p.loc[both, "heldout_bpb"] - h.loc[both, "heldout_bpb"]
            N.add(f"{kind}: parent minus hindsight cost at the same k (13 sizes): {d.min():+.4f} to {d.max():+.4f}, "
                  f"at k=0.5 n_distinct {d['0.5']:+.4f}")
            dr = S.line(s, kind, DROP)
            most, low = dr.loc[dr["n_groups"].idxmax()], dr.iloc[0]
            N.add(f"{kind}: with the drop rule, the point with the most tables (fewest merges) is "
                  f"{_fmt_point(most)}; the lowest-memory point {_fmt_point(low)}")
        # RQ3: the no-gain stop with +grow against none, file by file.
        f = S.files(name)
        nn = f[f["series"] == "none"].set_index("file")["heldout_bpb"]
        gr = f[f["series"] == GROW].set_index("file")["heldout_bpb"]
        wins = sorted((gr < nn).pipe(lambda w: w[w]).index)
        agg = {k: (S.point(s, k, GROW).heldout_bpb, S.point(s, k, "none").heldout_bpb) for k in ("text", "binary")}
        N.add(f"RQ3, no-gain stop with +grow: beats none on {len(wins)} of {len(nn)} files ({', '.join(wins)}); "
              f"text {agg['text'][0]:.3f} against {agg['text'][1]:.3f}, binary {agg['binary'][0]:.3f} against "
              f"{agg['binary'][1]:.3f}")
        # The frozen RQ3 result, for reference: adaptive cost, alpha = 1/256, L = 0.
        old = S.files(f"m3_d{order}")
        on = old[old["series"] == "none"].set_index("file")["heldout_bpb"]
        og = old[old["series"] == S.NO_GAIN].set_index("file")["heldout_bpb"]
        N.add(f"for reference, the frozen RQ3 method ({S.NO_GAIN}) beats none on {int((og < on).sum())} of {len(on)} "
              f"files {S.src(f'm3_d{order}')}")
        N.add(reproduction(order))


def fig_parent(out: Path, N: S.Numbers) -> None:
    """Text, both orders: the parent cost, with and without dropping, against the headline grouping and pruning."""
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.8))
    rows = []
    for ax, order, ylim, xlim in ((axes[0], 5, (2.035, 2.20), (11.3, 17.2)),
                                  (axes[1], 4, (2.06, 2.33), (4.0, 8.4))):
        name = f"post_parent_d{order}"
        s = S.summary(name)
        none, depth = S.point(s, "text", "none"), S.point(s, "text", "depth", str(order - 1))
        ax.axhline(none["heldout_bpb"], color=AXIS, lw=1.2, zorder=1)
        S.label(ax, xlim[1], none["heldout_bpb"], f"unbounded model, {none['mem_mb']:.1f} MB", dx=-4,
                dy=8 if order == 5 else -9, ha="right")
        for series, label, color, marker in GROUPINGS:
            # In sweep order: with the drop rule, memory does not rise steadily with k.
            t = S.line(s, "text", series).sort_values("n_groups")
            S.curve(ax, t, color, label, marker=marker)
            rows.append(t.assign(order=order))
        prune = S.line(s, "text", "prune-greedy")
        S.curve(ax, prune, ORANGE, "pruning (greedy, by bits lost)", marker="^")
        rows.append(prune.assign(order=order))
        S.ref(ax, depth["mem_mb"], depth["heldout_bpb"], f"depth limit {order - 1}", dx=9,
              dy=-16 if order == 5 else 0)
        rows.append(depth.to_frame().T.assign(order=order))
        ax.set_xlim(*xlim)
        ax.set_ylim(*ylim)
        ax.set_title(f"D = {order}" + ("  (primary)" if order == 5 else "  (secondary)"))
        ax.set_xlabel("modeled memory, 18 text files (MB)")
    axes[0].set_ylabel("held-out bits per byte")
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="lower center", ncol=2, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    cols = ["order", "series", "point", "n_groups", "mem_mb", "heldout_bpb"]
    S.save(fig, out, "parent_text", pd.concat(rows)[cols])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=S.RESULTS / "post_freeze")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    S.style()
    N = S.Numbers()
    parent_numbers(N)
    fig_parent(args.out, N)
    text = N.render().replace("Numbers quoted in docs/presentation-outline.md, written by harness.slides.",
                              "Post-freeze numbers (2026-11-30 on), written by harness.post_freeze.")
    (args.out / "numbers.txt").write_text(text)
    print(f"post_freeze: wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
