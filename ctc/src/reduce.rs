//! Memory-saving methods applied to the order-D contexts at the split.
//!
//! A context is an information set of a one-player game against nature, and
//! each method below is a version of a game-abstraction idea:
//!
//! - `none`: the unabstracted game. `none-frozen`: the game restricted to the
//!   information sets reached in the prefix (CTW's reference implementation
//!   also stops adding contexts when its tree is full).
//! - `depth:d`: coarser imperfect recall, forgetting all but the last d bytes.
//! - `prune-count:m`, `prune-greedy:n`: action-free analogs of removing
//!   information sets; a removed context falls back on its ancestor
//!   (Bartlett et al. 2010 delete the leaf that least lowers the likelihood).
//! - `hash:K`: an abstraction with arbitrary, similarity-blind buckets.
//! - `random:k`: random buckets at the same map cost, the control for RQ2.
//! - `group:FILE`: an imperfect-recall information abstraction computed by the
//!   harness (distribution-aware EMD, OCHS, merge cost, ...), read from a file.
//!   With `+partial`, the contexts the file omits are dropped first, as in
//!   pruning: the rarely reached information sets are removed and only the
//!   rest are abstracted, so thin tables are never pooled.
//!
//! The structure is built once, at the split, from the counts of the prefix.

use crate::codec::{get_varint, put_varint};
use crate::model::{Model, Table, MAX_ORDER};
use std::collections::HashSet;
use std::fmt;
use std::path::{Path, PathBuf};
use std::str::FromStr;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ReduceSpec {
    /// Unbounded model; new contexts are always added.
    None,
    /// Order-D structure frozen at the split.
    NoneFrozen,
    /// Maximum order d (contexts longer than d are never stored).
    Depth(usize),
    /// Drop order-D contexts seen fewer than m times in the prefix.
    PruneCount(u64),
    /// Drop the n order-D contexts with the smallest N_s KL(p_s || p_parent).
    PruneGreedy(u64),
    /// K hashed tables shared by all order-D contexts.
    Hash(u64),
    /// k random groups, balanced over the prefix's contexts.
    Random { k: u64, grow: bool },
    /// Groups read from a TSV of (context hex, group id). With `partial`,
    /// prefix contexts the file omits are dropped as in `prune-count`.
    Group {
        path: PathBuf,
        grow: bool,
        partial: bool,
    },
}

impl ReduceSpec {
    /// Whether the structure is built at the split (and so depends on it).
    pub fn uses_split(&self) -> bool {
        !matches!(self, ReduceSpec::None | ReduceSpec::Depth(_))
    }
}

impl fmt::Display for ReduceSpec {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let grow = |g: bool| if g { "+grow" } else { "" };
        match self {
            ReduceSpec::None => write!(f, "none"),
            ReduceSpec::NoneFrozen => write!(f, "none-frozen"),
            ReduceSpec::Depth(d) => write!(f, "depth:{d}"),
            ReduceSpec::PruneCount(m) => write!(f, "prune-count:{m}"),
            ReduceSpec::PruneGreedy(n) => write!(f, "prune-greedy:{n}"),
            ReduceSpec::Hash(k) => write!(f, "hash:{k}"),
            ReduceSpec::Random { k, grow: g } => write!(f, "random:{k}{}", grow(*g)),
            ReduceSpec::Group {
                path,
                grow: g,
                partial,
            } => {
                let partial = if *partial { "+partial" } else { "" };
                write!(f, "group:{}{}{partial}", path.display(), grow(*g))
            }
        }
    }
}

