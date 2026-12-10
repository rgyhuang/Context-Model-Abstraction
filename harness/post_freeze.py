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

Item 3, the recall sweep: `post_recall_d5.csv` and `post_recall_d4.csv`. The
headline grouping and the item-2 drop variant at bucket levels L = 0, 1, 2,
with the pre-pass at each level.

Item 4, where the memory goes: orders below D, order-D context keys and
order-D count tables, for each method's reported point (from the item-2 grids,
which hold every method in one commit).

Every rerun row that an earlier grid also has must be identical to it
(`reproduction`).

Paired per-file tests (added 2026-12-05 for the write-up): the same
equal-memory comparison with pruning, one file at a time, with a sign test
and a Wilcoxon signed-rank test over the files. The aggregates above are
total bits over total bytes, so three large files carry half the weight;
this shows whether a conclusion depends on that.

Two checks from the code audit (added 2026-12-10 for the write-up): the rank
correlations of harness.slides between hindsight loss and held-out excess,
recomputed without the +grow series, and the number of tables k-means built
against the k it was asked for. Points that the final review asked to quote
(`review_numbers`).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from harness import plot as P
from harness import slides as S
from harness.slides import AQUA, AXIS, BLUE, INK, INK2, MUTED, ORANGE, SURFACE, VIOLET, plt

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


def reproduction(new_name: str, old_names: list[str], what: str) -> str:
    """Are the rows of ``new_name`` that the older grids also have identical to them?"""
    new = S.raw(new_name)
    old = pd.concat([S.raw(n) for n in old_names])
    key = ["file", "method", "distance", "clustering", "bucket_L", "k"]
    for df in (new, old):
        for c in ("distance", "clustering"):
            df[c] = df[c].astype(object).fillna("")
    old = old.drop_duplicates(key)
    m = new.merge(old[key + ["heldout_bpb", "memory_bytes"]], on=key, suffixes=("", "_old"))
    same = (m["heldout_bpb"] == m["heldout_bpb_old"]) & (m["memory_bytes"] == m["memory_bytes_old"])
    return (f"{new_name}: {int(same.sum())} of {len(m)} rows ({what}) that the earlier grids also have are "
            f"identical in heldout_bpb and memory_bytes; {len(new) - len(m)} rows are new "
            f"{S.src(new_name, *old_names)}")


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
        N.add(reproduction(name, [f"m3_d{order}", f"m4_fine_d{order}"], "baselines and the hindsight grouping"))


def fig_parent(out: Path) -> None:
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


# ---------- item 3: recall ----------

RECALL_BLUES = ("#86b6ef", BLUE, "#174e94")  # light to dark: L = 0, 1, 2


def recall_numbers(N: S.Numbers) -> None:
    for order in (5, 4):
        name = f"post_recall_d{order}"
        s = S.summary(name)
        N.section(f"Item 3, D={order}: bucket level L = 0, 1, 2 {S.src(name)}")
        for kind in ("text", "binary"):
            prune = S.line(s, kind, "prune-greedy")
            pb, depth = S.best(s, kind, "prune-greedy"), S.point(s, kind, "depth", str(order - 1))
            N.add(f"{kind}: prune-greedy best {pb.heldout_bpb:.3f} at {pb.mem_mb:.2f} MB; depth:{order - 1} "
                  f"{depth.heldout_bpb:.3f} at {depth.mem_mb:.2f}")
            pre = s[(s["kind"] == kind) & (s["series"] == "lossless")].sort_values("bucket_L")
            N.add(f"{kind}: pre-pass alone " + "; ".join(
                f"L={int(r.bucket_L)} {r.heldout_bpb:.3f} at {r.mem_mb:.2f} MB ({int(r.n_groups):,} tables)"
                for r in pre.itertuples()))
            for L in (0, 1, 2):
                for series in (f"agglomerative/hindsight L={L}", f"agglomerative/parent L={L} +drop"):
                    t = S.line(s, kind, series).copy()
                    t["gap"] = gap_to(prune, t)
                    b = t.loc[t["heldout_bpb"].idxmin()]
                    floor = t.loc[t["n_groups"].idxmin()]
                    N.add(f"{kind} {series}: best {_fmt_point(b)}"
                          + (f", gap to pruning there {b.gap:+.3f}" if not np.isnan(b.gap) else ", outside pruning's range")
                          + (f"; at k=0.5 n_distinct {S.point(s, kind, series, '0.5').heldout_bpb:.3f} at "
                             f"{S.point(s, kind, series, '0.5').mem_mb:.2f} MB")
                          + f"; fewest tables {_fmt_point(floor)}")
            for series in ("agglomerative/hindsight", "agglomerative/parent"):
                curves = {L: S.line(s, kind, f"{series} L={L}" + (" +drop" if "parent" in series else ""))
                          .sort_values("n_groups") for L in (0, 1, 2)}
                rises = {L: float(np.diff(c["heldout_bpb"]).max()) for L, c in curves.items()}
                N.add(f"{kind} {series}{' +drop' if 'parent' in series else ''}: largest rise in bpb from one size to "
                      f"the next larger number of tables: " + ", ".join(f"L={L} {v:+.4f}" for L, v in rises.items())
                      + " (<= 0: more tables never hurt)")
        N.add(reproduction(name, [f"m3_d{order}", f"m4_fine_d{order}", f"post_parent_d{order}"],
                           "baselines, the pre-pass, the hindsight grouping at L = 0 and 1, the drop variant at L = 1"))


