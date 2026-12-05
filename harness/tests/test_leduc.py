"""harness.leduc: the game, CFR+ in an abstraction, exact best response.

Three independent references: hand-worked payoffs, OpenSpiel's leduc_poker
(value and exploitability of arbitrary profiles), and the published numbers
of Waugh et al. (2009), Table 1.
"""

import numpy as np
import pytest

from harness import leduc as L
from harness.clustering import lossless_prepass

GAME = L.Leduc(3)
J, J2, Q, Q2, K, K2 = range(6)
VALUE = -0.0856064  # player 0's value of Leduc hold'em


def pure_profile(game, plan):
    """Always call, except where ``plan`` names another action for a betting node."""
    n = game.n_cards
    out = {}
    for key in L.decision_keys():
        h1, h = key
        acts = L.ACTIONS[h]
        p = np.zeros((n, len(acts)) if h1 is None else (n, n, len(acts)))
        p[..., acts.index(plan.get(key, "c"))] = 1.0
        out[key] = p
    return out


def one_deal(game, c0, c1, b):
    w = np.zeros((game.n_cards,) * 3)
    w[c0, c1, b] = 1.0
    return w


@pytest.mark.parametrize(
    "deal, plan, payoff",
    [
        ((K, J, Q), {}, 1.0),  # check, check twice: the king wins the antes
        ((J, Q, K), {}, -1.0),
        ((J, J2, K), {}, 0.0),  # same rank, no pair: a tie
        ((K, Q, Q2), {}, -1.0),  # a pair beats a higher card
        ((J, K, Q), {(None, ""): "r", (None, "r"): "f"}, 1.0),  # bet, fold: the ante
        ((K, J, Q), {(None, "c"): "r", (None, "cr"): "f"}, -1.0),
        ((J, K, Q), {(None, "c"): "r", (None, "cr"): "r", (None, "crr"): "f"}, 3.0),  # ante + the bet it made
        ((K, J, Q), {(None, ""): "r", (None, "r"): "r", (None, "rr"): "f"}, -3.0),
        ((K, J, Q), {(None, ""): "r"}, 3.0),  # bet, call, then check, check
        ((K, J, Q), {(None, ""): "r", (None, "r"): "r"}, 5.0),
        ((K, J, Q), {(None, ""): "r", (None, "r"): "r", ("rrc", "c"): "r", ("rrc", "cr"): "r"}, 13.0),
        ((K, Q, Q2), {(None, ""): "r", (None, "r"): "r", ("rrc", "c"): "r", ("rrc", "cr"): "r"}, -13.0),
        ((J, K, Q), {("cc", ""): "r", ("cc", "r"): "f"}, 1.0),
        ((J, K, Q), {("cc", ""): "r", ("cc", "r"): "r", ("cc", "rr"): "f"}, -5.0),  # ante + a round-2 bet
        ((J, K, Q), {(None, ""): "r", ("rc", "c"): "r", ("rc", "cr"): "f"}, -3.0),
        ((K, J, Q), {(None, ""): "r", ("rc", ""): "r"}, 7.0),
    ],
)
def test_payoffs_by_hand(deal, plan, payoff):
    ev = L.Evaluator(GAME, one_deal(GAME, *deal))
    profile = pure_profile(GAME, plan)
    assert ev.value(profile, 0) == pytest.approx(payoff, abs=1e-12)
    assert ev.value(profile, 1) == pytest.approx(-payoff, abs=1e-12)


def test_deals_and_weights():
    assert len(GAME.deals()) == 6 * 5 * 4
    w = GAME.deal_weights()
    assert w.sum() == pytest.approx(1.0)
    assert w[J, J, Q] == 0 and w[J, Q, Q] == 0 and w[J, Q, J] == 0
    with pytest.raises(ValueError):
        L.Leduc(1)


def test_sample_deals():
    a = GAME.sample_deals(1000, seed=3)
    assert a.sum() == pytest.approx(1.0)
    assert np.array_equal(a, GAME.sample_deals(1000, seed=3))
    assert not np.array_equal(a, GAME.sample_deals(1000, seed=4))
    assert not a[GAME.deal_weights() == 0].any()
    assert np.allclose(a * 1000, np.round(a * 1000))
    big = GAME.sample_deals(400_000, seed=0)
    assert np.abs(big - GAME.deal_weights()).max() < 1e-3
    with pytest.raises(ValueError):
        GAME.sample_deals(0, seed=0)


# ---------- OpenSpiel as the independent reference ----------


