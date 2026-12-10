//! The memory model: the only place memory is computed (CLAUDE.md, "Memory
//! model"). Memory is modeled, not measured: the implementation uses ordinary
//! maps, but charges the compact layout below.
//!
//! - A count table with m distinct symbols: `table_base + table_per_sym * m`.
//! - A stored ungrouped context: `ctx_bytes` plus its table.
//! - A grouped context: `group_check_bits + ceil(log2 k)` bits (a check plus the
//!   group id in a static function that stores no keys), times `map_factor`,
//!   plus one table per group. In poker terms this is the bucket lookup table
//!   of an abstraction: one bucket id per information set.
//! - `hash:K`: K tables and nothing per context. A pruned context: 0.
//! - A shared table (group, `random:` group or `hash:` slot) costs
//!   `shared_table_extra` more, for its escape counter e_g.
//! - `static_frozen` (off by default; a sensitivity option, docs/writeup.tex,
//!   the "Memory model" paragraph of RQ1):
//!   a frozen ungrouped level (`none-frozen`, pruning) is as static as a
//!   grouping, so charge its contexts the same static map, `group_check_bits +
//!   ceil(log2 n)` bits each for n stored contexts, in place of `ctx_bytes`.
//!   This is an abstraction with one bucket per information set, stored the
//!   way the grouped one is. The default layout gives the compact map to
//!   grouped contexts only, which favours grouping.

use crate::model::{Model, TopLayout};

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MemoryModel {
    pub ctx_bytes: u64,
    pub table_base: u64,
    pub table_per_sym: u64,
    pub group_check_bits: u64,
    /// Space factor of the static map (1.0 = information-theoretic size,
    /// about 1.23 for a classic Bloomier filter).
    pub map_factor: f64,
    /// Extra bytes per shared table, for its escape counter.
    pub shared_table_extra: u64,
    /// Charge a frozen ungrouped order-D level the static map a grouping
    /// gets (the symmetric layout). Orders below D and `none` keep growing,
    /// so they always pay `ctx_bytes`.
    pub static_frozen: bool,
}

impl Default for MemoryModel {
    fn default() -> Self {
        MemoryModel {
            ctx_bytes: 8,
            table_base: 4,
            table_per_sym: 4,
            group_check_bits: 8,
            map_factor: 1.0,
            shared_table_extra: 4,
            static_frozen: false,
        }
    }
}

/// Modeled memory, in bytes.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub struct MemoryReport {
    pub total_bytes: u64,
    /// Orders below the requested D, which cost the same in every method.
    pub lower_bytes: u64,
    /// The order-D level: per-context cost (keys or the group map).
    pub top_ctx_bytes: u64,
    /// The order-D level: its count tables.
    pub top_table_bytes: u64,
}

/// ceil(log2 k), with 0 for k <= 1.
pub fn ceil_log2(k: u64) -> u64 {
    if k <= 1 {
        0
    } else {
        64 - (k - 1).leading_zeros() as u64
    }
}

impl MemoryModel {
    fn tables(&self, n_tables: u64, n_syms: u64) -> u64 {
        n_tables * self.table_base + n_syms * self.table_per_sym
    }

    /// Bytes of a static function from `n_keys` contexts to one of
    /// `n_targets` tables: a check plus the table id per context, no keys.
    fn static_map(&self, n_keys: u64, n_targets: u64) -> u64 {
        let bits_each = self.group_check_bits + ceil_log2(n_targets);
        let map_bits = n_keys as f64 * bits_each as f64 * self.map_factor;
        (map_bits / 8.0).ceil() as u64
    }