def fig_recall(out: Path) -> None:
    """Text, both orders: the headline grouping at L = 0, 1, 2 against pruning."""
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.8))
    rows = []
    for ax, order, ylim, xlim in ((axes[0], 5, (2.035, 2.20), (11.3, 18.2)),
                                  (axes[1], 4, (2.06, 2.33), (3.0, 9.4))):
        s = S.summary(f"post_recall_d{order}")
        none, depth = S.point(s, "text", "none"), S.point(s, "text", "depth", str(order - 1))
        ax.axhline(none["heldout_bpb"], color=AXIS, lw=1.2, zorder=1)
        S.label(ax, xlim[1], none["heldout_bpb"], f"unbounded model, {none['mem_mb']:.1f} MB", dx=-4,
                dy=-9, ha="right")
        for L, color in zip((0, 1, 2), RECALL_BLUES):
            t = S.line(s, "text", f"agglomerative/hindsight L={L}").sort_values("n_groups")
            label = {0: "no buckets (L = 0)", 1: "same last byte (L = 1, the headline)",
                     2: "same last two bytes (L = 2)"}[L]
            S.curve(ax, t, color, "grouping, " + label, marker="o")
            rows.append(t.assign(order=order))
        t = S.line(s, "text", "agglomerative/parent L=2 +drop").sort_values("n_groups")
        S.curve(ax, t, AQUA, "against the parent, may fall back to it, L = 2", marker="D")
        rows.append(t.assign(order=order))
        prune = S.line(s, "text", "prune-greedy")
        S.curve(ax, prune, ORANGE, "pruning (greedy, by bits lost)", marker="^")
        rows.append(prune.assign(order=order))
        if order == 5:
            S.ref(ax, depth["mem_mb"], depth["heldout_bpb"], f"depth limit {order - 1}", dx=9, dy=9)
        else:
            S.ref(ax, depth["mem_mb"], depth["heldout_bpb"], f"depth limit {order - 1}", dx=-9, ha="right")
        rows.append(depth.to_frame().T.assign(order=order))
        ax.set_xlim(*xlim)
        ax.set_ylim(*ylim)
        ax.set_title(f"D = {order}" + ("  (primary)" if order == 5 else "  (secondary)"))
        ax.set_xlabel("modeled memory, 18 text files (MB)")
    axes[0].set_ylabel("held-out bits per byte")
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="lower center", ncol=3, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    cols = ["order", "series", "point", "n_groups", "mem_mb", "heldout_bpb"]
    S.save(fig, out, "recall_text", pd.concat(rows)[cols])


# ---------- item 4: where the memory goes ----------

PARTS = (("memory_lower_bytes", "orders below D (the same for every method)", AXIS, INK),
         ("memory_top_ctx_bytes", "order-D context keys", MUTED, INK),
         ("memory_top_table_bytes", "order-D count tables", INK2, SURFACE))


