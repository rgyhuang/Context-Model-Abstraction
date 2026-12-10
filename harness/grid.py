"""Grid runner: a TOML config -> results/NAME.csv, one row per (file, method, point, seed).

Usage: .venv/bin/python -m harness.grid configs/NAME.toml [--allow-dirty] [--jobs N]
       [--files a,b,...] [--dry-run]

For every file and order the runner takes `ctc counts` on the prefix once,
resolves each method's size points (fractions of n_ctx, the number of order-D
contexts at the split) to integers, builds the group files it needs with the
clustering code in this package, and evaluates everything with `ctc eval`,
which computes every reported metric (CLAUDE.md, Evaluation protocol). Group
files and counts live under work/grid/NAME/ (not committed); the CSV records
the config, seed and git commit, from which they are reproducible.

Agglomerative clustering runs once per (file, order, distance, alpha, L) and
yields every k, plus the no-gain stop (k = 0, the RQ3 setting).

A grouping's hindsight loss is also computed in Python and must agree with
`ctc eval`'s (column hindsight_py_bits); a mismatch aborts the run. For a
min_count grouping that is the pruning part (from the order D-1 counts) plus
the grouping part, as in ctc.

The run resumes: rows already in the CSV (same key) are kept, not recomputed.
Refuses to run on a dirty tree unless --allow-dirty.

Config keys (see configs/*.toml):
  name, orders, split, seeds, fractions, files ("corpus" or a list of names)
  work = "OTHER" reuses work/grid/OTHER/ (its counts and group files, which
  depend only on the file, order, split, recipe, k and seed) instead of
  work/grid/NAME/. Do not run two grids on one work directory at once.
  mem_ctx_bytes, mem_map_factor, mem_static_frozen change the memory-model
  constants of every row. [[memory]] tables (tag = "...", plus any of those
  three keys) run every row once per variant: the bits are the same, the
  memory differs, and the CSV's mem_variant column holds the tag.
  fractions are of n_ctx for baselines and of n_distinct (points after the
  lossless pre-pass) for groupings; the CSV's k_of column says which
  [[baseline]]  method = none | none-frozen | depth | prune-count | prune-greedy |
                hash | random;  values = [...] (depth d, prune-count m) or
                fractions = [...] (kept fraction for prune-greedy, K/n for hash,
                k/n for random); seeds = [...] optional override
  [[grouping]]  clustering = lossless | kmeans | agglomerative | pairwise;
                distance; bucket_L; alpha (number or list, default 1/256);
                fractions (list) or k = 0 for the no-gain stop; grow = true for
                `+grow`; seeds optional override (ignored for seed-free methods);
                distance = "emd_succ" (kmeans only) also takes `ctc counts
                --order 1` of the prefix, for its ground distance;
                min_count = m > 1 clusters only contexts seen >= m times and
                drops the rest (`+partial`), with fractions of the n_distinct
                among those survivors;
                distance = "parent" (agglomerative only) is the merge cost
                measured against the parent, and takes `ctc counts --order d`
                for d < D to build the parents' predictions; drop = true
                (with distance "parent") lets a group whose table does not pay
                for itself fall back to its members' parents (`+partial`,
                method "group+drop")
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import time
import tomllib
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import numpy as np

from harness import clustering as cl
from harness.corpus import ENWIK_FILES, FILES, REPO_ROOT, CorpusFile
from harness.counts import Counts, load_counts, load_groups, write_groups
from harness.distances import (DATA_DISTANCES, DEFAULT_ALPHA, FeatureDistance, blend_predictions, order1_matrix,
                               successor_emd)

CTC = REPO_ROOT / "ctc" / "target" / "release" / "ctc"
WORK = REPO_ROOT / "work" / "grid"

# CLAUDE.md's columns first, then extras.
COLUMNS = [
    "file", "method", "distance", "clustering", "bucket_L", "k", "alpha", "order", "split",
    "heldout_bpb", "hindsight_loss_bits", "memory_bytes", "n_ctx", "n_distinct", "n_groups",
    "mem_ctx_bytes", "mem_table_base", "mem_table_per_sym", "mem_group_bits", "seed", "git_rev",
    "runtime_s",
    # extras
    "kind", "k_frac", "n_bytes", "prefix_bits", "suffix_bits", "memory_lower_bytes",
    "memory_top_ctx_bytes", "memory_top_table_bytes", "mem_map_factor", "mem_shared_extra",
    "hindsight_py_bits", "cluster_s", "k_of", "spec", "min_count", "mem_static_frozen", "mem_variant",
]
KEY = ("file", "order", "split", "method", "distance", "clustering", "bucket_L", "k", "alpha", "seed",
       "min_count", "mem_variant")

# The alpha in the key of a row that has none (a blank in the CSV); not a default.
NO_ALPHA = 0.5

SEEDED_BASELINES = {"random"}
SEEDED_CLUSTERINGS = {"kmeans", "pairwise"}


@dataclass(frozen=True)
class Job:
    """One CSV row to produce."""

    file: str
    kind: str
    relpath: str
    order: int
    split: float
    method: str  # baseline name, "lossless", "group" or "group+grow"
    k: int  # the spec's own parameter (d, m, n dropped, K, k); 0 for none/lossless/no-gain
    k_frac: float | None
    seed: int
    k_of: str = ""  # what k_frac is a fraction of: "n_ctx" (baselines) or "n_distinct" (groupings)
    distance: str = ""
    clustering: str = ""
    bucket_L: int = 0
    alpha: float = NO_ALPHA
    grow: bool = False
    min_count: int = 1  # > 1: cluster only contexts seen that often, drop the rest (+partial)
    drop: bool = False  # groups whose table does not pay fall back to the parents (+partial)
    mem_variant: str = ""  # tag of a [[memory]] variant; "" = the config's own constants

    def key(self) -> tuple:
        return (self.file, self.order, self.split, self.method, self.distance, self.clustering,
                self.bucket_L, self.k, self.alpha, self.seed, self.min_count, self.mem_variant)


@dataclass
class Plan:
    name: str
    orders: list[int]
    split: float
    seeds: list[int]
    fractions: list[float]
    files: list[CorpusFile]
    baselines: list[dict]
    groupings: list[dict]
    mem_args: list[str] = field(default_factory=list)
    memory: dict[str, list[str]] = field(default_factory=dict)  # variant tag -> extra ctc flags
    work: str = ""  # another config's work directory to reuse; "" = this config's own


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


def _ctc(*args: str) -> dict:
    r = subprocess.run([str(CTC), *args], cwd=REPO_ROOT, capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"ctc {' '.join(args)} failed: {r.stderr.strip()[:500]}")
    return json.loads(r.stdout)


def load_plan(path: Path) -> Plan:
    cfg = tomllib.loads(path.read_text())
    name = cfg.get("name", path.stem)
    files_cfg = cfg.get("files", "corpus")
    known = {f.name: f for f in FILES + ENWIK_FILES}
    if files_cfg == "corpus":
        files = list(FILES)
    else:
        missing = [n for n in files_cfg if n not in known]
        if missing:
            raise ValueError(f"unknown files {missing}")
        files = [known[n] for n in files_cfg]
    memory: dict[str, list[str]] = {}
    for variant in cfg.get("memory", []):
        tag = str(variant["tag"])
        if not tag or tag in memory:
            raise ValueError(f"[[memory]] needs a distinct, non-empty tag, got {tag!r}")
        memory[tag] = mem_flags(variant)
    return Plan(
        name=name,
        orders=[int(o) for o in cfg.get("orders", [5])],
        split=float(cfg.get("split", 0.5)),
        seeds=[int(s) for s in cfg.get("seeds", [0])],
        fractions=[float(f) for f in cfg.get("fractions", [0.5, 0.25, 0.125, 0.0625, 0.03125, 0.015625])],
        files=files,
        baselines=cfg.get("baseline", []),
        groupings=cfg.get("grouping", []),
        mem_args=mem_flags(cfg),
        memory=memory,
        work=str(cfg.get("work", "")),
    )


def mem_flags(cfg: dict) -> list[str]:
    """The ctc flags for the memory-model keys present in a config table."""
    args: list[str] = []
    for key, flag in (("mem_ctx_bytes", "--mem-ctx-bytes"), ("mem_map_factor", "--mem-map-factor")):
        if key in cfg:
            args += [flag, str(cfg[key])]
    if cfg.get("mem_static_frozen", False):
        args.append("--mem-static-frozen")
    return args


def frac_to_k(n_ctx: int, frac: float) -> int:
    return max(1, int(round(n_ctx * frac)))


def expand_jobs(plan: Plan, f: CorpusFile, order: int, n_ctx: int, n_distinct: int,
                survivors: dict[int, int] | None = None) -> list[Job]:
    """Every row for one file and order.

    Baseline sizes are fractions of n_ctx (CLAUDE.md's sweep). Grouping sizes
    are fractions of n_distinct, the points left after the lossless pre-pass,
    because no clustering can have more groups than that: on kennedy.xls
    123,444 contexts collapse to 1,415 points, so fractions of n_ctx would all
    land on the pre-pass. For a min_count grouping they are fractions of the
    points left among the contexts it keeps: ``survivors[min_count]``.
    """
    jobs: list[Job] = []
    base = dict(file=f.name, kind=f.kind, relpath=f.relpath, order=order, split=plan.split)

    for b in plan.baselines:
        m = b["method"]
        seeds = b.get("seeds", plan.seeds) if m in SEEDED_BASELINES else [0]
        if m in ("none", "none-frozen"):
            jobs.append(Job(**base, method=m, k=0, k_frac=None, seed=0))
        elif m in ("depth", "prune-count"):
            for v in b["values"]:
                if m == "depth" and int(v) >= order:
                    continue
                jobs.append(Job(**base, method=m, k=int(v), k_frac=None, seed=0))
        elif m in ("prune-greedy", "hash", "random"):
            for frac in b.get("fractions", plan.fractions):
                kept = frac_to_k(n_ctx, frac)
                k = n_ctx - kept if m == "prune-greedy" else kept
                for s in seeds:
                    jobs.append(Job(**base, method=m, k=k, k_frac=frac, seed=s, k_of="n_ctx"))
        else:
            raise ValueError(f"unknown baseline method {m!r}")

    for g in plan.groupings:
        clustering = g["clustering"]
        if clustering not in cl.CLUSTERINGS:
            raise ValueError(f"unknown clustering {clustering!r}")
        distance = g.get("distance", "")
        L = int(g.get("bucket_L", 0))
        grow = bool(g.get("grow", False))
        min_count = int(g.get("min_count", 1))
        drop = bool(g.get("drop", False))
        if distance == "parent" and clustering != "agglomerative":
            raise ValueError("the parent merge cost is implemented for agglomerative clustering only")
        if drop and distance != "parent":
            raise ValueError("drop = true needs distance = \"parent\"")
        n_points = n_distinct if min_count <= 1 else (survivors or {})[min_count]
        alphas = g.get("alpha", DEFAULT_ALPHA)
        alphas = [float(a) for a in (alphas if isinstance(alphas, list) else [alphas])]
        if distance != "adaptive":
            alphas = [NO_ALPHA]
        seeds = g.get("seeds", plan.seeds) if clustering in SEEDED_CLUSTERINGS else [0]
        suffix = ("+grow" if grow else "") + ("+partial" if min_count > 1 else "") + ("+drop" if drop else "")
        method = "group" + suffix
        if clustering == "lossless":
            jobs.append(Job(**base, method="lossless" + suffix, k=0, k_frac=None, seed=0,
                            clustering="lossless", bucket_L=L, grow=grow, min_count=min_count))
            continue
        points: list[tuple[int, float | None]] = []
        if "fractions" in g:
            points += [(frac_to_k(n_points, fr), fr) for fr in g["fractions"]]
        if int(g.get("k", -1)) == 0:
            points.append((0, None))  # the no-gain stop
        if not points:
            points = [(frac_to_k(n_points, fr), fr) for fr in plan.fractions]
            # The no-gain stop is only meaningful when costs can be < 0.
            if clustering == "agglomerative" and distance == "adaptive":
                points.append((0, None))
        for alpha in alphas:
            for k, frac in points:
                if k == 0 and clustering != "agglomerative":
                    continue
                for s in seeds:
                    jobs.append(Job(**base, method=method, k=k, k_frac=frac, seed=s,
                                    distance=distance, clustering=clustering, bucket_L=L,
                                    alpha=alpha, grow=grow, k_of="n_distinct", min_count=min_count,
                                    drop=drop))
    if plan.memory:  # every row once per memory variant: same bits, different memory
        jobs = [replace(j, mem_variant=tag) for tag in plan.memory for j in jobs]
    return jobs


def _counts_path(work: Path, f: CorpusFile, order: int, split: float) -> Path:
    return work / "counts" / f"{f.name}_D{order}_s{split}.tsv"


def count_points(counts_tsv: Path, min_count: int = 1) -> tuple[int, int]:
    """(n_ctx, n_distinct): contexts in the prefix, and the pre-pass points among
    those seen at least ``min_count`` times."""
    c = load_counts(counts_tsv)
    kept = c.counts[cl.min_count_mask(c.counts, min_count)]
    return c.n_ctx, cl.lossless_prepass(kept).n if kept.shape[0] else 0


def survivor_points(plan: Plan, counts_tsv: Path) -> dict[int, int]:
    """n_distinct among the survivors, for every min_count > 1 the plan uses."""
    wanted = sorted({int(g["min_count"]) for g in plan.groupings if int(g.get("min_count", 1)) > 1})
    return {m: count_points(counts_tsv, m)[1] for m in wanted}


def ensure_counts(work: Path, f: CorpusFile, order: int, split: float) -> Path:
    p = _counts_path(work, f, order, split)
    if not p.is_file():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        subprocess.run([str(CTC), "counts", f.relpath, "--order", str(order), "--split", str(split),
                        "-o", str(tmp)], cwd=REPO_ROOT, check=True, capture_output=True)
        tmp.replace(p)
    return p


def _group_path(work: Path, job: Job) -> Path:
    tag = f"{job.file}_D{job.order}_s{job.split}_{job.clustering}_{job.distance or 'none'}_L{job.bucket_L}"
    if job.min_count > 1:
        tag += f"_m{job.min_count}"
    if job.drop:
        tag += "_drop"
    if job.distance == "adaptive":
        tag += f"_a{job.alpha:g}"
    tag += f"_k{job.k}_seed{job.seed}"
    return work / "groups" / f"{tag}.tsv"


def _agglo_family(job: Job) -> tuple:
    return (job.file, job.order, job.split, job.distance, job.alpha, job.bucket_L, job.min_count)


def job_hindsight(c: Counts, parent: Counts | None, job: Job, labels: np.ndarray) -> float:
    """A grouping's Python hindsight loss; ``labels`` is -1 on contexts it drops.

    With min_count that is the pruning part, which needs the order D-1 counts,
    plus the grouping part, as ctc computes it.
    """
    loss = cl.hindsight_loss(c.counts, labels)
    if job.min_count > 1 or job.drop:
        loss += cl.pruning_loss(c.contexts, c.counts, parent.contexts, parent.counts, labels < 0)
    return loss


def build_group_files(work: Path, jobs: list[Job], counts_tsv: Path, parent: Counts | None = None,
                      distances: dict[str, FeatureDistance] | None = None,
                      predictions: tuple[dict[bytes, int], np.ndarray] | None = None,
                      ) -> dict[Path, tuple[float, float]]:
    """Write the group files these grouping jobs need.

    Returns (Python hindsight loss, clustering seconds) per group file written.
    Jobs that differ only in their memory variant share one file. An
    agglomerative run's time is shared equally by the files it yields.
    ``parent`` holds the order D-1 counts, needed only for min_count jobs;
    ``distances`` holds the data-built feature distances (emd_succ);
    ``predictions`` the parents' predictions (``blend_predictions``) for the
    parent merge cost.
    """
    todo: list[Job] = []
    paths: set[Path] = set()
    for j in jobs:
        p = _group_path(work, j)
        if j.clustering and p not in paths and not p.is_file():
            paths.add(p)
            todo.append(j)
    out: dict[Path, tuple[float, float]] = {}
    if not todo:
        return out
    c = load_counts(counts_tsv)
    (work / "groups").mkdir(parents=True, exist_ok=True)

    def emit(j: Job, labels: np.ndarray, seconds: float) -> None:
        p = _group_path(work, j)
        tmp = p.with_suffix(".tmp")
        listed = np.flatnonzero(labels >= 0)
        write_groups(tmp, [c.contexts[i] for i in listed], labels[listed])
        tmp.replace(p)
        out[p] = (job_hindsight(c, parent, j, labels), seconds)

    # Agglomerative: one run per family yields every k and the no-gain stop.
    families: dict[tuple, list[Job]] = {}
    for j in todo:
        if j.clustering == "agglomerative":
            families.setdefault(_agglo_family(j), []).append(j)
    for fam in sorted(families, key=str):
        members = families[fam]
        j0 = members[0]
        t0 = time.time()
        kept = np.flatnonzero(cl.min_count_mask(c.counts, j0.min_count))
        full = np.full(c.n_ctx, -1, dtype=np.int64)
        if not kept.size:  # nothing survives min_count: an empty file
            for j in members:
                emit(j, full, 0.0)
            continue
        kept_contexts = [c.contexts[i] for i in kept]
        buckets = cl.bucket_ids(kept_contexts, j0.bucket_L)
        points = cl.lossless_prepass(c.counts[kept], buckets)
        state = None
        if j0.distance == "parent":
            state = cl.parent_state(kept_contexts, c.counts[kept], points, *predictions)
        tree = cl.agglomerate(points, j0.distance, j0.alpha, seed=0, parent=state)
        seconds = (time.time() - t0) / len(members)
        for j in members:
            labels = tree.labels_no_gain() if j.k == 0 else tree.labels(j.k)
            out_labels = labels[points.members].copy()
            if j.drop:
                out_labels[cl.drop_mask(points, state, labels)[points.members]] = -1
            full[kept] = out_labels
            emit(j, full, seconds)

    for j in todo:
        if j.clustering == "agglomerative":
            continue
        cfg = cl.GroupingConfig(clustering=j.clustering, distance=j.distance, k=j.k,
                                bucket_L=j.bucket_L, alpha=j.alpha, seed=j.seed,
                                min_count=j.min_count)
        t0 = time.time()
        labels = cl.group_contexts(c.contexts, c.counts, cfg, distances)
        emit(j, labels, time.time() - t0)
    return out


def spec_of(job: Job, work: Path) -> str:
    m = job.method
    if m in ("none", "none-frozen"):
        return m
    if m in ("depth", "prune-count", "prune-greedy", "hash"):
        return f"{m}:{job.k}"
    if m == "random":
        return f"random:{job.k}"
    # lossless / group, with or without +grow and +partial
    return (f"group:{_group_path(work, job)}" + ("+grow" if job.grow else "")
            + ("+partial" if job.min_count > 1 or job.drop else ""))


def hindsight_tolerance(loss_bits: float, prefix_bytes: int) -> float:
    """How far the Python and ctc hindsight losses may differ, in bits.

    Each is a difference of two entropy sums of up to 8 bits per prefix byte,
    so its rounding error grows with the prefix even when the loss is exactly
    0: on enwik7's lossless pre-pass (5 x 10^6 prefix bytes) ctc gives 1.7e-6
    bits and Python 9e-10. The second term allows 1e-11 of that scale (4e-4
    bits there, 4e-6 on a 100 KB file); a real disagreement, one context in a
    different group, moves the loss by far more.
    """
    return 1e-6 * max(1.0, abs(loss_bits)) + 1e-11 * 8 * prefix_bytes


def run_job(job: Job, work: Path, mem_args: list[str], py_hindsight: float | None,
            cluster_s: float | None = None) -> dict:
    """One `ctc eval`. ``mem_args`` are the memory flags for this job's variant."""
    spec = spec_of(job, work)
    t0 = time.time()
    j = _ctc("eval", job.relpath, "--order", str(job.order), "--split", str(job.split),
             "--reduce", spec, "--seed", str(job.seed), "--json", *mem_args)
    row = {k: j.get(k) for k in COLUMNS if k in j}
    row.update(
        file=job.file, kind=job.kind, method=job.method, distance=job.distance,
        clustering=job.clustering, bucket_L=job.bucket_L, k=job.k, k_frac=job.k_frac, k_of=job.k_of,
        alpha=job.alpha if job.distance == "adaptive" else "", seed=job.seed,
        hindsight_py_bits=py_hindsight if py_hindsight is not None else "",
        cluster_s=round(cluster_s, 3) if cluster_s is not None else "",
        spec=spec.replace(str(work) + "/", ""), runtime_s=round(time.time() - t0, 3),
        min_count=job.min_count, mem_variant=job.mem_variant,
    )
    if py_hindsight is not None:
        ctc_h = float(j["hindsight_loss_bits"])
        if abs(ctc_h - py_hindsight) > hindsight_tolerance(ctc_h, int(j["prefix_bytes"])):
            raise RuntimeError(f"hindsight mismatch for {spec}: ctc {ctc_h} vs python {py_hindsight}")
    return row


def _file_order_worker(args: tuple) -> list[dict]:
    """Everything for one (file, order): counts, group files, evals. Runs in a worker process."""
    plan_dict, f_dict, order, work_s, done_keys = args
    plan = Plan(**{**plan_dict, "files": []})
    f = CorpusFile(**f_dict)
    work = Path(work_s)
    counts_tsv = ensure_counts(work, f, order, plan.split)
    n_ctx, n_distinct = count_points(counts_tsv)
    survivors = survivor_points(plan, counts_tsv)
    jobs = [j for j in expand_jobs(plan, f, order, n_ctx, n_distinct, survivors) if j.key() not in done_keys]
    # Dedupe (e.g. two configs mapping to the same k).
    seen: set[tuple] = set()
    jobs = [j for j in jobs if not (j.key() in seen or seen.add(j.key()))]
    parent = None
    predictions = None
    if any(j.distance == "parent" for j in jobs):
        # The parents' predictions at the split, from the order 0..D-1 prefix counts.
        levels = [load_counts(ensure_counts(work, f, d, plan.split)) for d in range(order)]
        predictions = blend_predictions(levels)
        parent = levels[-1]
    elif any(j.min_count > 1 or j.drop for j in jobs):
        parent = load_counts(ensure_counts(work, f, order - 1, plan.split))
    distances = None
    if any(j.distance in DATA_DISTANCES for j in jobs):
        # The ground distance of emd_succ, from the same prefix's order-1 counts.
        c1 = load_counts(ensure_counts(work, f, 1, plan.split))
        distances = {"emd_succ": successor_emd(order1_matrix(c1.contexts, c1.counts))}
    built = build_group_files(work, jobs, counts_tsv, parent, distances, predictions)
    cached = None
    rows = []
    for j in jobs:
        path = _group_path(work, j) if j.clustering else None
        h, secs = built.get(path, (None, None))
        if h is None and j.clustering:
            # Group file existed from an earlier run: recompute Python hindsight for the check.
            if cached is None:
                cached = load_counts(counts_tsv)
            listed, ids = load_groups(path)
            if j.min_count > 1 or j.drop:  # the file lists only the contexts it keeps
                index = {ctx: i for i, ctx in enumerate(cached.contexts)}
                full = np.full(cached.n_ctx, -1, dtype=np.int64)
                full[[index[ctx] for ctx in listed]] = ids
                ids = full
            h = job_hindsight(cached, parent, j, ids)
            built[path] = (h, None)  # the other memory variants of this file reuse it
        rows.append(run_job(j, work, plan.mem_args + plan.memory.get(j.mem_variant, []), h, secs))
    return rows


def read_rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def row_key(r: dict) -> tuple:
    def num(x, cast):
        try:
            return cast(x)
        except (TypeError, ValueError):
            return x
    return (r["file"], num(r["order"], int), num(r["split"], float), r["method"], r["distance"],
            r["clustering"], num(r["bucket_L"], int), num(r["k"], int),
            num(r["alpha"], float) if r["alpha"] not in ("", None) else NO_ALPHA, num(r["seed"], int),
            num(r.get("min_count") or 1, int), r.get("mem_variant") or "")


def sort_key(r: dict) -> tuple:
    """`row_key` with blanks first, so that rows of different methods compare."""
    return tuple((0, "") if v in ("", None) else (1, v) for v in row_key(r))


def write_rows(path: Path, rows: list[dict]) -> None:
    """Write the rows sorted by key, so the file does not depend on which worker finished first.

    The plots sum each point over files in row order, and settings that tie exactly
    (k-means pinned at one table per bucket for several k) stay tied only in one fixed order.
    """
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for r in sorted(rows, key=sort_key):
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in COLUMNS})
    tmp.replace(path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("config")
    ap.add_argument("--allow-dirty", action="store_true")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--files", default="", help="comma-separated subset of file names")
    ap.add_argument("--dry-run", action="store_true", help="print the job count per file and exit")
    args = ap.parse_args()

    subprocess.run(["cargo", "build", "--release", "--quiet", "--manifest-path",
                    str(REPO_ROOT / "ctc" / "Cargo.toml")], check=True)
    dirty = bool(_git("status", "--porcelain", "--", "ctc", "harness", "scripts", "configs"))
    if dirty and not args.allow_dirty:
        print("grid: working tree has uncommitted changes; commit first", file=sys.stderr)
        return 1

    plan = load_plan(Path(args.config))
    if args.files:
        wanted = set(args.files.split(","))
        plan.files = [f for f in plan.files if f.name in wanted]
    out_csv = REPO_ROOT / "results" / f"{plan.name}.csv"
    work = WORK / (plan.work or plan.name)
    existing = read_rows(out_csv)
    done_keys = {row_key(r) for r in existing}

    if args.dry_run:
        total = 0
        for f in plan.files:
            for order in plan.orders:
                counts_tsv = ensure_counts(work, f, order, plan.split)
                n_ctx, n_distinct = count_points(counts_tsv)
                survivors = survivor_points(plan, counts_tsv)
                jobs = [j for j in expand_jobs(plan, f, order, n_ctx, n_distinct, survivors)
                        if j.key() not in done_keys]
                print(f"{f.name:14s} D={order} n_ctx={n_ctx:7d} n_distinct={n_distinct:6d} jobs={len(jobs)}")
                total += len(jobs)
        print(f"total jobs to run: {total} ({len(existing)} rows already in {out_csv.name})")
        return 0

    plan_dict = {k: v for k, v in asdict(plan).items() if k != "files"}
    tasks = [(plan_dict, asdict(f), order, str(work), done_keys)
             for f in sorted(plan.files, key=lambda f: -f.size) for order in plan.orders]
    rows = list(existing)
    head = _git("rev-parse", "--short=12", "HEAD")
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        futures = {pool.submit(_file_order_worker, t): t for t in tasks}
        for fut in as_completed(futures):
            t = futures[fut]
            new = fut.result()
            if not dirty and any(r["git_rev"] != head for r in new):
                print(f"grid: binary reports a different git_rev than HEAD {head}", file=sys.stderr)
                return 1
            if dirty:  # ctc marks only its own crate dirty; mark an edited harness or config too
                for r in new:
                    r["git_rev"] = r["git_rev"].removesuffix("-dirty") + "-dirty"
            rows.extend(new)
            write_rows(out_csv, rows)
            print(f"grid: {t[1]['name']:14s} D={t[2]}: {len(new):4d} rows "
                  f"({time.time() - t0:6.0f} s elapsed)", flush=True)
    print(f"grid: wrote {len(rows)} rows to {out_csv.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
