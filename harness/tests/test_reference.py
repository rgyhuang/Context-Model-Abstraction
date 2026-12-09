"""harness.reference: the reference compressors, the ctc row, and the aggregation."""

from __future__ import annotations

import csv
import io
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from harness import reference as R

ROOT = Path(__file__).resolve().parents[2]

_rng = random.Random(888)
INPUTS = {
    "empty": b"",
    "one byte": b"a",
    # Ends in a NUL byte, which pyppmd's README warns its encoder may drop.
    "all zero": bytes(5000),
    "all 0xFF": b"\xff" * 5000,
    "random": bytes(_rng.randrange(256) for _ in range(20000)),
    "text": b"the quick brown fox jumps over the lazy dog. " * 300,
}


def _reference(name: str) -> R.Reference:
    if name == "ppmd":
        pytest.importorskip("pyppmd")
    return next(r for r in R.REFERENCES if r.name == name)


@pytest.mark.parametrize("name", R.REFERENCE_NAMES)
@pytest.mark.parametrize("label", sorted(INPUTS))
def test_reference_round_trips(name, label):
    ref = _reference(name)
    data = INPUTS[label]
    assert ref.decompress(ref.compress(data)) == data


@pytest.mark.parametrize("name", R.REFERENCE_NAMES)
def test_reference_gives_the_same_bytes_twice(name):
    ref = _reference(name)
    data = INPUTS["text"] + INPUTS["random"]
    assert ref.compress(data) == ref.compress(bytes(data))


@pytest.mark.parametrize("name", R.REFERENCE_NAMES)
def test_measure_reference_row(name):
    ref = _reference(name)
    data = INPUTS["text"]
    row = R.measure_reference(ref, data)
    out = ref.compress(data)
    assert row["n_bytes"] == len(data) and row["out_bytes"] == len(out)
    assert row["whole_file_bpb"] == pytest.approx(8 * len(out) / len(data))
    assert row["roundtrip_ok"] is True and row["deterministic_ok"] is True
    assert row["mem_not_binding"] == (True if name == "ppmd" else "")
    assert row["size_ok"] == ""
    assert row["version"] and "unknown" not in row["version"]


def test_ppmd_memory_does_not_change_the_output_when_it_does_not_bind():
    pytest.importorskip("pyppmd")
    data = INPUTS["text"] + INPUTS["random"]
    assert R._ppmd_compress(data, R.PPMD_CHECK_MEM) == R._ppmd_compress(data, R.PPMD_MEM)


def test_gzip_header_has_no_name_or_time():
    out = _reference("gzip").compress(b"abc")
    assert out[3] == 0  # FLG: no FNAME, no FEXTRA, no FCOMMENT
    assert out[4:8] == b"\0\0\0\0"  # MTIME


@pytest.fixture(scope="module")
def ctc():
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
    subprocess.run([cargo, "build", "--release", "--manifest-path", str(ROOT / "ctc" / "Cargo.toml")],
                   check=True, capture_output=True)
    return R.CTC


@pytest.mark.parametrize("order", R.CTC_ORDERS)
def test_measure_ctc_row_is_the_real_compressed_size(ctc, tmp_path, order):
    data = INPUTS["text"] + INPUTS["random"][:2000]
    src = tmp_path / "in.bin"
    src.write_bytes(data)
    row = R.measure_ctc(str(src), order)
    comp = tmp_path / "out.ctc"
    subprocess.run([str(ctc), "compress", str(src), str(comp), "--order", str(order)], check=True,
                   capture_output=True)
    assert row["n_bytes"] == len(data)
    assert row["out_bytes"] == comp.stat().st_size
    assert row["whole_file_bpb"] == pytest.approx(8 * comp.stat().st_size / len(data))
    assert row["roundtrip_ok"] is True and row["size_ok"] is True
    assert row["compressor"] == f"ctc_d{order}" and row["version"] == f"ctc {row['git_rev']}"


# Two text files and one binary file. The text aggregate is total bits over total
# bytes, 8 * (10 + 300) / (100 + 1000) = 2.2545..., not the mean of the per-file
# bpb, (0.8 + 2.4) / 2 = 1.6.
TINY = [
    {"file": "a", "kind": "text", "compressor": "ctc_d5", "n_bytes": 100, "out_bytes": 10},
    {"file": "b", "kind": "text", "compressor": "ctc_d5", "n_bytes": 1000, "out_bytes": 300},
    {"file": "c", "kind": "binary", "compressor": "ctc_d5", "n_bytes": 50, "out_bytes": 40},
    {"file": "a", "kind": "text", "compressor": "bzip2", "n_bytes": 100, "out_bytes": 20},
    {"file": "b", "kind": "text", "compressor": "bzip2", "n_bytes": 1000, "out_bytes": 250},
    {"file": "c", "kind": "binary", "compressor": "bzip2", "n_bytes": 50, "out_bytes": 40},
]


def test_aggregate_is_total_bits_over_total_bytes_by_hand():
    agg = R.aggregate(TINY)
    assert agg[("ctc_d5", "text")] == {"n_files": 2, "n_bytes": 1100, "out_bytes": 310,
                                       "bpb": pytest.approx(2480 / 1100)}
    assert agg[("bzip2", "text")]["bpb"] == pytest.approx(8 * 270 / 1100)
    assert agg[("ctc_d5", "binary")]["bpb"] == pytest.approx(6.4)
    assert set(agg) == {("ctc_d5", "text"), ("ctc_d5", "binary"), ("bzip2", "text"), ("bzip2", "binary")}


def test_aggregate_reads_csv_strings_and_refuses_a_file_twice():
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(TINY[0]))
    w.writeheader()
    w.writerows(TINY)
    rows = list(csv.DictReader(io.StringIO(buf.getvalue())))
    assert R.aggregate(rows) == R.aggregate(TINY)
    with pytest.raises(ValueError):
        R.aggregate(TINY + [TINY[0]])


def test_smaller_counts_by_hand():
    # ctc is smaller on a (10 < 20), larger on b (300 > 250), tied on c (40 = 40).
    assert R.smaller_counts(TINY, "ctc_d5") == {("bzip2", "binary"): (0, 1), ("bzip2", "text"): (1, 2)}


def test_numbers_text_quotes_the_aggregates_and_the_checks():
    rows = [dict(r, git_rev="abc", roundtrip_ok="True", size_ok="True" if r["compressor"] == "ctc_d5" else "",
                 deterministic_ok="" if r["compressor"] == "ctc_d5" else "True", mem_not_binding="")
            for r in TINY]
    text = R.numbers_text(rows, "x.csv")
    assert "NOT held-out" in text and "git_rev abc" in text
    assert "whole-file bpb, text (2 files, 1,100 bytes)" in text
    assert "  ctc_d5   2.255   (310 bytes out)" in text
    assert "  bzip2    1.964   (270 bytes out)" in text
    assert "  vs bzip2    text   1 of 2" in text
    assert "  round trip ok        6 of 6 rows" in text
    assert "  ctc size check ok    3 of 3 ctc rows" in text


@pytest.mark.skipif(not (ROOT / "data").is_dir(), reason="data/ missing; run scripts/get_data.sh")
def test_reference_files_are_the_24_distinct_files():
    files = R.reference_files()
    assert len(files) == 24 and "ptt5" not in {f.name for f in files}
    assert sum(f.kind == "text" for f in files) == 18
    assert sum(f.kind == "binary" for f in files) == 6
