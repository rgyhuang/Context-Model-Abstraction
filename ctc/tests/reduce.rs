//! The memory-saving methods: required identities (CLAUDE.md, Tests), the
//! hindsight loss against brute force, the memory model and group-file checks.

mod common;
use common::{random_bytes, reducer, roundtrip_with};
use ctc::codec::compress;
use ctc::counts::prefix_snapshot;
use ctc::eval::{evaluate, evaluate_with, EvalOptions, EvalResult};
use ctc::memory::{ceil_log2, MemoryModel};
use ctc::model::key_bytes;
use ctc::reduce::{ReduceSpec, Reducer};
use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::path::{Path, PathBuf};

const ORDER: usize = 3;

fn sample() -> Vec<u8> {
    let text = b"the quick brown fox jumps over the lazy dog; \
        pack my box with five dozen liquor jugs; how vexingly quick daft zebras jump. ";
    let mut v = text.repeat(12);
    v.extend(random_bytes(1500, 11, 26).iter().map(|b| b'a' + b));
    v.extend_from_slice(&text.repeat(8));
    v.extend(random_bytes(800, 12, 40).iter().map(|b| b'0' + b));
    v
}

fn split(data: &[u8]) -> usize {
    data.len() / 2
}

fn spec(s: &str) -> ReduceSpec {
    s.parse().unwrap()
}

fn run(data: &[u8], s: &str) -> EvalResult {
    evaluate(data, ORDER, split(data), &reducer(&spec(s))).unwrap()
}

fn same_bits(a: f64, b: f64, what: &str) {
    assert_eq!(a.to_bits(), b.to_bits(), "{what}: {a} vs {b}");
}

fn tmp(name: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(name)
}

/// Write a group file assigning each prefix context the id `id(key index)`.
fn write_groups(data: &[u8], name: &str, id: impl Fn(usize) -> u64) -> PathBuf {
    let mut s = String::new();
    for (i, (key, _)) in prefix_snapshot(data, ORDER, split(data)).iter().enumerate() {
        for b in key_bytes(*key, ORDER) {
            write!(s, "{b:02x}").unwrap();
        }
        writeln!(s, "\t{}", id(i)).unwrap();
    }
    let path = tmp(name);
    std::fs::write(&path, s).unwrap();
    path
}

fn group_spec(path: &Path, suffix: &str) -> String {
    format!("group:{}{suffix}", path.display())
}

#[test]
fn frozen_keeps_the_prefix_and_differs_on_new_contexts() {
    let data = sample();
    let (none, frozen) = (run(&data, "none"), run(&data, "none-frozen"));
    same_bits(none.prefix_bits, frozen.prefix_bits, "prefix");
    assert_ne!(none.suffix_bits.to_bits(), frozen.suffix_bits.to_bits());
    assert_eq!(frozen.hindsight_loss_bits, 0.0);
    assert_eq!(frozen.n_groups, frozen.n_ctx);
    assert!(frozen.memory.total_bytes < none.memory.total_bytes);
}

#[test]
fn identity_group_reproduces_none_frozen() {
    let data = sample();
    let path = write_groups(&data, "identity.tsv", |i| i as u64);
    let g = run(&data, &group_spec(&path, ""));
    let frozen = run(&data, "none-frozen");
    same_bits(g.suffix_bits, frozen.suffix_bits, "suffix");
    assert_eq!(g.n_groups, g.n_ctx);
    assert!(
        g.hindsight_loss_bits.abs() < 1e-9,
        "{}",
        g.hindsight_loss_bits
    );
}

#[test]
fn identity_group_with_grow_reproduces_none() {
    let data = sample();
    let path = write_groups(&data, "identity_grow.tsv", |i| i as u64);
    let g = run(&data, &group_spec(&path, "+grow"));
    same_bits(g.suffix_bits, run(&data, "none").suffix_bits, "suffix");
}

