"""ctc's reductions against the independent reference model.

The Rust code and harness/reference_model.py both come from the model spec in
CLAUDE.md. Comparing per-file bits catches a misreading of the spec, above all
the rule that a grouped context backs off to its own parent.
"""

import json
import math
import random
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import pytest

from harness import reference_model as ref
from harness.counts import write_groups

ROOT = Path(__file__).resolve().parents[2]
BINARY = ROOT / "ctc" / "target" / "release" / "ctc"

TEXT = (
    b"how much wood would a woodchuck chuck if a woodchuck could chuck wood? "
    b"a woodchuck would chuck all the wood that a woodchuck could chuck. "
) * 10 + b"peter piper picked a peck of pickled peppers; a peck of pickled peppers. " * 8


def inputs():
    rnd = random.Random(5)
    yield "text", TEXT
    yield "skewed", bytes(rnd.choices(range(5), weights=[9, 5, 3, 1, 1], k=2500))
    yield "uniform", bytes(rnd.randrange(32, 64) for _ in range(1500))


@pytest.fixture(scope="module")
def ctc():
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
    subprocess.run(
        [cargo, "build", "--release", "--manifest-path", str(ROOT / "ctc" / "Cargo.toml")],
        check=True,
        capture_output=True,
    )

    def run(path, order, spec):
        out = subprocess.run(
            [str(BINARY), "eval", str(path), "--order", str(order), "--split", "0.5",
             "--reduce", spec, "--json"],
            check=True,
            capture_output=True,
            text=True,
        )
        return json.loads(out.stdout)

    return run


def compare(data, got, order, build):
    split_pos = len(data) // 2
    bits = ref.code_lengths_reduced(data, order, split_pos, build)
    assert got["prefix_bits"] == pytest.approx(math.fsum(bits[:split_pos]), rel=1e-9, abs=1e-6)
    assert got["suffix_bits"] == pytest.approx(math.fsum(bits[split_pos:]), rel=1e-9, abs=1e-6)


@pytest.mark.parametrize("order", [1, 2, 3, 5])
def test_none_frozen(ctc, tmp_path, order):
    for name, data in inputs():
        f = tmp_path / f"{name}.bin"
        f.write_bytes(data)
        compare(data, ctc(f, order, "none-frozen"), order, ref.freeze)


@pytest.mark.parametrize("order,m", [(2, 2), (3, 2), (3, 5), (5, 2)])
def test_prune_count(ctc, tmp_path, order, m):
    for name, data in inputs():
        f = tmp_path / f"{name}.bin"
        f.write_bytes(data)
        compare(data, ctc(f, order, f"prune-count:{m}"), order, ref.prune_count(m))


def groups_for(data, order, k, seed):
    """An arbitrary grouping of the prefix's order-D contexts."""
    counts = ref.prefix_counts(data, order, 0.5)
    rnd = random.Random(seed)
    return {c: rnd.randrange(k) for c in sorted(counts)}


@pytest.mark.parametrize("order,k", [(1, 4), (2, 3), (3, 10), (3, 1), (5, 25)])
@pytest.mark.parametrize("grow", [False, True])
def test_group_file(ctc, tmp_path, order, k, grow):
    for name, data in inputs():
        f = tmp_path / f"{name}.bin"
        f.write_bytes(data)
        groups = groups_for(data, order, k, seed=order * 10 + k)
        path = tmp_path / f"{name}_{order}_{k}.tsv"
        contexts = sorted(groups)
        write_groups(path, contexts, [groups[c] for c in contexts])
        suffix = "+grow" if grow else ""
        compare(data, ctc(f, order, f"group:{path}{suffix}"), order, ref.grouped(groups, grow))


def test_grouped_context_backs_off_to_its_own_parent():
    """Hand-worked exact probabilities, D = 2, with the prefix "xabyac".

    Prefix "xabyac" (6 bytes, split_pos = 6) has order-2 contexts:
      xa -> b, ab -> y, by -> a, ya -> c.
    Put "xa" and "ya" in one group g, so n_g = {b:1, c:1}, N_g = 2, u_g = 2.
    The next byte after "...ac" is at t=6; take data = "xabyac" + "xa" + "b".
    At t=8 the order-2 context is "xa" (in g), order-1 is "a", order-0 is "".

    The parent of "xa" is "a" whose counts at t=8 come from every position so
    far where the previous byte was 'a': t=2 -> b, t=5 -> c. So n_a = {b:1, c:1}.
    Order 0 at t=8 has seen x,a,b,y,a,c,x,a: {x:2, a:3, b:1, y:1, c:1}, N=8, u=5.

    p0(b) = (1 + 5/256) / (8 + 5)
    p1(b) = (n_a(b) + u_a p0(b)) / (N_a + u_a) = (1 + 2 p0(b)) / (2 + 2)
    p2(b) = (n_g(b) + u_g p1(b)) / (N_g + u_g) = (1 + 2 p1(b)) / (2 + 2)
    """
    data = b"xabyacxab"
    p0 = (1 + Fraction(5, 256)) / (8 + 5)
    p1 = (1 + 2 * p0) / 4
    p2 = (1 + 2 * p1) / 4
    want = -math.log2(ref.floored(p2, exact=True))
    groups = {b"xa": 0, b"ya": 0, b"ab": 1, b"by": 2}
    bits = ref.code_lengths_reduced(data, 2, 6, ref.grouped(groups))
    assert bits[8] == pytest.approx(want, abs=1e-12)


def test_grouped_context_matches_ctc_on_the_hand_worked_case(ctc, tmp_path):
    data = b"xabyacxab"
    f = tmp_path / "hand.bin"
    f.write_bytes(data)
    groups = {b"xa": 0, b"ya": 0, b"ab": 1, b"by": 2}
    path = tmp_path / "hand.tsv"
    contexts = sorted(groups)
    write_groups(path, contexts, [groups[c] for c in contexts])
    # --split 0.6666... of 9 bytes puts split_pos at 6.
    out = subprocess.run(
        [str(BINARY), "eval", str(f), "--order", "2", "--split", "0.67",
         "--reduce", f"group:{path}", "--json"],
        check=True,
        capture_output=True,
        text=True,
    )
    got = json.loads(out.stdout)
    assert got["split_pos"] == 6
    bits = ref.code_lengths_reduced(data, 2, 6, ref.grouped(groups))
    assert got["suffix_bits"] == pytest.approx(math.fsum(bits[6:]), rel=1e-12)


def test_pair_merged_from_the_start_matches_the_reference(ctc, tmp_path):
    """The calibration's measurement: ctc eval --apply-at-start on a pair."""
    data = TEXT
    f = tmp_path / "pair.bin"
    f.write_bytes(data)
    a, b = b"wo", b"co"
    path = tmp_path / "pair.tsv"
    write_groups(path, [a, b], [0, 0])
    out = subprocess.run(
        [str(BINARY), "eval", str(f), "--order", "2", "--split", "0.5",
         "--reduce", f"group:{path}+grow", "--apply-at-start", "--json"],
        check=True,
        capture_output=True,
        text=True,
    )
    got = json.loads(out.stdout)

    def build(_top):
        shared = ref._Table()
        return {a: shared, b: shared}, True

    bits = ref.code_lengths_reduced(data, 2, 0, build)
    split_pos = len(data) // 2
    assert got["prefix_bits"] == pytest.approx(math.fsum(bits[:split_pos]), rel=1e-10)
    # Sharing a table must actually change the cost.
    assert got["prefix_bits"] != pytest.approx(ctc(f, 2, "none")["prefix_bits"], rel=1e-9)
