//! Command-line interface. See the "CLI" list in CLAUDE.md (keep in sync).

use ctc::codec::{coder_ok, compress, decompress, size_ok};
use ctc::counts::{prefix_snapshot, to_tsv};
use ctc::eval::{evaluate, evaluate_with, split_pos, EvalOptions};
use ctc::memory::MemoryModel;
use ctc::reduce::{ReduceSpec, Reducer};
use std::collections::BTreeMap;
use std::process::ExitCode;
use std::time::Instant;

const USAGE: &str = "\
usage:
  ctc counts FILE [--order D] [--split S] -o OUT.tsv
  ctc eval FILE [--order D] [--split S] [--reduce SPEC] [--seed N] [--json]
           [--mem-ctx-bytes N] [--mem-map-factor F] [--mem-static-frozen]
           [--apply-at-start] [--costs-out COSTS.tsv]
  ctc compress IN OUT [--order D] [--split S] [--reduce SPEC] [--seed N]
           [--no-verify] [--json]
  ctc decompress IN OUT [--order D] [--reduce SPEC]
  ctc check FILE [--order D] [--split S] [--reduce SPEC] [--seed N] [--json]
defaults: --order 5 --split 0.5 --reduce none --seed 0
SPEC: none | none-frozen | depth:d | prune-count:m | prune-greedy:n | hash:K
      | random:k[+grow] | group:FILE.tsv[+grow][+partial]";

struct Args {
    pos: Vec<String>,
    opts: BTreeMap<String, String>,
    flags: Vec<String>,
}

impl Args {
    fn parse(raw: &[String], valued: &[&str], boolean: &[&str]) -> Result<Args, String> {
        let mut a = Args {
            pos: vec![],
            opts: BTreeMap::new(),
            flags: vec![],
        };
        let mut it = raw.iter();
        while let Some(s) = it.next() {
            if valued.contains(&s.as_str()) {
                let v = it.next().ok_or_else(|| format!("{s} needs a value"))?;
                if a.opts.insert(s.clone(), v.clone()).is_some() {
                    return Err(format!("{s} given twice"));
                }
            } else if boolean.contains(&s.as_str()) {
                a.flags.push(s.clone());
            } else if s.starts_with('-') && s.len() > 1 {
                return Err(format!("unknown option {s}"));
            } else {
                a.pos.push(s.clone());
            }
        }
        Ok(a)
    }
    fn flag(&self, f: &str) -> bool {
        self.flags.iter().any(|x| x == f)
    }
    fn get<T: std::str::FromStr>(&self, key: &str, default: T) -> Result<T, String> {
        match self.opts.get(key) {
            None => Ok(default),
            Some(v) => v.parse().map_err(|_| format!("bad value {v:?} for {key}")),
        }
    }
    fn order(&self) -> Result<usize, String> {
        let d = self.get("--order", 5usize)?;
        if d > ctc::model::MAX_ORDER {
            return Err(format!("--order must be at most {}", ctc::model::MAX_ORDER));
        }
        Ok(d)
    }
    fn split(&self) -> Result<f64, String> {
        let s = self.get("--split", 0.5f64)?;
        if !(0.0..=1.0).contains(&s) {
            return Err("--split must be in [0, 1]".into());
        }
        Ok(s)
    }
    fn reduce(&self) -> Result<ReduceSpec, String> {
        self.opts
            .get("--reduce")
            .map(|s| s.parse())
            .unwrap_or(Ok(ReduceSpec::None))
    }
    fn positional(&self, n: usize) -> Result<&[String], String> {
        if self.pos.len() != n {
            return Err(format!("expected {n} file argument(s)\n{USAGE}"));
        }
        Ok(&self.pos)
    }
}

/// Minimal JSON object writer with fixed key order.
struct Json(Vec<(String, String)>);

