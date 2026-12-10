//! Witten–Bell context model over orders 0..D on top of a uniform order −1.
//!
//! In game terms (proposal §3) each context is an information set of a
//! one-player game against nature; this module is the unabstracted game.
//!
//! For context s with counts n_s(x), total N_s, u_s distinct symbols and parent
//! s' (s without its oldest byte):
//!     p_s(x) = (n_s(x) + u_s p_s'(x)) / (N_s + u_s),   and p_s = p_s' if N_s = 0.
//! This is PPM method C blending with no exclusions. After coding byte x_t the
//! counts of every existing order are incremented.
//!
//! A table shared by several contexts (a group, a `random:` group or a `hash:`
//! slot) blends with an escape count e_g in place of u_g:
//!     p_s(x) = (n_g(x) + e_g p_s'(x)) / (N_g + e_g),
//! where e_g starts at the sum of its members' u_s and grows by one whenever
//! the group table gains a symbol. For an unshared table e_g = u_s, so the
//! formula above is unchanged. The Witten-Bell weight u/(N+u) estimates the
//! novelty rate of one source; a table assembled by selecting contexts on
//! their observed symbol is not one source, and its u_g badly undercounts
//! the novelty the data showed (CLAUDE.md, Model; docs/writeup.tex,
//! "Reducing the top order"). In game
//! terms this is the abstraction's learner, not the abstraction: the
//! grouping is unchanged, only how the shared table is read.
//!
//! The model's prediction is the blend with the coder's floor folded in
//! (`floored`): p'(x) = (1 − 2^-8) p(x) + 2^-16. `prob` and `distribution`
//! return the blend p; `eval` charges −log2 p'(x_t), and the coder's quantizer
//! (`coder::CumFreq::from_probs`) is p' in integer form.
//!
//! Conventions:
//! - The order-d context at position t is x[t-d..t]; it exists only if t >= d.
//!   A context that does not exist (or has no table) is skipped, which is the
//!   same as N_s = 0.
//! - Context keys pack the last d bytes into a u64 with the most recent byte in
//!   the low 8 bits. Numeric key order is therefore lexicographic order of the
//!   context bytes read oldest first, which is the order used in every file.
//! - Iteration that affects output always goes through sorted keys (see
//!   `snapshot`); the hash maps are only used for lookups.

use std::collections::HashMap;
use std::hash::{BuildHasherDefault, Hasher};

/// Largest supported order (8 context bytes fit in a u64 key).
pub const MAX_ORDER: usize = 8;

/// log2 of the coder's frequency total; `coder::TOTAL` is 2^FLOOR_BITS.
pub const FLOOR_BITS: u32 = 16;
/// The coder's floor, 2^-16: the smallest probability any byte is coded with.
pub const FLOOR: f64 = 1.0 / (1u64 << FLOOR_BITS) as f64;

/// The model's prediction: the Witten–Bell blend p with the coder's floor
/// folded in, p'(x) = (1 − 2^-8) p(x) + 2^-16.
///
/// This is exactly the quantizer freq(x) = 1 + round(p(x)·(2^16 − 256)) out of
/// 2^16 written as a probability, so a byte never costs more than 16 bits and
/// `eval` charges what the coder pays, up to rounding. The 256 values still sum
/// to 1 when p does. Without it the blend (no exclusions) gives 0.5–2.8% of
/// bytes p < 2^-16 on the corpora and real files came out 1–3.6% smaller than
/// `eval`, by an amount that grows with model confidence (measured at M1,
/// before the floor was added; docs/writeup.tex, "The compressor").
#[inline]
pub fn floored(p: f64) -> f64 {
    (1.0 - 256.0 * FLOOR) * p + FLOOR
}

/// Next-byte counts of one context (or one group of contexts).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Table {
    /// N_s, the sum of the counts.
    pub total: u32,
    /// (symbol, count) pairs in first-seen order; u_s = syms.len().
    pub syms: Vec<(u8, u32)>,
    /// The count blended against the parent. Equal to `syms.len()` for an
    /// unshared table. For a shared one it is the sum of the members' u_s at
    /// the merge, plus one each time the shared table gains a symbol
    /// afterwards: per-member symbol sets no longer exist then, so novelty
    /// is judged against the group.
    pub escape: u32,
}