#[test]
fn random_with_k_nctx_reproduces_none_frozen() {
    let data = sample();
    let n = run(&data, "none").n_ctx;
    let r = run(&data, &format!("random:{n}"));
    same_bits(
        r.suffix_bits,
        run(&data, "none-frozen").suffix_bits,
        "suffix",
    );
    assert_eq!(r.n_groups, n);
    assert!(r.hindsight_loss_bits.abs() < 1e-9);
    let rg = run(&data, &format!("random:{n}+grow"));
    same_bits(
        rg.suffix_bits,
        run(&data, "none").suffix_bits,
        "suffix (+grow)",
    );
}

#[test]
fn random_is_seeded_and_reduces_tables() {
    let data = sample();
    let k = run(&data, "none").n_ctx / 8;
    let s: ReduceSpec = format!("random:{k}").parse().unwrap();
    let at = |seed| {
        evaluate(
            &data,
            ORDER,
            split(&data),
            &Reducer::new(s.clone(), seed).unwrap(),
        )
        .unwrap()
    };
    same_bits(at(1).suffix_bits, at(1).suffix_bits, "same seed");
    assert_ne!(at(1).suffix_bits.to_bits(), at(2).suffix_bits.to_bits());
    assert_eq!(at(1).n_groups, k);
    assert!(at(1).hindsight_loss_bits > 0.0);
}

#[test]
fn collision_free_hash_reproduces_none() {
    let data = sample();
    let h = run(&data, &format!("hash:{}", 1u64 << 40));
    same_bits(h.suffix_bits, run(&data, "none").suffix_bits, "suffix");
    assert!(h.hindsight_loss_bits.abs() < 1e-9);
    assert_eq!(h.n_groups, 1 << 40);
}

#[test]
fn dropping_everything_equals_the_shallower_model() {
    let data = sample();
    let lower = run(&data, &format!("depth:{}", ORDER - 1)).suffix_bits;
    for s in [
        "prune-count:4000000000".to_string(),
        format!("prune-greedy:{}", u32::MAX),
    ] {
        let r = run(&data, &s);
        same_bits(r.suffix_bits, lower, &s);
        assert_eq!(r.n_groups, 0);
        assert_eq!(r.memory.total_bytes, r.memory.lower_bytes, "{s}");
    }
}

#[test]
fn dropping_nothing_equals_none_frozen() {
    let data = sample();
    let frozen = run(&data, "none-frozen").suffix_bits;
    for s in ["prune-count:1", "prune-greedy:0"] {
        let r = run(&data, s);
        same_bits(r.suffix_bits, frozen, s);
        assert_eq!(r.hindsight_loss_bits, 0.0, "{s}");
    }
}

/// Prefix counts of every order, computed without using `Model`.
type Counts = BTreeMap<Vec<u8>, BTreeMap<u8, u64>>;

fn brute_counts(data: &[u8], d: usize) -> Counts {
    let mut c = Counts::new();
    for t in d..split(data) {
        *c.entry(data[t - d..t].to_vec())
            .or_default()
            .entry(data[t])
            .or_default() += 1;
    }
    c
}

fn entropy_bits(c: &BTreeMap<u8, u64>) -> f64 {
    let n: u64 = c.values().sum();
    let f = |x: f64| x * x.log2();
    f(n as f64) - c.values().map(|&v| f(v as f64)).sum::<f64>()
}

fn close(a: f64, b: f64, what: &str) {
    assert!(
        (a - b).abs() <= 1e-7 * b.abs().max(1.0),
        "{what}: {a} vs {b}"
    );
}

#[test]
fn hindsight_loss_of_a_grouping_matches_brute_force() {
    let data = sample();
    let path = write_groups(&data, "by_seven.tsv", |i| (i % 7) as u64);
    let got = run(&data, &group_spec(&path, "")).hindsight_loss_bits;
    let top = brute_counts(&data, ORDER);
    let mut pooled: BTreeMap<usize, BTreeMap<u8, u64>> = BTreeMap::new();
    let mut separate = 0.0;
    for (i, c) in top.values().enumerate() {
        separate += entropy_bits(c);
        let g = pooled.entry(i % 7).or_default();
        for (&x, &n) in c {
            *g.entry(x).or_default() += n;
        }
    }
    let pooled: f64 = pooled.values().map(entropy_bits).sum();
    assert!(got > 0.0);
    close(got, pooled - separate, "grouping");
}

