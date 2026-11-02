//! Range coder (carry-propagating, LZMA style) and probability quantization.
//!
//! The model's 256-way distribution is quantized to integer frequencies, each
//! at least 1, summing to exactly `TOTAL` = 2^16. The coder keeps a 32-bit range
//! normalized to at least 2^24, so `range / TOTAL >= 2^8` and the integer
//! truncation costs well under 0.01 bit per symbol. The symbol whose interval
//! ends at `TOTAL` also receives the leftover `range - (range >> 16) * TOTAL`.
//!
//! Everything here is integer arithmetic except `quantize`, which is shared,
//! bit-for-bit, by the encoder and the decoder.

/// log2 of the frequency total. Tied to the model's floor: the quantizer
/// below is `model::floored` in integer form.
pub const TOTAL_BITS: u32 = crate::model::FLOOR_BITS;
/// Every quantized table sums to exactly this.
pub const TOTAL: u32 = 1 << TOTAL_BITS;
const TOP: u32 = 1 << 24;

/// Encoder writing into a byte vector (which may already hold a header).
pub struct Encoder {
    low: u64,
    range: u32,
    cache: u8,
    cache_size: u64,
    /// The first byte the LZMA scheme emits is always 0; we drop it.
    first: bool,
    out: Vec<u8>,
}

impl Encoder {
    pub fn new(out: Vec<u8>) -> Self {
        Encoder {
            low: 0,
            range: u32::MAX,
            cache: 0,
            cache_size: 1,
            first: true,
            out,
        }
    }

    /// Encode the interval `[cum, cum + freq)` out of `TOTAL`.
    #[inline]
    pub fn encode(&mut self, cum: u32, freq: u32) {
        debug_assert!(freq >= 1 && cum + freq <= TOTAL);
        let r = self.range >> TOTAL_BITS;
        self.low += r as u64 * cum as u64;
        if cum + freq < TOTAL {
            self.range = r * freq;
        } else {
            self.range -= r * cum;
        }
        while self.range < TOP {
            self.range <<= 8;
            self.shift_low();
        }
    }

    #[inline]
    fn shift_low(&mut self) {
        if (self.low as u32) < 0xFF00_0000 || (self.low >> 32) != 0 {
            let carry = (self.low >> 32) as u8;
            let mut temp = self.cache;
            loop {
                let byte = temp.wrapping_add(carry);
                if self.first {
                    debug_assert_eq!(byte, 0, "first range-coder byte must be 0");
                    self.first = false;
                } else {
                    self.out.push(byte);
                }
                temp = 0xFF;
                self.cache_size -= 1;
                if self.cache_size == 0 {
                    break;
                }
            }
            self.cache = (self.low >> 24) as u8;
        }
        self.cache_size += 1;
        self.low = (self.low & 0x00FF_FFFF) << 8;
    }

    /// Flush the remaining state and return the output.
    pub fn finish(mut self) -> Vec<u8> {
        for _ in 0..5 {
            self.shift_low();
        }
        self.out
    }
}

/// Decoder reading from a byte slice. Reads past the end return 0.
pub struct Decoder<'a> {
    code: u32,
    range: u32,
    input: &'a [u8],
    pos: usize,
}

impl<'a> Decoder<'a> {
    pub fn new(input: &'a [u8]) -> Self {
        let mut d = Decoder {
            code: 0,
            range: u32::MAX,
            input,
            pos: 0,
        };
        for _ in 0..4 {
            d.code = (d.code << 8) | d.next_byte() as u32;
        }
        d
    }

    #[inline]
    fn next_byte(&mut self) -> u8 {
        let b = self.input.get(self.pos).copied().unwrap_or(0);
        self.pos += 1;
        b
    }

    /// The target value in `[0, TOTAL)`; the caller finds the symbol whose
    /// interval contains it and then calls `consume`.
    #[inline]
    pub fn target(&self) -> u32 {
        let r = self.range >> TOTAL_BITS;
        (self.code / r).min(TOTAL - 1)
    }

    /// Remove the decoded symbol's interval `[cum, cum + freq)`.
    #[inline]
    pub fn consume(&mut self, cum: u32, freq: u32) {
        let r = self.range >> TOTAL_BITS;
        self.code -= r * cum;
        if cum + freq < TOTAL {
            self.range = r * freq;
        } else {
            self.range -= r * cum;
        }
        while self.range < TOP {
            self.range <<= 8;
            self.code = (self.code << 8) | self.next_byte() as u32;
        }
    }
}