impl FromStr for ReduceSpec {
    type Err = String;
    fn from_str(s: &str) -> Result<Self, String> {
        let (name, arg) = match s.split_once(':') {
            Some((n, a)) => (n, Some(a)),
            None => (s, None),
        };
        // Only the end of the spec can be a suffix: a path may contain '+'.
        let (mut arg, mut grow, mut partial) = (arg, false, false);
        loop {
            match arg {
                Some(a) if !grow && a.ends_with("+grow") => {
                    arg = a.strip_suffix("+grow");
                    grow = true;
                }
                Some(a) if !partial && a.ends_with("+partial") => {
                    arg = a.strip_suffix("+partial");
                    partial = true;
                }
                _ => break,
            }
        }
        if grow && !matches!(name, "group" | "random") {
            return Err(format!(
                "+grow is only valid on group: and random:, got {s:?}"
            ));
        }
        if partial && name != "group" {
            return Err(format!("+partial is only valid on group:, got {s:?}"));
        }
        let num = |a: Option<&str>| -> Result<u64, String> {
            let a = a.ok_or_else(|| format!("--reduce {name} needs a number, e.g. {name}:4"))?;
            a.parse::<u64>()
                .map_err(|_| format!("bad number {a:?} in --reduce {s}"))
        };
        match name {
            "none" if arg.is_none() => Ok(ReduceSpec::None),
            "none-frozen" if arg.is_none() => Ok(ReduceSpec::NoneFrozen),
            "depth" => {
                let d = num(arg)?;
                if d as usize > MAX_ORDER {
                    return Err(format!("depth:{d} exceeds the maximum order"));
                }
                Ok(ReduceSpec::Depth(d as usize))
            }
            "prune-count" => Ok(ReduceSpec::PruneCount(num(arg)?)),
            "prune-greedy" => Ok(ReduceSpec::PruneGreedy(num(arg)?)),
            "hash" => match num(arg)? {
                0 => Err("hash:K needs K >= 1".into()),
                k => Ok(ReduceSpec::Hash(k)),
            },
            "random" => match num(arg)? {
                0 => Err("random:k needs k >= 1".into()),
                k => Ok(ReduceSpec::Random { k, grow }),
            },
            "group" => match arg {
                Some(p) if !p.is_empty() => Ok(ReduceSpec::Group {
                    path: PathBuf::from(p),
                    grow,
                    partial,
                }),
                _ => Err("group:FILE.tsv needs a file".into()),
            },
            _ => Err(format!("unknown --reduce spec {s:?}")),
        }
    }
}

/// A parsed group file: (context key, dense group id), sorted by key.
#[derive(Clone, Debug)]
pub struct GroupFile {
    pub entries: Vec<(u64, u32)>,
    pub n_groups: u32,
    /// Context length in bytes (None for an empty file).
    pub ctx_len: Option<usize>,
    /// FNV-1a of the raw bytes, stored in the compressed header so the
    /// decoder can detect a different group file.
    pub hash: u32,
}

fn fnv32(data: &[u8]) -> u32 {
    data.iter().fold(0x811c_9dc5u32, |h, &b| {
        (h ^ b as u32).wrapping_mul(0x0100_0193)
    })
}

fn parse_hex_context(s: &str) -> Option<(u64, usize)> {
    if !s.len().is_multiple_of(2) || s.len() > 2 * MAX_ORDER {
        return None;
    }
    let mut key = 0u64;
    for pair in s.as_bytes().chunks(2) {
        let hex = std::str::from_utf8(pair).ok()?;
        if !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
            return None;
        }
        key = (key << 8) | u8::from_str_radix(hex, 16).ok()? as u64;
    }
    Some((key, s.len() / 2))
}

impl GroupFile {
    pub fn load(path: &Path) -> Result<Self, String> {
        let raw =
            std::fs::read(path).map_err(|e| format!("cannot read {}: {e}", path.display()))?;
        Self::parse(&raw).map_err(|e| format!("{}: {e}", path.display()))
    }

    pub fn parse(raw: &[u8]) -> Result<Self, String> {
        let text = std::str::from_utf8(raw).map_err(|_| "not UTF-8".to_string())?;
        let mut entries: Vec<(u64, u64)> = Vec::new();
        let mut ctx_len = None;
        for (i, line) in text.lines().enumerate() {
            let at = i + 1;
            let (ctx, id) = line
                .split_once('\t')
                .ok_or_else(|| format!("line {at}: expected '<context hex>\\t<group id>'"))?;
            let (key, len) =
                parse_hex_context(ctx).ok_or_else(|| format!("line {at}: bad context {ctx:?}"))?;
            if *ctx_len.get_or_insert(len) != len {
                return Err(format!(
                    "line {at}: context length differs from earlier lines"
                ));
            }
            let id: u64 = id
                .parse()
                .map_err(|_| format!("line {at}: bad group id {id:?}"))?;
            entries.push((key, id));
        }
        entries.sort_unstable();
        if let Some(w) = entries.windows(2).find(|w| w[0].0 == w[1].0) {
            return Err(format!("context key {:#x} listed twice", w[0].0));
        }
        // Dense ids, in increasing order of the file's ids.
        let mut ids: Vec<u64> = entries.iter().map(|e| e.1).collect();
        ids.sort_unstable();
        ids.dedup();
        let dense = |id: u64| ids.binary_search(&id).expect("id is in the list") as u32;
        Ok(GroupFile {
            entries: entries.iter().map(|&(k, id)| (k, dense(id))).collect(),
            n_groups: ids.len() as u32,
            ctx_len,
            hash: fnv32(raw),
        })
    }
}

