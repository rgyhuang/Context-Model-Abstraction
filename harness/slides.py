"""Slide figures for the talk, and every number the presentation outline quotes.

Usage: .venv/bin/python -m harness.slides [--out results/slides]

Reads the committed CSVs in results/ and nothing else, except that the
byte-tree figure takes the prefix's order-1 counts of one file from
`ctc counts`. For each figure it writes NAME.png and NAME.csv, the table of
exactly what is drawn. It also writes numbers.txt: the figures quoted in
docs/presentation-outline.md, each with the results file and commit it came
from. No metric is computed here: bits and memory are ctc's, aggregated as in
harness.plot (summed over a kind's distinct files, seeds averaged).

Each color belongs to one thing on every slide: blue is grouping, orange is
pruning, aqua is "prune the rare contexts, then group". Reference points
(`none`, `depth:D-1`) and the similarity-blind baselines are drawn in ink and
gray and are told apart by their labels.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402
from scipy.cluster.hierarchy import dendrogram, linkage  # noqa: E402

from harness import distances as dist  # noqa: E402
from harness import plot as P  # noqa: E402
from harness.corpus import REPO_ROOT  # noqa: E402
from harness.counts import load_counts  # noqa: E402

RESULTS = REPO_ROOT / "results"

SURFACE, INK, INK2, MUTED, GRID, AXIS = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
BLUE, BLUE_LIGHT, ORANGE, AQUA, GREEN, VIOLET = "#2a78d6", "#86b6ef", "#eb6834", "#1baf7a", "#008300", "#6250d6"

GROUP = "agglomerative/hindsight L=1"  # the grouping every slide leads with
CONTROL = GROUP + " m≥3"
MB = 1e6

DISTANCE_NAMES = {
    "l2": "L2",
    "l1": "L1",
    "emd_tree": "EMD, hand-made class tree",
    "emd_succ": "EMD, tree learned from successors",
    "kl": "KL (the bits lost)",
    "emd_byte": "EMD, byte order",
    "ochs_l2": "class mass + L2 (OCHS-like)",
}
MEM_VARIANTS = [
    ("default", "default layout"),
    ("ctx4", "4 bytes per stored context"),
    ("ctx16", "16 bytes per stored context"),
    ("map1.23", "group map × 1.23"),
    ("static", "symmetric layout"),
]


def style() -> None:
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "font.family": "sans-serif",
        "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 13, "axes.titlesize": 14, "axes.titleweight": "bold", "axes.titlecolor": INK,
        "axes.titlelocation": "left", "axes.titlepad": 10,
        "axes.labelsize": 13, "axes.labelcolor": INK2, "axes.edgecolor": AXIS, "axes.linewidth": 1.0,
        "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "grid.linestyle": "-",
        "xtick.color": AXIS, "ytick.color": AXIS, "xtick.labelcolor": INK2, "ytick.labelcolor": INK2,
        "xtick.labelsize": 12, "ytick.labelsize": 12,
        "legend.frameon": False, "legend.fontsize": 12, "legend.labelcolor": INK2,
        "lines.linewidth": 2.0, "lines.markersize": 7.5, "lines.markeredgecolor": SURFACE,
        "lines.markeredgewidth": 1.5, "lines.solid_capstyle": "round", "lines.solid_joinstyle": "round",
    })


# ---------- data ----------


class Numbers:
    """The quoted numbers, grouped by slide topic."""

    def __init__(self) -> None:
        self.sections: list[tuple[str, list[str]]] = []

    def section(self, title: str) -> None:
        self.sections.append((title, []))

    def add(self, text: str) -> None:
        self.sections[-1][1].append(text)

    def render(self) -> str:
        out = ["Numbers quoted in docs/presentation-outline.md, written by harness.slides.",
               "bpb = heldout bits per byte; memory in MB (10^6 bytes) of the modeled layout.", ""]
        for title, lines in self.sections:
            out += [title, "-" * len(title), *lines, ""]
        return "\n".join(out)


_REVS: dict[str, str] = {}


def raw(name: str) -> pd.DataFrame:
    df = pd.read_csv(RESULTS / f"{name}.csv")
    _REVS[name] = "/".join(sorted(df["git_rev"].astype(str).unique()))
    return df


def src(*names: str) -> str:
    return "[" + ", ".join(f"{n}.csv @ {_REVS[n]}" for n in names) + "]"


def summary(name: str, variant: str | None = None, order: int | None = None) -> pd.DataFrame:
    """Aggregated points of one grid CSV (one memory variant, one order)."""
    df = raw(name)
    if variant is not None:
        df = df[df["mem_variant"] == variant]
    if order is not None:
        df = df[df["order"] == order]
    s = P.seed_summary(P.aggregate(P.prepare(df)))
    s["mem_mb"] = s["memory_bytes"] / MB
    return s


def files(name: str, order: int | None = None) -> pd.DataFrame:
    """Per-file rows of a grid CSV, seeds averaged."""
    df = raw(name)
    if order is not None:
        df = df[df["order"] == order]
    df = P.prepare(df)
    keys = ["file", "kind", "series", "order", *P.POINT_COLS]
    return df.groupby(keys, dropna=False).agg(
        heldout_bpb=("heldout_bpb", "mean"), memory_bytes=("memory_bytes", "mean"),
        n_groups=("n_groups", "mean"), n_bytes=("n_bytes", "first"),
        hindsight_loss_bits=("hindsight_loss_bits", "mean"),
    ).reset_index()


def line(s: pd.DataFrame, kind: str, series: str) -> pd.DataFrame:
    return s[(s["kind"] == kind) & (s["series"] == series)].sort_values("memory_bytes")


def point(s: pd.DataFrame, kind: str, series: str, pt: str | None = None) -> pd.Series:
    t = s[(s["kind"] == kind) & (s["series"] == series)]
    if pt is not None:
        t = t[t["point"] == pt]
    if len(t) != 1:
        raise ValueError(f"{series!r} at {pt!r} ({kind}): {len(t)} rows")
    return t.iloc[0]


def best(s: pd.DataFrame, kind: str, series: str) -> pd.Series:
    t = s[(s["kind"] == kind) & (s["series"] == series)]
    return t.loc[t["heldout_bpb"].idxmin()]


def grouping_curve(order: int, kind: str) -> pd.DataFrame:
    """The leading grouping at every size run: M3's k below n_distinct/2, M4's
    fine sweep from there up to the bucketed pre-pass."""
    coarse = line(summary(f"m3_d{order}"), kind, GROUP)
    fine = line(summary(f"m4_fine_d{order}"), kind, GROUP)
    both = pd.concat([coarse.assign(source=f"m3_d{order}"), fine.assign(source=f"m4_fine_d{order}")])
    return both.drop_duplicates("n_groups").sort_values("memory_bytes")


# ---------- drawing ----------


def save(fig, out: Path, name: str, table: pd.DataFrame) -> None:
    fig.savefig(out / f"{name}.png", dpi=200)
    plt.close(fig)
    table.to_csv(out / f"{name}.csv", index=False)
    print(f"slides: {name}.png")


def label(ax, x, y, text, dx=6, dy=0, ha="left", va="center", color=INK2, size=11.5) -> None:
    ax.annotate(text, (x, y), textcoords="offset points", xytext=(dx, dy), ha=ha, va=va,
                color=color, fontsize=size)


def hline(ax, y, text, color=AXIS, lw=1.2, x=0.995, va="bottom") -> None:
    ax.axhline(y, color=color, lw=lw, zorder=1)
    ax.annotate(text, (x, y), xycoords=("axes fraction", "data"), textcoords="offset points",
                xytext=(0, 3 if va == "bottom" else -3), ha="right", va=va, color=INK2, fontsize=11)


def curve(ax, t: pd.DataFrame, color, name, x="mem_mb", marker="o", **kw) -> None:
    ax.plot(t[x], t["heldout_bpb"], color=color, marker=marker, label=name, zorder=3, **kw)


def ref(ax, x, y, text, marker="s", dx=8, dy=0, ha="left", va="center") -> None:
    """A reference point (not a method under study): ink, labeled directly."""
    ax.plot([x], [y], marker=marker, color=INK2, linestyle="none", ms=16 if marker == "*" else 9, zorder=4)
    label(ax, x, y, text, dx=dx, dy=dy, ha=ha, va=va)


# ---------- figures ----------


def fig_rq1_text(out: Path, N: Numbers) -> None:
    """Slide 8: memory vs bpb on text, zoomed to where grouping and pruning meet."""
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6))
    rows = []
    N.section("RQ1, text (18 files): grouping against pruning at equal memory")
    for ax, order, ylim, xlim, below in ((axes[0], 5, (2.035, 2.20), (11.3, 17.2), False),
                                         (axes[1], 4, (2.055, 2.33), (4.0, 8.4), True)):
        s, fine = summary(f"m3_d{order}"), summary(f"m4_fine_d{order}")
        g = grouping_curve(order, "text")
        prune, ctl = line(s, "text", "prune-greedy"), line(s, "text", CONTROL)
        none, depth = point(s, "text", "none"), point(s, "text", "depth", str(order - 1))
        frozen = point(s, "text", "none-frozen")
        pre = fine[(fine["kind"] == "text") & (fine["series"] == "lossless")].sort_values("bucket_L")
        ax.axhline(none["heldout_bpb"], color=AXIS, lw=1.2, zorder=1)
        label(ax, xlim[1], none["heldout_bpb"], f"unbounded model, {none['mem_mb']:.1f} MB", dx=-4,
              dy=-9 if below else 8, ha="right")
        curve(ax, g, BLUE, "grouping (merge cost, within last-byte buckets)")
        curve(ax, ctl, AQUA, "prune contexts seen < 3 times, then group", marker="D")
        curve(ax, prune, ORANGE, "pruning (greedy, by bits lost)", marker="^")
        ref(ax, depth["mem_mb"], depth["heldout_bpb"], f"depth limit {order - 1}", dx=9, dy=-9 if not below else 0)
        ax.set_xlim(*xlim)
        ax.set_ylim(*ylim)
        ax.set_title(f"D = {order}" + ("  (primary)" if order == 5 else "  (secondary)"))
        ax.set_xlabel("modeled memory, 18 text files (MB)")
        rows += [t.assign(order=order)[["order", "series", "point", "n_groups", "mem_mb", "heldout_bpb"]]
                 for t in (g, ctl, prune, pre, s[(s.kind == "text") & s.series.isin(["none", "none-frozen"])],
                           depth.to_frame().T)]
        # numbers
        gb, cb, pb = g.loc[g.heldout_bpb.idxmin()], best(s, "text", CONTROL), best(s, "text", "prune-greedy")
        half = point(s, "text", GROUP, "0.5")
        km, kmc = point(s, "text", "kmeans/emd_tree L=1", "0.5"), best(s, "text", "kmeans/emd_tree L=1 m≥3")
        N.add(f"D={order}: none {none.heldout_bpb:.3f} at {none.mem_mb:.2f} MB; none-frozen {frozen.heldout_bpb:.3f} at "
              f"{frozen.mem_mb:.2f}; depth:{order - 1} {depth.heldout_bpb:.3f} at {depth.mem_mb:.2f} (the floor) "
              f"{src(f'm3_d{order}')}")
        N.add(f"D={order}: prune-greedy best {pb.heldout_bpb:.3f} at {pb.mem_mb:.2f} MB; whole curve "
              + ", ".join(f"{r.heldout_bpb:.3f}@{r.mem_mb:.2f}" for r in prune.itertuples()))
        N.add(f"D={order}: grouping (agglomerative, hindsight cost, L=1): k=n_distinct/2 {half.heldout_bpb:.3f} at "
              f"{half.mem_mb:.2f} MB; best over all k {gb.heldout_bpb:.3f} at {gb.mem_mb:.2f} MB "
              f"({int(gb.n_groups)} tables); whole curve "
              + ", ".join(f"{r.heldout_bpb:.3f}@{r.mem_mb:.2f}" for r in g.itertuples())
              + f" {src(f'm3_d{order}', f'm4_fine_d{order}')}")
        N.add(f"D={order}: lossless pre-pass by bucket level: "
              + "; ".join(f"L={int(r.bucket_L)} {r.heldout_bpb:.3f} at {r.mem_mb:.2f} MB" for r in pre.itertuples())
              + f" {src(f'm4_fine_d{order}')}")
        N.add(f"D={order}: prune-then-group control (m>=3): agglomerative {cb.heldout_bpb:.3f} at {cb.mem_mb:.2f} MB; "
              f"k-means/EMD {kmc.heldout_bpb:.3f} at {kmc.mem_mb:.2f} MB. k-means/EMD without it, k=n_distinct/2: "
              f"{km.heldout_bpb:.3f} at {km.mem_mb:.2f} MB")
        flat = line(fine, "text", "agglomerative/adaptive α=0.00390625 L=0")
        fb = flat.loc[flat.heldout_bpb.idxmin()]
        N.add(f"D={order}: flat adaptive-cost grouping above k=n_distinct/2: "
              + ", ".join(f"{r.heldout_bpb:.3f}@k={r.point}n" for r in flat.sort_values("n_groups").itertuples())
              + f"; best {fb.heldout_bpb:.3f} at k={fb.point} n_distinct against {pre.iloc[0].heldout_bpb:.3f} for its own "
              f"(L=0) pre-pass {src(f'm4_fine_d{order}')}")
        monotone = bool((np.diff(g.sort_values("n_groups")["heldout_bpb"]) <= 1e-9).all())
        N.add(f"D={order}: grouping's bpb falls with every increase in the number of tables (no interior optimum): {monotone}")
    axes[0].set_ylabel("held-out bits per byte")
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="lower center", ncol=3, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    save(fig, out, "rq1_text", pd.concat(rows))


def fig_blind_sharing(out: Path, N: Numbers) -> None:
    """Slide 8, first beat: grouping by similarity against similarity-blind sharing."""
    s = summary("m3_d5")
    g, prune = grouping_curve(5, "text"), line(s, "text", "prune-greedy")
    rnd, hsh = line(s, "text", "random"), line(s, "text", "hash")
    none = point(s, "text", "none")
    fig, ax = plt.subplots(figsize=(9.5, 5.6))
    curve(ax, hsh, MUTED, "hash (no similarity)", marker="X")
    curve(ax, rnd, MUTED, "random groups (no similarity)", marker="d")
    curve(ax, g, BLUE, "grouping by similarity")
    curve(ax, prune, ORANGE, "pruning", marker="^")
    ref(ax, none["mem_mb"], none["heldout_bpb"], "unbounded model", marker="*", dx=-6, dy=16, ha="right")
    label(ax, hsh["mem_mb"].iloc[-1], hsh["heldout_bpb"].iloc[-1], "hash", dx=8)
    label(ax, rnd["mem_mb"].iloc[-1], rnd["heldout_bpb"].iloc[-1], "random groups", dx=8)
    label(ax, g["mem_mb"].iloc[-1], g["heldout_bpb"].iloc[-1], "grouping", dx=6, dy=11)
    label(ax, prune["mem_mb"].iloc[-1], prune["heldout_bpb"].iloc[-1], "pruning", dx=6, dy=-11)
    ax.set_xlim(11.3, 26)
    ax.set_ylim(2.0, 3.2)
    ax.set_xlabel("modeled memory, 18 text files (MB)")
    ax.set_ylabel("held-out bits per byte")
    ax.set_title("Text, D = 5: sharing tables by similarity, or blindly")
    ax.legend(loc="upper right")
    fig.tight_layout()
    cols = ["series", "point", "n_groups", "mem_mb", "heldout_bpb"]
    save(fig, out, "rq1_blind_sharing", pd.concat([g, prune, rnd, hsh])[cols])
    N.section("RQ1, text, D=5: similarity against blind sharing")
    r, h, gh = rnd.iloc[-1], hsh.iloc[-1], point(s, "text", GROUP, "0.5")
    N.add(f"grouping at k=n_distinct/2: {gh.heldout_bpb:.3f} at {gh.mem_mb:.2f} MB; random at k=n_ctx/2: "
          f"{r.heldout_bpb:.3f} at {r.mem_mb:.2f} MB; hash at K=n_ctx/2: {h.heldout_bpb:.3f} at {h.mem_mb:.2f} MB "
          f"{src('m3_d5')}")
    N.add("random, every size: " + ", ".join(f"{x.heldout_bpb:.3f}@{x.mem_mb:.2f}" for x in rnd.itertuples()))
    N.add("hash, every size: " + ", ".join(f"{x.heldout_bpb:.3f}@{x.mem_mb:.2f}" for x in hsh.itertuples()))


def fig_learner(out: Path, N: Numbers) -> None:
    """Slide 9: the same groupings read by the stock blend and by the escape count."""
    before, after = summary("m3_d5_wb"), summary("m3_d5")
    items = [
        ("lossless", None, "lossless pre-pass\n(0 bits lost in hindsight)"),
        (GROUP, "0.5", "grouping, merge cost\n(L = 1, k = n_distinct/2)"),
        ("kmeans/emd_tree L=1", "0.5", "grouping, k-means + EMD\n(L = 1, k = n_distinct/2)"),
        ("agglomerative/adaptive α=0.00390625 L=0", "0.5", "grouping, adaptive cost\n(L = 0, k = n_distinct/2)"),
        ("random", "0.5", "random groups\n(k = n_ctx/2)"),
    ]
    frozen = point(after, "text", "none-frozen")["heldout_bpb"]
    prune = best(after, "text", "prune-greedy")["heldout_bpb"]
    fig, ax = plt.subplots(figsize=(11, 5.6))
    rows = []
    for i, (series, pt, name) in enumerate(items):
        b, a = point(before, "text", series, pt)["heldout_bpb"], point(after, "text", series, pt)["heldout_bpb"]
        y = len(items) - 1 - i
        ax.plot([a, b], [y, y], color=AXIS, lw=3, zorder=2, solid_capstyle="butt")
        ax.plot([b], [y], "o", color=BLUE_LIGHT, ms=11, zorder=3, label="stock Witten–Bell blend" if i == 0 else None)
        ax.plot([a], [y], "o", color=BLUE, ms=11, zorder=3, label="escape-count blend" if i == 0 else None)
        if abs(a - b) < 0.01:  # the two dots touch: one label for both
            label(ax, max(a, b), y, f"{b:.3f} before, {a:.3f} after", dx=12)
        else:
            label(ax, b, y, f"{b:.3f}", dx=11)
            label(ax, a, y, f"{a:.3f}", dx=0, dy=13, ha="center", va="bottom")
        rows.append(dict(series=series, point=pt, label=name.replace("\n", " "), stock_bpb=b, escape_count_bpb=a))
    for x, text in ((frozen, "same contexts,\nno sharing"), (prune, "pruning,\nbest point")):
        ax.axvline(x, color=ORANGE if "pruning" in text else INK2, lw=1.4, zorder=1)
        ax.annotate(f"{text}\n{x:.3f}", (x, len(items) - 0.45), ha="center", va="bottom", color=INK2, fontsize=11,
                    annotation_clip=False)
    ax.set_yticks(range(len(items)))
    ax.set_yticklabels([name for _, _, name in reversed(items)], color=INK)
    ax.set_ylim(-0.6, len(items) - 0.5)
    ax.set_xlim(2.03, 2.31)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("held-out bits per byte, 18 text files, D = 5")
    ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=1)
    fig.tight_layout()
    save(fig, out, "learner_before_after", pd.DataFrame(rows).assign(none_frozen=frozen, prune_greedy_best=prune))

    N.section("Learner against abstraction: stock blend (m3_d5_wb) to escape count (m3_d5), text")
    for order in (5, 4):
        b, a = summary(f"m3_d{order}_wb"), summary(f"m3_d{order}")
        fz, pg = point(a, "text", "none-frozen").heldout_bpb, best(a, "text", "prune-greedy").heldout_bpb
        lb, la = point(b, "text", "lossless").heldout_bpb, point(a, "text", "lossless").heldout_bpb
        kb = point(b, "text", "kmeans/emd_tree L=1", "0.5").heldout_bpb
        ka = point(a, "text", "kmeans/emd_tree L=1", "0.5").heldout_bpb
        gb_, ga = point(b, "text", GROUP, "0.5").heldout_bpb, point(a, "text", GROUP, "0.5").heldout_bpb
        N.add(f"D={order}: lossless pre-pass {lb:.3f} -> {la:.3f}; its excess over none-frozen ({fz:.3f}) "
              f"{lb - fz:+.3f} -> {la - fz:+.3f}, so {100 * (1 - (la - fz) / (lb - fz)):.0f}% of it was the blend "
              f"{src(f'm3_d{order}_wb', f'm3_d{order}')}")
        N.add(f"D={order}: k-means/EMD at k=n_distinct/2 {kb:.3f} -> {ka:.3f}; its gap to prune-greedy's best "
              f"({pg:.3f}) {kb - pg:+.3f} -> {ka - pg:+.3f} ({100 * (1 - (ka - pg) / (kb - pg)):.0f}% removed). "
              f"Agglomerative/hindsight L=1: {gb_:.3f} -> {ga:.3f}, gap {gb_ - pg:+.3f} -> {ga - pg:+.3f} "
              f"({100 * (1 - (ga - pg) / (gb_ - pg)):.0f}% removed)")


def distance_table(order: int, kind: str) -> pd.DataFrame:
    names = ["m3_d5", "m3_d5_dist", "m4_dist_d5"] if order == 5 else ["m3_d4", "m4_dist_d4"]
    parts = []
    for n in names:
        s = summary(n)
        s = s[(s["kind"] == kind) & (s["clustering"] == "kmeans") & (s["bucket_L"] == 1)
              & ~s["series"].str.contains("m≥")]
        parts.append(s.assign(source=n))
    return pd.concat(parts)


def fig_distances(out: Path, N: Numbers) -> None:
    """Slide 10: k-means at the same recall and size, one row per distance."""
    N.section("RQ2: k-means at L=1, by distance")
    for order, name in ((5, "rq2_distances"), (4, "rq2_distances_d4")):
        t = distance_table(order, "text")
        ranking = t[t["point"] == "0.5"].sort_values("heldout_bpb")["distance"].tolist()
        fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.9), sharey=True)
        for ax, pt, title in ((axes[0], "0.5", "k = n_distinct / 2"), (axes[1], "0.125", "k = n_distinct / 8")):
            u = t[t["point"] == pt].set_index("distance").loc[ranking]
            y = np.arange(len(ranking))[::-1]
            lo, hi = u["heldout_bpb"].min(), u["heldout_bpb"].max()
            pad = (hi - lo) * 0.16
            ax.hlines(y, lo - pad, u["heldout_bpb"], color=GRID, lw=1.2, zorder=1)
            ax.hlines(y, u["bpb_min"], u["bpb_max"], color=BLUE, lw=5, alpha=0.35, zorder=2)
            ax.plot(u["heldout_bpb"], y, "o", color=BLUE, ms=10, zorder=3)
            for yy, v in zip(y, u["heldout_bpb"]):
                label(ax, v, yy, f"{v:.3f}", dx=10)
            ax.set_xlim(lo - pad, hi + 2.2 * pad)
            ax.set_ylim(-0.6, len(ranking) - 0.4)
            ax.set_title(title)
            ax.set_xlabel(f"held-out bits per byte, 18 text files, D = {order}")
            ax.grid(axis="y", visible=False)
        axes[0].set_yticks(np.arange(len(ranking))[::-1])
        axes[0].set_yticklabels([DISTANCE_NAMES[d] for d in ranking], color=INK)
        fig.tight_layout()
        cols = ["distance", "point", "heldout_bpb", "bpb_min", "bpb_max", "n_seeds", "mem_mb", "source"]
        save(fig, out, name, t[cols].sort_values(["point", "heldout_bpb"]))
        for kind in ("text", "binary"):
            k = distance_table(order, kind)
            for pt in ("0.5", "0.125"):
                u = k[k["point"] == pt].sort_values("heldout_bpb")
                N.add(f"D={order} {kind}, k=n_distinct*{pt}: "
                      + ", ".join(f"{r.distance} {r.heldout_bpb:.3f}" + (f" (seeds {r.bpb_min:.3f}-{r.bpb_max:.3f})"
                                                                         if r.n_seeds > 1 else " (1 seed)")
                                  for r in u.itertuples())
                      + " " + src(*sorted(set(u["source"]))))
    for order in (5, 4):
        t = distance_table(order, "text").set_index(["distance", "point"])["heldout_bpb"]
        N.add(f"D={order} text, emd_succ minus emd_tree: "
              + ", ".join(f"k=n_distinct*{pt} {t[('emd_succ', pt)] - t[('emd_tree', pt)]:+.4f}" for pt in ("0.5", "0.25", "0.125")))
    s = summary("m3_d5")
    for pt in ("0.03125", "0.015625"):
        a = point(s, "text", "agglomerative/hindsight L=0", pt).heldout_bpb
        ad = point(s, "text", "agglomerative/adaptive α=0.00390625 L=0", pt).heldout_bpb
        km = point(s, "text", "kmeans/emd_tree L=1", pt).heldout_bpb
        N.add(f"recall, D=5 text, k=n_distinct*{pt}: agglomerative L=0 hindsight {a:.3f}, adaptive(1/256) {ad:.3f}; "
              f"k-means/EMD L=1 {km:.3f} {src('m3_d5')}")
    for order in (5, 4):
        s = summary(f"m3_d{order}")
        for kind in ("text", "binary"):
            a = point(s, kind, "agglomerative/adaptive α=0.00390625 L=0", "0.5").heldout_bpb
            b = point(s, kind, "agglomerative/adaptive α=0.5 L=0", "0.5").heldout_bpb
            N.add(f"alpha, D={order} {kind}, k=n_distinct/2: 1/256 {a:.3f}, 1/2 (KT) {b:.3f}, difference {b - a:+.3f}")


def fig_byte_tree(out: Path, N: Numbers, work: Path, relpath: str = "data/calgary/book1") -> None:
    """Slide 10: the ground distance emd_succ learns, as a tree over book1's bytes."""
    from harness import grid

    name = Path(relpath).name
    tsv = work / "counts" / f"{name}_D1_s0.5.tsv"
    if not tsv.is_file():
        f = next(f for f in grid.FILES if f.name == name)
        tsv = grid.ensure_counts(work, f, 1, 0.5)
    c1 = load_counts(tsv)
    C = dist.order1_matrix(c1.contexts, c1.counts)
    Q, active = dist.successor_distributions(C)
    leaves = np.flatnonzero(active)
    Z = linkage(Q[leaves], method="average", metric="cityblock")  # the tree successor_tree builds (tested equal)
    tree = dist.successor_tree(C)
    d = dendrogram(Z, no_plot=True)
    special = {32: "space", 10: "newline", 13: "cr", 9: "tab"}

    def show(b: int) -> str:
        return special.get(b, chr(b) if 33 <= b < 127 else f"x{b:02x}")

    fig, ax = plt.subplots(figsize=(13.5, 4.8))
    for xs, ys in zip(d["icoord"], d["dcoord"]):
        ax.plot(xs, ys, color=INK2, lw=1.2, marker="none", zorder=2)
    order = [int(leaves[i]) for i in d["leaves"]]
    ax.set_xticks(5 + 10 * np.arange(len(order)))
    # Multi-character names go one line down, alternating, so neighbours do not run together.
    names, low = [], False
    for b in order:
        text = show(b)
        if len(text) > 1:
            text, low = ("\n\n" if low else "\n") + text, not low
        names.append(text)
    ax.set_xticklabels(names, fontsize=10.5, color=INK)
    ax.tick_params(axis="x", length=0)
    ax.set_xlim(0, 10 * len(order))
    ax.set_ylim(0, 2.08)
    full = tree.path_metric()
    for chars, text in (("0123456789", "digits"), (".!?", "sentence ends"), (",:;", "pauses"), ("aiou", "vowels")):
        members = [ord(ch) for ch in chars if ord(ch) in order]
        if len(members) < 2:
            continue
        xs = [5 + 10 * order.index(b) for b in members]
        top = float(full[np.ix_(members, members)].max())  # where the last of them joins
        ax.annotate(text, (float(np.mean(xs)), top), textcoords="offset points", xytext=(0, 6), ha="center",
                    va="bottom", color=INK, fontsize=11.5, fontweight="bold", zorder=5,
                    bbox=dict(facecolor=SURFACE, edgecolor="none", pad=1.5))
    ax.grid(axis="x", visible=False)
    ax.spines["bottom"].set_visible(False)
    ax.set_ylabel("L1 distance between what\nthe model predicts next")
    ax.set_title(f"{name}: next bytes that the model treats alike afterwards sit together")
    fig.tight_layout()
    M = tree.path_metric()[np.ix_(leaves, leaves)]
    D = np.abs(Q[leaves][:, None, :] - Q[leaves][None, :, :]).sum(axis=2)
    iu = np.triu_indices(len(leaves), 1)
    fit = float(np.corrcoef(M[iu], D[iu])[0, 1])
    table = pd.DataFrame({"position": range(len(order)), "byte": order, "shown_as": [show(b) for b in order]})
    save(fig, out, "byte_tree_book1", table)
    N.section("emd_succ: the learned ground distance")
    N.add(f"{name}, prefix order-1 counts: {len(leaves)} next bytes, {len(tree.weights)} tree edges; correlation of "
          f"tree path distances with the L1 distances they approximate (cophenetic): {fit:.3f} "
          f"[ctc counts --order 1 --split 0.5 {relpath}; harness.distances.successor_tree]")
    N.add("leaf order, left to right: " + " ".join(show(b) for b in order))