/// Quantized 256-symbol table. Intervals are laid out in symbol order except
/// that the most probable symbol `best` is moved to the end, so the coder's
/// rounding leftover (see `Encoder::encode`) goes to it.
#[derive(Clone)]
pub struct CumFreq {
    /// cum[i]..cum[i + 1] is the interval of the symbol at position i.
    cum: [u32; 257],
    best: u8,
}

impl CumFreq {
    /// Quantize a probability vector: freq(x) = 1 + round(p(x) * (TOTAL - 256)),
    /// then the first most probable symbol absorbs the difference to `TOTAL`
    /// (at most ±128 from rounding; its own frequency is at least 256).
    /// Shared by encoder and decoder.
    ///
    /// This is `model::floored` in integer form: freq(x) / TOTAL is
    /// floored(p(x)) rounded to the nearest 1/TOTAL (see
    /// `quantize_matches_floored_model`). Rounding rather than truncating keeps
    /// the coder unbiased against the model: with truncation, bytes near the
    /// floor each lost up to a bit and the real size ran 0.2–1.4% over the
    /// ideal length on the corpora.
    pub fn from_probs(p: &[f64; 256]) -> Self {
        let scale = (TOTAL - 256) as f64;
        let mut freq = [0u32; 256];
        let mut sum: u32 = 0;
        let mut best = 0usize;
        for x in 0..256 {
            let q = (p[x] * scale).clamp(0.0, scale);
            let f = 1 + (q + 0.5) as u32; // truncation toward zero = round half up
            freq[x] = f;
            sum += f;
            if f > freq[best] {
                best = x;
            }
        }
        if sum <= TOTAL {
            freq[best] += TOTAL - sum;
        } else {
            let excess = sum - TOTAL;
            assert!(freq[best] > excess, "probabilities sum far above 1");
            freq[best] -= excess;
        }
        let best = best as u8;
        let mut cum = [0u32; 257];
        for i in 0..256 {
            cum[i + 1] = cum[i] + freq[Self::sym_at(best, i) as usize];
        }
        debug_assert_eq!(cum[256], TOTAL);
        CumFreq { cum, best }
    }

    #[inline]
    fn sym_at(best: u8, i: usize) -> u8 {
        if i == 255 {
            best
        } else if i < best as usize {
            i as u8
        } else {
            (i + 1) as u8
        }
    }

    #[inline]
    fn position(&self, x: u8) -> usize {
        match x.cmp(&self.best) {
            std::cmp::Ordering::Less => x as usize,
            std::cmp::Ordering::Greater => x as usize - 1,
            std::cmp::Ordering::Equal => 255,
        }
    }

    /// (cum, freq) of symbol x.
    #[inline]
    pub fn interval(&self, x: u8) -> (u32, u32) {
        let i = self.position(x);
        let lo = self.cum[i];
        (lo, self.cum[i + 1] - lo)
    }

