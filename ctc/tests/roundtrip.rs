//! Round trips on edge-case and synthetic inputs, determinism, and leakage.

mod common;
use common::{random_bytes, roundtrip};
use ctc::codec::compress;
use ctc::counts::{prefix_snapshot, to_tsv};
use ctc::eval::{evaluate, split_pos};
use ctc::reduce::ReduceSpec;

const TEXT: &[u8] = b"It was the best of times, it was the worst of times, it was the age \
of wisdom, it was the age of foolishness, it was the epoch of belief, it was the epoch of \
incredulity, it was the season of Light, it was the season of Darkness, it was the spring of \
hope, it was the winter of despair, we had everything before us, we had nothing before us.\n";

fn specs() -> Vec<(usize, ReduceSpec)> {
    let mut v: Vec<(usize, ReduceSpec)> = [0, 1, 2, 5, 8]
        .iter()
        .map(|&d| (d, ReduceSpec::None))
        .collect();
    v.push((5, ReduceSpec::Depth(2)));
    v.push((5, ReduceSpec::Depth(0)));
    v
}

fn inputs() -> Vec<(String, Vec<u8>)> {
    let mut v = vec![
        ("empty".to_string(), vec![]),
        ("zero1".into(), vec![0]),
        ("ff1".into(), vec![0xFF]),
        ("a1".into(), b"a".to_vec()),
        ("zeros4k".into(), vec![0; 4096]),
        ("ff4k".into(), vec![0xFF; 4096]),
        ("random50k".into(), random_bytes(50_000, 1, 256)),
        ("random4sym".into(), random_bytes(30_000, 2, 4)),
        ("text".into(), TEXT.to_vec()),
        (
            "text_x3_plus_noise".into(),
            [TEXT.repeat(3), random_bytes(2_000, 5, 96)].concat(),
        ),
    ];
    // Every byte value once, then twice.
    let all: Vec<u8> = (0..=255u8).collect();
    v.push(("allbytes".into(), [all.clone(), all].concat()));
    v
}

#[test]
fn edge_and_synthetic_inputs() {
    for (name, data) in inputs() {
        for (order, spec) in specs() {
            roundtrip(&name, &data, order, &spec, true);
        }
    }
}

/// Cost floor of the 16-bit coder: even the most probable symbol gets at
/// most (2^16 - 255) / 2^16, so every byte costs at least this many bits.
fn min_bits_per_byte() -> f64 {
    -((65536.0 - 255.0) / 65536.0f64).log2()
}

/// Very low-entropy inputs: the CLAUDE.md size check (1% + 16 bytes over the
/// ideal length) cannot hold once n * 0.0056 bits exceeds the slack, e.g. a
/// 200 KB constant run (ideal ~30 bits) or highly repetitive text. Check the
/// round trip, the coder against the quantized length, and the size against
/// the ideal length plus the coder's per-byte floor.
#[test]
fn low_entropy_inputs() {
    let cases = [
        ("zeros200k", vec![0u8; 200_000]),
        ("ff200k", vec![0xFFu8; 200_000]),
        ("text_x40", TEXT.repeat(40)),
    ];
    for (name, data) in cases {
        for (order, spec) in specs() {
            let o = roundtrip(name, &data, order, &spec, false);
            let floor_bits = data.len() as f64 * min_bits_per_byte();
            assert!(o.quant_bits >= floor_bits * 0.999, "{name}");
            let bound = (o.ideal_bits + floor_bits) / 8.0 * 1.01 + 16.0;
            assert!(
                (o.real_bytes as f64) <= bound,
                "{name} order {order} {spec}: real {} B > bound {bound} B",
                o.real_bytes
            );
        }
    }
}

#[test]
fn deterministic() {
    let data = [TEXT.repeat(20), random_bytes(20_000, 9, 64)].concat();
    for (order, spec) in specs() {
        let a = compress(&data, order, &spec).unwrap().bytes;
        let b = compress(&data, order, &spec).unwrap().bytes;
        assert_eq!(a, b);
        let e1 = evaluate(&data, order, data.len() / 2, &spec).unwrap();
        let e2 = evaluate(&data, order, data.len() / 2, &spec).unwrap();
        assert_eq!(e1.suffix_bits.to_bits(), e2.suffix_bits.to_bits());
    }
}

/// Nothing used for the prefix may depend on the suffix: the prefix bits and
/// the prefix counts must not change when the suffix is cut off or replaced.
#[test]
fn no_leakage_from_suffix() {
    let data = [TEXT.repeat(10), random_bytes(5_000, 3, 32)].concat();
    let mut other = data.clone();
    let sp = split_pos(data.len(), 0.5);
    for b in &mut other[sp..] {
        *b = b.wrapping_add(1);
    }
    for (order, spec) in specs() {
        let full = evaluate(&data, order, sp, &spec).unwrap();
        let cut = evaluate(&data[..sp], order, sp, &spec).unwrap();
        let alt = evaluate(&other, order, sp, &spec).unwrap();
        assert_eq!(full.prefix_bits.to_bits(), cut.total_bits().to_bits());
        assert_eq!(full.prefix_bits.to_bits(), alt.prefix_bits.to_bits());
        assert_eq!(full.n_ctx, cut.n_ctx);
        assert_eq!(full.n_ctx, alt.n_ctx);
        let tsv = to_tsv(&prefix_snapshot(&data, order, sp), order);
        assert_eq!(tsv, to_tsv(&prefix_snapshot(&other, order, sp), order));
        assert_eq!(full.n_ctx as usize, tsv.lines().count());
    }
}

#[test]
fn depth_equals_lower_order() {
    let data = TEXT.repeat(30);
    for d in 0..=5 {
        let a = evaluate(&data, 5, data.len() / 2, &ReduceSpec::Depth(d)).unwrap();
        let b = evaluate(&data, d, data.len() / 2, &ReduceSpec::None).unwrap();
        assert_eq!(a.suffix_bits.to_bits(), b.suffix_bits.to_bits());
        assert_eq!(a.prefix_bits.to_bits(), b.prefix_bits.to_bits());
    }
}

#[test]
fn split_extremes() {
    let data = TEXT.repeat(5);
    let e = evaluate(&data, 3, 0, &ReduceSpec::None).unwrap();
    assert_eq!((e.prefix_bits, e.n_ctx), (0.0, 0));
    let e = evaluate(&data, 3, data.len(), &ReduceSpec::None).unwrap();
    assert_eq!(e.suffix_bits, 0.0);
    assert!(e.heldout_bpb().is_none());
    assert_eq!(split_pos(101, 0.5), 50);
    assert_eq!(split_pos(0, 0.5), 0);
    assert_eq!(split_pos(7, 1.0), 7);
}

#[test]
fn unsupported_specs_are_refused() {
    for s in ["none-frozen", "hash:16", "random:4", "prune-count:2"] {
        let spec: ReduceSpec = s.parse().unwrap();
        assert!(compress(b"abc", 5, &spec).is_err());
        assert!(evaluate(b"abc", 5, 1, &spec).is_err());
    }
    assert!(evaluate(b"abc", 2, 1, &ReduceSpec::Depth(3)).is_err());
}