def hindsight_points(order: int, kind: str) -> pd.DataFrame:
    """The points of harness.plot's hindsight report, with a family for each."""
    s = summary(f"m3_d{order}")
    s = s[s["kind"] == kind]
    base = float(s[s["series"] == "none-frozen"]["heldout_bpb"].iloc[0])
    s = s[~s["series"].isin(["none", "none-frozen", "depth"])].copy()
    s["excess_bpb"] = s["heldout_bpb"] - base
    s = s[np.isfinite(s["hindsight_bpb"])]
    fam = s["series"].str.split("/").str[0].str.split(" ").str[0]
    s["family"] = fam.where(~s["series"].str.contains(" m≥"), fam + "+partial")
    return s


def fig_hindsight(out: Path, N: Numbers) -> None:
    """Slide 11: the exactly computable loss against the held-out one."""
    s = hindsight_points(5, "text")
    groups = [
        ("grouping (every distance and clustering)", BLUE, "o",
         ~s["family"].isin(["prune-count", "prune-greedy", "random", "hash"])),
        ("pruning", ORANGE, "^", s["family"].isin(["prune-count", "prune-greedy"])),
        ("random groups and hash", MUTED, "d", s["family"].isin(["random", "hash"])),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.3))
    for ax, zoom in ((axes[0], False), (axes[1], True)):
        ax.axhline(0, color=AXIS, lw=1.2, zorder=1)
        for name, color, marker, mask in groups:
            ax.plot(s[mask]["hindsight_bpb"], s[mask]["excess_bpb"], marker=marker, color=color,
                    linestyle="none", ms=8, label=name, zorder=3)
        ax.set_xlabel("bits lost in hindsight, per prefix byte")
        if zoom:
            ax.set_xlim(-0.02, 0.62)
            ax.set_ylim(-0.045, 0.125)
            ax.set_title("The same, near the origin")
            label(ax, 0.47, -0.022, "pruning: loses bits in hindsight,\ncompresses better", ha="center")
        else:
            ax.set_title("Text, D = 5: every method point")
            ax.legend(loc="upper left")
    axes[0].set_ylabel("held-out bpb above the\nsame contexts unshared")
    fig.tight_layout()
    save(fig, out, "hindsight_vs_heldout",
         s[["series", "family", "point", "hindsight_bpb", "excess_bpb", "heldout_bpb"]])
    N.section("Hindsight loss against held-out excess over none-frozen (Spearman rank correlation)")
    for order in (5, 4):
        for kind in ("text", "binary"):
            t = hindsight_points(order, kind)
            parts = [f"all {len(t)} points {stats.spearmanr(t.hindsight_bpb, t.excess_bpb).statistic:+.2f}"]
            for fam in ("kmeans", "agglomerative", "prune-count", "prune-greedy"):
                u = t[t["family"] == fam]
                if len(u) >= 4 and u["excess_bpb"].nunique() > 1:
                    parts.append(f"{fam} {stats.spearmanr(u.hindsight_bpb, u.excess_bpb).statistic:+.2f}")
            N.add(f"D={order} {kind}: " + ", ".join(parts) + f" {src(f'm3_d{order}')}")


