//! Ideal code length: the sum of -log2 p'(x_t) over the model's floored
//! prediction (`model::floored`), split into prefix and suffix. This is what
//! the coder pays up to rounding, so the real size must match it both ways.
//!
//! This is the offline protocol: the reduced structure (M2) is built at the
//! split from prefix counts only, and `heldout_bpb` is measured on the suffix.

use crate::model::{floored, Model};
use crate::reduce::ReduceSpec;

/// floor(split * n), clamped to [0, n].
pub fn split_pos(n: usize, split: f64) -> usize {
    assert!((0.0..=1.0).contains(&split), "split must be in [0, 1]");
    ((split * n as f64).floor() as usize).min(n)
}

#[derive(Clone, Debug)]
pub struct EvalResult {
    pub n_bytes: u64,
    pub split_pos: u64,
    pub prefix_bits: f64,
    pub suffix_bits: f64,
    /// Distinct order-D contexts (D = the requested order) followed by at
    /// least one byte inside the prefix.
    pub n_ctx: u64,
    /// Highest order the model actually stores.
    pub effective_order: usize,
}

impl EvalResult {
    pub fn total_bits(&self) -> f64 {
        self.prefix_bits + self.suffix_bits
    }
    pub fn suffix_bytes(&self) -> u64 {
        self.n_bytes - self.split_pos
    }
    /// Bits per byte on the suffix; None if the suffix is empty.
    pub fn heldout_bpb(&self) -> Option<f64> {
        let s = self.suffix_bytes();
        (s > 0).then(|| self.suffix_bits / s as f64)
    }
    pub fn total_bpb(&self) -> Option<f64> {
        (self.n_bytes > 0).then(|| self.total_bits() / self.n_bytes as f64)
    }
}

/// Run the model over `data` and sum the ideal code length.
pub fn evaluate(
    data: &[u8],
    order: usize,
    split_pos: usize,
    spec: &ReduceSpec,
) -> Result<EvalResult, String> {
    spec.check_supported(order)?;
    assert!(split_pos <= data.len());
    let eff = spec.effective_order(order);
    let mut model = Model::new(eff);
    let mut bits = [0.0f64; 2];
    let mut n_ctx = None;
    for (t, &x) in data.iter().enumerate() {
        if t == split_pos && eff == order {
            n_ctx = Some(model.n_contexts(order) as u64);
        }
        model.prepare();
        let p = floored(model.prob(x));
        bits[(t >= split_pos) as usize] -= p.log2();
        model.update(x);
    }
    let n_ctx = match n_ctx {
        Some(n) => n,
        None if eff == order => model.n_contexts(order) as u64,
        None => crate::counts::count_prefix_contexts(data, order, split_pos) as u64,
    };
    Ok(EvalResult {
        n_bytes: data.len() as u64,
        split_pos: split_pos as u64,
        prefix_bits: bits[0],
        suffix_bits: bits[1],
        n_ctx,
        effective_order: eff,
    })
}
