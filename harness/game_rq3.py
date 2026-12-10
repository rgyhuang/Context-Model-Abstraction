"""The game-side check of RQ3: coarser-beats-finer in a game that has an opponent.

Usage:
  .venv/bin/python -m harness.game_rq3 run [--allow-dirty] [--jobs N]
  .venv/bin/python -m harness.game_rq3 report

`run` writes results/game_rq3.csv, one row per solve. `report` reads that
file only and writes results/game/: numbers.txt (every number the docs
quote), two figures and the tables behind them. Protocol and predictions
were fixed before the first run and committed with this module (668b820); the
report lists them with their outcomes (docs/writeup.tex, "A check in a game
with an opponent").

The compressor's RQ3 found that a coarser abstraction can beat a finer one,
and docs/results.md attributes it to estimation, not to the equilibrium
selection behind the abstraction pathologies of Waugh et al. (2009). Leduc
hold'em (harness.leduc) has both causes, and three measurements separate them:

- best representable: one player abstracted, the opponent not. The
  exploitability of that player's equilibrium strategy is the least any
  strategy in the abstraction can have, and it can only fall when the
  abstraction is refined (Waugh et al., Theorem 3). The counterpart of
  `hindsight_loss_bits`, and of CFR-BR (Johanson et al. 2013).
- abstract equilibrium: both players abstracted, the true chance
  distribution, CFR+ run to convergence. Not monotone in refinement in
  general: the pathology, which has no counterpart in the compressor.
- sampled chance: both players abstracted, and the solver sees chance only
  through T sampled deals (it solves the empirical game). Exploitability is
  still measured in the true game. The counterpart of `heldout_bpb`: T is the
  amount of data, and a finer abstraction spreads it over more information sets.

Abstractions: FULL (the null abstraction after the lossless merge of suits)
and the pair/no-pair family of Waugh et al. over a partition of the private
ranks. At 3 ranks, their four partitions. At 8 ranks, the partitions that
harness.clustering's k-means with the distribution-aware EMD (Johanson et al.
2013) gives for k = 8..1 on the hand-strength histograms.
"""

from __future__ import annotations

import argparse
import csv
import functools
import multiprocessing
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from harness import leduc as L
from harness.corpus import REPO_ROOT

RESULTS = REPO_ROOT / "results"
MBH = 500.0  # millibets per hand per chip: a small bet is 2 chips (Waugh et al. 2009)

WAUGH_PARTITIONS = (("J.Q.K", (0, 1, 2)), ("JQ.K", (0, 0, 1)), ("J.QK", (0, 1, 1)), ("JQK", (0, 0, 0)))
# Waugh et al. (2009), Table 1: "player's abstraction-opponent's abstraction", mb/h, first player.
WAUGH_TABLE_1 = (("FULL", "FULL", 0.0), ("J.Q.K", "FULL", 55.2), ("JQ.K", "FULL", 69.0), ("J.QK", "FULL", 126.3),
                 ("JQK", "FULL", 219.3), ("JQ.K", "JQ.K", 272.2), ("JQ.K", "J.Q.K", 274.1), ("FULL", "J.QK", 345.7),
                 ("FULL", "JQ.K", 348.9), ("J.Q.K", "J.Q.K", 359.9), ("J.Q.K", "JQ.K", 401.3), ("J.QK", "J.QK", 440.6),
                 ("FULL", "JQK", 459.5), ("FULL", "J.Q.K", 491.0), ("JQK", "JQK", 755.8))


@dataclass(frozen=True)
class Config:
    """The pre-registered protocol (committed in 668b820, before the first run)."""

    sizes: tuple[int, ...] = (3, 8)
    samples: tuple[int, ...] = (10, 30, 100, 300, 1000, 3000, 10_000, 30_000, 100_000)
    seeds: tuple[int, ...] = tuple(range(20))
    iter_true: int = 8000
    iter_sampled: int = 2000
    iter_check: int = 4000  # the convergence check: the sampled solves at `check_samples`, rerun
    check_samples: int = 1000