NO_GAIN = "agglomerative/adaptive α=0.00390625 L=0 +grow"


def rq3_table(order: int) -> pd.DataFrame:
    f = files(f"m3_d{order}")
    none = f[f["series"] == "none"].set_index("file")
    agg = summary(f"m3_d{order}")
    keep = best(agg, "text", "prune-greedy")["point"]  # one setting for every file: text's best
    cols = {
        "depth": f[(f["series"] == "depth") & (f["point"] == str(order - 1))],
        "prune": f[(f["series"] == "prune-greedy") & (f["point"] == keep)],
        "prune_best": f[f["series"] == "prune-greedy"].sort_values("heldout_bpb").drop_duplicates("file"),
        "group": f[f["series"] == NO_GAIN],
    }
    t = none[["kind", "n_bytes", "heldout_bpb"]].rename(columns={"heldout_bpb": "none"})
    for k, v in cols.items():
        t[k] = v.set_index("file")["heldout_bpb"]
    t.attrs["keep"] = keep
    return t.reset_index().sort_values("n_bytes", ascending=False)


def fig_rq3(out: Path, N: Numbers) -> None:
    """Slide 12: with no memory limit, what beats the full order-5 model, file by file."""
    t = rq3_table(5)
    keep = t.attrs["keep"]
    fig, ax = plt.subplots(figsize=(10.5, 8.2))
    y = np.arange(len(t))[::-1]
    ax.axvline(0, color=INK2, lw=1.4, zorder=1)
    series = [("depth", INK2, "s", "depth limit 4 (drop order 5 entirely)"),
              ("prune", ORANGE, "^", f"pruning, keep the {float(keep):.1%} best contexts".replace(".0%", "%")),
              ("group", BLUE, "o", "grouping, merge while it saves bits; new contexts added")]
    for col, color, marker, name in series:
        ax.plot(t[col] - t["none"], y, marker=marker, color=color, linestyle="none", ms=8.5, label=name, zorder=3)
    ax.set_yticks(y)
    ax.set_yticklabels([f"{r.file}  ({r.n_bytes / 1000:,.0f} KB)" for r in t.itertuples()], fontsize=10.5, color=INK)
    ax.set_ylim(-0.7, len(t) - 0.3)
    ax.set_xlabel("held-out bits per byte minus the full order-5 model's   (left of the line: better than the full model)")
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.legend(loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=1, fontsize=11.5)
    fig.tight_layout()
    save(fig, out, "rq3_per_file", t.assign(prune_keep_fraction=keep))
    N.section("RQ3: against the unbounded model, per file (24 distinct files)")
    for order in (5, 4):
        t = rq3_table(order)
        k = t.attrs["keep"]
        for col, name in (("depth", f"depth:{order - 1}"), ("prune", f"prune-greedy keeping {k} of the contexts"),
                          ("prune_best", "prune-greedy at its best setting per file"),
                          ("group", "no-gain adaptive grouping (alpha 1/256) +grow")):
            wins = t[t[col] < t["none"]]
            N.add(f"D={order}: {name} beats none on {len(wins)} of {len(t)} files "
                  f"({(wins.kind == 'text').sum()} text, {(wins.kind == 'binary').sum()} binary)")
        g = t.assign(gain=t["none"] - t["group"]).sort_values("gain", ascending=False)
        N.add(f"D={order}: grouping's gains over none: "
              + ", ".join(f"{r.file} {r.gain:+.3f}" for r in g[g.gain > 0].itertuples())
              + "; worst: " + ", ".join(f"{r.file} {r.gain:+.3f}" for r in g.tail(3).itertuples())
              + f" {src(f'm3_d{order}')}")
        s = summary(f"m3_d{order}")
        N.add(f"D={order} text aggregate: none {point(s, 'text', 'none').heldout_bpb:.3f}, no-gain grouping +grow "
              f"{point(s, 'text', NO_GAIN).heldout_bpb:.3f}")


