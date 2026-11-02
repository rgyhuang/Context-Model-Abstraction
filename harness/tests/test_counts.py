"""Tests for harness.counts (TSV loaders/writers) and harness.corpus (file list).

All counts tests use synthetic files in tmp_path; only the last corpus test needs data/.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
import scipy.sparse as sp

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from harness import corpus  # noqa: E402
from harness.counts import (  # noqa: E402
    Counts,
    load_counts,
    load_groups,
    write_counts,
    write_groups,
)

# Same case as the tsv_format test in ctc/src/counts.rs: order-2 counts of "abracadabra".
ABRA_TSV = (
    "6162\t72:2\n6163\t61:1\n6164\t61:1\n6272\t61:2\n"
    "6361\t64:1\n6461\t62:1\n7261\t63:1\n"
)


def _write(tmp_path: Path, text: str | bytes, name: str = "c.tsv") -> Path:
    p = tmp_path / name
    p.write_bytes(text.encode("ascii") if isinstance(text, str) else text)
    return p


# --- load_counts -------------------------------------------------------------------


def test_load_abracadabra(tmp_path):
    c = load_counts(_write(tmp_path, ABRA_TSV))
    assert c.contexts == [b"ab", b"ac", b"ad", b"br", b"ca", b"da", b"ra"]
    assert isinstance(c.counts, sp.csr_matrix)
    assert c.counts.shape == (7, 256)
    assert c.counts.dtype == np.int64
    assert c.n_ctx == 7 and c.order == 2
    dense = c.counts.toarray()
    assert dense[0, ord("r")] == 2 and dense[3, ord("a")] == 2 and dense[6, ord("c")] == 1
    assert dense.sum() == 9
    assert c.totals().tolist() == [2, 1, 1, 2, 1, 1, 1]
    assert c.distinct().tolist() == [1] * 7
    assert c.totals().dtype == np.int64 and c.distinct().dtype == np.int64


def test_load_order0(tmp_path):
    c = load_counts(_write(tmp_path, "\t61:2\t62:1\n"))
    assert c.contexts == [b""] and c.order == 0
    assert c.totals().tolist() == [3] and c.distinct().tolist() == [2]


def test_load_empty_file(tmp_path):
    c = load_counts(_write(tmp_path, ""))
    assert c.contexts == [] and c.order is None
    assert c.counts.shape == (0, 256)
    assert c.totals().shape == (0,) and c.distinct().shape == (0,)


def test_missing_final_newline_ok(tmp_path):
    c = load_counts(_write(tmp_path, "61\t62:1\n62\t00:3\tff:4"))
    assert c.contexts == [b"a", b"b"]
    assert c.counts[1, 0] == 3 and c.counts[1, 255] == 4


def test_large_count(tmp_path):
    c = load_counts(_write(tmp_path, f"00\t01:{2**40}\n"))
    assert c.totals().tolist() == [2**40]


def _random_counts(rng: np.random.Generator, n: int, order: int):
    """n distinct random contexts (unsorted) with random sparse positive counts."""
    contexts: set[bytes] = set()
    while len(contexts) < n:
        contexts.add(bytes(rng.integers(0, 256, size=order, dtype=np.uint8)))
    ctx_list = sorted(contexts)
    rng.shuffle(ctx_list)  # write_counts must sort the rows itself
    dense = np.zeros((n, 256), dtype=np.int64)
    for i in range(n):
        syms = rng.choice(256, size=int(rng.integers(1, 20)), replace=False)
        dense[i, syms] = rng.integers(1, 1000, size=len(syms))
    return ctx_list, dense


@pytest.mark.parametrize("order", [0, 1, 3, 5])
def test_round_trip_random(tmp_path, order):
    rng = np.random.default_rng(1234 + order)
    n = 1 if order == 0 else 200
    ctxs, dense = _random_counts(rng, n, order)
    path = tmp_path / "rt.tsv"
    write_counts(path, ctxs, sp.csr_matrix(dense))
    c = load_counts(path)
    perm = sorted(range(n), key=lambda i: ctxs[i])
    assert c.contexts == [ctxs[i] for i in perm]
    np.testing.assert_array_equal(c.counts.toarray(), dense[perm])
    np.testing.assert_array_equal(c.totals(), dense[perm].sum(axis=1))
    np.testing.assert_array_equal(c.distinct(), (dense[perm] > 0).sum(axis=1))
    # Writing what we loaded reproduces the file byte for byte.
    path2 = tmp_path / "rt2.tsv"
    write_counts(path2, c.contexts, c.counts)
    assert path2.read_bytes() == path.read_bytes()


def test_write_counts_matches_rust_format(tmp_path):
    c = load_counts(_write(tmp_path, ABRA_TSV))
    out = tmp_path / "out.tsv"
    write_counts(out, c.contexts, c.counts)
    assert out.read_text() == ABRA_TSV


def test_write_counts_rejects_bad_input(tmp_path):
    out = tmp_path / "out.tsv"
    one = sp.csr_matrix(np.ones((2, 256), dtype=np.int64))
    with pytest.raises(ValueError, match="duplicate context"):
        write_counts(out, [b"a", b"a"], one)
    with pytest.raises(ValueError, match="different lengths"):
        write_counts(out, [b"a", b"ab"], one)
    with pytest.raises(ValueError, match="no symbols"):
        write_counts(out, [b"a"], sp.csr_matrix((1, 256), dtype=np.int64))
    with pytest.raises(ValueError, match="negative"):
        write_counts(out, [b"a"], sp.csr_matrix(-np.ones((1, 256), dtype=np.int64)))
    with pytest.raises(ValueError, match="shape"):
        write_counts(out, [b"a"], one)


# (file contents, line number named in the error, message fragment)
BAD_COUNTS = [
    ("6A\t62:1\n", 1, "bad context hex"),
    ("616\t62:1\n", 1, "bad context hex"),
    ("zz\t62:1\n", 1, "bad context hex"),
    (" 61\t62:1\n", 1, "bad context hex"),
    ("61\t62:1\n61\t63:1\n", 2, "duplicate context 61"),
    ("62\t62:1\n61\t63:1\n", 2, "out of sorted order"),
    ("6161\t62:1\n6162\t62:1\n63\t62:1\n", 3, "context length 1 != 2"),
    ("61\t63:1\t62:1\n", 1, "symbol 62 out of ascending order"),
    ("61\t62:1\t62:2\n", 1, "duplicate symbol 62"),
    ("61\t62:0\n", 1, "zero count"),
    ("61\t62:01\n", 1, "leading zero"),
    ("61\n", 1, "no symbols"),
    ("61\t6:1\n", 1, "bad symbol field"),
    ("61\t6A:1\n", 1, "bad symbol field"),
    ("61\t62-1\n", 1, "bad symbol field"),
    ("61\t62:\n", 1, "bad symbol field"),
    ("61\t62:x\n", 1, "bad symbol field"),
    ("61\t62:-1\n", 1, "bad symbol field"),
    ("61\t62:1 \n", 1, "bad symbol field"),
    ("61\t\t62:1\n", 1, "bad symbol field"),
    ("61\t62:1\r\n", 1, "bad symbol field"),
    (f"61\t62:{2**63}\n", 1, "overflows int64"),
    ("61\t62:1\n\n62\t62:1\n", 2, "blank line"),
    (b"61\t62:1\n62\t\xc3\xa9:1\n", 2, "non-ASCII"),
]


@pytest.mark.parametrize("text,lineno,msg", BAD_COUNTS)
def test_load_counts_rejects(tmp_path, text, lineno, msg):
    path = _write(tmp_path, text)
    with pytest.raises(ValueError, match=f"c.tsv:{lineno}: .*{msg}"):
        load_counts(path)


def test_counts_shape_checked():
    with pytest.raises(ValueError, match="shape"):
        Counts(contexts=[b"a"], counts=sp.csr_matrix((2, 256), dtype=np.int64))


# --- groups --------------------------------------------------------------------------


def test_groups_round_trip(tmp_path):
    path = tmp_path / "g.tsv"
    ctxs = [b"ba", b"ab", b"zz", b"aa"]
    ids = np.array([3, 0, 1, 0], dtype=np.int64)
    write_groups(path, ctxs, ids)
    assert path.read_text() == "6161\t0\n6162\t0\n6261\t3\n7a7a\t1\n"
    got_ctx, got_ids = load_groups(path)
    assert got_ctx == [b"aa", b"ab", b"ba", b"zz"]
    assert got_ids.dtype == np.int64 and got_ids.tolist() == [0, 0, 3, 1]


def test_groups_order0_and_empty(tmp_path):
    path = tmp_path / "g.tsv"
    write_groups(path, [b""], [7])
    assert path.read_text() == "\t7\n"
    assert load_groups(path)[0] == [b""]
    write_groups(path, [], [])
    ctx, ids = load_groups(path)
    assert ctx == [] and ids.shape == (0,)


def test_write_groups_rejects_bad_input(tmp_path):
    path = tmp_path / "g.tsv"
    with pytest.raises(ValueError, match="2 contexts but 1"):
        write_groups(path, [b"a", b"b"], [0])
    with pytest.raises(ValueError, match="duplicate context 61"):
        write_groups(path, [b"a", b"a"], [0, 1])
    with pytest.raises(ValueError, match="different lengths"):
        write_groups(path, [b"a", b"ab"], [0, 1])
    with pytest.raises(ValueError, match="negative group id"):
        write_groups(path, [b"a"], [-1])
    with pytest.raises(TypeError):
        write_groups(path, [b"a"], [1.0])


BAD_GROUPS = [
    ("61\n", 1, "expected 2 fields, got 1"),
    ("61\t0\t1\n", 1, "expected 2 fields, got 3"),
    ("61\t-1\n", 1, "bad group id"),
    ("61\t01\n", 1, "bad group id"),
    ("61\t1.0\n", 1, "bad group id"),
    ("61\t\n", 1, "bad group id"),
    ("6G\t0\n", 1, "bad context hex"),
    ("61\t0\n61\t1\n", 2, "duplicate context"),
    ("62\t0\n61\t1\n", 2, "out of sorted order"),
    ("61\t0\n6262\t1\n", 2, "context length 2 != 1"),
]


@pytest.mark.parametrize("text,lineno,msg", BAD_GROUPS)
def test_load_groups_rejects(tmp_path, text, lineno, msg):
    path = _write(tmp_path, text, name="g.tsv")
    with pytest.raises(ValueError, match=f"g.tsv:{lineno}: .*{msg}"):
        load_groups(path)


# --- corpus --------------------------------------------------------------------------


def test_corpus_list():
    files = corpus.FILES
    assert len(files) == 25
    assert [f.corpus for f in files] == ["calgary"] * 14 + ["canterbury"] * 11
    for c in ("calgary", "canterbury"):
        names = [f.name for f in files if f.corpus == c]
        assert names == sorted(names)
    binary = {f.name for f in files if f.kind == "binary"}
    assert binary == {"geo", "obj1", "obj2", "pic", "kennedy.xls", "ptt5", "sum"}
    assert all(f.kind in ("text", "binary") for f in files)
    assert all(f.relpath == f"data/{f.corpus}/{f.name}" for f in files)


def test_corpus_matches_manifest():
    manifest = ROOT / "scripts" / "data_manifest.sha256"
    if not manifest.is_file():
        pytest.skip("scripts/data_manifest.sha256 not present")
    listed = {line.split()[1] for line in manifest.read_text().splitlines()}
    assert {f.relpath for f in corpus.FILES + corpus.ENWIK_FILES} == listed


def test_corpus_files_missing_data(tmp_path):
    with pytest.raises(FileNotFoundError, match="scripts/get_data.sh"):
        corpus.corpus_files(tmp_path)
    bib = tmp_path / "data" / "calgary" / "bib"
    bib.parent.mkdir(parents=True)
    bib.write_bytes(b"abc")
    with pytest.raises(FileNotFoundError, match="data/calgary/bib: size 3, expected 111261"):
        corpus.corpus_files(tmp_path)


@pytest.mark.skipif(not (ROOT / "data").is_dir(), reason="data/ missing; run scripts/get_data.sh")
def test_corpus_files_present():
    files = corpus.corpus_files()
    assert len(files) == 25
    assert sum(f.kind == "binary" for f in files) == 7
    assert all(f.path().is_file() for f in files)
