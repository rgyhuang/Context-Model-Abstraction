//! The memory-saving methods: required identities (CLAUDE.md, Tests), the
//! hindsight loss against brute force, the memory model and group-file checks.

mod common;
use common::{random_bytes, reducer, roundtrip_with};
use ctc::codec::compress;
use ctc::counts::prefix_snapshot;
use ctc::eval::{evaluate, evaluate_with, EvalOptions, EvalResult};
use ctc::memory::{ceil_log2, MemoryModel};
use ctc::model::{bytes_key, key_bytes, Model};
use ctc::reduce::{ReduceSpec, Reducer};
use std::collections::{BTreeMap, BTreeSet};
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
    write_groups_of(data, name, |_| true, id)
}

/// The same, listing only the contexts whose total count satisfies `keep`.
fn write_groups_of(
    data: &[u8],
    name: &str,
    keep: impl Fn(u64) -> bool,
    id: impl Fn(usize) -> u64,
) -> PathBuf {
    let mut s = String::new();
    for (i, (key, syms)) in prefix_snapshot(data, ORDER, split(data)).iter().enumerate() {
        if !keep(syms.iter().map(|&(_, c)| c as u64).sum()) {
            continue;
        }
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

fn feed(m: &mut Model, bytes: &[u8]) {
    for &x in bytes {
        m.prepare();
        m.update(x);
    }
}

/// CLAUDE.md, Model: M once-seen contexts followed by the same byte, pooled.
/// With e_g = M = N_g the parent's weight is 1/2 for every member, as it was
/// when each stood alone; Witten-Bell's u_g = 1 would give it 1/(M + 1).
#[test]
fn pooling_once_seen_contexts_keeps_the_parents_weight() {
    let prefix = b"xabyabzab";
    let members: Vec<(u64, u32)> = [b"xa", b"ya", b"za"]
        .iter()
        .map(|c| (bytes_key(*c), 0))
        .collect();
    let mut m = Model::new(2);
    feed(&mut m, prefix);
    m.group_top(&members, 1, false);
    assert_eq!(m.group_tables()[0].total, 3);
    assert_eq!(m.group_tables()[0].syms.len(), 1);
    assert_eq!(m.group_tables()[0].escape, 3);

    // The orders below the shared table run identically without it.
    let mut parent = Model::new(1);
    feed(&mut parent, prefix);
    feed(&mut m, b"xa");
    feed(&mut parent, b"xa");

    // Context "xa": n_g = {b: 3}, N_g = 3, e_g = 3.
    m.prepare();
    parent.prepare();
    let blend = |n: f64, big_n: f64, e: f64, p: f64| (n + e * p) / (big_n + e);
    for (x, n) in [(b'b', 3.0), (b'a', 0.0), (b'q', 0.0)] {
        same_bits(m.prob(x), blend(n, 3.0, 3.0, parent.prob(x)), "before");
        assert!((m.prob(x) - (n / 6.0 + parent.prob(x) / 2.0)).abs() < 1e-15);
    }
    // A symbol new to the group raises the escape count by one...
    m.update(b'c');
    parent.update(b'c');
    assert_eq!(m.group_tables()[0].escape, 4);
    // ...and one it already holds does not.
    feed(&mut m, b"ya");
    feed(&mut parent, b"ya");
    m.prepare();
    parent.prepare();
    for (x, n) in [(b'b', 3.0), (b'c', 1.0), (b'q', 0.0)] {
        same_bits(m.prob(x), blend(n, 4.0, 4.0, parent.prob(x)), "after");
    }
    m.update(b'b');
    assert_eq!(m.group_tables()[0].escape, 4);
    assert_eq!(m.group_tables()[0].total, 5);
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

    // Tables by brute force: 4 + 4 (escape counter) + 4 per distinct symbol,
    // over the whole file, because frozen group tables keep gaining symbols.
    let snap = prefix_snapshot(&data, ORDER, split(&data));
    let group_of: BTreeMap<u64, usize> = snap
        .iter()
        .enumerate()
        .map(|(i, (key, _))| (*key, i % 5))
        .collect();
    let mut syms = vec![BTreeSet::new(); 5];
    for t in ORDER..data.len() {
        if let Some(&g) = group_of.get(&bytes_key(&data[t - ORDER..t])) {
            syms[g].insert(data[t]);
        }
    }
    let per_sym: usize = syms.iter().map(BTreeSet::len).sum();
    assert_eq!(r.memory.top_table_bytes, 5 * (4 + 4) + 4 * per_sym as u64);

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
            ..Default::default()
        };
        evaluate_with(&data, ORDER, split(&data), &r, &o).unwrap()
    };
    let (a, b) = (with(8), with(16));
    assert_eq!(b.memory.top_ctx_bytes, 2 * a.memory.top_ctx_bytes);
    assert_eq!(b.memory.top_table_bytes, a.memory.top_table_bytes);
    same_bits(a.suffix_bits, b.suffix_bits, "memory cannot change coding");
}