def breakdown(order: int, kind: str) -> pd.DataFrame:
    """Memory by part for each method's reported point, summed over the kind's files."""
    name = f"post_parent_d{order}"
    s = S.summary(name)
    df = P.prepare(S.raw(name))
    df = df[df["kind"] == kind]
    picks = [("unbounded model (none)", "none", None),
             ("frozen full model (none-frozen)", "none-frozen", None),
             ("depth limit D−1", "depth", str(order - 1)),
             ("pruning, best point", "prune-greedy", S.best(s, kind, "prune-greedy").point),
             ("grouping, k = n_distinct/2", HINDSIGHT, "0.5"),
             ("grouping, best point", HINDSIGHT, S.best(s, kind, HINDSIGHT).point),
             ("against the parent + drop, best point", DROP, S.best(s, kind, DROP).point)]
    out = []
    for label, series, point in picks:
        r = df[df["series"] == series]
        if point is not None:
            r = r[r["point"] == point]
        if r["file"].nunique() != len(r):
            raise ValueError(f"{label}: {len(r)} rows for {r['file'].nunique()} files")
        sums = r[["memory_bytes", *(c for c, *_ in PARTS)]].sum()
        if sums["memory_bytes"] != sum(sums[c] for c, *_ in PARTS):
            raise ValueError(f"{label}: the parts do not add up to memory_bytes")
        bits, sbytes = r["suffix_bits"].sum(), (r["n_bytes"] - np.floor(r["n_bytes"] * 0.5)).sum()
        out.append({"order": order, "kind": kind, "method": label, "series": series, "point": point,
                    "n_groups": int(r["n_groups"].sum()), "heldout_bpb": bits / sbytes,
                    **{c: sums[c] / S.MB for c in ("memory_bytes", *(c for c, *_ in PARTS))}})
    return pd.DataFrame(out)


def breakdown_numbers(N: S.Numbers) -> pd.DataFrame:
    tables = []
    for order in (5, 4):
        N.section(f"Item 4, D={order}: where the memory goes {S.src(f'post_parent_d{order}')}")
        for kind in ("text", "binary"):
            t = breakdown(order, kind)
            tables.append(t)
            for r in t.itertuples():
                N.add(f"{kind} {r.method}: {r.memory_bytes:.2f} MB = below D {r.memory_lower_bytes:.2f} "
                      f"({100 * r.memory_lower_bytes / r.memory_bytes:.0f}%) + keys {r.memory_top_ctx_bytes:.2f} "
                      f"({100 * r.memory_top_ctx_bytes / r.memory_bytes:.0f}%) + tables {r.memory_top_table_bytes:.2f} "
                      f"({100 * r.memory_top_table_bytes / r.memory_bytes:.0f}%); {r.n_groups:,} order-D tables; "
                      f"bpb {r.heldout_bpb:.3f}")
    return pd.concat(tables)


def fig_breakdown(out: Path, table: pd.DataFrame) -> None:
    """Text, both orders: stacked bars of each method's memory by part."""
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.4), sharey=True)
    for ax, order in zip(axes, (5, 4)):
        t = table[(table["order"] == order) & (table["kind"] == "text")].iloc[::-1]
        y = np.arange(len(t))
        left = np.zeros(len(t))
        for col, name, color, ink in PARTS:
            v = t[col].to_numpy()
            ax.barh(y, v, left=left, height=0.62, color=color, edgecolor=SURFACE, linewidth=2, label=name, zorder=3)
            for yy, lft, val in zip(y, left, v):
                if val > 1.6:
                    ax.text(lft + val / 2, yy, f"{val:.1f}", ha="center", va="center", color=ink, fontsize=11)
            left += v
        for yy, tot, bpb in zip(y, t["memory_bytes"], t["heldout_bpb"]):
            ax.text(tot, yy, f"  {tot:.1f} MB · {bpb:.3f} bpb", ha="left", va="center", color=INK2, fontsize=11)
        ax.set_yticks(y)
        ax.set_yticklabels(t["method"], color=INK)
        ax.set_xlim(0, t["memory_bytes"].max() * 1.45)
        ax.grid(axis="y", visible=False)
        ax.set_title(f"D = {order}" + ("  (primary)" if order == 5 else "  (secondary)"))
        ax.set_xlabel("modeled memory, 18 text files (MB)")
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="lower center", ncol=3, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    S.save(fig, out, "memory_breakdown_text", table)