impl Table {
    #[inline]
    pub fn count(&self, x: u8) -> u32 {
        for &(s, c) in &self.syms {
            if s == x {
                return c;
            }
        }
        0
    }

    #[inline]
    pub fn add(&mut self, x: u8) {
        self.total += 1;
        for e in self.syms.iter_mut() {
            if e.0 == x {
                e.1 += 1;
                return;
            }
        }
        self.syms.push((x, 1));
        self.escape += 1;
    }

    /// Pool another table's counts into this one (a merge of two contexts).
    /// The escape counts add: each member keeps the novelty it showed.
    pub fn merge_from(&mut self, other: &Table) {
        self.total += other.total;
        self.escape += other.escape;
        'outer: for &(x, c) in &other.syms {
            for e in self.syms.iter_mut() {
                if e.0 == x {
                    e.1 += c;
                    continue 'outer;
                }
            }
            self.syms.push((x, c));
        }
    }

    /// The (symbol, count) pairs sorted by symbol.
    pub fn sorted(&self) -> Vec<(u8, u32)> {
        let mut v = self.syms.clone();
        v.sort_unstable();
        v
    }
}

/// The murmur3 finalizer: every input bit reaches every output bit.
#[inline]
pub fn mix64(x: u64) -> u64 {
    let mut z = x;
    z = (z ^ (z >> 33)).wrapping_mul(0xff51_afd7_ed55_8ccd);
    z = (z ^ (z >> 33)).wrapping_mul(0xc4ce_b9fe_1a85_ec53);
    z ^ (z >> 33)
}

/// Hasher for u64 context keys (murmur3 finalizer: every input bit reaches
/// the low output bits, which hashbrown uses for bucket selection).
#[derive(Default)]
pub struct KeyHasher(u64);

impl Hasher for KeyHasher {
    fn write(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.0 = (self.0 ^ b as u64).wrapping_mul(0x100_0000_01b3);
        }
    }
    #[inline]
    fn write_u64(&mut self, x: u64) {
        self.0 = mix64(x ^ self.0);
    }
    #[inline]
    fn finish(&self) -> u64 {
        self.0
    }
}

pub type KeyMap<V> = HashMap<u64, V, BuildHasherDefault<KeyHasher>>;

/// Mask selecting the last `d` bytes of a history word.
#[inline]
pub fn order_mask(d: usize) -> u64 {
    if d >= 8 {
        u64::MAX
    } else {
        (1u64 << (8 * d)) - 1
    }
}

/// Context bytes, oldest first, for a key of order `d`.
pub fn key_bytes(key: u64, d: usize) -> Vec<u8> {
    (0..d).rev().map(|i| (key >> (8 * i)) as u8).collect()
}

/// Key for context bytes given oldest first.
pub fn bytes_key(ctx: &[u8]) -> u64 {
    assert!(ctx.len() <= MAX_ORDER);
    ctx.iter().fold(0u64, |k, &b| (k << 8) | b as u64)
}

/// Sentinel for "no table" in the per-step context list.
const NONE: u32 = u32::MAX;

/// How order-D contexts are looked up. Only order D is ever reduced.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum TopMode {
    /// A context not yet in the map gets its own new table (`none`, `+grow`).
    Grow,
    /// No new contexts: one missing from the map backs off to order D-1.
    Frozen,
    /// `hash:K`: every context uses slot `mix64(key) % K`, with no membership
    /// test, so contexts first seen after the split use their slot too.
    Hashed(u64),
}

/// What the order-D level currently stores, for the memory model.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TopLayout {
    /// Stored contexts, each with its own table. `frozen` says that no
    /// context can be added any more (`none-frozen`, pruning), so the set of
    /// keys is as static as a grouping's.
    Ungrouped {
        n_ctx: u64,
        n_syms: u64,
        frozen: bool,
    },
    /// `n_mapped` contexts share `n_groups` tables holding `group_syms`
    /// symbols; `+grow` contexts first seen later are stored on their own.
    Grouped {
        n_mapped: u64,
        n_groups: u64,
        group_syms: u64,
        grown_ctx: u64,
        grown_syms: u64,
    },
    /// K slots, `used_slots` of them holding `n_syms` symbols in total.
    Hashed {
        k: u64,
        used_slots: u64,
        n_syms: u64,
    },
}