    /// The symbol whose interval contains `target`.
    #[inline]
    pub fn find(&self, target: u32) -> u8 {
        // Largest i with cum[i] <= target; cum is strictly increasing.
        let (mut lo, mut hi) = (0usize, 256usize);
        while hi - lo > 1 {
            let mid = (lo + hi) / 2;
            if self.cum[mid] <= target {
                lo = mid;
            } else {
                hi = mid;
            }
        }
        Self::sym_at(self.best, lo)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Small deterministic PRNG for tests (SplitMix64).
    struct Rng(u64);
    impl Rng {
        fn next(&mut self) -> u64 {
            self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
            let mut z = self.0;
            z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
            z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
            z ^ (z >> 31)
        }
        fn unit(&mut self) -> f64 {
            (self.next() >> 11) as f64 / (1u64 << 53) as f64
        }
    }

    fn random_probs(rng: &mut Rng, sharp: bool) -> [f64; 256] {
        let mut p = [0.0f64; 256];
        let mut s = 0.0;
        for v in p.iter_mut() {
            let u = rng.unit();
            *v = if sharp { u.powi(40) } else { u };
            s += *v;
        }
        for v in p.iter_mut() {
            *v /= s;
        }
        p
    }

    fn roundtrip(tables: &[CumFreq], syms: &[u8]) -> Vec<u8> {
        let mut enc = Encoder::new(Vec::new());
        for (t, &x) in tables.iter().zip(syms) {
            let (c, f) = t.interval(x);
            enc.encode(c, f);
        }
        let bytes = enc.finish();
        let mut dec = Decoder::new(&bytes);
        for (t, &x) in tables.iter().zip(syms) {
            let y = t.find(dec.target());
            assert_eq!(x, y);
            let (c, f) = t.interval(y);
            dec.consume(c, f);
        }
        bytes
    }

    #[test]
    fn quantize_sums_and_floors() {
        let mut rng = Rng(1);
        for i in 0..200 {
            let p = random_probs(&mut rng, i % 2 == 0);
            let t = CumFreq::from_probs(&p);
            let mut total = 0;
            for x in 0..=255u8 {
                let (c, f) = t.interval(x);
                assert!(f >= 1);
                total += f;
                assert_eq!(t.find(c), x);
                assert_eq!(t.find(c + f - 1), x);
            }
            assert_eq!(total, TOTAL);
            // The most probable symbol's interval ends at TOTAL. After
            // absorbing a rounding excess it may sit a little below another
            // symbol's frequency, but its probability is within one quantum
            // of the largest.
            let (c, f) = t.interval(t.best);
            assert_eq!(c + f, TOTAL);
            let quantum = 1.0 / (TOTAL - 256) as f64;
            let pb = p[t.best as usize];
            assert!(p.iter().all(|&px| px <= pb + quantum));
            assert!(f >= 256 - 128);
        }
        // A point mass and a uniform distribution.
        let mut p = [0.0; 256];
        p[7] = 1.0;
        let t = CumFreq::from_probs(&p);
        assert_eq!(t.interval(7).1, TOTAL - 255);
        let t = CumFreq::from_probs(&[1.0 / 256.0; 256]);
        assert!((0..=255u8).all(|x| t.interval(x).1 == 256));
    }

    #[test]
    fn quantize_matches_floored_model() {
        // For every symbol but the one that absorbs the rounding difference,
        // freq(x) is floored(p(x)) * TOTAL rounded to the nearest integer.
        use crate::model::floored;
        let mut rng = Rng(5);
        for i in 0..200 {
            let p = random_probs(&mut rng, i % 2 == 0);
            let t = CumFreq::from_probs(&p);
            for x in 0..=255u8 {
                if x == t.best {
                    continue;
                }
                let f = t.interval(x).1 as f64;
                let q = floored(p[x as usize]) * TOTAL as f64;
                assert!((q - f).abs() <= 0.5 + 1e-6, "x {x}: freq {f} vs {q}");
            }
        }
    }

    #[test]
    fn roundtrip_random_tables_near_ideal() {
        let mut rng = Rng(42);
        let n = 20_000;
        let mut tables = Vec::with_capacity(n);
        let mut syms = Vec::with_capacity(n);
        let mut ideal = 0.0f64;
        for i in 0..n {
            let p = random_probs(&mut rng, i % 3 != 0);
            let t = CumFreq::from_probs(&p);
            // Sample a symbol from p.
            let u = rng.unit();
            let mut acc = 0.0;
            let mut x = 255u8;
            for (j, &pj) in p.iter().enumerate() {
                acc += pj;
                if u < acc {
                    x = j as u8;
                    break;
                }
            }
            let (_, f) = t.interval(x);
            ideal += -(f as f64 / TOTAL as f64).log2();
            tables.push(t);
            syms.push(x);
        }
        let bytes = roundtrip(&tables, &syms);
        let real_bits = bytes.len() as f64 * 8.0;
        // Coder overhead over the quantized ideal: tiny per symbol plus a flush.
        assert!(
            real_bits <= ideal * 1.001 + 64.0,
            "real {real_bits} vs ideal {ideal}"
        );
    }

    #[test]
    fn roundtrip_extremes() {
        // Long runs of the cheapest and the most expensive symbol.
        let mut p = [0.0; 256];
        p[0] = 1.0;
        let sharp = CumFreq::from_probs(&p);
        for &x in &[0u8, 255, 1] {
            let tables: Vec<CumFreq> = (0..5000).map(|_| sharp.clone()).collect();
            let syms = vec![x; 5000];
            roundtrip(&tables, &syms);
        }
        // Empty stream decodes nothing and is short.
        let bytes = Encoder::new(Vec::new()).finish();
        assert!(bytes.len() <= 4);
    }
}