/// What building the reduced structure at the split reports.
#[derive(Clone, Copy, Debug, Default)]
pub struct Built {
    /// Order-D contexts in the prefix.
    pub n_ctx: u64,
    /// Distinct next-byte distributions among them (the lossless pre-pass).
    pub n_distinct: u64,
    /// Order-D count tables held after the build.
    pub n_groups: u64,
    /// Bits lost on the prefix counts under the best per-table predictor.
    pub hindsight_loss_bits: f64,
}

/// N H(p) in bits for one table: N log2 N − Σ n log2 n.
fn entropy_bits(syms: &[(u8, u32)]) -> f64 {
    let total: u64 = syms.iter().map(|&(_, c)| c as u64).sum();
    if total == 0 {
        return 0.0;
    }
    let f = |c: f64| c * c.log2();
    f(total as f64) - syms.iter().map(|&(_, c)| f(c as f64)).sum::<f64>()
}

/// N_s KL(p_s || p_a) in bits, for ancestor table `a` (p_a has p_s's support).
fn kl_bits(syms: &[(u8, u32)], a: &Table) -> f64 {
    let total: f64 = syms.iter().map(|&(_, c)| c as f64).sum();
    let at = a.total as f64;
    syms.iter()
        .map(|&(x, c)| {
            let c = c as f64;
            c * ((c / total).log2() - (a.count(x) as f64 / at).log2())
        })
        .sum()
}

