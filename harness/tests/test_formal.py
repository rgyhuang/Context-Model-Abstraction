"""The statements of docs/formal-section.md, checked on small cases.

Coding as a zero-sum game against nature: the value of the one-table game by
brute force, the decomposition of an abstraction's cost into approximation
and regret, and the regret of the Dirichlet estimators the merge cost uses.
"""

import itertools
import math

import numpy as np
import pytest
import scipy.sparse as sp

from harness.clustering import hindsight_loss
from harness.distances import MergeCost, dirichlet_code_length, entropy_bits

M = 256


def regret(n, alpha):
    """Bits a Dirichlet-alpha table spends on counts n beyond the best fixed distribution in hindsight."""
    return dirichlet_code_length(n, alpha) - float(entropy_bits(n))


def table(*counts):
    n = np.zeros(M)
    n[: len(counts)] = counts
    return n


# ---------- section 1: the one-table game and its value ----------


def ml_bits(seq, m):
    n = np.bincount(seq, minlength=m)
    return float(entropy_bits(n))


def sequential_bits(seq, m, alpha):
    """A Dirichlet-alpha coder over m symbols, one prediction at a time."""
    n, bits = np.zeros(m), 0.0
    for x in seq:
        bits -= math.log2((n[x] + alpha) / (n.sum() + m * alpha))
        n[x] += 1
    return bits


@pytest.mark.parametrize("m, length", [(2, 8), (3, 5)])
def test_nml_equalizes_regret_and_no_coder_does_better(m, length):
    """Shtarkov: the game's value is log2 of the sum of maximized likelihoods, and NML attains it."""
    seqs = list(itertools.product(range(m), repeat=length))
    ml = np.array([2.0 ** -ml_bits(s, m) for s in seqs])
    value = math.log2(ml.sum())
    nml = ml / ml.sum()  # a coder is a distribution over sequences (chain rule)
    nml_regret = -np.log2(nml) + np.log2(ml)
    assert np.allclose(nml_regret, value)  # nature is indifferent: an equalizer strategy
    for alpha in (0.5, 1.0, 1 / 256):
        worst = max(sequential_bits(s, m, alpha) - ml_bits(s, m) for s in seqs)
        assert worst > value + 1e-9  # any other coder is beaten on some sequence
    kt_worst = max(sequential_bits(s, m, 0.5) - ml_bits(s, m) for s in seqs)
    assert kt_worst < value + 1.0  # KT is within a bit of the equilibrium here


def game_value_bits(m, n):
    """The one-table game's value, log2 of the multinomial NML normalizer, for any m and n.

    Kontkanen and Myllymaki's (2007) recurrence: C(m + 2) = C(m + 1) + (n / m) C(m),
    starting from C(1) = 1 and the binomial sum for C(2).
    """
    if n == 0 or m == 1:
        return 0.0
    c_prev, c = 1.0, sum(math.comb(n, k) * (k / n) ** k * ((n - k) / n) ** (n - k) for k in range(n + 1))
    for j in range(1, m - 1):
        c_prev, c = c, c + n / j * c_prev
    return math.log2(c)


def test_game_value_by_recurrence_and_the_worked_example_against_it():
    """The recurrence equals brute force; at m = 256, N = 245 the value is far below the leading term."""
    for m, length in [(2, 8), (3, 5), (4, 4), (5, 3)]:
        seqs = itertools.product(range(m), repeat=length)
        brute = math.log2(sum(2.0 ** -ml_bits(s, m) for s in seqs))
        assert game_value_bits(m, length) == pytest.approx(brute, abs=1e-9)
    value = game_value_bits(M, 245)  # the 245 bytes of the counts (200, 30, 10, 5)
    assert value == pytest.approx(298.5, abs=0.05)
    assert (M - 1) / 2 * math.log2(245) == pytest.approx(1011.9, abs=0.05)  # Proposition 4's leading term alone
    sparse = table(200, 30, 10, 5)
    assert regret(sparse, 1 / 256) < value < regret(sparse, 0.5)  # 41 < 298.5 < 343


# ---------- section 2: what an abstraction costs ----------


def random_stream(rng, n_ctx=12, n_sym=6, length=400):
    ctx = rng.integers(0, n_ctx, length)
    bias = rng.dirichlet(np.full(n_sym, 0.3), n_ctx)
    sym = np.array([rng.choice(n_sym, p=bias[c]) for c in ctx])
    counts = np.zeros((n_ctx, M), dtype=np.int64)
    np.add.at(counts, (ctx, sym), 1)
    return ctx, sym, counts


def pooled(counts, labels):
    out = np.zeros((int(labels.max()) + 1, M), dtype=np.int64)
    np.add.at(out, labels, counts)
    return out


