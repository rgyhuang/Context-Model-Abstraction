"""Tests for harness/reference_model.py, and cross-checks of the ctc binary against it.

Part a pins the reference down by hand-worked exact probabilities; part b checks
its internal consistency; parts c and d compare ``ctc eval`` and ``ctc counts``
with it. The binary tests build ctc once per session. They skip only when cargo
is missing; a failed build or an unimplemented command makes them FAIL.
"""

import json
import math
import random
import shutil
import subprocess
import sys
from fractions import Fraction as F
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from harness import reference_model as ref  # noqa: E402

MANIFEST = ROOT / "ctc" / "Cargo.toml"
BINARY = ROOT / "ctc" / "target" / "release" / "ctc"
DATA = ROOT / "data"


# ---------------------------------------------------------------------------
# a. Hand-worked cases.
#
# Notation: p_-1 = 1/256 (uniform base); order-d context s at position t is
# data[t-d:t]; p_d(x) = (n(x) + u * p_{d-1}(x)) / (N + u), or p_{d-1}(x) when
# N = 0 or the context does not exist (t < d). The blend is p at order
# min(D, t); the coded probability is the floored blend
# p' = (65280 p + 1) / 65536. Counts are updated after coding, at every order
# 0..min(D, t). The cases below list the blend p.
#
# b"ab", D = 0:
#   t=0 'a': order 0 has N=0                     -> 1/256
#   t=1 'b': order 0 {a:1}, N=1, u=1: (0 + 1/256)/2 -> 1/512
# b"ab", D = 1 or 2: at t=0 only order 0 exists; at t=1 order 1 ("a") has N=0,
#   so both probabilities equal the D = 0 ones (order 2 never exists).
#
# b"aaa", D = 0:
#   t=0: 1/256
#   t=1: {a:1}: (1 + 1/256)/2 = 257/512
#   t=2: {a:2}, N=2, u=1: (2 + 1/256)/3 = (513/256)/3 = 513/768
# b"aaa", D = 1:
#   t=0: 1/256;  t=1: order 1 "a" has N=0 -> 257/512
#   t=2: p_0 = 513/768; order 1 "a" = {a:1} (from t=1):
#        (1 + 1 * 513/768)/2 = (1281/768)/2 = 1281/1536
# b"aaa", D = 2: at t=2 the order-2 context "aa" exists but has N=0,
#   so p_2 = p_1 = 1281/1536; t=0 and t=1 as for D = 1.
#
# b"abab", D = 0:
#   t=0 'a': 1/256
#   t=1 'b': {a:1}: (0 + 1/256)/2 = 1/512
#   t=2 'a': {a:1,b:1}, N=2, u=2: (1 + 2/256)/4 = 258/1024 = 129/512
#   t=3 'b': {a:2,b:1}, N=3, u=2: (1 + 2/256)/5 = 258/1280 = 129/640
# b"abab", D = 1:
#   t=0, t=1 as D=0 (order 1 "a" is empty at t=1)
#   t=2 'a': order 1 "b" has N=0 -> p_0 = 129/512
#   t=3 'b': p_0(b) = 129/640; order 1 "a" = {b:1} (from t=1):
#        (1 + 1 * 129/640)/2 = (769/640)/2 = 769/1280
# b"abab", D = 2: order-2 contexts "ab" (t=2) and "ba" (t=3) are both empty
#   when used, so every probability equals the D = 1 one.
#
# b"ababa", D = 2 (t=0..3 as b"abab"):
#   t=4 'a': p_0(a): {a:2,b:2}, N=4, u=2: (2 + 2/256)/6 = 514/1536 = 257/768
#            p_1(a): "b" = {a:1}: (1 + 257/768)/2 = 1025/1536
#            p_2(a): "ab" = {a:1} (from t=2): (1 + 1025/1536)/2 = 2561/3072
# ---------------------------------------------------------------------------