/// What the order-D level contributes at the current position, after
/// `prepare`. A diagnostic for `ctc eval --costs-out`: the coding path never
/// reads it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TopUse {
    /// Nothing: the context does not exist yet (position < D), the level is
    /// frozen and does not store it (so it backs off to order D-1), or its
    /// table is still empty, which the blend skips.
    Absent,
    /// The context's own table.
    Own,
    /// A table shared by a group (`group:`, `random:`).
    Group,
    /// A `hash:K` slot.
    Slot,
}

impl TopUse {
    pub fn name(self) -> &'static str {
        match self {
            TopUse::Absent => "absent",
            TopUse::Own => "own",
            TopUse::Group => "group",
            TopUse::Slot => "slot",
        }
    }
}

/// The context model. Use `prepare` before each byte, then `prob` or
/// `distribution`, then `update` with the actual byte.
pub struct Model {
    order: usize,
    /// maps[d]: order-d context key -> index into `tables`.
    maps: Vec<KeyMap<u32>>,
    tables: Vec<Table>,
    /// Last bytes seen, most recent in the low 8 bits.
    hist: u64,
    /// Number of bytes seen so far (= position of the next byte).
    pos: u64,
    /// Table index for each order at the current position (NONE if absent).
    cur: [u32; MAX_ORDER + 1],
    prepared: bool,
    /// Dense count scratch for `distribution`; all zero between calls.
    scratch: Box<[f64; 256]>,
    top_mode: TopMode,
    /// Grouped order D: tables `base..base + k` are the shared group tables.
    groups: Option<(u32, u32)>,
    /// Number of order-D contexts mapped to a group.
    n_mapped: u64,
}

impl Model {
    pub fn new(order: usize) -> Self {
        assert!(order <= MAX_ORDER, "order must be at most {MAX_ORDER}");
        Model {
            order,
            maps: (0..=order).map(|_| KeyMap::default()).collect(),
            tables: Vec::new(),
            hist: 0,
            pos: 0,
            cur: [NONE; MAX_ORDER + 1],
            prepared: false,
            scratch: Box::new([0.0; 256]),
            top_mode: TopMode::Grow,
            groups: None,
            n_mapped: 0,
        }
    }

    pub fn order(&self) -> usize {
        self.order
    }

    /// Bytes processed so far.
    pub fn position(&self) -> u64 {
        self.pos
    }

    /// Highest order whose context exists at the current position.
    #[inline]
    fn max_existing_order(&self) -> usize {
        (self.order as u64).min(self.pos) as usize
    }

    /// Locate (creating if needed) the table of every existing order.
    #[inline]
    pub fn prepare(&mut self) {
        let top = self.max_existing_order();
        for d in 0..=top {
            let key = self.hist & order_mask(d);
            self.cur[d] = if d == self.order {
                self.locate_top(key)
            } else {
                self.locate(d, key)
            };
        }
        for d in top + 1..=self.order {
            self.cur[d] = NONE;
        }
        self.prepared = true;
    }

    /// The table of an order-d context, created if new.
    #[inline]
    fn locate(&mut self, d: usize, key: u64) -> u32 {
        let next = self.tables.len() as u32;
        let idx = *self.maps[d].entry(key).or_insert(next);
        if idx == next {
            self.tables.push(Table::default());
        }
        idx
    }

    /// The table of the order-D context, according to the current mode.
    #[inline]
    fn locate_top(&mut self, key: u64) -> u32 {
        match self.top_mode {
            TopMode::Grow => self.locate(self.order, key),
            TopMode::Frozen => self.maps[self.order].get(&key).copied().unwrap_or(NONE),
            TopMode::Hashed(k) => self.locate(self.order, mix64(key) % k),
        }
    }