impl Json {
    fn new() -> Self {
        Json(vec![])
    }
    fn str(&mut self, k: &str, v: &str) -> &mut Self {
        let mut e = String::from("\"");
        for c in v.chars() {
            match c {
                '"' => e.push_str("\\\""),
                '\\' => e.push_str("\\\\"),
                c if (c as u32) < 0x20 => e.push_str(&format!("\\u{:04x}", c as u32)),
                c => e.push(c),
            }
        }
        e.push('"');
        self.0.push((k.into(), e));
        self
    }
    fn int(&mut self, k: &str, v: u64) -> &mut Self {
        self.0.push((k.into(), v.to_string()));
        self
    }
    fn num(&mut self, k: &str, v: Option<f64>) -> &mut Self {
        let s = match v {
            Some(x) if x.is_finite() => format!("{x}"),
            _ => "null".into(),
        };
        self.0.push((k.into(), s));
        self
    }
    fn bool(&mut self, k: &str, v: bool) -> &mut Self {
        self.0.push((k.into(), v.to_string()));
        self
    }
    fn render(&self, pretty: bool) -> String {
        let parts: Vec<String> = self
            .0
            .iter()
            .map(|(k, v)| format!("\"{k}\": {v}"))
            .collect();
        if pretty {
            parts.join("\n")
        } else {
            format!("{{{}}}", parts.join(", "))
        }
    }
}

fn read(path: &str) -> Result<Vec<u8>, String> {
    std::fs::read(path).map_err(|e| format!("cannot read {path}: {e}"))
}

fn write(path: &str, data: &[u8]) -> Result<(), String> {
    std::fs::write(path, data).map_err(|e| format!("cannot write {path}: {e}"))
}

fn cmd_counts(raw: &[String]) -> Result<(), String> {
    let a = Args::parse(raw, &["--order", "--split", "-o"], &[])?;
    let file = &a.positional(1)?[0];
    let out = a.opts.get("-o").ok_or("counts needs -o OUT.tsv")?;
    let order = a.order()?;
    let data = read(file)?;
    let sp = split_pos(data.len(), a.split()?);
    let snap = prefix_snapshot(&data, order, sp);
    write(out, to_tsv(&snap, order).as_bytes())?;
    eprintln!(
        "{} contexts of order {order} from the first {sp} bytes",
        snap.len()
    );
    Ok(())
}

/// `--costs-out`: a header line, then one line per byte of the file, in
/// order: its cost −log2 p′ in bits (shortest round-trip decimal) and what
/// the order-D level contributed (`model::TopUse::name`).
fn costs_tsv(r: &ctc::eval::EvalResult) -> String {
    use std::fmt::Write as _;
    let mut s = String::with_capacity(16 * r.costs.len() + 16);
    s.push_str("bits\ttop\n");
    for &(bits, top) in &r.costs {
        writeln!(s, "{bits}\t{}", top.name()).unwrap();
    }
    s
}