fn gcd(mut a: u32, mut b: u32) -> u32 {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

/// Number of distinct next-byte distributions (counts reduced by their gcd).
pub fn count_distinct(snapshot: &[(u64, Vec<(u8, u32)>)]) -> u64 {
    let mut seen: HashSet<Vec<(u8, u32)>> = HashSet::new();
    for (_, syms) in snapshot {
        let g = syms.iter().fold(0, |g, &(_, c)| gcd(g, c));
        seen.insert(syms.iter().map(|&(x, c)| (x, c / g)).collect());
    }
    seen.len() as u64
}

/// A deterministic shuffle of 0..n (Fisher–Yates with SplitMix64).
fn shuffled(n: usize, seed: u64) -> Vec<usize> {
    let mut s = seed;
    let mut next = move || {
        s = s.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = s;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    };
    let mut v: Vec<usize> = (0..n).collect();
    for i in (1..n).rev() {
        let j = (next() % (i as u64 + 1)) as usize;
        v.swap(i, j);
    }
    v
}

/// Header flag bits on the reduce-kind byte (the kind is the low six bits).
const FLAG_GROW: u8 = 0x80;
const FLAG_PARTIAL: u8 = 0x40;

/// A reduction ready to run: its spec, seed and, for `group:`, the loaded file.
#[derive(Clone, Debug)]
pub struct Reducer {
    pub spec: ReduceSpec,
    pub seed: u64,
    groups: Option<GroupFile>,
}

impl Reducer {
    pub fn new(spec: ReduceSpec, seed: u64) -> Result<Self, String> {
        let groups = match &spec {
            ReduceSpec::Group { path, .. } => Some(GroupFile::load(path)?),
            _ => None,
        };
        Ok(Reducer { spec, seed, groups })
    }

    /// A reducer for a group file already in memory (tests).
    pub fn with_groups(spec: ReduceSpec, raw: &[u8]) -> Result<Self, String> {
        Ok(Reducer {
            spec,
            seed: 0,
            groups: Some(GroupFile::parse(raw)?),
        })
    }

    /// The highest order the model stores under this spec.
    pub fn effective_order(&self, order: usize) -> usize {
        match self.spec {
            ReduceSpec::Depth(d) => d.min(order),
            _ => order,
        }
    }

    pub fn validate(&self, order: usize) -> Result<(), String> {
        if let ReduceSpec::Depth(d) = self.spec {
            if d > order {
                return Err(format!("depth:{d} exceeds --order {order}"));
            }
        }
        if let Some(g) = &self.groups {
            if g.ctx_len.is_some_and(|l| l != order) {
                return Err(format!(
                    "group file has contexts of length {}, expected {order}",
                    g.ctx_len.unwrap_or(0)
                ));
            }
        }
        Ok(())
    }

    /// Group from the first byte instead of at the split, for the
    /// adaptive-merge-cost calibration: the file's contexts share tables from
    /// the start. There are no prefix counts to check the file against.
    pub fn apply_at_start(&self, model: &mut Model) -> Result<(), String> {
        let (ReduceSpec::Group { grow, partial, .. }, Some(g)) = (&self.spec, &self.groups) else {
            return Err("--apply-at-start needs a group: spec".into());
        };
        if *partial {
            return Err("--apply-at-start has no prefix to drop contexts from: no +partial".into());
        }
        model.group_top(&g.entries, g.n_groups, *grow);
        Ok(())
    }

    /// Replace the order-D level by the reduced structure, from the prefix
    /// counts in `model` only. With `metrics`, also compute what `eval`
    /// reports; the logs involved never reach the coding path that way.
    ///
    /// `prune-greedy` is the exception: its ranking uses logs, so a file it
    /// compressed is only guaranteed to decode with the same binary.
    pub fn apply(&self, model: &mut Model, metrics: bool) -> Result<Built, String> {
        let order = model.order();
        let snap = model.snapshot(order);
        let n_ctx = snap.len() as u64;
        let mut built = Built {
            n_ctx,
            n_distinct: if metrics { count_distinct(&snap) } else { 0 },
            n_groups: n_ctx,
            hindsight_loss_bits: 0.0,
        };
        // Sum of N_s H(p_s) over the contexts, in key order.
        let context_bits = |snap: &[(u64, Vec<(u8, u32)>)]| -> f64 {
            snap.iter().map(|(_, syms)| entropy_bits(syms)).sum()
        };
        match &self.spec {
            ReduceSpec::None | ReduceSpec::Depth(_) => {}
            ReduceSpec::NoneFrozen => model.freeze_top(),
            ReduceSpec::PruneCount(m) => {
                let total = |syms: &[(u8, u32)]| syms.iter().map(|&(_, c)| c as u64).sum::<u64>();
                let dropped: Vec<u64> = snap
                    .iter()
                    .filter(|(_, syms)| total(syms) < *m)
                    .map(|e| e.0)
                    .collect();
                self.finish_prune(model, &snap, &dropped, metrics, &mut built);
            }
            ReduceSpec::PruneGreedy(n) => {
                let mut ranked: Vec<(f64, u64)> = snap
                    .iter()
                    .map(|(key, syms)| (self.prune_cost(model, order, *key, syms), *key))
                    .collect();
                ranked.sort_unstable_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
                let dropped: Vec<u64> = ranked.iter().take(*n as usize).map(|e| e.1).collect();
                self.finish_prune(model, &snap, &dropped, metrics, &mut built);
            }
            ReduceSpec::Hash(k) => {
                model.hash_top(*k);
                built.n_groups = *k;
                if metrics {
                    let pooled: f64 = model
                        .slot_tables()
                        .iter()
                        .map(|(_, t)| entropy_bits(&t.sorted()))
                        .sum();
                    built.hindsight_loss_bits = pooled - context_bits(&snap);
                }
            }
            ReduceSpec::Random { k, grow } => {
                // Balanced: k = n_ctx is exactly the identity grouping.
                let groups = (*k).min(n_ctx.max(1));
                let perm = shuffled(snap.len(), self.seed);
                let assign: Vec<(u64, u32)> = snap
                    .iter()
                    .zip(&perm)
                    .map(|((key, _), &i)| (*key, (i as u64 % groups) as u32))
                    .collect();
                self.finish_group(
                    model,
                    &assign,
                    groups as u32,
                    *grow,
                    &snap,
                    metrics,
                    &mut built,
                );
            }
            ReduceSpec::Group { grow, partial, .. } => {
                let g = self.groups.as_ref().ok_or("group file not loaded")?;
                if *partial {
                    self.check_listed_in_prefix(g, &snap)?;
                    let (listed, dropped): (Vec<_>, Vec<_>) = snap
                        .iter()
                        .cloned()
                        .partition(|(key, _)| g.entries.binary_search_by_key(key, |e| e.0).is_ok());
                    let dropped: Vec<u64> = dropped.iter().map(|e| e.0).collect();
                    // Prune first: its hindsight reads the tables still in place.
                    self.finish_prune(model, &snap, &dropped, metrics, &mut built);
                    self.finish_group(
                        model, &g.entries, g.n_groups, *grow, &listed, metrics, &mut built,
                    );
                } else {
                    self.check_covers_prefix(g, &snap)?;
                    self.finish_group(
                        model, &g.entries, g.n_groups, *grow, &snap, metrics, &mut built,
                    );
                }
            }
        }
        Ok(built)
    }

    /// The group file must list exactly the prefix's order-D contexts. A
    /// listed context that the prefix never saw means the clustering read
    /// data it should not have (leakage).
    fn check_covers_prefix(
        &self,
        g: &GroupFile,
        snap: &[(u64, Vec<(u8, u32)>)],
    ) -> Result<(), String> {
        let same =
            g.entries.len() == snap.len() && g.entries.iter().zip(snap).all(|(a, b)| a.0 == b.0);
        if same {
            return Ok(());
        }
        let extra = g
            .entries
            .iter()
            .filter(|e| snap.binary_search_by_key(&e.0, |s| s.0).is_err());
        Err(format!(
            "group file lists {} contexts ({} of them absent from the prefix); \
             the prefix has {}. A group file must cover exactly the prefix's contexts",
            g.entries.len(),
            extra.count(),
            snap.len()
        ))
    }

    /// The leakage guard for `+partial`: a file may omit prefix contexts, but
    /// everything it lists must have been seen in the prefix.
    fn check_listed_in_prefix(
        &self,
        g: &GroupFile,
        snap: &[(u64, Vec<(u8, u32)>)],
    ) -> Result<(), String> {
        let extra = g
            .entries
            .iter()
            .filter(|e| snap.binary_search_by_key(&e.0, |s| s.0).is_err())
            .count();
        if extra == 0 {
            return Ok(());
        }
        Err(format!(
            "group file lists {extra} contexts absent from the prefix; \
             a +partial file may only omit contexts, not add them"
        ))
    }

    fn prune_cost(&self, model: &Model, order: usize, key: u64, syms: &[(u8, u32)]) -> f64 {
        if order == 0 {
            return 0.0;
        }
        let parent_key = key & crate::model::order_mask(order - 1);
        match model.find(order - 1, parent_key) {
            Some(a) => kl_bits(syms, a),
            None => 0.0,
        }
    }

    fn finish_prune(
        &self,
        model: &mut Model,
        snap: &[(u64, Vec<(u8, u32)>)],
        dropped: &[u64],
        metrics: bool,
        built: &mut Built,
    ) {
        if metrics {
            let order = model.order();
            let set: HashSet<u64> = dropped.iter().copied().collect();
            built.hindsight_loss_bits = snap
                .iter()
                .filter(|(key, _)| set.contains(key))
                .map(|(key, syms)| self.prune_cost(model, order, *key, syms))
                .sum();
        }
        built.n_groups = built.n_ctx - dropped.len() as u64;
        model.drop_top(dropped);
    }

    #[allow(clippy::too_many_arguments)]
    fn finish_group(
        &self,
        model: &mut Model,
        assign: &[(u64, u32)],
        n_groups: u32,
        grow: bool,
        snap: &[(u64, Vec<(u8, u32)>)],
        metrics: bool,
        built: &mut Built,
    ) {
        model.group_top(assign, n_groups, grow);
        built.n_groups = n_groups as u64;
        if metrics {
            let pooled: f64 = model
                .group_tables()
                .iter()
                .map(|t| entropy_bits(&t.sorted()))
                .sum();
            let separate: f64 = snap.iter().map(|(_, syms)| entropy_bits(syms)).sum();
            // Added, not assigned: `+partial` has already charged its pruning.
            built.hindsight_loss_bits += pooled - separate;
        }
    }

    /// Spec bytes for the compressed-file header.
    pub fn header_bytes(&self) -> Vec<u8> {
        let flag = |g: bool| if g { FLAG_GROW } else { 0 };
        let mut out = Vec::new();
        match &self.spec {
            ReduceSpec::None => out.push(0),
            ReduceSpec::Depth(d) => out.extend_from_slice(&[1, *d as u8]),
            ReduceSpec::NoneFrozen => out.push(2),
            ReduceSpec::PruneCount(m) => {
                out.push(3);
                put_varint(&mut out, *m);
            }
            ReduceSpec::PruneGreedy(n) => {
                out.push(4);
                put_varint(&mut out, *n);
            }
            ReduceSpec::Hash(k) => {
                out.push(5);
                put_varint(&mut out, *k);
            }
            ReduceSpec::Random { k, grow } => {
                out.push(6 | flag(*grow));
                put_varint(&mut out, *k);
                put_varint(&mut out, self.seed);
            }
            ReduceSpec::Group { grow, partial, .. } => {
                out.push(7 | flag(*grow) | if *partial { FLAG_PARTIAL } else { 0 });
                let hash = self.groups.as_ref().map_or(0, |g| g.hash);
                out.extend_from_slice(&hash.to_le_bytes());
            }
        }
        out
    }

    /// Inverse of `header_bytes`; returns the reducer and the bytes consumed.
    /// A `group:` file is side information: the decoder must be given the
    /// same file, which is checked against the hash in the header.
    pub fn from_header(b: &[u8], group_file: Option<&Path>) -> Result<(Self, usize), String> {
        let first = *b.first().ok_or("truncated header")?;
        let (kind, grow, partial) = (
            first & !(FLAG_GROW | FLAG_PARTIAL),
            first & FLAG_GROW != 0,
            first & FLAG_PARTIAL != 0,
        );
        if partial && kind != 7 {
            return Err(format!("+partial flag on reduce kind {kind} in header"));
        }
        let mut pos = 1;
        let plain = |spec| Reducer {
            spec,
            seed: 0,
            groups: None,
        };
        let reducer = match kind {
            0 => plain(ReduceSpec::None),
            1 => {
                let d = *b.get(pos).ok_or("truncated header")?;
                pos += 1;
                plain(ReduceSpec::Depth(d as usize))
            }
            2 => plain(ReduceSpec::NoneFrozen),
            3 => plain(ReduceSpec::PruneCount(get_varint(b, &mut pos)?)),
            4 => plain(ReduceSpec::PruneGreedy(get_varint(b, &mut pos)?)),
            5 => plain(ReduceSpec::Hash(get_varint(b, &mut pos)?)),
            6 => {
                let k = get_varint(b, &mut pos)?;
                let seed = get_varint(b, &mut pos)?;
                Reducer {
                    spec: ReduceSpec::Random { k, grow },
                    seed,
                    groups: None,
                }
            }
            7 => {
                let raw = b.get(pos..pos + 4).ok_or("truncated header")?;
                let want = u32::from_le_bytes([raw[0], raw[1], raw[2], raw[3]]);
                pos += 4;
                let path = group_file
                    .ok_or("this file was compressed with group:FILE; pass --reduce group:FILE")?;
                let r = Reducer::new(
                    ReduceSpec::Group {
                        path: path.to_path_buf(),
                        grow,
                        partial,
                    },
                    0,
                )?;
                if r.groups.as_ref().map(|g| g.hash) != Some(want) {
                    return Err(format!(
                        "{} is not the group file this was compressed with",
                        path.display()
                    ));
                }
                r
            }
            k => return Err(format!("unknown reduce kind {k} in header")),
        };
        Ok((reducer, pos))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_display_roundtrip() {
        for s in [
            "none",
            "none-frozen",
            "depth:3",
            "prune-count:2",
            "prune-greedy:1000",
            "hash:4096",
            "random:64",
            "random:64+grow",
            "group:g.tsv",
            "group:a+b.tsv+grow",
            "group:g.tsv+partial",
            "group:a+b.tsv+grow+partial",
        ] {
            let spec: ReduceSpec = s.parse().unwrap();
            assert_eq!(spec.to_string(), s);
        }
        for bad in [
            "",
            "depth",
            "depth:x",
            "hash:0",
            "none:1",
            "group:",
            "foo",
            "hash:4+grow",
            "none+grow",
            "hash:4+partial",
            "random:4+partial",
            "none+partial",
        ] {
            assert!(bad.parse::<ReduceSpec>().is_err(), "{bad}");
        }
        assert_eq!(
            "group:a+b.tsv".parse::<ReduceSpec>().unwrap(),
            ReduceSpec::Group {
                path: "a+b.tsv".into(),
                grow: false,
                partial: false,
            }
        );
        // Either order parses; the display is canonical.
        let spec: ReduceSpec = "group:g.tsv+partial+grow".parse().unwrap();
        assert_eq!(spec.to_string(), "group:g.tsv+grow+partial");
    }

    #[test]
    fn header_roundtrip() {
        for spec in [
            ReduceSpec::None,
            ReduceSpec::Depth(0),
            ReduceSpec::Depth(5),
            ReduceSpec::NoneFrozen,
            ReduceSpec::PruneCount(300),
            ReduceSpec::PruneGreedy(70000),
            ReduceSpec::Hash(1 << 40),
            ReduceSpec::Random { k: 9, grow: true },
        ] {
            let r = Reducer {
                spec: spec.clone(),
                seed: 12345,
                groups: None,
            };
            let b = r.header_bytes();
            let (back, used) = Reducer::from_header(&b, None).unwrap();
            assert_eq!(back.spec, spec);
            assert_eq!(used, b.len());
            if matches!(spec, ReduceSpec::Random { .. }) {
                assert_eq!(back.seed, 12345);
            }
        }
    }

    #[test]
    fn partial_flag_is_only_valid_on_a_group_spec() {
        let e = Reducer::from_header(&[FLAG_PARTIAL], None).err().unwrap();
        assert!(e.contains("+partial"), "{e}");
    }

    #[test]
    fn group_file_parsing() {
        let g = GroupFile::parse(b"6162\t7\n6163\t7\n6164\t100\n").unwrap();
        assert_eq!(g.n_groups, 2);
        assert_eq!(g.ctx_len, Some(2));
        assert_eq!(g.entries, vec![(0x6162, 0), (0x6163, 0), (0x6164, 1)]);
        for bad in [
            &b"6162\n"[..],
            b"61zz\t1\n",
            b"616\t1\n",
            b"6162\tx\n",
            b"6162\t1\n61\t1\n",
            b"6162\t1\n6162\t2\n",
        ] {
            assert!(GroupFile::parse(bad).is_err(), "{:?}", bad);
        }
        assert_eq!(GroupFile::parse(b"").unwrap().n_groups, 0);
    }

    #[test]
    fn count_distinct_uses_proportions() {
        let snap = vec![
            (1, vec![(0, 1), (1, 2)]),
            (2, vec![(0, 2), (1, 4)]),
            (3, vec![(0, 2), (1, 3)]),
            (4, vec![(9, 5)]),
            (5, vec![(9, 1)]),
        ];
        assert_eq!(count_distinct(&snap), 3);
    }

    #[test]
    fn entropy_and_kl_by_hand() {
        // {a:1, b:1}: N H(p) = 2 log2 2 - 0 = 2 bits.
        assert_eq!(entropy_bits(&[(0, 1), (1, 1)]), 2.0);
        // KL of a point mass to a {a:1, b:3} ancestor: 2 * log2(1 / (1/4)).
        let mut a = Table::default();
        a.add(0);
        a.add(1);
        a.add(1);
        a.add(1);
        assert_eq!(kl_bits(&[(0, 2)], &a), 4.0);
    }

    #[test]
    fn shuffle_is_a_permutation_and_seeded() {
        let a = shuffled(1000, 1);
        let mut s = a.clone();
        s.sort_unstable();
        assert_eq!(s, (0..1000).collect::<Vec<_>>());
        assert_eq!(a, shuffled(1000, 1));
        assert_ne!(a, shuffled(1000, 2));
    }
}