HAND_CASES = [
    (b"ab", 0, [F(1, 256), F(1, 512)]),
    (b"ab", 1, [F(1, 256), F(1, 512)]),
    (b"ab", 2, [F(1, 256), F(1, 512)]),
    (b"aaa", 0, [F(1, 256), F(257, 512), F(513, 768)]),
    (b"aaa", 1, [F(1, 256), F(257, 512), F(1281, 1536)]),
    (b"aaa", 2, [F(1, 256), F(257, 512), F(1281, 1536)]),
    (b"abab", 0, [F(1, 256), F(1, 512), F(129, 512), F(129, 640)]),
    (b"abab", 1, [F(1, 256), F(1, 512), F(129, 512), F(769, 1280)]),
    (b"abab", 2, [F(1, 256), F(1, 512), F(129, 512), F(769, 1280)]),
    (b"ababa", 2, [F(1, 256), F(1, 512), F(129, 512), F(769, 1280), F(2561, 3072)]),
]


def _floor_exact(p):
    """The coder's floor written out independently: (65280 p + 1) / 65536."""
    return F(65280, 65536) * p + F(1, 65536)


def test_floor_by_hand():
    assert _floor_exact(F(0)) == F(1, 65536)
    assert _floor_exact(F(1, 256)) == F(1, 256)
    assert _floor_exact(F(1)) == F(65281, 65536)
    assert _floor_exact(F(1, 512)) == F(257, 131072)
    for p in (F(0), F(1, 256), F(1), F(1, 512), F(129, 512), F(769, 1280)):
        assert ref.floored(p, exact=True) == _floor_exact(p)
        assert math.isclose(ref.floored(float(p)), float(_floor_exact(p)), rel_tol=1e-15)
    # no byte costs more than 16 bits, and the floor is never exceeded upward
    assert -math.log2(ref.floored(0.0)) == 16.0
    assert -math.log2(ref.floored(1e-300)) <= 16.0
    assert ref.floored(1.0) < 1.0


@pytest.mark.parametrize(
    "data,order,expected", HAND_CASES, ids=[f"{d.decode()}-D{o}" for d, o, _ in HAND_CASES]
)
def test_hand_worked_probabilities(data, order, expected):
    for t, want in enumerate(expected):
        dist = ref.blend(data, t, order, exact=True)
        assert dist[data[t]] == want, f"t={t}"
        assert sum(dist) == 1, f"t={t}"
        pred = ref.distribution(data, t, order, exact=True)
        assert pred[data[t]] == _floor_exact(want), f"t={t}"
        assert sum(pred) == 1, f"t={t}"
    bits = ref.code_lengths(data, order)
    assert len(bits) == len(expected)
    for t, want in enumerate(expected):
        cost = -math.log2(_floor_exact(want))
        assert math.isclose(bits[t], cost, rel_tol=1e-12, abs_tol=0), f"t={t}"


def test_hand_worked_full_distribution():
    # b"abab", D = 1, t = 3 (context "a" = {b:1}; order 0 = {a:2, b:1}, N=3, u=2):
    #   p_0(a) = (2 + 2/256)/5 = 257/640,  p_0(b) = 129/640,  p_0(other) = (2/256)/5 = 1/640
    #   p_1(x) = (n_a(x) + 1 * p_0(x))/2:
    #     p_1(a) = 257/1280,  p_1(b) = (1 + 129/640)/2 = 769/1280,  p_1(other) = 1/1280
    #   check: 257 + 769 + 254 = 1280.
    dist = ref.blend(b"abab", 3, 1, exact=True)
    want = [F(1, 1280)] * 256
    want[ord("a")] = F(257, 1280)
    want[ord("b")] = F(769, 1280)
    assert dist == want
    # floored: 1/1280 -> 13/16384, 257/1280 -> 3277/16384, 769/1280 -> 9805/16384;
    # check: 254 * 13 + 3277 + 9805 = 16384.
    pred = ref.distribution(b"abab", 3, 1, exact=True)
    want_floored = [F(13, 16384)] * 256
    want_floored[ord("a")] = F(3277, 16384)
    want_floored[ord("b")] = F(9805, 16384)
    assert pred == want_floored


def test_hand_worked_evaluate():
    # b"abab", D = 1, split 0.5 -> split_pos 2. Blend: 1/256, 1/512, 129/512,
    # 769/1280; floored: 1/256, 257/131072, 32897/131072, 9805/16384.
    # prefix = 8 + log2(131072/257); suffix = log2(131072/32897) + log2(16384/9805).
    # One order-1 context ("a", at t=1) is followed by a prefix byte.
    out = ref.evaluate(b"abab", 1, 0.5)
    prefix = 8.0 + math.log2(131072 / 257)
    suffix = math.log2(131072 / 32897) + math.log2(16384 / 9805)
    assert out["n_bytes"] == 4 and out["split_pos"] == 2
    assert math.isclose(out["prefix_bits"], prefix, rel_tol=1e-12)
    assert math.isclose(out["suffix_bits"], suffix, rel_tol=1e-12)
    assert math.isclose(out["total_bits"], prefix + suffix, rel_tol=1e-12)
    assert math.isclose(out["heldout_bpb"], suffix / 2, rel_tol=1e-12)
    assert out["n_ctx"] == 1