/// The symmetric layout (`static_frozen`): frozen ungrouped contexts pay the
/// static map a grouping pays. An identity grouping is then `none-frozen`
/// plus one escape counter per table, and nothing that still grows changes.
#[test]
fn static_frozen_charges_frozen_contexts_like_an_identity_grouping() {
    let data = sample();
    let sym = EvalOptions {
        memory: MemoryModel {
            static_frozen: true,
            ..Default::default()
        },
        apply_at_start: false,
        ..Default::default()
    };
    let eval = |s: &str, o: &EvalOptions| {
        evaluate_with(&data, ORDER, split(&data), &reducer(&spec(s)), o).unwrap()
    };
    let default = EvalOptions::default();

    let frozen = eval("none-frozen", &sym);
    let n = frozen.n_ctx;
    assert_eq!(
        frozen.memory.top_ctx_bytes,
        (n * (8 + ceil_log2(n))).div_ceil(8)
    );
    let frozen_default = eval("none-frozen", &default);
    assert_eq!(frozen_default.memory.top_ctx_bytes, 8 * n);
    assert_eq!(
        frozen.memory.top_table_bytes,
        frozen_default.memory.top_table_bytes
    );
    assert_eq!(frozen.memory.lower_bytes, frozen_default.memory.lower_bytes);
    same_bits(
        frozen.suffix_bits,
        frozen_default.suffix_bits,
        "memory cannot change coding",
    );

    let path = write_groups(&data, "identity_sym.tsv", |i| i as u64);
    let identity = eval(&group_spec(&path, ""), &sym);
    assert_eq!(identity.memory.top_ctx_bytes, frozen.memory.top_ctx_bytes);
    assert_eq!(
        identity.memory.total_bytes,
        frozen.memory.total_bytes + 4 * n
    );

    // Pruning keeps m contexts: each pays 8 + ceil(log2 m) bits.
    let pruned = eval("prune-count:2", &sym);
    let m = pruned.n_groups;
    assert!(0 < m && m < n);
    assert_eq!(
        pruned.memory.top_ctx_bytes,
        (m * (8 + ceil_log2(m))).div_ceil(8)
    );

    // `none`, `depth`, `hash` and a grouping have nothing frozen and ungrouped.
    let by_five = write_groups(&data, "by_five_sym.tsv", |i| (i % 5) as u64);
    for s in [
        "none".to_string(),
        "depth:2".to_string(),
        "hash:64".to_string(),
        group_spec(&by_five, ""),
    ] {
        assert_eq!(eval(&s, &sym).memory, eval(&s, &default).memory, "{s}");
    }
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

#[test]
fn partial_listing_every_context_is_the_plain_spec() {
    let data = sample();
    let path = write_groups(&data, "partial_all.tsv", |i| (i % 9) as u64);
    let (plain, partial) = (
        run(&data, &group_spec(&path, "")),
        run(&data, &group_spec(&path, "+partial")),
    );
    same_bits(partial.suffix_bits, plain.suffix_bits, "suffix");
    same_bits(
        partial.hindsight_loss_bits,
        plain.hindsight_loss_bits,
        "hindsight",
    );
    assert_eq!(partial.n_groups, 9);
    assert_eq!(partial.memory.total_bytes, plain.memory.total_bytes);
}

#[test]
fn partial_listing_no_context_drops_them_all() {
    let data = sample();
    let path = write_groups_of(&data, "partial_none.tsv", |_| false, |_| 0);
    let partial = run(&data, &group_spec(&path, "+partial"));
    let pruned = run(&data, "prune-count:4000000000");
    same_bits(partial.suffix_bits, pruned.suffix_bits, "suffix");
    same_bits(
        partial.hindsight_loss_bits,
        pruned.hindsight_loss_bits,
        "hindsight",
    );
    assert_eq!(partial.n_groups, 0);
    assert_eq!(partial.memory.total_bytes, pruned.memory.total_bytes);
}

#[test]
fn partial_hindsight_is_pruning_plus_grouping() {
    let data = sample();
    let m = 3;
    let path = write_groups_of(&data, "partial_m3.tsv", |n| n >= m, |i| (i % 7) as u64);
    let r = run(&data, &group_spec(&path, "+partial"));

    // The grouping part, by brute force over the listed contexts.
    let (mut pooled, mut separate) = (BTreeMap::new(), 0.0);
    let mut used = BTreeSet::new();
    for (i, c) in brute_counts(&data, ORDER).values().enumerate() {
        if c.values().sum::<u64>() >= m {
            separate += entropy_bits(c);
            used.insert(i % 7);
            let g: &mut BTreeMap<u8, u64> = pooled.entry(i % 7).or_default();
            for (&x, &n) in c {
                *g.entry(x).or_default() += n;
            }
        }
    }
    let grouping: f64 = pooled.values().map(entropy_bits).sum::<f64>() - separate;
    let pruning = run(&data, &format!("prune-count:{m}")).hindsight_loss_bits;
    assert!(grouping > 0.0 && pruning > 0.0);
    close(r.hindsight_loss_bits, pruning + grouping, "partial");
    assert_eq!(r.n_groups, used.len() as u64);
    // The omitted contexts cost nothing: only the listed ones are in the map.
    let listed = prefix_snapshot(&data, ORDER, split(&data))
        .iter()
        .filter(|(_, syms)| syms.iter().map(|&(_, c)| c as u64).sum::<u64>() >= m)
        .count() as u64;
    let bits = listed * (8 + ceil_log2(r.n_groups));
    assert_eq!(r.memory.top_ctx_bytes, bits.div_ceil(8));
}

#[test]
fn partial_still_refuses_contexts_absent_from_the_prefix() {
    let data = sample();
    let path = write_groups_of(&data, "partial_base.tsv", |n| n >= 2, |i| i as u64);
    let text = std::fs::read_to_string(&path).unwrap();
    let p = tmp("partial_extra.tsv");
    std::fs::write(&p, format!("ffffff\t9999\n{text}")).unwrap();
    let r = reducer(&spec(&group_spec(&p, "+partial")));
    let e = evaluate(&data, ORDER, split(&data), &r).unwrap_err();
    assert!(e.contains("absent from the prefix"), "{e}");
    // Without +partial an incomplete file is still refused.
    let r = reducer(&spec(&group_spec(&path, "")));
    let e = evaluate(&data, ORDER, split(&data), &r).unwrap_err();
    assert!(e.contains("cover exactly"), "{e}");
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
    let path = write_groups_of(&data, "rt_partial.tsv", |n| n >= 2, |i| (i % 9) as u64);
    for suffix in ["+partial", "+grow+partial"] {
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

#[test]
fn per_byte_costs_sum_to_the_totals_and_say_what_order_d_did() {
    use ctc::model::TopUse::{self, Absent, Group, Own, Slot};
    let data = sample();
    let sp = split(&data);
    let prefix: BTreeMap<u64, u64> = prefix_snapshot(&data, ORDER, sp)
        .into_iter()
        .map(|(k, syms)| (k, syms.iter().map(|&(_, c)| c as u64).sum()))
        .collect();
    let identity = write_groups(&data, "costs_identity.tsv", |i| i as u64);
    let pooled = write_groups(&data, "costs_pooled.tsv", |i| (i % 3) as u64);
    let specs = [
        "none".to_string(),
        "none-frozen".into(),
        "prune-count:2".into(),
        "hash:64".into(),
        "depth:1".into(),
        group_spec(&identity, ""),
        group_spec(&pooled, "+grow"),
    ];
    let o = EvalOptions {
        record_costs: true,
        ..Default::default()
    };
    let sum = |c: &[(f64, TopUse)]| c.iter().fold(0.0, |acc, e| acc + e.0);
    for s in &specs {
        let r = reducer(&spec(s));
        let plain = evaluate(&data, ORDER, sp, &r).unwrap();
        let rec = evaluate_with(&data, ORDER, sp, &r, &o).unwrap();
        assert!(plain.costs.is_empty());
        assert_eq!(rec.costs.len(), data.len(), "{s}");
        same_bits(plain.prefix_bits, rec.prefix_bits, s);
        same_bits(plain.suffix_bits, rec.suffix_bits, s);
        same_bits(sum(&rec.costs[..sp]), rec.prefix_bits, s);
        same_bits(sum(&rec.costs[sp..]), rec.suffix_bits, s);
        // Contexts seen before position t, and those first seen after the split.
        let mut seen = BTreeSet::new();
        let mut slots = 0;
        for (t, &(_, top)) in rec.costs.iter().enumerate() {
            if t < ORDER {
                assert_eq!(top, Absent, "{s} at {t}");
                continue;
            }
            let key = bytes_key(&data[t - ORDER..t]);
            let before = seen.contains(&key);
            let in_prefix = prefix.get(&key).copied();
            let want = if s == "depth:1" {
                Some(Absent)
            } else if t < sp || s == "none" {
                Some(if before { Own } else { Absent })
            } else if s == "none-frozen" {
                Some(if in_prefix.is_some() { Own } else { Absent })
            } else if s == "prune-count:2" {
                Some(if in_prefix >= Some(2) { Own } else { Absent })
            } else if s.starts_with("hash:") {
                assert!(matches!(top, Slot | Absent), "{s} at {t}");
                slots += (top == Slot) as usize;
                None
            } else if in_prefix.is_some() {
                Some(Group)
            } else if s.ends_with("+grow") {
                Some(if before { Own } else { Absent })
            } else {
                Some(Absent)
            };
            if let Some(w) = want {
                assert_eq!(top, w, "{s} at {t}");
            }
            seen.insert(key);
        }
        if s.starts_with("hash:") {
            assert!(slots > 0);
        }
    }
}
