//! Memory-saving methods applied to the order-D contexts.
//!
//! M1 implements `none` (the unabstracted game) and `depth:d` (a coarser
//! imperfect-recall abstraction: forget everything before the last d bytes).
//! The other specs parse so the CLI and file formats are fixed, but running
//! them reports that they arrive in M2.

use std::fmt;
use std::path::PathBuf;
use std::str::FromStr;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ReduceSpec {
    /// Unbounded model; new contexts are always added.
    None,
    /// Order-D structure frozen at the split.
    NoneFrozen,
    /// Maximum order d (contexts longer than d are never stored).
    Depth(usize),
    /// Drop order-D contexts seen fewer than m times in the prefix.
    PruneCount(u64),
    /// Drop the n order-D contexts with the smallest N_s KL(p_s || p_parent).
    PruneGreedy(u64),
    /// K hashed tables shared by all order-D contexts.
    Hash(u64),
    /// k random groups.
    Random(u64),
    /// Groups read from a TSV of (context hex, group id).
    Group(PathBuf),
}

impl ReduceSpec {
    /// The highest order the model stores under this spec.
    pub fn effective_order(&self, order: usize) -> usize {
        match self {
            ReduceSpec::Depth(d) => (*d).min(order),
            _ => order,
        }
    }

    /// Whether this spec is implemented yet.
    pub fn check_supported(&self, order: usize) -> Result<(), String> {
        match self {
            ReduceSpec::None => Ok(()),
            ReduceSpec::Depth(d) if *d <= order => Ok(()),
            ReduceSpec::Depth(d) => Err(format!("depth:{d} exceeds --order {order}")),
            other => Err(format!(
                "--reduce {other} is not implemented yet (planned for M2)"
            )),
        }
    }

    /// Compact encoding for the compressed-file header.
    pub fn header_bytes(&self) -> Result<Vec<u8>, String> {
        match self {
            ReduceSpec::None => Ok(vec![0]),
            ReduceSpec::Depth(d) => Ok(vec![1, *d as u8]),
            other => Err(format!("no header encoding for --reduce {other} yet")),
        }
    }

    /// Inverse of `header_bytes`; returns the spec and the bytes consumed.
    pub fn from_header(b: &[u8]) -> Result<(Self, usize), String> {
        match b.first() {
            Some(0) => Ok((ReduceSpec::None, 1)),
            Some(1) => match b.get(1) {
                Some(&d) => Ok((ReduceSpec::Depth(d as usize), 2)),
                None => Err("truncated header".into()),
            },
            Some(k) => Err(format!("unknown reduce kind {k} in header")),
            None => Err("truncated header".into()),
        }
    }
}

impl fmt::Display for ReduceSpec {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ReduceSpec::None => write!(f, "none"),
            ReduceSpec::NoneFrozen => write!(f, "none-frozen"),
            ReduceSpec::Depth(d) => write!(f, "depth:{d}"),
            ReduceSpec::PruneCount(m) => write!(f, "prune-count:{m}"),
            ReduceSpec::PruneGreedy(n) => write!(f, "prune-greedy:{n}"),
            ReduceSpec::Hash(k) => write!(f, "hash:{k}"),
            ReduceSpec::Random(k) => write!(f, "random:{k}"),
            ReduceSpec::Group(p) => write!(f, "group:{}", p.display()),
        }
    }
}

impl FromStr for ReduceSpec {
    type Err = String;
    fn from_str(s: &str) -> Result<Self, String> {
        let (name, arg) = match s.split_once(':') {
            Some((n, a)) => (n, Some(a)),
            None => (s, None),
        };
        let num = |a: Option<&str>| -> Result<u64, String> {
            let a = a.ok_or_else(|| format!("--reduce {name} needs a number, e.g. {name}:4"))?;
            a.parse::<u64>()
                .map_err(|_| format!("bad number {a:?} in --reduce {s}"))
        };
        match name {
            "none" if arg.is_none() => Ok(ReduceSpec::None),
            "none-frozen" if arg.is_none() => Ok(ReduceSpec::NoneFrozen),
            "depth" => {
                let d = num(arg)?;
                if d as usize > crate::model::MAX_ORDER {
                    return Err(format!("depth:{d} exceeds the maximum order"));
                }
                Ok(ReduceSpec::Depth(d as usize))
            }
            "prune-count" => Ok(ReduceSpec::PruneCount(num(arg)?)),
            "prune-greedy" => Ok(ReduceSpec::PruneGreedy(num(arg)?)),
            "hash" => match num(arg)? {
                0 => Err("hash:K needs K >= 1".into()),
                k => Ok(ReduceSpec::Hash(k)),
            },
            "random" => match num(arg)? {
                0 => Err("random:k needs k >= 1".into()),
                k => Ok(ReduceSpec::Random(k)),
            },
            "group" => match arg {
                Some(p) if !p.is_empty() => Ok(ReduceSpec::Group(PathBuf::from(p))),
                _ => Err("group:FILE.tsv needs a file".into()),
            },
            _ => Err(format!("unknown --reduce spec {s:?}")),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_display_roundtrip() {
        for s in [
            "none",
            "none-frozen",
            "depth:3",
            "prune-count:2",
            "prune-greedy:1000",
            "hash:4096",
            "random:64",
            "group:g.tsv",
        ] {
            let spec: ReduceSpec = s.parse().unwrap();
            assert_eq!(spec.to_string(), s);
        }
        for bad in ["", "depth", "depth:x", "hash:0", "none:1", "group:", "foo"] {
            assert!(bad.parse::<ReduceSpec>().is_err(), "{bad}");
        }
    }

    #[test]
    fn header_roundtrip() {
        for spec in [ReduceSpec::None, ReduceSpec::Depth(0), ReduceSpec::Depth(5)] {
            let b = spec.header_bytes().unwrap();
            assert_eq!(ReduceSpec::from_header(&b).unwrap(), (spec, b.len()));
        }
    }
}