def test_split_position_floors():
    assert ref.split_position(5, 0.5) == 2
    assert ref.split_position(0, 0.5) == 0
    assert ref.split_position(7, 1.0) == 7
    assert ref.split_position(7, 0.0) == 0
    # float64 product, then floor: 0.29 * 100 = 28.999999999999996
    assert ref.split_position(100, 0.29) == 28
    with pytest.raises(ValueError):
        ref.split_position(10, 1.5)


def test_evaluate_edge_cases():
    empty = ref.evaluate(b"", 3, 0.5)
    assert empty["n_bytes"] == 0 and empty["split_pos"] == 0
    assert empty["prefix_bits"] == empty["suffix_bits"] == empty["total_bits"] == 0
    assert empty["heldout_bpb"] is None and empty["n_ctx"] == 0

    one = ref.evaluate(b"x", 3, 0.5)  # split_pos 0: the one byte is the suffix
    assert one["split_pos"] == 0 and one["prefix_bits"] == 0
    assert one["suffix_bits"] == 8.0 and one["heldout_bpb"] == 8.0 and one["n_ctx"] == 0

    full = ref.evaluate(b"abab", 1, 1.0)
    assert full["split_pos"] == 4 and full["suffix_bits"] == 0
    assert full["heldout_bpb"] is None


def test_depth_is_lower_order_model():
    data = b"the cat sat on the mat; the cat ate the rat. " * 20
    for d in range(0, 7):
        got = ref.evaluate(data, 5, 0.5, reduce=f"depth:{d}")
        want = ref.evaluate(data, min(d, 5), 0.5)
        for key in ("prefix_bits", "suffix_bits", "total_bits", "heldout_bpb"):
            assert got[key] == want[key], (d, key)
        # n_ctx always counts contexts of the --order value
        assert got["n_ctx"] == ref.evaluate(data, 5, 0.5)["n_ctx"]
    with pytest.raises(NotImplementedError):
        ref.evaluate(data, 5, 0.5, reduce="hash:16")


def test_prefix_counts_and_tsv_by_hand():
    # b"abcab", order 1, whole file: t=1 "a"->b, t=2 "b"->c, t=3 "c"->a, t=4 "a"->b
    counts = ref.prefix_counts(b"abcab", 1, 1.0)
    assert counts == {b"a": {0x62: 2}, b"b": {0x63: 1}, b"c": {0x61: 1}}
    assert ref.counts_tsv(counts) == "61\t62:2\n62\t63:1\n63\t61:1\n"
    # order 0, split_pos = floor(2.5) = 2: bytes 'a', 'b'; empty first field
    assert ref.counts_tsv(ref.prefix_counts(b"abcab", 0, 0.5)) == "\t61:1\t62:1\n"
    # order 2, split_pos 2: no position t with 2 <= t < 2
    assert ref.prefix_counts(b"abcab", 2, 0.5) == {}
    assert ref.counts_tsv({}) == ""
    # lines sorted by context bytes, symbols ascending, lowercase hex
    counts = ref.prefix_counts(b"\xff\x00\xff\x01", 1, 1.0)
    assert ref.counts_tsv(counts) == "00\tff:1\nff\t00:1\t01:1\n"
    # n_ctx is the number of order-D contexts in the prefix counts
    data = b"abracadabra, abracadabra"
    for order in (0, 1, 2, 5):
        assert ref.evaluate(data, order, 0.5)["n_ctx"] == len(ref.prefix_counts(data, order, 0.5))


# ---------------------------------------------------------------------------
# b. Internal consistency on random inputs.
# ---------------------------------------------------------------------------

RANDOM_INPUTS = {
    # uniform bytes: high-order contexts rarely repeat
    "uniform": random.Random(15888).randbytes(1200),
    # three symbols: high-order contexts repeat, so every order gets counts
    "abc": bytes(random.Random(888).choice(b"ab ") for _ in range(1200)),
}
POSITIONS = [0, 1, 2, 3, 5, 17, 100, 640, 1199, 1200]