def to_openspiel(profile):
    """The same profile as an OpenSpiel TabularPolicy for leduc_poker."""
    pyspiel = pytest.importorskip("pyspiel")
    from open_spiel.python import policy

    game = pyspiel.load_game("leduc_poker")
    tab = policy.TabularPolicy(game)
    action_id = {"f": 0, "c": 1, "r": 2}
    for idx, state in enumerate(tab.states):
        hist = state.history()
        own = hist[state.current_player()]
        h1, i = "", 2
        while h1 not in L.ROUND_ENDS and i < len(hist):
            h1 += "fcr"[hist[i]]
            i += 1
        if i == len(hist) and h1 not in L.ROUND_ENDS:
            key, probs = (None, h1), profile[(None, h1)][own]
        else:
            board = hist[i]
            h = "".join("fcr"[a] for a in hist[i + 1:])
            key, probs = (h1, h), profile[(h1, h)][board, own]
        assert L.PLAYER[key[1]] == state.current_player()
        assert sorted(action_id[a] for a in L.ACTIONS[key[1]]) == state.legal_actions()
        tab.action_probability_array[idx] = 0.0
        for a, p in zip(L.ACTIONS[key[1]], probs):
            tab.action_probability_array[idx, action_id[a]] = p
    return game, tab


def random_profile(game, seed):
    rng = np.random.default_rng(seed)
    n = game.n_cards
    out = {}
    for key in L.decision_keys():
        h1, h = key
        x = rng.random((n, len(L.ACTIONS[h])) if h1 is None else (n, n, len(L.ACTIONS[h])))
        out[key] = x / x.sum(axis=-1, keepdims=True)
    return out


@pytest.mark.parametrize("make", [lambda: L.uniform_profile(GAME), lambda: random_profile(GAME, 1),
                                  lambda: random_profile(GAME, 2)])
def test_value_and_exploitability_match_openspiel(make):
    profile = make()
    game, tab = to_openspiel(profile)
    from open_spiel.python.algorithms import expected_game_score, exploitability

    ev = L.Evaluator(GAME)
    values = expected_game_score.policy_value(game.new_initial_state(), [tab, tab])
    assert ev.value(profile, 0) == pytest.approx(values[0], abs=1e-10)
    assert ev.value(profile, 1) == pytest.approx(values[1], abs=1e-10)
    assert 2 * ev.exploitability(profile) == pytest.approx(exploitability.nash_conv(game, tab), abs=1e-10)
    for player in (0, 1):
        assert ev.best_response(player, profile) >= ev.value(profile, player) - 1e-12


def test_cfr_plus_average_matches_openspiel_exploitability():
    full = L.full(GAME)
    profile = L.Solver(GAME, full, full).run(50).average()
    game, tab = to_openspiel(profile)
    from open_spiel.python.algorithms import exploitability

    assert 2 * L.Evaluator(GAME).exploitability(profile) == pytest.approx(exploitability.nash_conv(game, tab), abs=1e-10)


# ---------- the solver ----------


def test_cfr_plus_solves_leduc():
    full = L.full(GAME)
    ev = L.Evaluator(GAME)
    solver = L.Solver(GAME, full, full).run(100)
    early = ev.exploitability(solver.average())
    profile = solver.run(900).average()
    assert ev.exploitability(profile) < 5e-4 < early
    assert ev.value(profile) == pytest.approx(VALUE, abs=2e-4)
    # The bounds a best response gives on the game's value bracket it.
    assert -ev.best_response(1, profile) <= VALUE + 1e-6 <= ev.best_response(0, profile) + 2e-6


def test_merging_suits_is_lossless():
    """FULL has one bucket per rank, yet no card-level best response gains on it; CARDS agrees."""
    ev = L.Evaluator(GAME)
    c = L.cards(GAME)
    profile = L.Solver(GAME, c, c).run(600).average()
    assert ev.exploitability(profile) < 1e-3
    assert ev.value(profile) == pytest.approx(VALUE, abs=3e-4)
    assert L.full(GAME).sizes == (3, 9) and c.sizes == (6, 30)
    assert c.refines(L.full(GAME)) and not L.full(GAME).refines(c)


def test_solver_is_deterministic_and_default_weights_are_the_true_ones():
    a = L.pair_nopair(GAME, (0, 0, 1))
    f = L.full(GAME)
    p1 = L.Solver(GAME, a, f).run(30).average()
    p2 = L.Solver(GAME, a, f, GAME.deal_weights()).run(30).average()
    for key in p1:
        assert np.array_equal(p1[key], p2[key])


def test_an_abstract_strategy_is_constant_on_its_buckets():
    a = L.pair_nopair(GAME, (0, 0, 1))
    profile = L.Solver(GAME, a, L.full(GAME)).run(20).average()
    first = profile[(None, "")]
    assert np.array_equal(first[J], first[Q]) and np.array_equal(first[J], first[J2])
    assert not np.array_equal(first[J], first[K])
    second = profile[("cc", "")]  # [board, card]: J on a K board and Q on a K board are both "JQ, no pair"
    assert np.array_equal(second[K, J], second[K, Q]) and np.array_equal(second[K, J], second[Q, J])
    assert not np.array_equal(second[J2, J], second[K, J])  # a pair is told apart