fn kl_to_ancestor(c: &BTreeMap<u8, u64>, a: &BTreeMap<u8, u64>) -> f64 {
    let (nc, na): (u64, u64) = (c.values().sum(), a.values().sum());
    c.iter()
        .map(|(x, &v)| {
            let p = v as f64 / nc as f64;
            let q = a[x] as f64 / na as f64;
            v as f64 * (p / q).log2()
        })
        .sum()
}

#[test]
fn hindsight_loss_of_pruning_matches_brute_force() {
    let data = sample();
    let top = brute_counts(&data, ORDER);
    let parent = brute_counts(&data, ORDER - 1);
    let m = 3u64;
    let want: f64 = top
        .iter()
        .filter(|(_, c)| c.values().sum::<u64>() < m)
        .map(|(s, c)| kl_to_ancestor(c, &parent[&s[1..]]))
        .sum();
    assert!(want > 0.0);
    close(
        run(&data, &format!("prune-count:{m}")).hindsight_loss_bits,
        want,
        "prune-count",
    );

    // prune-greedy:n drops the n smallest costs.
    let mut costs: Vec<f64> = top
        .iter()
        .map(|(s, c)| kl_to_ancestor(c, &parent[&s[1..]]))
        .collect();
    costs.sort_by(f64::total_cmp);
    let n = costs.len() / 3;
    let want: f64 = costs[..n].iter().sum();
    close(
        run(&data, &format!("prune-greedy:{n}")).hindsight_loss_bits,
        want,
        "prune-greedy",
    );
}

#[test]
fn hindsight_loss_of_depth_matches_brute_force() {
    let data = sample();
    let top = brute_counts(&data, ORDER);
    for d in 0..ORDER {
        let a = brute_counts(&data, d);
        let want: f64 = top
            .iter()
            .map(|(s, c)| kl_to_ancestor(c, &a[&s[ORDER - d..]]))
            .sum();
        close(
            run(&data, &format!("depth:{d}")).hindsight_loss_bits,
            want,
            "depth",
        );
    }
    assert_eq!(
        run(&data, &format!("depth:{ORDER}")).hindsight_loss_bits,
        0.0
    );
}

#[test]
fn group_memory_matches_the_memory_model() {
    let data = sample();
    let path = write_groups(&data, "by_five.tsv", |i| (i % 5) as u64);
    let r = run(&data, &group_spec(&path, ""));
    let bits = r.n_ctx * (8 + ceil_log2(5));
    assert_eq!(r.memory.top_ctx_bytes, bits.div_ceil(8));
    assert_eq!(r.n_groups, 5);
    // Larger than `hash:5`'s context cost of zero, smaller than unbounded.
    assert!(r.memory.total_bytes < run(&data, "none-frozen").memory.total_bytes);
    assert_eq!(
        run(&data, "hash:5").memory.top_ctx_bytes,
        0,
        "hash has no per-context cost"
    );
}

#[test]
fn memory_constants_can_be_changed() {
    let data = sample();
    let r = reducer(&spec("none-frozen"));
    let with = |ctx_bytes| {
        let o = EvalOptions {
            memory: MemoryModel {
                ctx_bytes,
                ..Default::default()
            },
            apply_at_start: false,
        };
        evaluate_with(&data, ORDER, split(&data), &r, &o).unwrap()
    };
    let (a, b) = (with(8), with(16));
    assert_eq!(b.memory.top_ctx_bytes, 2 * a.memory.top_ctx_bytes);
    assert_eq!(b.memory.top_table_bytes, a.memory.top_table_bytes);
    same_bits(a.suffix_bits, b.suffix_bits, "memory cannot change coding");
}