def paired_gaps(files: pd.DataFrame, series: str, point: str, baseline: str = "prune-greedy") -> pd.DataFrame:
    """Per file: this point's bpb minus the baseline's at the same modeled memory.

    The baseline's curve is linear in memory between its points and flat
    beyond its ends; ``outside`` marks the files where that happens.
    """
    rows = []
    for name, f in files.groupby("file", sort=True):
        g = f[(f["series"] == series) & (f["point"] == point)]
        b = f[f["series"] == baseline].sort_values("memory_bytes")
        if len(g) != 1 or b.empty:
            raise ValueError(f"{series!r} at {point!r} on {name}: {len(g)} rows, {len(b)} baseline points")
        mem, bpb = float(g["memory_bytes"].iloc[0]), float(g["heldout_bpb"].iloc[0])
        at = float(np.interp(mem, b["memory_bytes"], b["heldout_bpb"]))
        rows.append({"file": name, "kind": g["kind"].iloc[0], "gap": bpb - at,
                     "outside": not b["memory_bytes"].min() <= mem <= b["memory_bytes"].max()})
    return pd.DataFrame(rows)


def paired_summary(gap: np.ndarray) -> dict:
    """How many files are behind (gap > 0), and two-sided sign and Wilcoxon signed-rank tests."""
    gap = np.asarray(gap, dtype=float)
    behind, ahead = int((gap > 0).sum()), int((gap < 0).sum())
    sign_p = float(stats.binomtest(behind, behind + ahead, 0.5).pvalue) if behind + ahead else float("nan")
    wilcoxon_p = float(stats.wilcoxon(gap).pvalue) if np.any(gap != 0) else float("nan")
    return {"n": int(gap.size), "behind": behind, "mean": float(gap.mean()), "median": float(np.median(gap)),
            "sign_p": sign_p, "wilcoxon_p": wilcoxon_p}


PAIRED = (("agglomerative/hindsight L=1", "0.5"), ("agglomerative/hindsight L=1", None),
          ("agglomerative/hindsight L=2", None), ("agglomerative/parent L=1 +drop", None),
          ("agglomerative/parent L=2 +drop", None))  # (series, point); None: the series' best aggregate point


def paired_numbers(N: S.Numbers) -> pd.DataFrame:
    rows = []
    for order in (5, 4):
        name = f"post_recall_d{order}"
        s, files = S.summary(name), S.files(name, order)
        N.section(f"Paired per-file tests, D={order}: grouping minus prune-greedy at the same memory {S.src(name)}")
        for kind in ("text", "binary"):
            f = files[files["kind"] == kind]
            for series, point in PAIRED:
                pt = point if point is not None else str(S.best(s, kind, series)["point"])
                g = paired_gaps(f, series, pt)
                p = paired_summary(g["gap"].to_numpy())
                N.add(f"{kind} {series} at k={pt} n_distinct{'' if point else ' (its best aggregate point)'}: behind "
                      f"pruning on {p['behind']} of {p['n']} files; mean gap {p['mean']:+.4f} bpb, median "
                      f"{p['median']:+.4f}; sign test p={p['sign_p']:.2g}, Wilcoxon p={p['wilcoxon_p']:.2g}; "
                      f"{int(g['outside'].sum())} files outside pruning's memory range"
                      + ("; ahead on " + ", ".join(f"{r.file} ({r.gap:+.3f})" for r in g[g["gap"] < 0].itertuples())
                         if 0 < (g["gap"] < 0).sum() <= 4 else ""))
                rows.append(g.assign(order=order, series=series, point=pt))
    return pd.concat(rows)[["order", "kind", "series", "point", "file", "gap", "outside"]]


def hindsight_numbers(N: S.Numbers) -> None:
    """harness.slides' hindsight-vs-held-out rank correlations, with and without the +grow series.

    slides measures each method's held-out excess over none-frozen, the same
    contexts unshared. A +grow series adds tables for contexts first seen after
    the split, as none does, and the hindsight loss cannot see that, so none-frozen
    is the wrong baseline for those series. slides stays as the frozen record.
    """
    lines = []
    for order in (5, 4):
        for kind in ("text", "binary"):
            s = S.hindsight_points(order, kind)
            grow = s["series"].str.contains("+grow", regex=False)
            parts = []
            for scope in ("all points", "kmeans", "agglomerative"):
                rho = []
                for t in (s, s[~grow]):
                    t = t if scope == "all points" else t[t["family"] == scope]
                    rho.append((stats.spearmanr(t["hindsight_bpb"], t["excess_bpb"]).statistic, len(t)))
                parts.append(f"{scope} {rho[0][0]:+.3f} over {rho[0][1]}, {rho[1][0]:+.3f} over {rho[1][1]} without +grow")
            lines.append(f"D={order} {kind}: " + "; ".join(parts))
    N.section("Hindsight loss against held-out excess over none-frozen (Spearman), with and without the +grow "
              f"series {S.src('m3_d5', 'm3_d4')}")
    for line in lines:
        N.add(line)