    /// The blend p(x) for the next byte, before the floor (see `floored`).
    /// Same arithmetic, in the same order, as each entry of `distribution`.
    #[inline]
    pub fn prob(&self, x: u8) -> f64 {
        debug_assert!(self.prepared);
        let mut p = 1.0 / 256.0;
        for d in 0..=self.order {
            let i = self.cur[d];
            if i == NONE {
                continue;
            }
            let t = &self.tables[i as usize];
            if t.total == 0 {
                continue;
            }
            let u = t.escape as f64;
            p = (t.count(x) as f64 + u * p) / (t.total as f64 + u);
        }
        p
    }

    /// The full 256-way blend for the next byte, before the floor. This is
    /// what the coder quantizes.
    pub fn distribution(&mut self, out: &mut [f64; 256]) {
        debug_assert!(self.prepared);
        out.fill(1.0 / 256.0);
        for d in 0..=self.order {
            let i = self.cur[d];
            if i == NONE {
                continue;
            }
            let t = &self.tables[i as usize];
            if t.total == 0 {
                continue;
            }
            let u = t.escape as f64;
            let denom = t.total as f64 + u;
            for &(s, c) in &t.syms {
                self.scratch[s as usize] = c as f64;
            }
            for (o, &n) in out.iter_mut().zip(self.scratch.iter()) {
                *o = (n + u * *o) / denom;
            }
            for &(s, _) in &t.syms {
                self.scratch[s as usize] = 0.0;
            }
        }
    }

    /// Count byte x in every existing order and advance.
    #[inline]
    pub fn update(&mut self, x: u8) {
        debug_assert!(self.prepared);
        for d in 0..=self.order {
            let i = self.cur[d];
            if i != NONE {
                self.tables[i as usize].add(x);
            }
        }
        self.hist = (self.hist << 8) | x as u64;
        self.pos += 1;
        self.prepared = false;
    }

    /// What the order-D level contributes to the current prediction (see
    /// `TopUse`). Call after `prepare`.
    pub fn top_use(&self) -> TopUse {
        debug_assert!(self.prepared);
        let i = self.cur[self.order];
        if i == NONE || self.tables[i as usize].total == 0 {
            return TopUse::Absent;
        }
        if let TopMode::Hashed(_) = self.top_mode {
            return TopUse::Slot;
        }
        match self.groups {
            Some((base, k)) if (base..base + k).contains(&i) => TopUse::Group,
            _ => TopUse::Own,
        }
    }

    /// The table of an order-d context, if it is stored. Only meaningful for
    /// a level that has not been hashed.
    pub fn find(&self, d: usize, key: u64) -> Option<&Table> {
        self.maps[d].get(&key).map(|&i| &self.tables[i as usize])
    }

    /// `none-frozen` and the end of every pruning method: stop adding
    /// order-D contexts. Existing tables keep updating.
    pub fn freeze_top(&mut self) {
        self.top_mode = TopMode::Frozen;
    }

    /// Delete these order-D contexts and freeze the level; a deleted context
    /// backs off to order D-1.
    pub fn drop_top(&mut self, keys: &[u64]) {
        for key in keys {
            if let Some(i) = self.maps[self.order].remove(key) {
                self.tables[i as usize] = Table::default();
            }
        }
        self.top_mode = TopMode::Frozen;
    }

    /// Replace the order-D tables by `n_groups` shared tables, each the pool
    /// of its members' counts. `assign` holds (key, group) pairs; a key not
    /// yet seen starts sharing its group's table from now on. A grouped
    /// context's parent is unchanged: it still backs off to its own order
    /// D-1 context. With `grow`, contexts not in `assign` get their own
    /// tables as they appear; otherwise the level is frozen.
    pub fn group_top(&mut self, assign: &[(u64, u32)], n_groups: u32, grow: bool) {
        let base = self.tables.len() as u32;
        self.tables
            .resize(self.tables.len() + n_groups as usize, Table::default());
        for &(key, g) in assign {
            debug_assert!(g < n_groups);
            let shared = base + g;
            if let Some(old) = self.maps[self.order].insert(key, shared) {
                let t = std::mem::take(&mut self.tables[old as usize]);
                self.tables[shared as usize].merge_from(&t);
            }
        }
        self.groups = Some((base, n_groups));
        self.n_mapped = assign.len() as u64;
        self.top_mode = if grow { TopMode::Grow } else { TopMode::Frozen };
    }

