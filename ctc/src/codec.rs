//! Compressed-file format and the compress/decompress loops.
//!
//! Layout: magic "CTC", format version, order D, reduce spec, the split
//! position (LEB128, only for specs built at the split), the original length
//! (LEB128), then the range-coder bytes. The coder input is
//! the model's full 256-way distribution quantized by `CumFreq::from_probs`;
//! the encoder and decoder run the identical model code, so they see
//! bit-identical floats.

use crate::coder::{CumFreq, Decoder, Encoder, TOTAL};
use crate::model::{floored, Model, FLOOR, MAX_ORDER};
use crate::reduce::{ReduceSpec, Reducer};
use std::path::Path;

const MAGIC: &[u8; 3] = b"CTC";
/// Bump on any incompatible change. Version 3: shared tables blend with an
/// escape count, so a version 2 file would decode to garbage.
const VERSION: u8 = 3;

/// Slack allowed between the real size and a code length: 1% + 16 bytes.
pub const SIZE_TOL_REL: f64 = 0.01;
pub const SIZE_TOL_ABS_BYTES: f64 = 16.0;

fn slack(bits: f64) -> f64 {
    bits / 8.0 * SIZE_TOL_REL + SIZE_TOL_ABS_BYTES
}

/// The CLAUDE.md size check, two-sided: the real size is within 1% + 16 bytes
/// of eval's ideal length. It can be two-sided because the model's prediction
/// includes the coder's floor (`model::floored`), so eval never charges a byte
/// more than 16 bits, which is all the coder can charge.
pub fn size_ok(real_bytes: usize, ideal_bits: f64) -> bool {
    (real_bytes as f64 - ideal_bits / 8.0).abs() <= slack(ideal_bits)
}

/// Coder fidelity, two-sided: real size within 1% + 16 bytes of the code
/// length of the quantized frequencies actually handed to the coder.
pub fn coder_ok(real_bytes: usize, quant_bits: f64) -> bool {
    (real_bytes as f64 - quant_bits / 8.0).abs() <= slack(quant_bits)
}

pub struct Compressed {
    pub bytes: Vec<u8>,
    /// Sum of -log2 p'(x_t) under the floored model (= eval's total_bits).
    pub ideal_bits: f64,
    /// Sum of -log2 (freq(x_t) / 2^16) under the quantized tables.
    pub quant_bits: f64,
    /// Bytes whose blend probability was below 2^-16, i.e. where the floor
    /// binds and the byte costs 16 bits instead of more.
    pub n_below_floor: u64,
}

pub(crate) fn put_varint(out: &mut Vec<u8>, mut v: u64) {
    while v >= 0x80 {
        out.push((v as u8) | 0x80);
        v >>= 7;
    }
    out.push(v as u8);
}

pub(crate) fn get_varint(b: &[u8], pos: &mut usize) -> Result<u64, String> {
    let mut v = 0u64;
    for shift in (0..64).step_by(7) {
        let byte = *b.get(*pos).ok_or("truncated header")?;
        *pos += 1;
        v |= ((byte & 0x7f) as u64) << shift;
        if byte < 0x80 {
            return Ok(v);
        }
    }
    Err("bad length in header".into())
}