@pytest.mark.parametrize("name", sorted(RANDOM_INPUTS))
@pytest.mark.parametrize("order", [0, 1, 2, 3, 5])
def test_distribution_sums_to_one_and_matches_code_lengths(name, order):
    data = RANDOM_INPUTS[name]
    bits = ref.code_lengths(data, order)
    assert len(bits) == len(data)
    for t in POSITIONS:
        blend = ref.blend(data, t, order)
        dist = ref.distribution(data, t, order)
        assert len(blend) == len(dist) == 256
        assert all(p > 0 for p in blend)
        assert abs(math.fsum(blend) - 1.0) <= 1e-9, f"t={t}"
        assert all(p >= 2.0**-16 for p in dist)
        assert abs(math.fsum(dist) - 1.0) <= 1e-9, f"t={t}"
        if t < len(data):
            assert math.isclose(bits[t], -math.log2(dist[data[t]]), rel_tol=1e-12, abs_tol=0)
            assert bits[t] <= 16.0


def test_exact_distribution_sums_to_exactly_one():
    data = RANDOM_INPUTS["abc"][:60]
    for order in (0, 2, 5):
        for t in (0, 4, 30, 60):
            assert sum(ref.blend(data, t, order, exact=True)) == 1
            assert sum(ref.distribution(data, t, order, exact=True)) == 1


def test_three_symbol_input_reaches_high_orders():
    # guards the consistency test above against only exercising order 0
    data = RANDOM_INPUTS["abc"]
    assert ref.evaluate(data, 5, 1.0)["total_bits"] < ref.evaluate(data, 0, 1.0)["total_bits"]


# ---------------------------------------------------------------------------
# c, d. Cross-checks against the ctc binary.
# ---------------------------------------------------------------------------

ENGLISH_TEXT = """\
The river below the old mill runs faster in spring than at any other time of
the year. Snow on the northern hills melts in the first warm week of April, and
for a fortnight the water is brown, loud and cold. Children are told to keep
away from the bank, and most of them do, at least while anyone is watching.

By June the river has settled. It is clear enough to see the stones on the
bottom, and the trout hold still in the shade of the bridge, facing upstream,
waiting for whatever the current brings them. An old man named Walter fishes
there every morning at six. He has fished there, he says, for 41 years, and in
all that time he has caught exactly three fish worth keeping. "It isn't about
the fish," he tells anyone who asks. "It never was."

The mill itself has been closed since 1962. Its wheel still turns when the
water is high, though it drives nothing now; the gears were sold for scrap long
ago. A sign on the door says NO ENTRY, and below it someone has written, in
neat pencil, "except for owls." There are, in fact, two owls. They live in the
loft, and on summer evenings they can be seen leaving through the broken window
at the gable end, one after the other, always in the same order.

In the autumn the town holds a fair on the meadow beside the mill. There is a
brass band, a tent full of cakes, a tug-of-war across a shallow part of the
river, and a competition for the largest marrow. The marrow competition is
taken very seriously. In 2019 the winning entry weighed 38.5 kilograms, and the
grower was accused, without evidence, of watering it with beer. She denied it.
"Milk," she said, "and patience. Mostly patience."

Winter is quiet. The river freezes at the edges but never in the middle, where
the current is strongest. Ducks gather on the open water, and the path along
the bank is used only by dog walkers and by Walter, who no longer fishes in the
cold but still walks to the bridge every morning, stands for a minute, and then
walks home again. Asked why, he says he likes to check that the river is still
there. So far, it always has been.

Questions about the mill come up at every town meeting. Should it be restored?
Sold? Turned into flats, or a museum, or a cafe with a view of the water? Each
proposal is discussed, costed, and set aside for further study. The owls, for
their part, have expressed no opinion, and the river goes on as it always has:
fast in spring, clear in summer, brown again after the October rains.
"""


def _corpus_slice(relpath, n=30000):
    path = DATA / relpath
    return path.read_bytes()[:n] if path.is_file() else None


