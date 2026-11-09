//! Round trip and size checks on all 25 Calgary and Canterbury files.
//! Needs the corpora: run scripts/get_data.sh first.

mod common;
use common::{roundtrip, roundtrip_with};
use ctc::counts::prefix_snapshot;
use ctc::eval::{evaluate, split_pos};
use ctc::model::key_bytes;
use ctc::reduce::{ReduceSpec, Reducer};
use std::fmt::Write as _;
use std::path::PathBuf;

fn corpus_files() -> Vec<PathBuf> {
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../data");
    let mut files = vec![];
    for dir in ["calgary", "canterbury"] {
        let d = root.join(dir);
        let entries = std::fs::read_dir(&d)
            .unwrap_or_else(|_| panic!("{} missing: run scripts/get_data.sh", d.display()));
        for e in entries {
            let p = e.unwrap().path();
            if p.is_file() {
                files.push(p);
            }
        }
    }
    files.sort();
    assert_eq!(
        files.len(),
        25,
        "expected 25 corpus files, run scripts/get_data.sh"
    );
    files
}

/// Every memory-saving method on one corpus file, at both pre-registered
/// orders' primary D = 5, with a grouping that pools contexts arbitrarily.
fn roundtrip_reductions(name: &str, data: &[u8]) {
    let split = split_pos(data.len(), 0.5);
    let snap = prefix_snapshot(data, 5, split);
    let n = snap.len() as u64;
    let specs = [
        ReduceSpec::NoneFrozen,
        ReduceSpec::PruneCount(2),
        ReduceSpec::PruneGreedy(n / 2),
        ReduceSpec::Hash(1 << 12),
        ReduceSpec::Random {
            k: (n / 4).max(1),
            grow: false,
        },
    ];
    for spec in &specs {
        let r = Reducer::new(spec.clone(), 1).unwrap();
        roundtrip_with(name, data, 5, split, &r, true);
    }
    let mut groups = String::new();
    for (i, (key, _)) in snap.iter().enumerate() {
        for b in key_bytes(*key, 5) {
            write!(groups, "{b:02x}").unwrap();
        }
        writeln!(groups, "\t{}", i % 16).unwrap();
    }
    let path = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("groups_{name}.tsv"));
    std::fs::write(&path, groups).unwrap();
    for grow in [false, true] {
        let r = Reducer::new(
            ReduceSpec::Group {
                path: path.clone(),
                grow,
                partial: false,
            },
            0,
        )
        .unwrap();
        roundtrip_with(name, data, 5, split, &r, true);
    }

    // The control: drop the once-seen contexts, group the rest.
    let mut survivors = String::new();
    for (i, (key, syms)) in snap.iter().enumerate() {
        if syms.iter().map(|&(_, c)| c as u64).sum::<u64>() >= 2 {
            for b in key_bytes(*key, 5) {
                write!(survivors, "{b:02x}").unwrap();
            }
            writeln!(survivors, "\t{}", i % 16).unwrap();
        }
    }
    let path = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("partial_{name}.tsv"));
    std::fs::write(&path, survivors).unwrap();
    for grow in [false, true] {
        let r = Reducer::new(
            ReduceSpec::Group {
                path: path.clone(),
                grow,
                partial: true,
            },
            0,
        )
        .unwrap();
        roundtrip_with(name, data, 5, split, &r, true);
    }
}

/// The escape-count amendment must leave every unshared table alone: these
/// are `heldout_bpb` values from results/m1_check.csv (commit f0b22e8, D = 5,
/// split 0.5), produced before the amendment.
#[test]
fn unshared_specs_are_unchanged_by_the_escape_count() {
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../data");
    let cases = [
        ("calgary/paper1", "none", 2.209719043429643),
        ("calgary/paper1", "depth:3", 2.29593046586992),
        ("calgary/geo", "none", 4.946544336925405),
        ("calgary/geo", "depth:3", 4.757692279967991),
    ];
    for (file, spec, want) in cases {
        let data = std::fs::read(root.join(file)).unwrap();
        let r = Reducer::new(spec.parse().unwrap(), 0).unwrap();
        let got = evaluate(&data, 5, split_pos(data.len(), 0.5), &r)
            .unwrap()
            .heldout_bpb()
            .unwrap();
        assert!(
            (got - want).abs() <= 1e-12,
            "{file} {spec}: {got} vs {want}"
        );
    }
}

#[test]
fn corpus_roundtrip_and_size() {
    let files = corpus_files();
    std::thread::scope(|s| {
        for f in &files {
            s.spawn(move || {
                let data = std::fs::read(f).unwrap();
                let name = f.file_name().unwrap().to_string_lossy().to_string();
                for spec in [ReduceSpec::None, ReduceSpec::Depth(2)] {
                    roundtrip(&name, &data, 5, &spec, true);
                }
                roundtrip_reductions(&name, &data);
            });
        }
    });
}
