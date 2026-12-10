//! Ideal code length: the sum of -log2 p'(x_t) over the model's floored
//! prediction (`model::floored`), split into prefix and suffix. This is what
//! the coder pays up to rounding, so the real size must match it both ways.
//!
//! This is the offline protocol: the reduced structure is built at the
//! split from prefix counts only, and `heldout_bpb` is measured on the suffix.

use crate::memory::{MemoryModel, MemoryReport};
use crate::model::{floored, order_mask, Model, TopUse};
use crate::reduce::{count_distinct, Built, ReduceSpec, Reducer};

/// floor(split * n), clamped to [0, n].
pub fn split_pos(n: usize, split: f64) -> usize {
    assert!((0.0..=1.0).contains(&split), "split must be in [0, 1]");
    ((split * n as f64).floor() as usize).min(n)
}

/// Options that change what `evaluate` builds or charges.
#[derive(Clone, Copy, Debug, Default)]
pub struct EvalOptions {
    pub memory: MemoryModel,
    /// Apply a `group:` file from the first byte, not at the split. Used only
    /// by the adaptive-merge-cost calibration (CLAUDE.md, Evaluation protocol).
    pub apply_at_start: bool,
    /// Keep every byte's cost and what order D contributed to it
    /// (`EvalResult::costs`). A diagnostic; it changes no other field.
    pub record_costs: bool,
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
    /// Distinct next-byte distributions among those contexts.
    pub n_distinct: u64,
    /// Order-D count tables after the build (see `reduce::Built`); 0 for
    /// `depth:d` with d < D, which has no order-D level.
    pub n_groups: u64,
    /// Bits lost on the prefix counts under the best per-table predictor.
    pub hindsight_loss_bits: f64,
    /// Modeled memory after the last byte: the most it reaches after the
    /// split. A reducing method can hold more just before the split.
    pub memory: MemoryReport,
    /// Highest order the model actually stores.
    pub effective_order: usize,
    /// With `EvalOptions::record_costs`, one entry per byte: −log2 p′(x_t)
    /// and what the order-D level contributed. Summed in order, the entries
    /// before and after `split_pos` give `prefix_bits` and `suffix_bits`
    /// bit for bit. Empty otherwise.
    pub costs: Vec<(f64, TopUse)>,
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

/// `depth:d` keeps no order-D level, so its statistics come from a separate
/// pass over the prefix at the requested order: the bits lost are
/// Σ_s N_s KL(p_s || p_a), with a the order-d suffix of s.
fn depth_statistics(data: &[u8], order: usize, d: usize, split_pos: usize) -> Built {
    let mut full = Model::new(order);
    for &x in &data[..split_pos] {
        full.prepare();
        full.update(x);
    }
    let snap = full.snapshot(order);
    let mut loss = 0.0;
    if d < order {
        for (key, syms) in &snap {
            let a = full.find(d, key & order_mask(d)).expect("ancestor exists");
            let total: f64 = syms.iter().map(|&(_, c)| c as f64).sum();
            for &(x, c) in syms {
                let c = c as f64;
                loss += c * ((c / total).log2() - (a.count(x) as f64 / a.total as f64).log2());
            }
        }
    }
    Built {
        n_ctx: snap.len() as u64,
        n_distinct: count_distinct(&snap),
        n_groups: if d < order { 0 } else { snap.len() as u64 },
        hindsight_loss_bits: loss,
    }
}

/// Run the model over `data` and sum the ideal code length, with the default
/// options.
pub fn evaluate(
    data: &[u8],
    order: usize,
    split_pos: usize,
    reducer: &Reducer,
) -> Result<EvalResult, String> {
    evaluate_with(data, order, split_pos, reducer, &EvalOptions::default())
}

/// Run the model over `data`, build the reduced structure at the split from
/// the prefix only, and sum the ideal code length of the prefix and suffix.
pub fn evaluate_with(
    data: &[u8],
    order: usize,
    split_pos: usize,
    reducer: &Reducer,
    options: &EvalOptions,
) -> Result<EvalResult, String> {
    reducer.validate(order)?;
    assert!(split_pos <= data.len());
    let eff = reducer.effective_order(order);
    let mut model = Model::new(eff);
    if options.apply_at_start {
        reducer.apply_at_start(&mut model)?;
    }
    let build = |model: &mut Model| -> Result<Built, String> {
        if options.apply_at_start {
            // Nothing is built at the split. The statistics describe the
            // prefix of an ordinary run, not this calibration run.
            return Ok(Built::default());
        }
        match reducer.spec {
            ReduceSpec::Depth(d) => Ok(depth_statistics(data, order, d, split_pos)),
            _ => reducer.apply(model, true),
        }
    };
    let mut bits = [0.0f64; 2];
    let mut built = None;
    let mut costs = Vec::with_capacity(if options.record_costs { data.len() } else { 0 });
    for (t, &x) in data.iter().enumerate() {
        if t == split_pos {
            built = Some(build(&mut model)?);
        }
        model.prepare();
        let p = floored(model.prob(x));
        bits[(t >= split_pos) as usize] -= p.log2();
        if options.record_costs {
            // `depth:d` with d < D has no order-D level at all.
            let top = if eff == order {
                model.top_use()
            } else {
                TopUse::Absent
            };
            costs.push((-p.log2(), top));
        }
        model.update(x);
    }
    let built = match built {
        Some(b) => b,
        None => build(&mut model)?,
    };
    Ok(EvalResult {
        n_bytes: data.len() as u64,
        split_pos: split_pos as u64,
        prefix_bits: bits[0],
        suffix_bits: bits[1],
        n_ctx: built.n_ctx,
        n_distinct: built.n_distinct,
        n_groups: built.n_groups,
        hindsight_loss_bits: built.hindsight_loss_bits,
        memory: options.memory.report(&model, order),
        effective_order: eff,
        costs,
    })
}
