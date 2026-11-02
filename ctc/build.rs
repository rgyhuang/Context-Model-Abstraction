//! Records the git revision in the binary so every result can name its commit.
use std::process::Command;

fn git(args: &[&str]) -> Option<String> {
    let out = Command::new("git").args(args).output().ok()?;
    out.status
        .success()
        .then(|| String::from_utf8_lossy(&out.stdout).trim().to_string())
}

fn main() {
    let rev = git(&["rev-parse", "--short=12", "HEAD"]).unwrap_or_else(|| "unknown".into());
    // Any modified or untracked file inside the crate (target/ is ignored).
    let dirty = git(&["status", "--porcelain", "--", "."])
        .map(|s| !s.is_empty())
        .unwrap_or(false);
    let suffix = if dirty { "-dirty" } else { "" };
    println!("cargo:rustc-env=CTC_GIT_REV={rev}{suffix}");
    for p in [
        "../.git/HEAD",
        "../.git/index",
        "../.git/refs",
        "src",
        "tests",
        "Cargo.toml",
    ] {
        println!("cargo:rerun-if-changed={p}");
    }
}