INPUT_BUILDERS = {
    "empty": lambda: b"",
    "one_byte": lambda: b"x",
    "zeros_1000": lambda: bytes(1000),
    "ff_1000": lambda: b"\xff" * 1000,
    "random_3000": lambda: random.Random(20261102).randbytes(3000),
    "english": lambda: ENGLISH_TEXT.encode("ascii"),
    "paper1_30k": lambda: _corpus_slice("calgary/paper1"),
    "geo_30k": lambda: _corpus_slice("calgary/geo"),
    "fields_c_30k": lambda: _corpus_slice("canterbury/fields.c"),
}
INPUT_NAMES = list(INPUT_BUILDERS)

EVAL_CONFIGS = [(0, "none"), (1, "none"), (2, "none"), (3, "none"), (5, "none"), (5, "depth:2")]
EVAL_IDS = [f"D{o}-{r}" for o, r in EVAL_CONFIGS]
REQUIRED_KEYS = {
    "file", "order", "split", "reduce", "seed", "n_bytes", "split_pos", "prefix_bits",
    "suffix_bits", "total_bits", "heldout_bpb", "n_ctx", "runtime_s",
}


@lru_cache(maxsize=None)
def input_bytes(name):
    return INPUT_BUILDERS[name]()


@lru_cache(maxsize=None)
def reference_eval(name, order, split, reduce):
    return ref.evaluate(input_bytes(name), order, split, reduce)


def _reject_constant(token):
    raise ValueError(f"non-standard JSON constant {token}")


class Ctc:
    """Runs the ctc binary; every failure is a test failure, never a skip."""

    def __init__(self, binary=None, error=None):
        self.binary = binary
        self.error = error

    def run(self, *args):
        if self.error:
            pytest.fail(self.error, pytrace=False)
        cmd = [str(self.binary), *map(str, args)]
        proc = subprocess.run(cmd, capture_output=True, timeout=300)
        if proc.returncode != 0:
            pytest.fail(
                f"`ctc {' '.join(map(str, args))}` exited with {proc.returncode}\n"
                f"stdout: {proc.stdout.decode(errors='replace')[:2000]}\n"
                f"stderr: {proc.stderr.decode(errors='replace')[:2000]}",
                pytrace=False,
            )
        return proc

    def eval(self, path, order, split, reduce):
        proc = self.run("eval", path, "--order", order, "--split", repr(split), "--reduce", reduce, "--json")
        text = proc.stdout.decode(errors="replace")
        try:
            out = json.loads(text, parse_constant=_reject_constant)
        except ValueError as e:
            pytest.fail(f"`ctc eval` stdout is not one JSON object ({e}):\n{text[:2000]}", pytrace=False)
        if not isinstance(out, dict):
            pytest.fail(f"`ctc eval` printed {type(out).__name__}, not an object", pytrace=False)
        return out

    def counts(self, path, order, split, out_path):
        self.run("counts", path, "--order", order, "--split", repr(split), "-o", out_path)
        if not Path(out_path).is_file():
            pytest.fail(f"`ctc counts` did not write {out_path}", pytrace=False)
        return Path(out_path).read_bytes()