    /// `hash:K`: pool the order-D contexts into K direct-mapped slots. Slots
    /// are allocated when first used; the memory model still charges all K.
    pub fn hash_top(&mut self, k: u64) {
        let old = std::mem::take(&mut self.maps[self.order]);
        let mut entries: Vec<(u64, u32)> = old.into_iter().collect();
        entries.sort_unstable();
        for (key, i) in entries {
            let t = std::mem::take(&mut self.tables[i as usize]);
            let slot = self.locate(self.order, mix64(key) % k);
            self.tables[slot as usize].merge_from(&t);
        }
        self.top_mode = TopMode::Hashed(k);
    }

    /// The shared tables of a grouped order D, by group id.
    pub fn group_tables(&self) -> &[Table] {
        match self.groups {
            Some((base, k)) => &self.tables[base as usize..(base + k) as usize],
            None => &[],
        }
    }

    /// The slot tables of a hashed order D, sorted by slot.
    pub fn slot_tables(&self) -> Vec<(u64, &Table)> {
        let mut v: Vec<(u64, &Table)> = self.maps[self.order]
            .iter()
            .map(|(&s, &i)| (s, &self.tables[i as usize]))
            .collect();
        v.sort_unstable_by_key(|e| e.0);
        v
    }

    /// (stored contexts, total distinct symbols) of a level with one table
    /// per context, for the memory model.
    pub fn level_size(&self, d: usize) -> (u64, u64) {
        let (mut n, mut syms) = (0u64, 0u64);
        for &i in self.maps[d].values() {
            let t = &self.tables[i as usize];
            if t.total > 0 {
                n += 1;
                syms += t.syms.len() as u64;
            }
        }
        (n, syms)
    }

    /// What the order-D level currently stores, for the memory model.
    pub fn top_layout(&self) -> TopLayout {
        if let TopMode::Hashed(k) = self.top_mode {
            let (used_slots, n_syms) = self.level_size(self.order);
            return TopLayout::Hashed {
                k,
                used_slots,
                n_syms,
            };
        }
        let Some((base, k)) = self.groups else {
            let (n_ctx, n_syms) = self.level_size(self.order);
            return TopLayout::Ungrouped {
                n_ctx,
                n_syms,
                frozen: self.top_mode == TopMode::Frozen,
            };
        };
        let in_group = |i: u32| i >= base && i < base + k;
        let group_syms = self
            .group_tables()
            .iter()
            .map(|t| t.syms.len() as u64)
            .sum();
        let (mut grown_ctx, mut grown_syms) = (0u64, 0u64);
        for &i in self.maps[self.order].values() {
            let t = &self.tables[i as usize];
            if !in_group(i) && t.total > 0 {
                grown_ctx += 1;
                grown_syms += t.syms.len() as u64;
            }
        }
        TopLayout::Grouped {
            n_mapped: self.n_mapped,
            n_groups: k as u64,
            group_syms,
            grown_ctx,
            grown_syms,
        }
    }

    /// Number of contexts of order d with at least one count.
    pub fn n_contexts(&self, d: usize) -> usize {
        self.maps[d]
            .values()
            .filter(|&&i| self.tables[i as usize].total > 0)
            .count()
    }