def fig_kennedy(out: Path, N: Numbers) -> None:
    """Slide 12: kennedy.xls, bpb against the number of shared tables."""
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.4), sharey=True)
    rows = []
    N.section("kennedy.xls: the fine k sweep")
    for ax, order in ((axes[0], 5), (axes[1], 4)):
        s = summary("m4_kennedy", order=order)
        g1 = s[s["series"] == GROUP].sort_values("n_groups").drop_duplicates("n_groups")
        g0 = s[s["series"] == "agglomerative/hindsight L=0"].sort_values("n_groups")
        km = s[s["series"] == "kmeans/kl L=1"].sort_values("n_groups").drop_duplicates("n_groups")
        none = point(s, "binary", "none")
        frozen = point(s, "binary", "none-frozen")
        prune = best(s, "binary", "prune-greedy")
        d3 = s[s["series"] == "depth"].sort_values("heldout_bpb").iloc[0]
        ax.axhline(none.heldout_bpb, color=INK2, lw=1.4, zorder=1)
        ax.axhline(prune.heldout_bpb, color=ORANGE, lw=2, zorder=1)
        label(ax, 1900, none.heldout_bpb, f"unbounded: {none.heldout_bpb:.3f}", dx=-4, dy=9, ha="right")
        label(ax, 7.5, prune.heldout_bpb, f"pruning, best {prune.heldout_bpb:.3f}", dx=0, dy=-10)
        curve(ax, g0, GREEN, "grouping, no buckets (L = 0)", x="n_groups", marker="s")
        curve(ax, km, VIOLET, "k-means with KL, same buckets", x="n_groups", marker="D")
        curve(ax, g1, BLUE, "grouping within last-byte buckets (L = 1)", x="n_groups")
        ax.set_xscale("log")
        ax.set_xlim(6.5, 1900)
        ax.set_ylim(1.86, 2.13)
        ax.set_xticks([10, 30, 100, 300, 1000])
        ax.set_xticklabels(["10", "30", "100", "300", "1,000"])
        ax.minorticks_off()
        ax.set_title(f"D = {order}")
        ax.set_xlabel(f"shared order-{order} tables")
        pinned = g1.iloc[0]
        ax.annotate(f"one table per bucket: {pinned.heldout_bpb:.2f}", (pinned.n_groups, 2.13),
                    xytext=(-8, -16), textcoords="offset points", ha="right", va="top", color=INK2, fontsize=11,
                    arrowprops=dict(arrowstyle="-|>", color=INK2, lw=1.2, shrinkA=0, shrinkB=0))
        plateau = g1[g1["heldout_bpb"] <= g1["heldout_bpb"].min() + 0.01]
        rows += [t.assign(order=order)[["order", "series", "point", "n_groups", "mem_mb", "heldout_bpb"]]
                 for t in (g1, g0, km, s[s.series.isin(["none", "none-frozen", "prune-greedy", "depth", "lossless"])])]
        pre = s[s["series"] == "lossless"].sort_values("bucket_L")
        N.add(f"D={order}: none {none.heldout_bpb:.3f} at {none.mem_mb:.2f} MB; none-frozen {frozen.heldout_bpb:.3f}; "
              f"best depth depth:{d3.point} {d3.heldout_bpb:.3f} at {d3.mem_mb:.2f} MB; prune-greedy best "
              f"{prune.heldout_bpb:.3f} at {prune.mem_mb:.2f} MB {src('m4_kennedy')}")
        N.add(f"D={order}: agglomerative/hindsight L=1: {int(pinned.n_groups)} tables {pinned.heldout_bpb:.3f}; within "
              f"0.01 bpb of its best ({g1.heldout_bpb.min():.3f}) from {int(plateau.n_groups.min())} to "
              f"{int(plateau.n_groups.max())} tables, at {plateau.mem_mb.min():.2f}-{plateau.mem_mb.max():.2f} MB "
              f"({100 * plateau.mem_mb.max() / none.mem_mb:.0f}% of none's memory); all sizes: "
              + ", ".join(f"{int(r.n_groups)}:{r.heldout_bpb:.3f}" for r in g1.itertuples()))
        N.add(f"D={order}: hindsight loss on that plateau {plateau.hindsight_bpb.min():.3f}-{plateau.hindsight_bpb.max():.3f} "
              f"bits per prefix byte; of the L=1 lossless pre-pass 0")
        N.add(f"D={order}: lossless pre-pass " + "; ".join(
            f"L={int(r.bucket_L)} {int(r.n_groups)} tables {r.heldout_bpb:.3f}" for r in pre.itertuples())
            + f". Flat (L=0) agglomerative best {g0.heldout_bpb.min():.3f}; k-means/KL L=1 "
            + ", ".join(f"{int(r.n_groups)}:{r.heldout_bpb:.3f}" for r in km.itertuples()))
    axes[0].set_ylabel("held-out bits per byte, kennedy.xls")
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h[::-1], lab[::-1], loc="lower center", ncol=3, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    save(fig, out, "kennedy_sweep", pd.concat(rows))