@pytest.fixture(scope="session")
def ctc():
    cargo = shutil.which("cargo")
    if cargo is None and (Path.home() / ".cargo" / "bin" / "cargo").is_file():
        cargo = str(Path.home() / ".cargo" / "bin" / "cargo")
    if cargo is None:
        pytest.skip("cargo not found (PATH or ~/.cargo/bin); cannot build the ctc binary")
    cmd = [cargo, "build", "--release", "--manifest-path", str(MANIFEST)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0:
        return Ctc(error=f"`{' '.join(cmd)}` failed (exit {proc.returncode}):\n{proc.stderr[-4000:]}")
    if not BINARY.is_file():
        return Ctc(error=f"cargo build succeeded but {BINARY} does not exist")
    return Ctc(binary=BINARY)


@pytest.fixture(scope="session")
def input_files(tmp_path_factory):
    """name -> path of the input written to a temp dir, or None if its corpus is absent."""
    root = tmp_path_factory.mktemp("ctc_inputs")
    paths = {}
    for name in INPUT_NAMES:
        data = input_bytes(name)
        if data is None:
            paths[name] = None
            continue
        path = root / f"{name}.bin"
        path.write_bytes(data)
        paths[name] = path
    return paths


def _input_path(input_files, name):
    path = input_files[name]
    if path is None:
        pytest.skip(f"{name}: corpus file not present under {DATA} (run scripts/get_data.sh)")
    return path


def _assert_close(key, got, want, where):
    assert isinstance(got, (int, float)) and not isinstance(got, bool), (
        f"{where}: {key} is {got!r}, expected a number (reference {want!r})"
    )
    assert math.isclose(got, want, rel_tol=1e-9, abs_tol=1e-6), (
        f"{where}: {key} ctc={got!r} reference={want!r} diff={got - want:+.3e}"
    )


def _check_eval(ctc, path, name, order, split, reduce, tmp_path):
    where = f"input={name} order={order} split={split} reduce={reduce}"
    got = ctc.eval(path, order, split, reduce)
    want = reference_eval(name, order, split, reduce)

    missing = REQUIRED_KEYS - set(got)
    assert not missing, f"{where}: ctc eval JSON lacks keys {sorted(missing)}"
    assert got["order"] == order, f"{where}: order ctc={got['order']!r}"
    assert got["split"] == split, f"{where}: split ctc={got['split']!r}"
    assert got["reduce"] == reduce, f"{where}: reduce ctc={got['reduce']!r}"
    assert Path(str(got["file"])).name == path.name, f"{where}: file ctc={got['file']!r}"

    for key in ("n_bytes", "split_pos", "n_ctx"):
        assert got[key] == want[key], f"{where}: {key} ctc={got[key]!r} reference={want[key]!r}"
    for key in ("prefix_bits", "suffix_bits", "total_bits"):
        _assert_close(key, got[key], want[key], where)
    if want["heldout_bpb"] is None:
        assert got["heldout_bpb"] is None, f"{where}: heldout_bpb ctc={got['heldout_bpb']!r}, want null"
    else:
        _assert_close("heldout_bpb", got["heldout_bpb"], want["heldout_bpb"], where)

    tsv = ctc.counts(path, order, split, tmp_path / "counts.tsv")
    n_lines = len(tsv.decode("ascii", errors="replace").splitlines())
    assert got["n_ctx"] == n_lines, (
        f"{where}: n_ctx={got['n_ctx']} but `ctc counts` wrote {n_lines} lines"
    )


@pytest.mark.parametrize("order,reduce", EVAL_CONFIGS, ids=EVAL_IDS)
@pytest.mark.parametrize("name", INPUT_NAMES)
def test_eval_matches_reference(ctc, input_files, name, order, reduce, tmp_path):
    _check_eval(ctc, _input_path(input_files, name), name, order, 0.5, reduce, tmp_path)


@pytest.mark.parametrize("order,reduce", EVAL_CONFIGS, ids=EVAL_IDS)
@pytest.mark.parametrize("split", [0.0, 1.0])
def test_eval_split_extremes(ctc, input_files, split, order, reduce, tmp_path):
    _check_eval(ctc, _input_path(input_files, "english"), "english", order, split, reduce, tmp_path)


def _first_difference(got, want):
    got_lines = got.split(b"\n")
    want_lines = want.split(b"\n")
    for i, (g, w) in enumerate(zip(got_lines, want_lines)):
        if g != w:
            return f"line {i + 1}: ctc={g[:200]!r} reference={w[:200]!r}"
    return f"line counts differ: ctc={len(got_lines)} reference={len(want_lines)} (split on \\n)"


def _check_counts(ctc, path, name, order, split, tmp_path):
    got = ctc.counts(path, order, split, tmp_path / "counts.tsv")
    want = ref.counts_tsv(ref.prefix_counts(input_bytes(name), order, split)).encode("ascii")
    assert got == want, (
        f"input={name} order={order} split={split}: TSV differs, "
        f"{len(got)} vs {len(want)} bytes; first difference {_first_difference(got, want)}"
    )


@pytest.mark.parametrize("order", [0, 2, 5])
@pytest.mark.parametrize("name", INPUT_NAMES)
def test_counts_tsv_identical(ctc, input_files, name, order, tmp_path):
    _check_counts(ctc, _input_path(input_files, name), name, order, 0.5, tmp_path)


@pytest.mark.parametrize("order", [0, 2, 5])
@pytest.mark.parametrize("split", [0.0, 1.0])
def test_counts_tsv_split_extremes(ctc, input_files, split, order, tmp_path):
    _check_counts(ctc, _input_path(input_files, "english"), "english", order, split, tmp_path)