fn cmd_eval(raw: &[String]) -> Result<(), String> {
    let a = Args::parse(
        raw,
        &[
            "--order",
            "--split",
            "--reduce",
            "--seed",
            "--mem-ctx-bytes",
            "--mem-map-factor",
            "--costs-out",
        ],
        &["--json", "--apply-at-start", "--mem-static-frozen"],
    )?;
    let file = &a.positional(1)?[0];
    let (order, split, spec) = (a.order()?, a.split()?, a.reduce()?);
    let seed = a.get("--seed", 0u64)?;
    let memory = MemoryModel {
        ctx_bytes: a.get("--mem-ctx-bytes", MemoryModel::default().ctx_bytes)?,
        map_factor: a.get("--mem-map-factor", MemoryModel::default().map_factor)?,
        static_frozen: a.flag("--mem-static-frozen"),
        ..MemoryModel::default()
    };
    if !(memory.map_factor.is_finite() && memory.map_factor > 0.0) {
        return Err(format!(
            "--mem-map-factor must be a positive number, got {}",
            memory.map_factor
        ));
    }
    let costs_out = a.opts.get("--costs-out");
    let options = EvalOptions {
        memory,
        apply_at_start: a.flag("--apply-at-start"),
        record_costs: costs_out.is_some(),
    };
    let reducer = Reducer::new(spec.clone(), seed)?;
    let data = read(file)?;
    let start = Instant::now();
    let r = evaluate_with(
        &data,
        order,
        split_pos(data.len(), split),
        &reducer,
        &options,
    )?;
    if let Some(path) = costs_out {
        write(path, costs_tsv(&r).as_bytes())?;
    }
    let mut j = Json::new();
    j.str("file", file)
        .int("order", order as u64)
        .num("split", Some(split))
        .str("reduce", &spec.to_string())
        .int("seed", seed)
        .int("n_bytes", r.n_bytes)
        .int("split_pos", r.split_pos)
        .int("prefix_bytes", r.split_pos)
        .int("suffix_bytes", r.suffix_bytes())
        .num("prefix_bits", Some(r.prefix_bits))
        .num("suffix_bits", Some(r.suffix_bits))
        .num("total_bits", Some(r.total_bits()))
        .num("heldout_bpb", r.heldout_bpb())
        .num("total_bpb", r.total_bpb())
        .num("hindsight_loss_bits", Some(r.hindsight_loss_bits))
        .int("memory_bytes", r.memory.total_bytes)
        .int("memory_lower_bytes", r.memory.lower_bytes)
        .int("memory_top_ctx_bytes", r.memory.top_ctx_bytes)
        .int("memory_top_table_bytes", r.memory.top_table_bytes)
        .int("n_ctx", r.n_ctx)
        .int("n_distinct", r.n_distinct)
        .int("n_groups", r.n_groups)
        .int("mem_ctx_bytes", memory.ctx_bytes)
        .int("mem_table_base", memory.table_base)
        .int("mem_table_per_sym", memory.table_per_sym)
        .int("mem_group_bits", memory.group_check_bits)
        .int("mem_shared_extra", memory.shared_table_extra)
        .num("mem_map_factor", Some(memory.map_factor))
        .bool("mem_static_frozen", memory.static_frozen)
        .bool("apply_at_start", options.apply_at_start)
        .int("effective_order", r.effective_order as u64)
        .str("git_rev", ctc::GIT_REV)
        .num("runtime_s", Some(start.elapsed().as_secs_f64()));
    println!("{}", j.render(!a.flag("--json")));
    Ok(())
}

/// The group file named by a `group:` spec, which the decoder needs.
fn group_path(spec: &ReduceSpec) -> Option<&std::path::Path> {
    match spec {
        ReduceSpec::Group { path, .. } => Some(path),
        _ => None,
    }
}

fn cmd_compress(raw: &[String]) -> Result<(), String> {
    let a = Args::parse(
        raw,
        &["--order", "--split", "--reduce", "--seed"],
        &["--no-verify", "--json"],
    )?;
    let p = a.positional(2)?;
    let (order, split, spec) = (a.order()?, a.split()?, a.reduce()?);
    let reducer = Reducer::new(spec.clone(), a.get("--seed", 0u64)?)?;
    let data = read(&p[0])?;
    let start = Instant::now();
    let c = compress(&data, order, split_pos(data.len(), split), &reducer)?;
    let verified = !a.flag("--no-verify");
    if verified && decompress(&c.bytes, group_path(&spec))?.data != data {
        return Err("internal error: decompressed output differs from input".into());
    }
    write(&p[1], &c.bytes)?;
    let mut j = Json::new();
    j.str("file", &p[0])
        .int("order", order as u64)
        .str("reduce", &spec.to_string())
        .int("n_bytes", data.len() as u64)
        .int("out_bytes", c.bytes.len() as u64)
        .num("ideal_bits", Some(c.ideal_bits))
        .num("quant_bits", Some(c.quant_bits))
        .bool("verified", verified)
        .str("git_rev", ctc::GIT_REV)
        .num("runtime_s", Some(start.elapsed().as_secs_f64()));
    if a.flag("--json") {
        println!("{}", j.render(false));
    } else {
        eprintln!(
            "{} -> {} bytes ({:.4} bpb){}",
            data.len(),
            c.bytes.len(),
            c.bytes.len() as f64 * 8.0 / data.len().max(1) as f64,
            if verified { ", verified" } else { "" }
        );
    }
    Ok(())
}