#[test]
fn group_file_must_cover_exactly_the_prefix() {
    let data = sample();
    let good = write_groups(&data, "good.tsv", |i| i as u64);
    let text = std::fs::read_to_string(&good).unwrap();

    // A missing context.
    let short: String = text.lines().skip(1).map(|l| format!("{l}\n")).collect();
    let p = tmp("short.tsv");
    std::fs::write(&p, short).unwrap();
    let r = reducer(&spec(&group_spec(&p, "")));
    let e = evaluate(&data, ORDER, split(&data), &r).unwrap_err();
    assert!(e.contains("cover exactly"), "{e}");

    // A context absent from the prefix would mean leakage from the suffix.
    let extra = format!("ffffff\t9999\n{text}");
    let p = tmp("extra.tsv");
    std::fs::write(&p, extra).unwrap();
    let r = reducer(&spec(&group_spec(&p, "")));
    let e = evaluate(&data, ORDER, split(&data), &r).unwrap_err();
    assert!(e.contains("absent from the prefix"), "{e}");

    // Contexts of the wrong length.
    let p = tmp("len.tsv");
    std::fs::write(&p, "6162\t1\n").unwrap();
    let r = reducer(&spec(&group_spec(&p, "")));
    assert!(evaluate(&data, ORDER, split(&data), &r).is_err());
}

/// The calibration run: two contexts share one table from the first byte,
/// and every other context behaves as in `none`.
#[test]
fn applying_a_pair_at_the_start() {
    let data = sample();
    let snap = prefix_snapshot(&data, ORDER, split(&data));
    let line = |key: u64, id: u32| {
        let hex: String = key_bytes(key, ORDER)
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect();
        format!("{hex}\t{id}\n")
    };
    let (a, b) = (snap[10].0, snap[200].0);
    let run_pair = |name: &str, id_b: u32| {
        let p = tmp(name);
        std::fs::write(&p, line(a, 0) + &line(b, id_b)).unwrap();
        let r = reducer(&spec(&group_spec(&p, "+grow")));
        let o = EvalOptions {
            apply_at_start: true,
            ..Default::default()
        };
        evaluate_with(&data, ORDER, split(&data), &r, &o).unwrap()
    };
    let none = run(&data, "none");
    // Two separate groups: each context keeps its own counts, so nothing changes.
    same_bits(
        run_pair("apart.tsv", 1).prefix_bits,
        none.prefix_bits,
        "unmerged",
    );
    // Sharing a table does change the prefix cost.
    assert_ne!(
        run_pair("together.tsv", 0).prefix_bits.to_bits(),
        none.prefix_bits.to_bits()
    );
}

fn all_specs(data: &[u8]) -> Vec<(String, u64)> {
    let n = run(data, "none").n_ctx;
    let mut v: Vec<(String, u64)> = ["none", "none-frozen", "depth:1", "prune-count:2", "hash:64"]
        .iter()
        .map(|s| (s.to_string(), 0))
        .collect();
    v.push((format!("prune-greedy:{}", n / 2), 0));
    v.push((format!("random:{}", n / 4), 3));
    v.push((format!("random:{}+grow", n / 4), 4));
    v
}

#[test]
fn every_method_round_trips_within_tolerance() {
    let data = sample();
    for (s, seed) in all_specs(&data) {
        let r = Reducer::new(spec(&s), seed).unwrap();
        roundtrip_with(&s, &data, ORDER, split(&data), &r, true);
    }
    let path = write_groups(&data, "rt.tsv", |i| (i % 9) as u64);
    for suffix in ["", "+grow"] {
        let r = reducer(&spec(&group_spec(&path, suffix)));
        roundtrip_with(suffix, &data, ORDER, split(&data), &r, true);
    }
}

#[test]
fn decoder_refuses_a_different_group_file() {
    let data = sample();
    let a = write_groups(&data, "a.tsv", |i| (i % 3) as u64);
    let b = write_groups(&data, "b.tsv", |i| (i % 4) as u64);
    let r = reducer(&spec(&group_spec(&a, "")));
    let c = compress(&data, ORDER, split(&data), &r).unwrap();
    assert!(ctc::codec::decompress(&c.bytes, None).is_err());
    let e = ctc::codec::decompress(&c.bytes, Some(b.as_path()))
        .err()
        .unwrap();
    assert!(e.contains("not the group file"), "{e}");
}

#[test]
fn n_distinct_is_reported() {
    let data = sample();
    let r = run(&data, "none");
    assert!(r.n_distinct >= 1 && r.n_distinct <= r.n_ctx);
    assert_eq!(run(&data, "depth:1").n_distinct, r.n_distinct);
}