def binary_table(order: int) -> pd.DataFrame:
    f = files(f"m3_d{order}")
    fine = files(f"m4_fine_d{order}")
    agg = summary(f"m3_d{order}")
    keep = best(agg, "binary", "prune-greedy")["point"]
    b = f[f["kind"] == "binary"]
    t = b[b["series"] == "none"].set_index("file")[["n_bytes", "heldout_bpb"]].rename(columns={"heldout_bpb": "none"})
    t["prune"] = b[(b["series"] == "prune-greedy") & (b["point"] == keep)].set_index("file")["heldout_bpb"]
    t["group"] = b[(b["series"] == GROUP) & (b["point"] == "0.5")].set_index("file")["heldout_bpb"]
    pre = fine[(fine["kind"] == "binary") & (fine["series"] == "lossless") & (fine["bucket_L"] == 1)]
    t["prepass_L1"] = pre.set_index("file")["heldout_bpb"]
    t.attrs["keep"] = keep
    return t.reset_index().sort_values("n_bytes", ascending=False)


def fig_binary(out: Path, N: Numbers) -> None:
    """Slide 12 caveat: the binary result file by file."""
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.3), sharey=True)
    handles = [plt.Rectangle((0, 0), 1, 1, color=BLUE), plt.Rectangle((0, 0), 1, 1, color=ORANGE)]
    fig.legend(handles, ["grouping better", "pruning better"], loc="upper right", ncol=2)
    N.section("Binary (6 distinct files): grouping against pruning, per file and without kennedy.xls")
    tables = []
    for ax, order in ((axes[0], 5), (axes[1], 4)):
        t = binary_table(order)
        delta = t["group"] - t["prune"]
        y = np.arange(len(t))[::-1]
        ax.axvline(0, color=INK2, lw=1.4, zorder=1)
        ax.barh(y, delta, height=0.34, color=[BLUE if v < 0 else ORANGE for v in delta], zorder=3)
        for yy, v in zip(y, delta):
            label(ax, v, yy, f"{v:+.3f}", dx=6 if v >= 0 else -6, ha="left" if v >= 0 else "right")
        ax.set_xlim(-0.085, 0.16)
        ax.set_title(f"D = {order}")
        ax.set_xlabel("grouping minus pruning, held-out bpb\n(left of the line: grouping better)")
        ax.grid(axis="y", visible=False)
        ax.set_yticks(y)
        ax.set_yticklabels([f"{r.file}  ({r.n_bytes / 1000:,.0f} KB)" for r in t.itertuples()], color=INK)
        tables.append(t.assign(order=order, prune_keep_fraction=t.attrs["keep"]))
        s, fine = summary(f"m3_d{order}"), summary(f"m4_fine_d{order}")
        g, p = point(s, "binary", GROUP, "0.5"), best(s, "binary", "prune-greedy")
        gc = grouping_curve(order, "binary")
        gb = gc.loc[gc.heldout_bpb.idxmin()]
        pre = fine[(fine.kind == "binary") & (fine.series == "lossless") & (fine.bucket_L == 1)].iloc[0]
        N.add(f"D={order} aggregate: grouping (agglomerative/hindsight L=1) at k=n_distinct/2 {g.heldout_bpb:.3f} at "
              f"{g.mem_mb:.2f} MB; best over k {gb.heldout_bpb:.3f} at {gb.mem_mb:.2f} MB; L=1 lossless pre-pass "
              f"{pre.heldout_bpb:.3f} at {pre.mem_mb:.2f} MB; prune-greedy best {p.heldout_bpb:.3f} at {p.mem_mb:.2f} MB; "
              f"none {point(s, 'binary', 'none').heldout_bpb:.3f} {src(f'm3_d{order}', f'm4_fine_d{order}')}")
        N.add(f"D={order} per file, grouping at k=n_distinct/2 minus prune-greedy keeping {t.attrs['keep']}: "
              + ", ".join(f"{r.file} {r.group - r.prune:+.3f}" for r in t.itertuples())
              + f"; grouping better on {(delta < 0).sum()} of {len(t)}")
        # The five other files, summed the way the aggregate is.
        rest = P.prepare(raw(f"m3_d{order}"))
        rest = rest[(rest["kind"] == "binary") & (rest["file"] != "kennedy.xls")]
        sb = (rest.groupby("file")["n_bytes"].first() - np.floor(rest.groupby("file")["n_bytes"].first() * 0.5)).sum()

        def pooled(mask) -> tuple[float, float]:
            u = rest[mask]
            return u["suffix_bits"].sum() / sb, u["memory_bytes"].sum() / MB

        gbpb, gmem = pooled((rest["series"] == GROUP) & (rest["point"] == "0.5"))
        pbpb, pmem = pooled((rest["series"] == "prune-greedy") & (rest["point"] == t.attrs["keep"]))
        nbpb, _ = pooled(rest["series"] == "none")
        N.add(f"D={order}, the five files other than kennedy.xls, summed: grouping {gbpb:.3f} at {gmem:.2f} MB, "
              f"prune-greedy {pbpb:.3f} at {pmem:.2f} MB, none {nbpb:.3f}")
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    save(fig, out, "binary_per_file", pd.concat(tables))