def kmeans_table_numbers(N: S.Numbers) -> None:
    """How many tables k-means built against the k it was asked for.

    group_contexts splits k across buckets by context count, then caps each
    bucket at its distinct points, and the groups it cuts go to no other bucket.
    So a row can have fewer tables than k (and more at small k, where every bucket
    keeps one). ctc's n_groups and memory are those of the tables built.
    """
    names = ("m3_d5", "m3_d4", "m4_kennedy")
    lines = []
    for name in names:
        km = S.raw(name)
        km = km[(km["clustering"] == "kmeans") & (km["k"] > 0)].copy()
        km["min_count"] = km["min_count"].fillna(1) if "min_count" in km else 1
        same = bool((km.groupby(["file", "order", "bucket_L", "k", "min_count"])["n_groups"].nunique() == 1).all())
        full = km[km["min_count"] == 1]
        ratio = full["n_groups"] / full["k"]
        lines.append(f"{name}: {len(full)} k-means rows without the control; {int((ratio < 1).sum())} built fewer "
                     f"tables than k, down to {ratio.min():.3f} of k; every distance and seed built the same number "
                     f"of tables at each file, order, L, k and min_count: {same}")
    df = S.raw("m4_kennedy")
    for order in (5, 4):
        km = df[(df["clustering"] == "kmeans") & (df["order"] == order)]
        built = km.groupby("k")["n_groups"].first()
        best = km.loc[km["heldout_bpb"].idxmin()]
        lines.append(f"kennedy.xls D={order}, k-means L=1, k asked: tables built "
                     + ", ".join(f"{k}: {g}" for k, g in built.items())
                     + f"; best {best.heldout_bpb:.3f} ({best.distance}, k={best.k}, {best.n_groups} tables)")
    N.section(f"k-means: tables built against the k asked for {S.src(*names)}")
    for line in lines:
        N.add(line)


def review_numbers(N: S.Numbers) -> None:
    """Points of the frozen D = 5 grids that the final review of the report asked to quote.

    Pairwise clustering, which ran only with the adaptive cost within buckets of
    the last two bytes; k-means with L2 beside the headline grouping at the same
    k; and agglomerative merging with and without buckets at k = n_distinct/32,
    where less recall wins.
    """
    def point(name: str, series: str, pt: str) -> str:
        s = S.summary(name)
        r = s[(s["kind"] == "text") & (s["series"] == series) & (s["point"] == pt)]
        if len(r) != 1:
            raise ValueError(f"{name}: {series} at k={pt}: {len(r)} rows")
        r = r.iloc[0]
        return f"{series} at k={pt} n_distinct: {r.heldout_bpb:.3f} at {r.mem_mb:.2f} MB"

    lines = [point("m3_d5", "pairwise/adaptive α=0.00390625 L=2", "0.5"),
             point("m3_d5_dist", "kmeans/l2 L=1", "0.5"),
             point("m3_d5", "agglomerative/hindsight L=1", "0.5"),
             point("m3_d5", "agglomerative/hindsight L=0", "0.03125"),
             point("m3_d5", "agglomerative/hindsight L=1", "0.03125")]
    N.section(f"D=5 text points quoted after the final review {S.src('m3_d5', 'm3_d5_dist')}")
    for line in lines:
        N.add(line)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=S.RESULTS / "post_freeze")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    S.style()
    N = S.Numbers()
    parent_numbers(N)
    fig_parent(args.out)
    recall_numbers(N)
    fig_recall(args.out)
    fig_breakdown(args.out, breakdown_numbers(N))
    paired_numbers(N).to_csv(args.out / "paired_per_file.csv", index=False)
    hindsight_numbers(N)
    kmeans_table_numbers(N)
    review_numbers(N)
    text = N.render().replace("Numbers quoted in docs/presentation-outline.md, written by harness.slides.",
                              "Post-freeze numbers (2026-11-30 on), written by harness.post_freeze.")
    (args.out / "numbers.txt").write_text(text)
    print(f"post_freeze: wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
