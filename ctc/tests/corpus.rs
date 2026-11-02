//! Round trip and size checks on all 25 Calgary and Canterbury files.
//! Needs the corpora: run scripts/get_data.sh first.

mod common;
use common::roundtrip;
use ctc::reduce::ReduceSpec;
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
            });
        }
    });
}