def fig_memory_sensitivity(out: Path, N: Numbers) -> None:
    """Slide 13 / backup: the main comparison under each memory-model variant."""
    fig, axes = plt.subplots(2, 5, figsize=(16, 7.2), sharey="row")
    rows = []
    N.section("Memory-model sensitivity, text: grouping against pruning under each variant")
    for r, (order, ylim) in enumerate(((5, (2.035, 2.20)), (4, (2.06, 2.33)))):
        for c, (tag, title) in enumerate(MEM_VARIANTS):
            ax = axes[r, c]
            s = summary(f"m4_mem_d{order}", variant=tag)
            g, ctl, prune = line(s, "text", GROUP), line(s, "text", CONTROL), line(s, "text", "prune-greedy")
            none, depth = point(s, "text", "none"), point(s, "text", "depth", str(order - 1))
            ax.axhline(none["heldout_bpb"], color=AXIS, lw=1.2, zorder=1)
            curve(ax, g, BLUE, "grouping")
            curve(ax, ctl, AQUA, "prune rare contexts, then group", marker="D")
            curve(ax, prune, ORANGE, "pruning", marker="^")
            ax.plot([depth["mem_mb"]], [depth["heldout_bpb"]], "s", color=INK2, ms=8, zorder=4,
                    label=f"depth limit D − 1")
            lo = depth["mem_mb"]
            hi = max(prune["mem_mb"].max(), g["mem_mb"].max())
            ax.set_xlim(lo - 0.04 * (hi - lo), hi + 0.06 * (hi - lo))
            ax.set_ylim(*ylim)
            ax.set_title(title if r == 0 else "", fontsize=12.5)
            ax.tick_params(labelsize=10.5)
            if r == 1:
                ax.set_xlabel("memory (MB)", fontsize=12)
            if c == 0:
                ax.set_ylabel(f"D = {order}\nheld-out bpb")
            for t in (g, ctl, prune):
                rows.append(t.assign(order=order, variant=tag)[["order", "variant", "series", "point", "mem_mb", "heldout_bpb"]])
            # At the memory of grouping's best point, what does pruning get?
            gb = g.loc[g.heldout_bpb.idxmin()]
            at = float(np.interp(gb.mem_mb, prune["mem_mb"], prune["heldout_bpb"]))
            cb = ctl.loc[ctl.heldout_bpb.idxmin()]
            atc = float(np.interp(cb.mem_mb, prune["mem_mb"], prune["heldout_bpb"]))
            N.add(f"D={order} {tag}: floor {depth.mem_mb:.2f} MB; grouping best {gb.heldout_bpb:.3f} at {gb.mem_mb:.2f} MB, "
                  f"pruning interpolated there {at:.3f} (gap {gb.heldout_bpb - at:+.3f}); control best "
                  f"{cb.heldout_bpb:.3f} at {cb.mem_mb:.2f} MB, pruning there {atc:.3f} (gap {cb.heldout_bpb - atc:+.3f}); "
                  f"pruning's best {prune.heldout_bpb.min():.3f}")
    N.add("In every variant and at both orders the gap is positive: pruning is ahead at equal memory "
          + src("m4_mem_d5", "m4_mem_d4"))
    h, lab = axes[0, 0].get_legend_handles_labels()
    fig.legend(h, lab, loc="lower center", ncol=4, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.055, 1, 1))
    save(fig, out, "memory_sensitivity", pd.concat(rows))

    N.section("Memory-model sensitivity, binary: does the kennedy.xls-driven result survive?")
    for order in (5, 4):
        for tag, _ in MEM_VARIANTS:
            s = summary(f"m4_mem_d{order}", variant=tag)
            g, p = point(s, "binary", GROUP, "0.5"), best(s, "binary", "prune-greedy")
            N.add(f"D={order} {tag}: grouping at k=n_distinct/2 {g.heldout_bpb:.3f} at {g.mem_mb:.2f} MB; prune-greedy "
                  f"best {p.heldout_bpb:.3f} at {p.mem_mb:.2f} MB; none at {point(s, 'binary', 'none').mem_mb:.2f} MB")


