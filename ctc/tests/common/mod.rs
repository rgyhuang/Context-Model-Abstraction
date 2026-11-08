//! Shared checks for the integration tests.
#![allow(dead_code)]

use ctc::codec::{coder_ok, compress, decompress, size_ok};
use ctc::eval::{evaluate, split_pos};
use ctc::reduce::{ReduceSpec, Reducer};

/// SplitMix64, for seeded test inputs.
pub fn random_bytes(n: usize, seed: u64, alphabet: u16) -> Vec<u8> {
    let mut s = seed;
    (0..n)
        .map(|_| {
            s = s.wrapping_add(0x9E37_79B9_7F4A_7C15);
            let mut z = s;
            z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
            z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
            ((z ^ (z >> 31)) % alphabet as u64) as u8
        })
        .collect()
}

/// A reducer for a spec, with seed 0.
pub fn reducer(spec: &ReduceSpec) -> Reducer {
    Reducer::new(spec.clone(), 0).unwrap()
}

pub struct Outcome {
    pub real_bytes: usize,
    pub ideal_bits: f64,
    pub quant_bits: f64,
}

/// Compress, decompress, compare byte for byte, and check that compress's
/// ideal length is bit-identical to eval's. With `check_size`, also apply the
/// two-sided size check against eval and the two-sided coder check.
pub fn roundtrip(
    name: &str,
    data: &[u8],
    order: usize,
    spec: &ReduceSpec,
    check_size: bool,
) -> Outcome {
    let r = Reducer::new(spec.clone(), 0).unwrap();
    roundtrip_with(
        name,
        data,
        order,
        split_pos(data.len(), 0.5),
        &r,
        check_size,
    )
}

pub fn roundtrip_with(
    name: &str,
    data: &[u8],
    order: usize,
    split: usize,
    r: &Reducer,
    check_size: bool,
) -> Outcome {
    let spec = &r.spec;
    let c = compress(data, order, split, r).unwrap();
    let group = match spec {
        ReduceSpec::Group { path, .. } => Some(path.as_path()),
        _ => None,
    };
    let d = decompress(&c.bytes, group).unwrap();
    assert!(
        d.data == data,
        "{name} order {order} {spec}: round trip differs"
    );
    assert_eq!((d.order, &d.spec), (order, spec), "{name}: header");
    let e = evaluate(data, order, split, r).unwrap();
    assert_eq!(
        c.ideal_bits.to_bits(),
        e.total_bits().to_bits(),
        "{name} order {order} {spec}: compress ideal {} != eval {}",
        c.ideal_bits,
        e.total_bits()
    );
    assert!(
        coder_ok(c.bytes.len(), c.quant_bits),
        "{name} order {order} {spec}: real {} B vs quantized {} bits",
        c.bytes.len(),
        c.quant_bits
    );
    if check_size {
        assert!(
            size_ok(c.bytes.len(), c.ideal_bits),
            "{name} order {order} {spec}: real {} B vs ideal {} bits",
            c.bytes.len(),
            c.ideal_bits
        );
    }
    Outcome {
        real_bytes: c.bytes.len(),
        ideal_bits: c.ideal_bits,
        quant_bits: c.quant_bits,
    }
}
