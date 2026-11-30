"""Plots and summaries from a grid CSV (CLAUDE.md, Evaluation protocol).

Usage: .venv/bin/python -m harness.plot results/NAME.csv [--out results/plots]

Writes, for NAME:
  NAME_memory_<kind>.png      memory vs heldout_bpb, every method, summed over
                              the kind's distinct files (ptt5 = pic is dropped),
                              with the orders-below-D floor and depth:D-1 marked
  NAME_top_memory_<kind>.png  the same with memory above the floor on a log axis
  NAME_files.png              one small panel per file
  NAME_hindsight_<kind>.png   hindsight loss (bits per prefix byte) against the
                              real excess over none-frozen, per method point
  NAME_agg.csv                the aggregated points behind the plots
and prints the hindsight-vs-heldout rank correlations and a table of each
method's best point.

Series named with a trailing "m≥N" are the `+partial` control: contexts seen
fewer than N times are dropped and the rest grouped. Each keeps its parent
method's color and has its own marker, so the other series match older plots.

A "point" is a method at one size setting (k, k_frac, d, m, ...). Memory and
bits are summed over files so that a point means "this setting applied to the
whole set"; heldout_bpb is then total suffix bits / total suffix bytes. Seeded
methods are averaged over seeds, with a min-max band.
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

DUPLICATE_FILES = {"ptt5"}  # byte-identical to pic
POINT_COLS = ["method", "distance", "clustering", "bucket_L", "alpha", "point"]

BASELINE_STYLE = {
    "none": dict(color="black", marker="*", ms=13),
    "none-frozen": dict(color="black", marker="P", ms=9),
    "depth": dict(color="tab:gray", marker="s"),
    "prune-count": dict(color="tab:brown", marker="v"),
    "prune-greedy": dict(color="tab:red", marker="^"),
    "hash": dict(color="tab:olive", marker="x"),
    "random": dict(color="tab:pink", marker="d"),
    "lossless": dict(color="tab:cyan", marker="o", ms=9),
    "lossless+grow": dict(color="tab:cyan", marker="o", ms=9, mfc="none"),
    "lossless+partial": dict(color="tab:cyan", marker="X", ms=9),
}
GROUP_COLORS = ["tab:blue", "tab:orange", "tab:green", "tab:purple", "navy", "darkorange",
                "seagreen", "indigo", "teal", "goldenrod", "crimson", "slateblue"]


def series_name(r: pd.Series) -> str:
    m = r["method"]
    partial = f" m≥{int(r['min_count'])}" if m.endswith("+partial") else ""
    if not isinstance(r["clustering"], str) or not r["clustering"] or m.startswith("lossless"):
        return m + partial
    name = f"{r['clustering']}/{r['distance']}"
    if r["distance"] == "adaptive" and pd.notna(r["alpha"]):
        name += f" α={float(r['alpha']):g}"
    name += f" L={int(r['bucket_L'])}"
    if "+grow" in m:
        name += " +grow"
    if "+drop" in m:
        name += " +drop"
    return name + partial


def load(path: Path) -> pd.DataFrame:
    return prepare(pd.read_csv(path))


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """Grid rows ready to aggregate: one order and one memory variant at a time."""
    df = df[~df["file"].isin(DUPLICATE_FILES)].copy()
    for c in ("distance", "clustering", "k_of"):
        df[c] = df[c].astype(object).fillna("")  # an all-blank column is read as float
    if "min_count" not in df:  # CSVs from before the +partial control
        df["min_count"] = 1
    if "mem_variant" in df and df["mem_variant"].astype(object).fillna("").nunique() > 1:
        raise SystemExit("plot: this CSV holds several memory variants; see harness.slides")
    # The size setting that identifies a point across files.
    df["point"] = np.where(df["k_of"] == "", df["k"].astype(str), df["k_frac"].astype(str))
    df["series"] = df.apply(series_name, axis=1)
    df["alpha"] = df["alpha"].fillna(-1.0)
    return df


def aggregate(df: pd.DataFrame) -> pd.DataFrame:
    """One row per (kind, series, point, seed), summed over the kind's files.

    Points missing on some file are dropped, so every row is the same setting
    applied to every file of its kind.
    """
    n_files = df.groupby("kind")["file"].nunique()
    g = df.groupby(["kind", "series", "order", "seed", *POINT_COLS], dropna=False)
    agg = g.agg(
        n=("file", "nunique"),
        memory_bytes=("memory_bytes", "sum"),
        memory_lower_bytes=("memory_lower_bytes", "sum"),
        suffix_bits=("suffix_bits", "sum"),
        prefix_bits=("prefix_bits", "sum"),
        hindsight_loss_bits=("hindsight_loss_bits", "sum"),
        n_groups=("n_groups", "sum"),
        n_bytes=("n_bytes", "sum"),
        cluster_s=("cluster_s", "sum"),
    ).reset_index()
    agg = agg[agg["n"] == agg["kind"].map(n_files)].copy()
    # Suffix bytes per kind, exactly as ctc splits each file: n - floor(0.5 n).
    sb = df.groupby(["kind", "file"])["n_bytes"].first().groupby("kind").apply(lambda s: (s - np.floor(s * 0.5)).sum())
    agg["suffix_bytes"] = agg["kind"].map(sb)
    agg["prefix_bytes"] = agg["n_bytes"] - agg["suffix_bytes"]
    agg["heldout_bpb"] = agg["suffix_bits"] / agg["suffix_bytes"]
    agg["hindsight_bpb"] = agg["hindsight_loss_bits"] / agg["prefix_bytes"]
    return agg


def seed_summary(agg: pd.DataFrame) -> pd.DataFrame:
    """Mean over seeds with min and max, per (kind, series, point)."""
    g = agg.groupby(["kind", "series", "order", *POINT_COLS], dropna=False)
    out = g.agg(
        memory_bytes=("memory_bytes", "mean"),
        memory_lower_bytes=("memory_lower_bytes", "first"),
        heldout_bpb=("heldout_bpb", "mean"),
        bpb_min=("heldout_bpb", "min"),
        bpb_max=("heldout_bpb", "max"),
        hindsight_bpb=("hindsight_bpb", "mean"),
        n_groups=("n_groups", "mean"),
        n_seeds=("seed", "nunique"),
        cluster_s=("cluster_s", "mean"),
    ).reset_index()
    return out


def _style(series: str, palette: dict[str, str]) -> dict:
    base = series.split(" ")[0]
    if series in BASELINE_STYLE:
        return dict(BASELINE_STYLE[series])
    if base in BASELINE_STYLE:
        return dict(BASELINE_STYLE[base])
    st = dict(color=palette[series], marker="o", ms=5)
    if " +grow" in series:
        st["mfc"] = "none"
    if series.startswith("agglomerative"):
        st["marker"] = "D"
        st["ms"] = 4
    elif series.startswith("pairwise"):
        st["marker"] = "h"
    if " m≥" in series:
        st["marker"] = "X"
        st["ms"] = 8
    return st


def _palette(series: list[str]) -> dict[str, str]:
    def parent(s: str) -> str:
        return s.split(" m≥")[0]

    groups = sorted({parent(s) for s in series if s.split(" ")[0] not in BASELINE_STYLE})
    color = {s: GROUP_COLORS[i % len(GROUP_COLORS)] for i, s in enumerate(groups)}
    return {s: color[parent(s)] for s in series if s.split(" ")[0] not in BASELINE_STYLE}


def _draw(ax, summ: pd.DataFrame, x_col: str, palette: dict[str, str], order: int, label=True):
    for series, s in summ.groupby("series", sort=False):
        s = s.sort_values(x_col)
        st = _style(series, palette)
        single = series in ("none", "none-frozen") or series.startswith("lossless")
        ax.plot(s[x_col], s["heldout_bpb"], linestyle="none" if single else "-", lw=1.2,
                label=series if label else None, **st)
        if (s["n_seeds"] > 1).any():
            ax.fill_between(s[x_col], s["bpb_min"], s["bpb_max"], color=st["color"], alpha=0.15, lw=0)
    floor = summ["memory_lower_bytes"].iloc[0]
    if x_col == "memory_bytes":
        ax.axvline(floor, color="gray", ls=":", lw=1)
    d1 = summ[(summ["series"] == "depth") & (summ["point"] == str(order - 1))]
    if len(d1):
        ax.annotate(f"depth:{order - 1}", (d1[x_col].iloc[0], d1["heldout_bpb"].iloc[0]),
                    textcoords="offset points", xytext=(6, -12), fontsize=8, color="tab:gray")
    for name, dy in (("none", 8), ("none-frozen", -14)):
        p = summ[summ["series"] == name]
        if len(p):
            ax.annotate(name, (p[x_col].iloc[0], p["heldout_bpb"].iloc[0]),
                        textcoords="offset points", xytext=(6, dy), fontsize=8)


def plot_kind(summ: pd.DataFrame, kind: str, order: int, out: Path, name: str, palette) -> None:
    s = summ[summ["kind"] == kind].copy()
    if s.empty:
        return
    n_files = {"text": 18, "binary": 6}.get(kind, "")
    s["top_memory"] = s["memory_bytes"] - s["memory_lower_bytes"]
    floor = float(s["memory_lower_bytes"].iloc[0])
    none_mem = float(s.loc[s["series"] == "none", "memory_bytes"].max()) if (s["series"] == "none").any() else s["memory_bytes"].max()
    focus = s[~s["series"].isin(["depth", "hash"])]
    y_lo, y_hi = focus["heldout_bpb"].min() - 0.03, focus["heldout_bpb"].max() + 0.08
    for x_col, suffix, xlabel, log in (
        ("memory_bytes", "memory", "modeled memory, summed over files (bytes)", False),
        ("top_memory", "top_memory", "modeled memory above the orders-below-D floor (bytes)", True),
    ):
        fig, ax = plt.subplots(figsize=(10, 6.5))
        _draw(ax, s, x_col, palette, order)
        if log:
            ax.set_xscale("log")
        else:
            # Zoom on the range grouping can reach; depth:0..D-2 and hash's worst points are off-axis.
            ax.set_xlim(floor * 0.97, none_mem * 1.04)
            ax.set_ylim(y_lo, y_hi)
        ax.set_xlabel(xlabel)
        ax.set_ylabel("heldout bits per byte (suffix bits / suffix bytes, summed)")
        ax.set_title(f"{name}: {kind} files ({n_files} distinct), D = {order}, split 0.5"
                     + ("" if log else f"  (zoomed; depth:0–{order - 2} off-axis left)"))
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7, ncol=2, loc="upper right")
        fig.tight_layout()
        fig.savefig(out / f"{name}_{suffix}_{kind}.png", dpi=140)
        plt.close(fig)


def plot_files(df: pd.DataFrame, order: int, out: Path, name: str, palette) -> None:
    files = sorted(df["file"].unique(), key=lambda f: -df[df["file"] == f]["n_bytes"].iloc[0])
    ncol = 5
    nrow = int(np.ceil(len(files) / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(4.2 * ncol, 3.4 * nrow), squeeze=False)
    for ax, f in zip(axes.ravel(), files):
        d = df[df["file"] == f]
        g = d.groupby(["series", *POINT_COLS], dropna=False).agg(
            memory_bytes=("memory_bytes", "mean"), heldout_bpb=("heldout_bpb", "mean"),
            bpb_min=("heldout_bpb", "min"), bpb_max=("heldout_bpb", "max"),
            n_seeds=("seed", "nunique"), memory_lower_bytes=("memory_lower_bytes", "first"),
        ).reset_index()
        g["kind"] = d["kind"].iloc[0]
        _draw(ax, g, "memory_bytes", palette, order, label=False)
        ax.set_title(f"{f} ({d['kind'].iloc[0]}, {d['n_bytes'].iloc[0] // 1000} KB)", fontsize=9)
        ax.tick_params(labelsize=7)
        ax.grid(alpha=0.3)
    for ax in axes.ravel()[len(files):]:
        ax.axis("off")
    handles, labels = axes.ravel()[0].get_legend_handles_labels()
    series = list(dict.fromkeys(df["series"]))
    handles = [plt.Line2D([], [], **_style(s, palette), linestyle="-") for s in series]
    fig.legend(handles, series, loc="lower center", ncol=6, fontsize=8, bbox_to_anchor=(0.5, -0.01))
    fig.suptitle(f"{name}: memory (bytes) vs heldout bpb per file, D = {order}", y=1.0)
    fig.tight_layout(rect=(0, 0.06, 1, 0.99))
    fig.savefig(out / f"{name}_files.png", dpi=110, bbox_inches="tight")
    plt.close(fig)


def hindsight_report(summ: pd.DataFrame, out: Path, name: str, palette) -> pd.DataFrame:
    """Hindsight loss vs the real excess over none-frozen, with rank correlations."""
    rows = []
    for kind, s in summ.groupby("kind"):
        base = s[s["series"] == "none-frozen"]["heldout_bpb"]
        if base.empty:
            continue
        s = s[~s["series"].isin(["none", "none-frozen"]) & (s["series"] != "depth")].copy()
        s["excess_bpb"] = s["heldout_bpb"] - float(base.iloc[0])
        s = s[np.isfinite(s["hindsight_bpb"])]
        rho_all = stats.spearmanr(s["hindsight_bpb"], s["excess_bpb"]).statistic
        rows.append(dict(kind=kind, scope="all points", n=len(s), spearman=rho_all))
        # The +partial series mix pruning into the loss, so they are their own family.
        family = s["series"].str.split("/").str[0].str.split(" ").str[0]
        family = family.where(~s["series"].str.contains(" m≥"), family + "+partial")
        for fam, t in s.groupby(family):
            if len(t) >= 4 and t["hindsight_bpb"].nunique() > 1 and t["excess_bpb"].nunique() > 1:
                rows.append(dict(kind=kind, scope=fam, n=len(t),
                                 spearman=stats.spearmanr(t["hindsight_bpb"], t["excess_bpb"]).statistic))
        fig, ax = plt.subplots(figsize=(8, 6))
        for series, t in s.groupby("series", sort=False):
            st = _style(series, palette)
            ax.plot(t["hindsight_bpb"], t["excess_bpb"], linestyle="none", label=series, **st)
        ax.axhline(0, color="gray", lw=0.8)
        ax.set_xlabel("hindsight loss on the prefix (bits per prefix byte)")
        ax.set_ylabel("heldout bpb minus none-frozen's")
        ax.set_title(f"{name}: hindsight vs real loss, {kind} files (Spearman {rho_all:+.2f})")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7, ncol=2)
        fig.tight_layout()
        fig.savefig(out / f"{name}_hindsight_{kind}.png", dpi=140)
        plt.close(fig)
    return pd.DataFrame(rows)


def best_table(summ: pd.DataFrame) -> pd.DataFrame:
    """Each series' lowest heldout_bpb point per kind, with its memory."""
    idx = summ.groupby(["kind", "series"])["heldout_bpb"].idxmin()
    t = summ.loc[idx, ["kind", "series", "point", "memory_bytes", "memory_lower_bytes", "n_groups",
                       "heldout_bpb", "hindsight_bpb", "n_seeds"]].copy()
    t["mem_over_floor_kB"] = (t["memory_bytes"] - t["memory_lower_bytes"]) / 1000
    return t.sort_values(["kind", "heldout_bpb"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("csv")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    path = Path(args.csv)
    name = path.stem
    out = Path(args.out) if args.out else path.parent / "plots"
    out.mkdir(parents=True, exist_ok=True)

    df = load(path)
    orders = sorted(df["order"].unique())
    if len(orders) != 1:
        print(f"plot: expected one order per CSV, got {orders}", file=sys.stderr)
        return 1
    order = int(orders[0])
    agg = aggregate(df)
    summ = seed_summary(agg)
    summ.to_csv(out / f"{name}_agg.csv", index=False)
    palette = _palette(list(summ["series"].unique()))
    for kind in sorted(summ["kind"].unique()):
        plot_kind(summ, kind, order, out, name, palette)
    plot_files(df, order, out, name, palette)
    corr = hindsight_report(summ, out, name, palette)

    pd.set_option("display.width", 200)
    print(f"\n{name}: {df['file'].nunique()} distinct files, {len(df)} rows, D = {order}\n")
    print("Hindsight loss vs heldout excess, Spearman rank correlation:")
    print(corr.to_string(index=False, float_format=lambda x: f"{x:+.2f}"))
    print("\nBest point per method:")
    t = best_table(summ)
    print(t.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
    print(f"\nplots in {out}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