def fig_memory_breakdown(out: Path, N: Numbers) -> None:
    """Slide 7 / backup: where the unbounded model's memory goes."""
    df = P.prepare(raw("m3_d5"))
    t = df[df["series"] == "none"].groupby("kind")[
        ["memory_lower_bytes", "memory_top_ctx_bytes", "memory_top_table_bytes", "memory_bytes"]].sum() / MB
    t = t.loc[["text", "binary"]]
    parts = [("memory_lower_bytes", "orders 0–4 (the same for every method)", AXIS, INK),
             ("memory_top_ctx_bytes", "order-5 context keys", VIOLET, "#ffffff"),
             ("memory_top_table_bytes", "order-5 count tables", GREEN, "#ffffff")]
    fig, ax = plt.subplots(figsize=(11, 3.0))
    y = [0.6, 0]
    left = np.zeros(2)
    for col, name, color, ink in parts:
        ax.barh(y, t[col], left=left, height=0.34, color=color, edgecolor=SURFACE, linewidth=2, label=name, zorder=3)
        for yy, lft, v, tot in zip(y, left, t[col], t["memory_bytes"]):
            ax.text(lft + v / 2, yy, f"{v:.1f} MB · {100 * v / tot:.0f}%", ha="center", va="center", color=ink, fontsize=11.5)
        left += t[col].to_numpy()
    ax.set_yticks(y)
    ax.set_ylim(-0.32, 0.92)
    ax.set_yticklabels(["18 text files", "6 binary files"], color=INK)
    ax.set_xlabel("modeled memory of the unbounded order-5 model at the end of the file (MB)")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3)
    fig.tight_layout()
    save(fig, out, "memory_breakdown", t.reset_index())
    N.section("Memory of the unbounded model (none) at D=5")
    for kind, r in t.iterrows():
        N.add(f"{kind}: {r.memory_bytes:.2f} MB = orders 0-4 {r.memory_lower_bytes:.2f} "
              f"({100 * r.memory_lower_bytes / r.memory_bytes:.0f}%) + order-5 keys {r.memory_top_ctx_bytes:.2f} "
              f"({100 * r.memory_top_ctx_bytes / r.memory_bytes:.0f}%) + order-5 tables {r.memory_top_table_bytes:.2f} "
              f"({100 * r.memory_top_table_bytes / r.memory_bytes:.0f}%) {src('m3_d5')}")