fn cmd_decompress(raw: &[String]) -> Result<(), String> {
    let a = Args::parse(raw, &["--order", "--reduce"], &[])?;
    let p = a.positional(2)?;
    let given = a.reduce()?;
    let d = decompress(&read(&p[0])?, group_path(&given))?;
    if a.opts.contains_key("--order") && a.order()? != d.order {
        return Err(format!("file was compressed with --order {}", d.order));
    }
    if a.opts.contains_key("--reduce") && given != d.spec {
        return Err(format!("file was compressed with --reduce {}", d.spec));
    }
    write(&p[1], &d.data)
}

fn pct(real_bits: f64, reference_bits: f64) -> Option<f64> {
    (reference_bits > 0.0).then(|| 100.0 * (real_bits - reference_bits) / reference_bits)
}

/// In-memory round trip plus the size checks: real size vs eval's ideal
/// length and vs the quantized length, both two-sided (`codec::size_ok`,
/// `codec::coder_ok`).
fn cmd_check(raw: &[String]) -> Result<(), String> {
    let a = Args::parse(
        raw,
        &["--order", "--split", "--reduce", "--seed"],
        &["--json"],
    )?;
    let file = &a.positional(1)?[0];
    let (order, split, spec) = (a.order()?, a.split()?, a.reduce()?);
    let reducer = Reducer::new(spec.clone(), a.get("--seed", 0u64)?)?;
    let data = read(file)?;
    let sp = split_pos(data.len(), split);
    let start = Instant::now();
    let ideal = evaluate(&data, order, sp, &reducer)?.total_bits();
    let c = compress(&data, order, sp, &reducer)?;
    let roundtrip_ok = decompress(&c.bytes, group_path(&spec))?.data == data;
    let size_ok = size_ok(c.bytes.len(), ideal);
    let coder_ok = coder_ok(c.bytes.len(), c.quant_bits);
    let n = data.len().max(1) as f64;
    let mut j = Json::new();
    j.str("file", file)
        .int("order", order as u64)
        .str("reduce", &spec.to_string())
        .int("n_bytes", data.len() as u64)
        .int("real_bytes", c.bytes.len() as u64)
        .num("ideal_bits", Some(ideal))
        .num("quant_bits", Some(c.quant_bits))
        .int("n_below_floor", c.n_below_floor)
        .num("real_bpb", Some(c.bytes.len() as f64 * 8.0 / n))
        .num("ideal_bpb", Some(ideal / n))
        .num("quant_bpb", Some(c.quant_bits / n))
        .num(
            "real_minus_ideal_pct",
            pct(c.bytes.len() as f64 * 8.0, ideal),
        )
        .num(
            "real_minus_quant_pct",
            pct(c.bytes.len() as f64 * 8.0, c.quant_bits),
        )
        .bool(
            "ideal_matches_eval",
            c.ideal_bits.to_bits() == ideal.to_bits(),
        )
        .bool("roundtrip_ok", roundtrip_ok)
        .bool("size_ok", size_ok)
        .bool("coder_ok", coder_ok)
        .str("git_rev", ctc::GIT_REV)
        .num("runtime_s", Some(start.elapsed().as_secs_f64()));
    println!("{}", j.render(!a.flag("--json")));
    if roundtrip_ok && size_ok && coder_ok {
        Ok(())
    } else {
        Err(format!("check failed for {file}"))
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let Some(cmd) = args.first() else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };
    let rest = &args[1..];
    let r = match cmd.as_str() {
        "counts" => cmd_counts(rest),
        "eval" => cmd_eval(rest),
        "compress" => cmd_compress(rest),
        "decompress" => cmd_decompress(rest),
        "check" => cmd_check(rest),
        "-h" | "--help" | "help" => {
            println!("{USAGE}");
            Ok(())
        }
        other => Err(format!("unknown command {other:?}\n{USAGE}")),
    };
    match r {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("ctc: {e}");
            ExitCode::from(1)
        }
    }
}
