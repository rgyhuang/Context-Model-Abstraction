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

/// Next-byte counts of one context (or one group of contexts).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Table {
    /// N_s, the sum of the counts.
    pub total: u32,
    /// (symbol, count) pairs in first-seen order; u_s = syms.len().
    pub syms: Vec<(u8, u32)>,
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
    }

    /// The (symbol, count) pairs sorted by symbol.
    pub fn sorted(&self) -> Vec<(u8, u32)> {
        let mut v = self.syms.clone();
        v.sort_unstable();
        v
    }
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
        let mut z = x ^ self.0;
        z = (z ^ (z >> 33)).wrapping_mul(0xff51_afd7_ed55_8ccd);
        z = (z ^ (z >> 33)).wrapping_mul(0xc4ce_b9fe_1a85_ec53);
        self.0 = z ^ (z >> 33);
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
            let next = self.tables.len() as u32;
            let idx = *self.maps[d].entry(key).or_insert(next);
            if idx == next {
                self.tables.push(Table::default());
            }
            self.cur[d] = idx;
        }
        for d in top + 1..=self.order {
            self.cur[d] = NONE;
        }
        self.prepared = true;
    }

    /// p(x) for the next byte. Same arithmetic, in the same order, as each
    /// entry of `distribution`.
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
            let u = t.syms.len() as f64;
            p = (t.count(x) as f64 + u * p) / (t.total as f64 + u);
        }
        p
    }

    /// The full 256-way prediction for the next byte.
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
            let u = t.syms.len() as f64;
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
                    for y in 0..=255u8 {
                        assert_eq!(dist[y as usize].to_bits(), m.prob(y).to_bits());
                    }
                }
                m.update(x);
            }
        }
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