    /// Memory of `model` as it stands, for requested order D = `order`. A
    /// `depth:d` model has no order-D level, so all of it counts as lower.
    pub fn report(&self, model: &Model, order: usize) -> MemoryReport {
        let mut r = MemoryReport::default();
        let lower_levels = if model.order() == order {
            model.order()
        } else {
            model.order() + 1
        };
        for d in 0..lower_levels {
            let (n, syms) = model.level_size(d);
            r.lower_bytes += n * self.ctx_bytes + self.tables(n, syms);
        }
        if model.order() == order {
            match model.top_layout() {
                TopLayout::Ungrouped {
                    n_ctx,
                    n_syms,
                    frozen,
                } => {
                    r.top_ctx_bytes = if frozen && self.static_frozen {
                        self.static_map(n_ctx, n_ctx)
                    } else {
                        n_ctx * self.ctx_bytes
                    };
                    r.top_table_bytes = self.tables(n_ctx, n_syms);
                }
                TopLayout::Grouped {
                    n_mapped,
                    n_groups,
                    group_syms,
                    grown_ctx,
                    grown_syms,
                } => {
                    r.top_ctx_bytes =
                        self.static_map(n_mapped, n_groups) + grown_ctx * self.ctx_bytes;
                    r.top_table_bytes = self.tables(n_groups, group_syms)
                        + n_groups * self.shared_table_extra
                        + self.tables(grown_ctx, grown_syms);
                }
                TopLayout::Hashed { k, n_syms, .. } => {
                    r.top_table_bytes = self.tables(k, n_syms) + k * self.shared_table_extra;
                }
            }
        }
        r.total_bytes = r.lower_bytes + r.top_ctx_bytes + r.top_table_bytes;
        r
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ceil_log2_values() {
        let cases = [
            (0, 0),
            (1, 0),
            (2, 1),
            (3, 2),
            (4, 2),
            (5, 3),
            (1024, 10),
            (1025, 11),
        ];
        for (k, want) in cases {
            assert_eq!(ceil_log2(k), want, "k = {k}");
        }
    }

    /// Hand count on "abab" at order 1 (D = 1).
    /// Order 0: one context with {a, b}: 8 + 4 + 4*2 = 20 bytes.
    /// Order 1: "a" -> {b}, "b" -> {a}: 2 * (8 + 4 + 4) = 32 bytes.
    #[test]
    fn ungrouped_by_hand() {
        let mut m = Model::new(1);
        for &x in b"abab" {
            m.prepare();
            m.update(x);
        }
        let r = MemoryModel::default().report(&m, 1);
        assert_eq!(r.lower_bytes, 20);
        assert_eq!(r.top_ctx_bytes, 16);
        assert_eq!(r.top_table_bytes, 16);
        assert_eq!(r.total_bytes, 52);
        // Read as a depth-limited run of a D = 2 model, everything is lower.
        let r = MemoryModel::default().report(&m, 2);
        assert_eq!((r.lower_bytes, r.top_ctx_bytes), (52, 0));
    }

    /// The same model after grouping both order-1 contexts into one table:
    /// the map costs 2 * (8 + 0) bits = 2 bytes; the group table holds {a, b}
    /// and has the 4-byte escape counter of a shared table.
    #[test]
    fn grouped_by_hand() {
        let mut m = Model::new(1);
        for &x in b"abab" {
            m.prepare();
            m.update(x);
        }
        m.group_top(&[(b'a' as u64, 0), (b'b' as u64, 0)], 1, false);
        let r = MemoryModel::default().report(&m, 1);
        assert_eq!(r.top_ctx_bytes, 2);
        assert_eq!(r.top_table_bytes, 4 + 8 + 4);
        // The 1.23x map factor rounds up to whole bytes.
        let mm = MemoryModel {
            map_factor: 1.23,
            ..Default::default()
        };
        assert_eq!(mm.report(&m, 1).top_ctx_bytes, 3);
    }

    /// The symmetric layout: a frozen ungrouped level pays the static map a
    /// grouping pays, 2 * (8 + 1) bits = 3 bytes here in place of 2 * 8
    /// bytes. A level that still grows, and the orders below D, do not change.
    #[test]
    fn static_frozen_by_hand() {
        let mut m = Model::new(1);
        for &x in b"abab" {
            m.prepare();
            m.update(x);
        }
        let sym = MemoryModel {
            static_frozen: true,
            ..Default::default()
        };
        assert_eq!(sym.report(&m, 1), MemoryModel::default().report(&m, 1));
        m.freeze_top();
        let r = sym.report(&m, 1);
        assert_eq!(r.top_ctx_bytes, 3);
        assert_eq!(r.top_table_bytes, 16);
        assert_eq!(r.lower_bytes, 20);
        assert_eq!(MemoryModel::default().report(&m, 1).top_ctx_bytes, 16);
        // The map factor applies to it as it does to a grouping's map.
        let mm = MemoryModel {
            map_factor: 1.23,
            ..sym
        };
        assert_eq!(mm.report(&m, 1).top_ctx_bytes, 3); // ceil(18 * 1.23 / 8)
    }

    /// K slots are all charged, used or not; contexts cost nothing.
    #[test]
    fn hashed_by_hand() {
        let mut m = Model::new(1);
        for &x in b"abab" {
            m.prepare();
            m.update(x);
        }
        m.hash_top(1000);
        let r = MemoryModel::default().report(&m, 1);
        assert_eq!(r.top_ctx_bytes, 0);
        // Two used slots with one symbol each (no collision at K = 1000), and
        // the escape counter of each of the K shared slots.
        assert_eq!(r.top_table_bytes, 1000 * 4 + 2 * 4 + 1000 * 4);
    }
}