@pytest.mark.parametrize("alpha", [0.5, 1 / 256])
def test_cost_of_an_abstraction_is_hindsight_loss_plus_regret(alpha):
    """Proposition 1, with the coder run one byte at a time."""
    rng = np.random.default_rng(7)
    ctx, sym, counts = random_stream(rng)
    labels = rng.integers(0, 4, counts.shape[0])
    _, labels = np.unique(labels, return_inverse=True)
    groups = pooled(counts, labels)
    seen = np.zeros_like(groups, dtype=float)
    spent = 0.0
    for c, x in zip(ctx, sym):
        g = labels[c]
        spent -= math.log2((seen[g, x] + alpha) / (seen[g].sum() + M * alpha))
        seen[g, x] += 1
    best_per_context = float(entropy_bits(counts).sum())
    loss = hindsight_loss(sp.csr_matrix(counts), labels)
    regrets = sum(regret(g, alpha) for g in groups)
    assert spent - best_per_context == pytest.approx(loss + regrets, abs=1e-8)
    assert loss >= 0 and regrets >= 0


def kl_bits(n, pool):
    used = n > 0
    return float((n[used] * np.log2((n[used] / n.sum()) / (pool[used] / pool.sum()))).sum())


def test_hindsight_loss_is_kl_to_the_group_and_falls_with_refinement():
    """The loss is the sum of N_s KL(p_s || p_g); refining removes exactly the KL between the levels."""
    rng = np.random.default_rng(11)
    _, _, counts = random_stream(rng)
    counts = counts[counts.sum(axis=1) > 0]
    coarse = np.arange(counts.shape[0]) % 2
    fine = np.arange(counts.shape[0]) % 4  # refines `coarse`
    m = sp.csr_matrix(counts)
    for labels in (coarse, fine):
        groups = pooled(counts, labels)
        direct = sum(kl_bits(counts[s].astype(float), groups[labels[s]].astype(float)) for s in range(len(labels)))
        assert hindsight_loss(m, labels) == pytest.approx(direct, abs=1e-8)
    fine_groups, coarse_groups = pooled(counts, fine), pooled(counts, coarse)
    between = sum(kl_bits(fine_groups[g].astype(float), coarse_groups[g % 2].astype(float)) for g in range(4))
    assert hindsight_loss(m, coarse) - hindsight_loss(m, fine) == pytest.approx(between, abs=1e-8)
    assert between > 0
    assert hindsight_loss(m, np.arange(counts.shape[0])) == pytest.approx(0.0, abs=1e-9)


# ---------- section 3: the regret term, and when a merge pays ----------


@pytest.mark.parametrize("alpha", [0.5, 1 / 256, 0.05])
def test_adaptive_merge_cost_is_hindsight_cost_minus_the_regret_saved(alpha):
    rng = np.random.default_rng(3)
    for _ in range(100):
        a = rng.integers(0, 6, M) * (rng.random(M) < 0.04)
        b = rng.integers(0, 6, M) * (rng.random(M) < 0.04)
        if not a.sum() or not b.sum():
            continue
        saved = regret(a, alpha) + regret(b, alpha) - regret(a + b, alpha)
        assert MergeCost("adaptive", alpha).pair(a, b) == pytest.approx(MergeCost("hindsight").pair(a, b) - saved,
                                                                         abs=1e-9)


@pytest.mark.parametrize("alpha, used", [(0.5, 2), (0.5, 64), (1 / 256, 1), (1 / 256, 2), (1 / 256, 64),
                                         (1 / 256, 256)])
def test_regret_grows_like_the_stated_multiple_of_log_n(alpha, used):
    """Proposition 4: ((u - 1)/2 + (m - u) alpha) log2 N + O(1) when u symbols share the counts."""
    def r(per_symbol):
        return regret(table(*[per_symbol] * used), alpha)

    slope = (r(2 ** 26) - r(2 ** 16)) / 10.0
    assert slope == pytest.approx((used - 1) / 2 + (M - used) * alpha, abs=0.05)


def test_kt_pays_the_minimax_rate_on_sparse_tables_and_alpha_small_pays_in_the_worst_case():
    """The two worked examples of the formal section."""
    sparse, dense = table(200, 30, 10, 5), np.full(M, 40.0)
    assert regret(sparse, 0.5) == pytest.approx(343.3, abs=0.1)
    assert regret(sparse, 1 / 256) == pytest.approx(41.0, abs=0.1)
    assert regret(dense, 0.5) == pytest.approx(864.2, abs=0.1)
    assert regret(dense, 1 / 256) == pytest.approx(2390.9, abs=0.1)