pub fn compress(
    data: &[u8],
    order: usize,
    split_pos: usize,
    reducer: &Reducer,
) -> Result<Compressed, String> {
    reducer.validate(order)?;
    if split_pos > data.len() {
        return Err("split position beyond the end of the input".into());
    }
    let mut out = Vec::with_capacity(data.len() / 3 + 32);
    out.extend_from_slice(MAGIC);
    out.push(VERSION);
    out.push(order as u8);
    out.extend_from_slice(&reducer.header_bytes());
    if reducer.spec.uses_split() {
        put_varint(&mut out, split_pos as u64);
    }
    put_varint(&mut out, data.len() as u64);
    if data.is_empty() {
        return Ok(Compressed {
            bytes: out,
            ideal_bits: 0.0,
            quant_bits: 0.0,
            n_below_floor: 0,
        });
    }
    let mut model = Model::new(reducer.effective_order(order));
    let mut enc = Encoder::new(out);
    let mut dist = [0.0f64; 256];
    // Split into prefix and suffix like `eval`, so the totals match exactly.
    let mut ideal = [0.0f64; 2];
    let (mut quant_bits, mut n_below_floor) = (0.0f64, 0u64);
    let unit = 1.0 / TOTAL as f64;
    for (t, &x) in data.iter().enumerate() {
        if t == split_pos {
            reducer.apply(&mut model, false)?;
        }
        model.prepare();
        model.distribution(&mut dist);
        let p = dist[x as usize];
        ideal[(t >= split_pos) as usize] -= floored(p).log2();
        n_below_floor += (p < FLOOR) as u64;
        let cf = CumFreq::from_probs(&dist);
        let (c, f) = cf.interval(x);
        quant_bits -= (f as f64 * unit).log2();
        enc.encode(c, f);
        model.update(x);
    }
    Ok(Compressed {
        bytes: enc.finish(),
        ideal_bits: ideal[0] + ideal[1],
        quant_bits,
        n_below_floor,
    })
}

pub struct Decompressed {
    pub data: Vec<u8>,
    pub order: usize,
    pub spec: ReduceSpec,
}

/// Decode `bytes`. A file compressed with `group:` needs the same group file.
pub fn decompress(bytes: &[u8], group_file: Option<&Path>) -> Result<Decompressed, String> {
    if bytes.len() < 4 || &bytes[..3] != MAGIC {
        return Err("not a ctc file".into());
    }
    if bytes[3] != VERSION {
        return Err(format!("unsupported format version {}", bytes[3]));
    }
    let order = *bytes.get(4).ok_or("truncated header")? as usize;
    if order > MAX_ORDER {
        return Err(format!("bad order {order} in header"));
    }
    let (reducer, used) = Reducer::from_header(bytes.get(5..).unwrap_or(&[]), group_file)?;
    reducer.validate(order)?;
    let mut pos = 5 + used;
    let split_pos = if reducer.spec.uses_split() {
        get_varint(bytes, &mut pos)? as usize
    } else {
        usize::MAX
    };
    let n = get_varint(bytes, &mut pos)? as usize;
    let mut data = Vec::with_capacity(n.min(1 << 32));
    if n > 0 {
        let mut model = Model::new(reducer.effective_order(order));
        let mut dec = Decoder::new(&bytes[pos..]);
        let mut dist = [0.0f64; 256];
        for t in 0..n {
            if t == split_pos {
                reducer.apply(&mut model, false)?;
            }
            model.prepare();
            model.distribution(&mut dist);
            let cf = CumFreq::from_probs(&dist);
            let x = cf.find(dec.target());
            let (c, f) = cf.interval(x);
            dec.consume(c, f);
            data.push(x);
            model.update(x);
        }
    }
    Ok(Decompressed {
        data,
        order,
        spec: reducer.spec,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn varint_roundtrip() {
        for v in [0u64, 1, 127, 128, 300, 100_000_000, u64::MAX] {
            let mut b = Vec::new();
            put_varint(&mut b, v);
            let mut pos = 0;
            assert_eq!(get_varint(&b, &mut pos).unwrap(), v);
            assert_eq!(pos, b.len());
        }
    }

    #[test]
    fn rejects_garbage() {
        assert!(decompress(b"", None).is_err());
        assert!(decompress(b"XYZ\x02\x05\x00\x00", None).is_err());
        assert!(decompress(b"CTC\x09\x05\x00\x00", None).is_err());
        assert!(decompress(b"CTC\x03\x05\x3f\x00", None).is_err());
        assert!(decompress(b"CTC\x03\x05\x40\x00", None).is_err());
        // A group file is side information the decoder must be given.
        assert!(decompress(b"CTC\x03\x05\x07\x00\x00\x00\x00\x00\x00", None).is_err());
    }

    #[test]
    fn refuses_a_version_2_file() {
        // Otherwise-valid `none` header for an empty input, in the old version.
        let e = decompress(b"CTC\x02\x05\x00\x00", None).err().unwrap();
        assert!(e.contains("version 2"), "{e}");
        assert!(decompress(b"CTC\x03\x05\x00\x00", None).is_ok());
    }
}
