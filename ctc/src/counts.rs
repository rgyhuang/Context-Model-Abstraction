//! Order-D next-byte counts from the prefix, the input to offline clustering.
//!
//! TSV, one line per context: the context bytes in lowercase hex (oldest byte
//! first), then one `SS:C` field per next byte (SS = byte in hex, C = count),
//! symbols ascending, lines sorted by context bytes.

use crate::model::{key_bytes, order_mask, KeyMap, Model};
use std::fmt::Write as _;

/// The model's order-`order` tables after processing the first `split_pos`
/// bytes, sorted by context. Nothing at or after `split_pos` is read.
pub fn prefix_snapshot(data: &[u8], order: usize, split_pos: usize) -> Vec<(u64, Vec<(u8, u32)>)> {
    let mut model = Model::new(order);
    for &x in &data[..split_pos] {
        model.prepare();
        model.update(x);
    }
    model.snapshot(order)
}

/// Number of distinct order-`order` contexts followed by a byte in the prefix.
pub fn count_prefix_contexts(data: &[u8], order: usize, split_pos: usize) -> usize {
    let mut seen: KeyMap<()> = KeyMap::default();
    let mask = order_mask(order);
    let mut hist = 0u64;
    for (t, &x) in data[..split_pos].iter().enumerate() {
        if t >= order {
            seen.insert(hist & mask, ());
        }
        hist = (hist << 8) | x as u64;
    }
    seen.len()
}

/// Render a snapshot in the TSV format.
pub fn to_tsv(snapshot: &[(u64, Vec<(u8, u32)>)], order: usize) -> String {
    let mut s = String::new();
    for (key, syms) in snapshot {
        for b in key_bytes(*key, order) {
            write!(s, "{b:02x}").unwrap();
        }
        for (sym, c) in syms {
            write!(s, "\t{sym:02x}:{c}").unwrap();
        }
        s.push('\n');
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tsv_format() {
        let data = b"abracadabra";
        let snap = prefix_snapshot(data, 2, data.len());
        let tsv = to_tsv(&snap, 2);
        // Contexts: ab->r x2, ac->a, ad->a, br->a x2, ca->d, da->b, ra->c.
        let want = "6162\t72:2\n6163\t61:1\n6164\t61:1\n6272\t61:2\n\
                    6361\t64:1\n6461\t62:1\n7261\t63:1\n";
        assert_eq!(tsv, want);
        assert_eq!(count_prefix_contexts(data, 2, data.len()), 7);
        // Only (context, next byte) pairs inside the prefix count.
        let snap = prefix_snapshot(data, 2, 4);
        assert_eq!(to_tsv(&snap, 2), "6162\t72:1\n6272\t61:1\n");
        assert_eq!(count_prefix_contexts(data, 2, 4), 2);
        // Order 0: one line with an empty context.
        assert_eq!(to_tsv(&prefix_snapshot(b"aab", 0, 3), 0), "\t61:2\t62:1\n");
    }
}