def fig_enwik7(out: Path, N: Numbers) -> None:
    """Slide 13 / backup: the same comparison on 10^7 bytes of enwik8."""
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.4))
    rows = []
    N.section("enwik7 (first 10^7 bytes of enwik8), one file")
    for ax, order in ((axes[0], 5), (axes[1], 4)):
        s = summary("m4_enwik7", order=order)
        g, ctl, prune = line(s, "text", GROUP), line(s, "text", CONTROL), line(s, "text", "prune-greedy")
        rnd = line(s, "text", "random")
        none, frozen = point(s, "text", "none"), point(s, "text", "none-frozen")
        depth = point(s, "text", "depth", str(order - 1))
        pre = point(s, "text", "lossless")
        ax.axhline(none["heldout_bpb"], color=AXIS, lw=1.2, zorder=1)
        curve(ax, g, BLUE, "grouping (merge cost, within last-byte buckets)")
        curve(ax, ctl, AQUA, "prune contexts seen < 3 times, then group", marker="D")
        curve(ax, prune, ORANGE, "pruning (greedy, by bits lost)", marker="^")
        ref(ax, depth["mem_mb"], depth["heldout_bpb"], f"depth limit {order - 1}", dx=9)
        lo, hi = depth["mem_mb"], max(prune["mem_mb"].max(), g["mem_mb"].max())
        ax.set_xlim(lo - 0.05 * (hi - lo), hi + 0.08 * (hi - lo))
        low = min(prune["heldout_bpb"].min(), g["heldout_bpb"].min(), none["heldout_bpb"])
        span = depth["heldout_bpb"] - low
        ax.set_ylim(low - 0.13 * span, depth["heldout_bpb"] + 0.3 * span)
        label(ax, ax.get_xlim()[1], none["heldout_bpb"], f"unbounded model, {none['mem_mb']:.0f} MB", dx=-4, dy=-10, ha="right")
        ax.set_title(f"enwik7, D = {order}")
        ax.set_xlabel("modeled memory (MB)")
        rows += [t.assign(order=order)[["order", "series", "point", "n_groups", "mem_mb", "heldout_bpb"]]
                 for t in (g, ctl, prune, rnd, s[s.series.isin(["none", "none-frozen", "depth", "lossless", "prune-count"])])]
        gb, cb, pb = g.loc[g.heldout_bpb.idxmin()], ctl.loc[ctl.heldout_bpb.idxmin()], prune.loc[prune.heldout_bpb.idxmin()]
        N.add(f"D={order}: none {none.heldout_bpb:.3f} at {none.mem_mb:.1f} MB; none-frozen {frozen.heldout_bpb:.3f} at "
              f"{frozen.mem_mb:.1f}; depth:{order - 1} {depth.heldout_bpb:.3f} at {depth.mem_mb:.1f}; lossless pre-pass "
              f"{pre.heldout_bpb:.3f} at {pre.mem_mb:.1f} {src('m4_enwik7')}")
        N.add(f"D={order}: prune-greedy " + ", ".join(f"{r.heldout_bpb:.3f}@{r.mem_mb:.1f}" for r in prune.itertuples())
              + f" (best {pb.heldout_bpb:.3f})")
        N.add(f"D={order}: grouping " + ", ".join(f"{r.heldout_bpb:.3f}@{r.mem_mb:.1f}" for r in g.itertuples())
              + f" (best {gb.heldout_bpb:.3f}); control " + ", ".join(f"{r.heldout_bpb:.3f}@{r.mem_mb:.1f}" for r in ctl.itertuples())
              + f" (best {cb.heldout_bpb:.3f}); random " + ", ".join(f"{r.heldout_bpb:.3f}@{r.mem_mb:.1f}" for r in rnd.itertuples()))
    axes[0].set_ylabel("held-out bits per byte")
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="lower center", ncol=3, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    save(fig, out, "enwik7", pd.concat(rows))


def numbers_misc(N: Numbers) -> None:
    N.section("Corpus")
    df = P.prepare(raw("m3_d5"))
    one = df[df["series"] == "none"]
    for kind, g in one.groupby("kind"):
        big = g.sort_values("n_bytes", ascending=False)
        N.add(f"{kind}: {len(g)} distinct files, {g.n_bytes.sum():,} bytes; largest: "
              + ", ".join(f"{r.file} {100 * r.n_bytes / g.n_bytes.sum():.0f}%" for r in big.head(3).itertuples())
              + f"; order-5 contexts at the split {int(g.n_ctx.sum()):,}, distinct distributions among them "
              f"{int(g.n_distinct.sum()):,} ({100 * g.n_distinct.sum() / g.n_ctx.sum():.0f}%) {src('m3_d5')}")
    k = one[one["file"] == "kennedy.xls"].iloc[0]
    N.add(f"kennedy.xls: {int(k.n_ctx):,} order-5 contexts at the split, {int(k.n_distinct)} distinct distributions")
    N.section("Binary, D=5 and D=4: best point per method")
    for order in (5, 4):
        s = summary(f"m3_d{order}")
        for series in ("none", "none-frozen", "prune-greedy", "prune-count", GROUP, "lossless", "random", "hash"):
            b = best(s, "binary", series)
            N.add(f"D={order} {series}: {b.heldout_bpb:.3f} at {b.mem_mb:.2f} MB")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(RESULTS / "slides"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    style()
    N = Numbers()
    numbers_misc(N)
    fig_memory_breakdown(out, N)
    fig_blind_sharing(out, N)
    fig_rq1_text(out, N)
    fig_learner(out, N)
    fig_distances(out, N)
    fig_byte_tree(out, N, REPO_ROOT / "work" / "grid" / "m3_d5")
    fig_hindsight(out, N)
    fig_rq3(out, N)
    fig_kennedy(out, N)
    fig_binary(out, N)
    fig_memory_sensitivity(out, N)
    if (RESULTS / "m4_enwik7.csv").is_file():
        fig_enwik7(out, N)
    (out / "numbers.txt").write_text(N.render())
    print(f"slides: numbers.txt; everything in {out}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