    /// All order-d contexts with at least one count, sorted by key, with
    /// their (symbol, count) pairs sorted by symbol.
    pub fn snapshot(&self, d: usize) -> Vec<(u64, Vec<(u8, u32)>)> {
        let mut v: Vec<(u64, Vec<(u8, u32)>)> = self.maps[d]
            .iter()
            .filter(|(_, &i)| self.tables[i as usize].total > 0)
            .map(|(&k, &i)| (k, self.tables[i as usize].sorted()))
            .collect();
        v.sort_unstable_by_key(|e| e.0);
        v
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn lcg_bytes(n: usize, seed: u64, alphabet: u8) -> Vec<u8> {
        let mut s = seed;
        (0..n)
            .map(|_| {
                s = s
                    .wrapping_mul(6364136223846793005)
                    .wrapping_add(1442695040888963407);
                ((s >> 33) % alphabet as u64) as u8
            })
            .collect()
    }

    #[test]
    fn probabilities_sum_to_one_and_match_scalar() {
        let data = lcg_bytes(3000, 7, 12);
        for order in [0, 1, 3, 5, 8] {
            let mut m = Model::new(order);
            let mut dist = [0.0f64; 256];
            for (t, &x) in data.iter().enumerate() {
                m.prepare();
                if t % 37 == 0 {
                    m.distribution(&mut dist);
                    let s: f64 = dist.iter().sum();
                    assert!((s - 1.0).abs() < 1e-9, "order {order} t {t}: sum {s}");
                    let s: f64 = dist.iter().map(|&p| floored(p)).sum();
                    assert!(
                        (s - 1.0).abs() < 1e-9,
                        "order {order} t {t}: floored sum {s}"
                    );
                    for y in 0..=255u8 {
                        assert_eq!(dist[y as usize].to_bits(), m.prob(y).to_bits());
                    }
                }
                m.update(x);
            }
        }
    }

    #[test]
    fn floor_bounds_and_fixed_points() {
        // Never below the floor, never above 1 - 255/2^16; uniform is a fixed
        // point; a point mass gets exactly the top frequency.
        assert_eq!(floored(0.0), FLOOR);
        assert_eq!(floored(1.0), 1.0 - 255.0 * FLOOR);
        assert_eq!(floored(1.0 / 256.0), 1.0 / 256.0);
        let p = floored(1e-30);
        assert!(p >= FLOOR && -p.log2() <= 16.0);
    }

    #[test]
    fn hand_worked_order1() {
        // "aab", D = 1.
        let mut m = Model::new(1);
        // t = 0: nothing seen, uniform.
        m.prepare();
        assert_eq!(m.prob(b'a'), 1.0 / 256.0);
        m.update(b'a');
        // t = 1: order 0 has {a:1}, N=1, u=1: p(a) = (1 + 1/256)/2.
        // Order-1 context "a" is new (N = 0), so it passes p through.
        m.prepare();
        let p0 = (1.0 + 1.0 / 256.0) / 2.0;
        assert_eq!(m.prob(b'a'), p0);
        m.update(b'a');
        // t = 2: order 0 {a:2}: p0(b) = (0 + 1/256)/3; order 1 "a" {a:1}:
        // p1(b) = (0 + 1 * p0(b)) / 2.
        m.prepare();
        let p0b = (1.0 / 256.0) / 3.0;
        assert_eq!(m.prob(b'b'), p0b / 2.0);
    }

    #[test]
    fn escape_counts_novelty_and_adds_on_merge() {
        // Unshared: one escape per distinct symbol, however often it repeats.
        let mut a = Table::default();
        for x in [1, 1, 2, 1] {
            a.add(x);
        }
        assert_eq!((a.total, a.syms.len(), a.escape), (4, 2, 2));
        // Merging tables that saw the same symbols keeps both members' novelty.
        let mut g = Table::default();
        g.merge_from(&a);
        g.merge_from(&a);
        assert_eq!((g.total, g.syms.len(), g.escape), (8, 2, 4));
        // Afterwards only a symbol new to the group counts.
        g.add(1);
        assert_eq!(g.escape, 4);
        g.add(3);
        assert_eq!((g.syms.len(), g.escape), (3, 5));
    }

    #[test]
    fn snapshot_matches_brute_force() {
        let data = lcg_bytes(5000, 3, 5);
        let d = 3;
        let mut m = Model::new(d);
        for &x in &data {
            m.prepare();
            m.update(x);
        }
        let mut brute: std::collections::BTreeMap<Vec<u8>, std::collections::BTreeMap<u8, u32>> =
            Default::default();
        for t in d..data.len() {
            *brute
                .entry(data[t - d..t].to_vec())
                .or_default()
                .entry(data[t])
                .or_default() += 1;
        }
        let snap = m.snapshot(d);
        assert_eq!(snap.len(), brute.len());
        for ((k, syms), (ctx, bs)) in snap.iter().zip(brute.iter()) {
            assert_eq!(&key_bytes(*k, d), ctx);
            assert_eq!(bytes_key(ctx), *k);
            let b: Vec<(u8, u32)> = bs.iter().map(|(&s, &c)| (s, c)).collect();
            assert_eq!(syms, &b);
        }
    }
}