@dataclass(frozen=True)
class Job:
    ranks: int
    kind: str  # "true" (true chance), "sampled", "check"
    abs_p0: str
    abs_p1: str
    samples: int  # 0: the true distribution
    seed: int
    iterations: int


@functools.lru_cache(maxsize=None)
def abstractions(ranks: int) -> dict[str, tuple[L.Abstraction, str]]:
    """Name -> (abstraction, rank partition as text), finest first."""
    game = L.Leduc(ranks)
    out = {"FULL": (L.full(game), "")}
    if ranks == 3:
        parts = list(WAUGH_PARTITIONS)
    else:
        parts = [(f"k={k}", L.rank_partition(game, k)) for k in range(ranks, 0, -1)]
    for name, part in parts:
        out[name] = (L.pair_nopair(game, part, name), L.partition_name(part, "JQK" if ranks == 3 else None))
    return out


def chains(ranks: int) -> list[list[str]]:
    """Refinement chains, finest first: each abstraction refines the next. Checked, not assumed."""
    if ranks == 3:
        out = [["FULL", "J.Q.K", "JQ.K", "JQK"], ["FULL", "J.Q.K", "J.QK", "JQK"]]
    else:
        ks = [ranks]
        while ks[-1] > 1:
            ks.append(ks[-1] // 2)
        out = [["FULL"] + [f"k={k}" for k in ks]]
    table = abstractions(ranks)
    for chain in out:
        for fine, coarse in zip(chain, chain[1:]):
            if not table[fine][0].refines(table[coarse][0]):
                raise RuntimeError(f"{fine} does not refine {coarse} at {ranks} ranks")
    return out


def plan(cfg: Config) -> list[Job]:
    jobs = []
    for ranks in cfg.sizes:
        names = list(abstractions(ranks))
        if ranks == 3:  # every pairing, as in Waugh et al.'s Table 1
            pairs = [(a, b) for a in names for b in names]
        else:
            pairs = [(a, a) for a in names] + [p for a in names[1:] for p in ((a, "FULL"), ("FULL", a))]
        jobs += [Job(ranks, "true", a, b, 0, 0, cfg.iter_true) for a, b in pairs]
        jobs += [Job(ranks, "sampled", a, a, t, s, cfg.iter_sampled)
                 for a in names for t in cfg.samples for s in cfg.seeds]
        jobs += [Job(ranks, "check", a, a, cfg.check_samples, s, cfg.iter_check) for a in names for s in cfg.seeds]
    return jobs


def solve(job: Job) -> dict:
    """CFR+ in the (possibly sampled) abstract game, then exact best responses in the true game."""
    t0 = time.perf_counter()
    game = L.Leduc(job.ranks)
    table = abstractions(job.ranks)
    (a0, part0), (a1, part1) = table[job.abs_p0], table[job.abs_p1]
    weights = game.sample_deals(job.samples, job.seed) if job.samples else None
    profile = L.Solver(game, a0, a1, weights).run(job.iterations).average()
    ev = L.Evaluator(game)
    return {**asdict(job), "partition_p0": part0, "partition_p1": part1,
            "buckets_p0": a0.sizes[0], "buckets_p1": a1.sizes[0], "infosets_p0": a0.infosets, "infosets_p1": a1.infosets,
            "br_p0": ev.best_response(0, profile), "br_p1": ev.best_response(1, profile),
            "value_p0": ev.value(profile), "runtime_s": round(time.perf_counter() - t0, 3)}


COLUMNS = ["ranks", "kind", "abs_p0", "abs_p1", "partition_p0", "partition_p1", "buckets_p0", "buckets_p1",
           "infosets_p0", "infosets_p1", "samples", "seed", "iterations", "br_p0", "br_p1", "value_p0", "game_value",
           "eps_p0", "eps_p1", "exploitability", "git_rev", "runtime_s"]


def finish(rows: list[dict], git_rev: str) -> list[dict]:
    """Add the game value and what each seat's strategy gives up to a best response.

    The value is read off the converged solve of the unabstracted game: a best
    response to either side brackets it, and the midpoint is taken.
    ``eps_p0`` is the exploitability of player 0's strategy, the quantity of
    Waugh et al.'s Table 1; ``exploitability`` is the mean of the two seats.
    """
    value = {}
    for r in rows:
        if r["kind"] == "true" and r["abs_p0"] == r["abs_p1"] == "FULL":
            value[r["ranks"]] = 0.5 * (r["br_p0"] - r["br_p1"])
    for r in rows:
        v = value[r["ranks"]]
        r.update(game_value=v, eps_p0=r["br_p1"] + v, eps_p1=r["br_p0"] - v,
                 exploitability=0.5 * (r["br_p0"] + r["br_p1"]), git_rev=git_rev)
    return rows


class _Serial:
    """In-process stand-in for a Pool, for --jobs 1 and the tests."""

    def __enter__(self) -> _Serial:
        return self

    def __exit__(self, *exc) -> None:
        return None

    @staticmethod
    def imap(fn, items, chunksize: int = 1):
        return map(fn, items)


def run(cfg: Config, out: Path, jobs: int, git_rev: str) -> int:
    todo = plan(cfg)
    print(f"game_rq3: {len(todo)} solves on {jobs} processes", flush=True)
    t0 = time.time()
    rows = []
    with multiprocessing.get_context("spawn").Pool(jobs) if jobs > 1 else _Serial() as pool:
        for i, row in enumerate(pool.imap(solve, todo, chunksize=4), 1):
            rows.append(row)
            if i % 200 == 0 or i == len(todo):
                print(f"game_rq3: {i}/{len(todo)} ({time.time() - t0:.0f}s)", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(finish(rows, git_rev))
    print(f"game_rq3: wrote {out}")
    return 0


# ---------- report ----------


def load(path: Path):
    import pandas as pd

    df = pd.read_csv(path, keep_default_na=False)
    df["mbh"] = MBH * df["exploitability"]
    df["mbh_p0"], df["mbh_p1"] = MBH * df["eps_p0"], MBH * df["eps_p1"]
    return df


def representable(df, ranks: int):
    """Per abstraction: the least exploitability any strategy in it can have, by seat (mb/h)."""
    import pandas as pd

    t = df[(df["ranks"] == ranks) & (df["kind"] == "true")]
    rows = []
    for name in abstractions(ranks):
        seat0 = t[(t["abs_p0"] == name) & (t["abs_p1"] == "FULL")]["mbh_p0"].iloc[0]
        seat1 = t[(t["abs_p0"] == "FULL") & (t["abs_p1"] == name)]["mbh_p1"].iloc[0]
        rows.append({"abstraction": name, "seat0": seat0, "seat1": seat1, "mean": 0.5 * (seat0 + seat1)})
    return pd.DataFrame(rows).set_index("abstraction")


def converged(df, ranks: int):
    """Per abstraction: both players in it, true chance (mb/h)."""
    t = df[(df["ranks"] == ranks) & (df["kind"] == "true") & (df["abs_p0"] == df["abs_p1"])]
    t = t.set_index("abs_p0").loc[list(abstractions(ranks))]
    return t[["mbh_p0", "mbh_p1", "mbh", "infosets_p0", "partition_p0"]].rename(
        columns={"mbh_p0": "seat0", "mbh_p1": "seat1", "mbh": "mean", "infosets_p0": "infosets",
                 "partition_p0": "partition"})


def sampled(df, ranks: int, kind: str = "sampled"):
    """Mean, min and max over seeds of the true exploitability (mb/h): index abstraction, columns T."""
    t = df[(df["ranks"] == ranks) & (df["kind"] == kind)]
    g = t.groupby(["abs_p0", "samples"])["mbh"]
    order = list(abstractions(ranks))
    return tuple(x.unstack("samples").loc[order] for x in (g.mean(), g.min(), g.max()))


def refinement_pairs(ranks: int) -> list[tuple[str, str]]:
    """Every (finer, coarser) pair of distinct abstractions where the first refines the second."""
    table = abstractions(ranks)
    return [(a, b) for a in table for b in table if a != b and table[a][0].refines(table[b][0])]


def report(csv_path: Path, out: Path) -> int:
    import pandas as pd
    from scipy import stats

    from harness import slides as S

    df = load(csv_path)
    revs = "/".join(sorted(df["git_rev"].astype(str).unique()))
    src = f"[{csv_path.name} @ {revs}]"
    out.mkdir(parents=True, exist_ok=True)
    S.style()
    N = S.Numbers()
    cfg = {k: sorted(df[df["kind"] == k]["iterations"].unique().tolist()) for k in ("true", "sampled", "check")}
    seeds = df[df["kind"] == "sampled"]["seed"].nunique()

    N.section(f"Setup {src}")
    N.add("Exploitability is in millibets per hand (mb/h; 1 chip = 500 mb), measured in the full game by exact best "
          "response. 'seat 0' is the first player's strategy, as in Waugh et al. (2009), Table 1; 'mean' is over the "
          f"two seats. CFR+ iterations: true chance {cfg['true']}, sampled chance {cfg['sampled']}, convergence check "
          f"{cfg['check']}. Sampled chance: {seeds} seeds, the same sampled deals for every abstraction at a seed.")
    for ranks in sorted(df["ranks"].unique()):
        t = df[(df["ranks"] == ranks) & (df["kind"] == "true")]
        f = t[(t["abs_p0"] == "FULL") & (t["abs_p1"] == "FULL")].iloc[0]
        c = converged(df, ranks)
        N.add(f"{ranks} ranks: game value {f.game_value:+.6f} chips for player 0; the unabstracted game solved to "
              f"{f.mbh:.3f} mb/h. Abstractions (information sets per player): "
              + "; ".join(f"{n} ({int(r.infosets)}{', ' + r.partition if r.partition else ''})" for n, r in c.iterrows())
              + ". Refinement chains: " + " | ".join(" > ".join(ch) for ch in chains(ranks)))

    if 3 in df["ranks"].unique():
        t = df[(df["ranks"] == 3) & (df["kind"] == "true")].set_index(["abs_p0", "abs_p1"])
        N.section(f"Validation: Waugh et al. (2009), Table 1, limit Leduc hold'em {src}")
        rows = []
        for a, b, published in WAUGH_TABLE_1:
            ours = t.loc[(a, b), "mbh_p0"]
            rows.append({"player": a, "opponent": b, "published": published, "ours": ours,
                         "selection_free": b == "FULL"})
        w = pd.DataFrame(rows)
        w.to_csv(out / "waugh_table1.csv", index=False)
        free = w[w["selection_free"]]
        N.add("Opponent not abstracted (the entry does not depend on which equilibrium a solver returns), published / "
              "ours: " + "; ".join(f"{r.player}-{r.opponent} {r.published:.1f} / {r.ours:.1f}" for r in free.itertuples())
              + f". Largest difference {np.abs(free['ours'] - free['published']).max():.2f} mb/h.")
        rest = w[~w["selection_free"]]
        N.add("Opponent abstracted (the abstract game has many equilibria; theirs is CPLEX's, ours is CFR+'s), "
              "published / ours: "
              + "; ".join(f"{r.player}-{r.opponent} {r.published:.1f} / {r.ours:.1f}" for r in rest.itertuples()))

    tables = {}
    for ranks in sorted(df["ranks"].unique()):
        rep, conv = representable(df, ranks), converged(df, ranks)
        mean, lo, hi = sampled(df, ranks)
        tables[ranks] = (rep, conv, mean, lo, hi)
        pairs = refinement_pairs(ranks)
        names = list(conv.index)

        N.section(f"{ranks} ranks, P1: the best a strategy in the abstraction can do (opponent not abstracted) {src}")
        N.add("seat 0 / seat 1 / mean: " + "; ".join(f"{n} {r.seat0:.1f} / {r.seat1:.1f} / {r['mean']:.1f}"
                                                      for n, r in rep.iterrows()))
        bad = [(a, b, s) for a, b in pairs for s in ("seat0", "seat1") if rep.loc[a, s] > rep.loc[b, s] + 0.5]
        N.add(f"Refinement pairs (finer, coarser): {len(pairs)}. Pairs where the finer one is worse by more than "
              f"0.5 mb/h in either seat: {len(bad)}" + (f" {bad}" if bad else "") + ".")

        N.section(f"{ranks} ranks, P2: abstract equilibrium, both players abstracted, true chance {src}")
        N.add("seat 0 / seat 1 / mean: " + "; ".join(f"{n} {r.seat0:.1f} / {r.seat1:.1f} / {r['mean']:.1f}"
                                                      for n, r in conv.iterrows()))
        for col in ("seat0", "seat1", "mean"):
            worse = [(a, b, conv.loc[a, col] - conv.loc[b, col]) for a, b in pairs if conv.loc[a, col] > conv.loc[b, col] + 1.0]
            N.add(f"{col}: refinement pairs where the finer abstraction is more exploitable by more than 1 mb/h: "
                  f"{len(worse)} of {len(pairs)}"
                  + ("" if not worse else ": " + "; ".join(f"{a} over {b} by {d:.1f}" for a, b, d in worse)))

        N.section(f"{ranks} ranks, P3 and P4: sampled chance, both players abstracted {src}")
        for n in names:
            N.add(f"{n}: " + "; ".join(f"T={t} {mean.loc[n, t]:.1f} [{lo.loc[n, t]:.1f}, {hi.loc[n, t]:.1f}]"
                                       for t in mean.columns) + f"; true chance {conv.loc[n, 'mean']:.1f}")
        s = df[(df["ranks"] == ranks) & (df["kind"] == "sampled")]
        best_sizes = []
        for t in mean.columns:
            best = mean[t].idxmin()
            coarse = mean[t].drop("FULL").idxmin()
            per_seed = s[s["samples"] == t].pivot(index="seed", columns="abs_p0", values="mbh")
            wins = int((per_seed[coarse] < per_seed["FULL"]).sum())
            best_sizes.append(int(conv.loc[best, "infosets"]))
            N.add(f"T={t}: best {best} ({int(conv.loc[best, 'infosets'])} information sets) at {mean.loc[best, t]:.1f}; "
                  f"FULL {mean.loc['FULL', t]:.1f}; FULL minus the best coarser one ({coarse}) "
                  f"{mean.loc['FULL', t] - mean.loc[coarse, t]:+.1f}, coarser ahead on {wins} of {len(per_seed)} seeds")
        mono = all(a <= b for a, b in zip(best_sizes, best_sizes[1:]))
        first_full = next((int(t) for t in mean.columns if mean[t].idxmin() == "FULL"), None)
        N.add(f"Information sets of the best abstraction by T: {best_sizes}; non-decreasing in T: {mono}. "
              f"Smallest T at which FULL is the best: {first_full}.")
        big = mean.columns[-1]
        gap = (mean[big] - conv["mean"]).abs()
        N.add(f"At T={big} each abstraction is within {gap.max():.1f} mb/h of its true-chance value "
              f"(largest gap: {gap.idxmax()}).")
        still = [(a, b) for a, b in pairs if conv.loc[a, "mean"] > conv.loc[b, "mean"] + 1.0]
        N.add(f"Refinement pairs that are non-monotone under true chance (mean of seats): {len(still)}; of these, "
              f"still non-monotone at T={big}: {sum(mean.loc[a, big] > mean.loc[b, big] for a, b in still)}.")

        N.section(f"{ranks} ranks, P5: does the best-representable measure rank abstractions as realised? {src}")
        rho = {f"T={t}": stats.spearmanr(rep["mean"], mean[t]).statistic for t in mean.columns}
        rho["true chance"] = stats.spearmanr(rep["mean"], conv["mean"]).statistic
        N.add(f"Spearman rank correlation over the {len(names)} abstractions between best-representable and realised "
              "exploitability (mean of seats): " + "; ".join(f"{k} {v:+.2f}" for k, v in rho.items()))

        N.section(f"{ranks} ranks: convergence check {src}")
        cm, _, _ = sampled(df, ranks, "check")
        t_check = cm.columns[0]
        both = df[(df["ranks"] == ranks) & (df["samples"] == t_check) & (df["kind"].isin(["sampled", "check"]))]
        per = both.pivot(index=["abs_p0", "seed"], columns="kind", values="mbh")
        d = (per["check"] - per["sampled"])
        N.add(f"T={t_check}, every abstraction and seed, {cfg['check']} against {cfg['sampled']} iterations: the mean "
              f"over seeds moves by at most {(cm[t_check] - mean[t_check]).abs().max():.2f} mb/h "
              f"({(cm[t_check] - mean[t_check]).abs().idxmax()}); a single solve by at most {d.abs().max():.2f} mb/h, "
              f"median {d.abs().median():.3f}.")

    fig_samples(out, tables)
    fig_sizes(out, tables)
    text = N.render().replace("Numbers quoted in docs/presentation-outline.md, written by harness.slides.",
                              "The game-side check of RQ3 (post-freeze, 2026-12-05), written by harness.game_rq3.")
    text = text.replace("bpb = heldout bits per byte; memory in MB (10^6 bytes) of the modeled layout.",
                        "Leduc hold'em with 3 and 8 ranks. Protocol: docs/progress.md, 'Pre-registered 2026-12-05'.")
    (out / "numbers.txt").write_text(text)
    print(f"game_rq3: wrote {out}")
    return 0


def _shown(ranks: int) -> list[str]:
    """The abstractions the figures draw: all five at 3 ranks, the refinement chain at 8."""
    return list(abstractions(ranks)) if ranks == 3 else chains(ranks)[0]


def fig_samples(out: Path, tables: dict) -> None:
    """Exploitability in the true game against the number of sampled deals, one line per abstraction."""
    import pandas as pd

    from harness import slides as S
    from harness.slides import AQUA, BLUE, INK, INK2, ORANGE, VIOLET, plt

    colors = [INK, BLUE, AQUA, VIOLET, ORANGE]
    fig, axes = plt.subplots(1, len(tables), figsize=(7.2 * len(tables), 5.6), squeeze=False)
    rows = []
    for ax, (ranks, (rep, conv, mean, lo, hi)) in zip(axes[0], tables.items()):
        x = mean.columns.to_numpy(dtype=float)
        for name, color in zip(_shown(ranks), colors):
            label = f"{name}  ({int(conv.loc[name, 'infosets'])})"
            ax.plot(x, mean.loc[name], color=color, marker="o", label=label, lw=2.6 if name == "FULL" else 2.0)
            ax.fill_between(x, lo.loc[name], hi.loc[name], color=color, alpha=0.12, lw=0)
            true = conv.loc[name, "mean"]
            if true > 1.0:
                ax.plot([x[-1] * 1.6, x[-1] * 3.2], [true, true], color=color, lw=2.0)
            for t in mean.columns:
                rows.append({"ranks": ranks, "abstraction": name, "samples": t, "mean": mean.loc[name, t],
                             "min": lo.loc[name, t], "max": hi.loc[name, t], "true_chance": true})
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(x[0] / 1.4, x[-1] * 3.6)
        ax.set_xlabel("sampled deals the solver sees (T)")
        ax.set_title(f"Leduc hold'em, {ranks} ranks")
        ax.annotate("true\nchance", (x[-1] * 2.3, ax.get_ylim()[0]), textcoords="offset points", xytext=(0, 6),
                    ha="center", va="bottom", color=INK2, fontsize=10.5)
        ax.legend(title="abstraction (information sets per player)", title_fontsize=11, loc="lower left")
    axes[0][0].set_ylabel("exploitability in the true game (mb/h)")
    fig.tight_layout()
    S.save(fig, out, "game_samples", pd.DataFrame(rows))


def fig_sizes(out: Path, tables: dict) -> None:
    """The three measurements against abstraction size, coarsest to finest."""
    import pandas as pd

    from harness import slides as S
    from harness.slides import AQUA, BLUE, INK, ORANGE, VIOLET, plt

    fig, axes = plt.subplots(1, len(tables), figsize=(7.2 * len(tables), 5.6), squeeze=False)
    rows = []
    for ax, (ranks, (rep, conv, mean, lo, hi)) in zip(axes[0], tables.items()):
        names = list(conv.index)[::-1]  # coarsest first
        pos = np.arange(len(names))
        cols = list(mean.columns)
        picks = [cols[0], cols[len(cols) // 3], cols[2 * len(cols) // 3]]
        series = [("best a strategy in it can do", rep.loc[names, "mean"], INK, "s", 2.6)]
        series += [(f"equilibrium of {t:,} sampled deals", mean.loc[names, t], c, "o", 2.0)
                   for t, c in zip(picks, (ORANGE, VIOLET, AQUA))]
        series += [("equilibrium under true chance", conv.loc[names, "mean"], BLUE, "D", 2.6)]
        for label, y, color, marker, lw in series:
            ax.plot(pos, y.to_numpy(), color=color, marker=marker, lw=lw, label=label)
            rows += [{"ranks": ranks, "abstraction": n, "infosets": int(conv.loc[n, "infosets"]), "series": label,
                      "mbh": v} for n, v in zip(names, y.to_numpy())]
        ax.set_xticks(pos)
        ax.set_xticklabels([f"{n}\n{int(conv.loc[n, 'infosets'])}" for n in names], fontsize=10.5)
        ax.set_yscale("symlog", linthresh=10)
        ax.set_ylim(0, 1.6 * max(float(np.max(y.to_numpy())) for _, y, _, _, _ in series))
        ax.set_xlabel("abstraction, coarsest to finest (information sets per player)")
        ax.set_title(f"Leduc hold'em, {ranks} ranks")
    axes[0][0].set_ylabel("exploitability in the true game (mb/h)")
    handles, labels = axes[0][-1].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.11, 1, 1))
    S.save(fig, out, "game_sizes", pd.DataFrame(rows))


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--allow-dirty", action="store_true")
    r.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    r.add_argument("--out", type=Path, default=RESULTS / "game_rq3.csv")
    p = sub.add_parser("report")
    p.add_argument("--csv", type=Path, default=RESULTS / "game_rq3.csv")
    p.add_argument("--out", type=Path, default=RESULTS / "game")
    args = ap.parse_args()
    if args.cmd == "report":
        return report(args.csv, args.out)
    dirty = bool(_git("status", "--porcelain", "--", "ctc", "harness", "scripts", "configs"))
    if dirty and not args.allow_dirty:
        print("game_rq3: the tree is dirty; commit first (or --allow-dirty, which marks the rows -dirty)",
              file=sys.stderr)
        return 1
    return run(Config(), args.out, args.jobs, _git("rev-parse", "HEAD")[:12] + ("-dirty" if dirty else ""))


if __name__ == "__main__":
    sys.exit(main())