# Waugh et al. (2009), Table 1: exploitability, in millibets per hand, of the first player's
# equilibrium strategy in an abstraction when the opponent is not abstracted. A millibet is
# 1/1000 of a small bet, and a small bet is 2 chips. These entries do not depend on which
# equilibrium a solver returns: the opponent best-responds in the full game either way.
WAUGH_VS_FULL = {(0, 1, 2): 55.2, (0, 0, 1): 69.0, (0, 1, 1): 126.3, (0, 0, 0): 219.3}


@pytest.mark.parametrize("partition, published", sorted(WAUGH_VS_FULL.items()))
def test_reproduces_waugh_table_1(partition, published):
    a = L.pair_nopair(GAME, partition)
    profile = L.Solver(GAME, a, L.full(GAME)).run(1500).average()
    eps = L.Evaluator(GAME).best_response(1, profile) + VALUE
    assert 500 * eps == pytest.approx(published, abs=0.5)


def test_refining_against_an_unabstracted_opponent_never_hurts():
    """Waugh et al.'s Theorem 3, on a chain the clustering produced for a 4-rank game."""
    game = L.Leduc(4)
    ev = L.Evaluator(game)
    f = L.full(game)
    chain = [f] + [L.pair_nopair(game, L.rank_partition(game, k)) for k in (4, 2, 1)]
    for fine, coarse in zip(chain, chain[1:]):
        assert fine.refines(coarse)
    value = ev.value(L.Solver(game, f, f).run(1500).average())
    for seat in (0, 1):
        eps = []
        for a in chain:
            pair = (a, f) if seat == 0 else (f, a)
            profile = L.Solver(game, *pair).run(800).average()
            eps.append(ev.best_response(1 - seat, profile) + (value if seat == 0 else -value))
        assert eps[0] < 2e-3
        assert all(x <= y + 2e-3 for x, y in zip(eps, eps[1:])), eps
        assert eps[-1] > eps[0] + 0.05


# ---------- abstractions ----------


def test_abstraction_sizes_names_and_refinement():
    f = L.full(GAME)
    jqk = [L.pair_nopair(GAME, p) for p in ((0, 1, 2), (0, 0, 1), (0, 1, 1), (0, 0, 0))]
    assert [a.name for a in jqk] == ["J.Q.K", "JQ.K", "J.QK", "JQK"]
    assert [a.infosets for a in [f, *jqk]] == [144, 99, 66, 66, 33]
    assert f.refines(jqk[0]) and jqk[0].refines(jqk[1]) and jqk[0].refines(jqk[2])
    assert jqk[1].refines(jqk[3]) and jqk[2].refines(jqk[3])
    assert not jqk[1].refines(jqk[2]) and not jqk[2].refines(jqk[1]) and not jqk[0].refines(f)
    assert L.partition_name((0, 1, 0), "JQK") == "JK.Q" and L.partition_name((0, 0, 1, 1)) == "0,1.2,3"
    with pytest.raises(ValueError):
        L.pair_nopair(GAME, (0, 1))


def test_imperfect_recall_is_refused():
    r = GAME.rank()
    forget = np.zeros((6, 6), dtype=np.int64)  # round 2 forgets the private card
    with pytest.raises(ValueError, match="imperfect recall"):
        L.Abstraction.build(GAME, "forgets", r, forget)
    L.Abstraction.build(GAME, "blind", np.zeros(6, dtype=np.int64), forget)  # nothing to forget


def test_strength_histograms_by_hand():
    h = L.strength_histograms(GAME).toarray()
    assert h.sum(axis=1).tolist() == [5] * 6
    assert np.array_equal(h[J], h[J2]) and np.array_equal(h[Q], h[Q2]) and np.array_equal(h[K], h[K2])
    # Unpaired: a jack only ties the other jack (1/8); a king beats two ranks and ties (5/8).
    assert {i: int(v) for i, v in enumerate(h[J]) if v} == {32: 4, 255: 1}
    assert {i: int(v) for i, v in enumerate(h[Q]) if v} == {32: 2, 160: 2, 255: 1}
    assert {i: int(v) for i, v in enumerate(h[K]) if v} == {160: 4, 255: 1}


def test_the_prepass_finds_the_suit_isomorphism():
    for ranks in (3, 8):
        game = L.Leduc(ranks)
        points = lossless_prepass(L.strength_histograms(game))
        assert points.n == ranks
        assert points.members.tolist() == [c // 2 for c in range(game.n_cards)]


def test_rank_partitions_from_the_clustering():
    game = L.Leduc(8)
    parts = {k: L.rank_partition(game, k) for k in (8, 4, 2, 1)}
    assert parts[8] == tuple(range(8)) and parts[1] == (0,) * 8
    assert parts[4] == (0, 0, 1, 1, 2, 2, 3, 3) and parts[2] == (0, 0, 0, 0, 1, 1, 1, 1)
    assert parts[4] == L.rank_partition(game, 4)
    assert L.rank_partition(GAME, 2) in ((0, 0, 1), (0, 1, 1))
