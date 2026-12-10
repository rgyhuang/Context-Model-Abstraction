"""Leduc hold'em with R ranks: CFR+ in an abstracted game, exact exploitability in the full one.

The game-side check of RQ3 (docs/writeup.tex, "A check in a game with an
opponent"). In the compressor a coarser abstraction can beat a finer one, and
docs/results.md argues that the cause is estimation, not the
equilibrium-selection pathology of Waugh et al. (2009). Here the same question
is put to a game that has an opponent, where both causes exist and can be told
apart.

The game is limit Leduc hold'em (Southey et al. 2005) with R ranks in two
suits; R = 3 is the standard game. Each player antes 1 and gets one private
card; a betting round with bets of 2; one public card; a betting round with
bets of 4. At most two bets per round, player 0 acts first, a pair with the
public card beats any unpaired hand, otherwise the higher rank wins.

What is here:

- ``Abstraction``: an information abstraction of one player, a bucket for the
  private card in round 1 and for (private card, public card) in round 2,
  with perfect recall. ``full`` is the null abstraction after the lossless
  merge of suits; ``pair_nopair`` is the family of Waugh et al. (2009): a
  partition of the private ranks, and whether the public card pairs it.
- ``Solver``: CFR+ (Tammelin 2014: regret matching+, alternating updates,
  linear averaging) in vector form over the public tree, each player in its
  own abstraction, for any distribution over deals. The true distribution
  gives the abstract game; an empirical one from ``sample_deals`` gives the
  game a solver sees when chance is sampled.
- ``Evaluator``: value and best response in the full game for any strategy
  profile, hence exploitability with no sampling error.
- ``strength_histograms`` and ``rank_partition``: the abstraction pipeline of
  Johanson et al. (2013) on this game, run through ``harness.clustering``
  unchanged: each card's histogram of round-2 hand strength, the lossless
  pre-pass (which finds the suit isomorphism), then k-means with the
  distribution-aware EMD.

Deterministic: no RNG except ``sample_deals``, which is seeded.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp

ANTE = 1.0
BETS = (2.0, 4.0)

# One betting round, player 0 first: 'c' check or call, 'r' bet or raise, 'f' fold.
ACTIONS = {"": "cr", "c": "cr", "r": "fcr", "cr": "fcr", "rr": "fc", "crr": "fc"}
PLAYER = {"": 0, "c": 1, "r": 1, "cr": 0, "rr": 0, "crr": 1}
ROUND_ENDS = ("cc", "rc", "crc", "rrc", "crrc")  # the round is over and nobody folded

Key = tuple[str | None, str]  # (round-1 betting or None while in round 1, betting of the current round)


def decision_keys() -> list[Key]:
    """Every decision node of the public betting tree, round 1 first."""
    return [(None, h) for h in ACTIONS] + [(h1, h) for h1 in ROUND_ENDS for h in ACTIONS]


@dataclass(frozen=True)
class Leduc:
    """Leduc hold'em with ``ranks`` ranks in two suits. Card c has rank c // 2."""

    ranks: int = 3

    def __post_init__(self) -> None:
        if self.ranks < 2:
            raise ValueError("Leduc needs at least 2 ranks")

    @property
    def n_cards(self) -> int:
        return 2 * self.ranks

    def rank(self) -> np.ndarray:
        return np.arange(self.n_cards) // 2

    def strength(self) -> np.ndarray:
        """strength[b, c]: showdown strength of private card c on public card b."""
        r = self.rank()
        return np.where(r[None, :] == r[:, None], self.ranks + r[None, :], r[None, :])

    def showdown_sign(self) -> np.ndarray:
        """sign[b, c0, c1]: +1 if player 0 wins the showdown, -1 if player 1 does, 0 on a tie."""
        s = self.strength()
        return np.sign(s[:, :, None] - s[:, None, :]).astype(np.float64)

    def deals(self) -> np.ndarray:
        """Every deal (c0, c1, b) of three distinct cards, in lexicographic order."""
        n = self.n_cards
        c0, c1, b = np.meshgrid(np.arange(n), np.arange(n), np.arange(n), indexing="ij")
        ok = (c0 != c1) & (c0 != b) & (c1 != b)
        return np.stack([c0[ok], c1[ok], b[ok]], axis=1)

    def deal_weights(self) -> np.ndarray:
        """W[c0, c1, b]: the true probability of each deal."""
        n = self.n_cards
        d = self.deals()
        w = np.zeros((n, n, n))
        w[d[:, 0], d[:, 1], d[:, 2]] = 1.0 / len(d)
        return w

    def sample_deals(self, samples: int, seed: int) -> np.ndarray:
        """Empirical deal distribution of ``samples`` independent deals: the sampled-chance game."""
        if samples <= 0:
            raise ValueError("samples must be positive")
        n = self.n_cards
        d = self.deals()
        rng = np.random.default_rng(seed)
        counts = np.bincount(rng.integers(0, len(d), size=samples), minlength=len(d))
        w = np.zeros((n, n, n))
        w[d[:, 0], d[:, 1], d[:, 2]] = counts / samples
        return w


@dataclass(frozen=True)
class Abstraction:
    """One player's information abstraction: a bucket per private state in each round.

    ``maps[0][c]`` is the round-1 bucket of card c and ``maps[1][b, c]`` the
    round-2 bucket of card c on public card b (0 where b == c, a state that
    never occurs). ``onehot[r]`` is the (states, buckets) membership matrix and
    ``rep[r]`` one member state per bucket, both over flattened states.
    """

    name: str
    maps: tuple[np.ndarray, np.ndarray]
    sizes: tuple[int, int]
    onehot: tuple[np.ndarray, np.ndarray]
    rep: tuple[np.ndarray, np.ndarray]

    @staticmethod
    def build(game: Leduc, name: str, round1: Sequence[int], round2: np.ndarray) -> Abstraction:
        """From raw labels; buckets are renumbered densely. Refuses imperfect recall.

        Perfect recall: states that share a round-2 bucket share their round-1
        bucket, so a player never forgets what it knew. CFR's guarantees, and
        the monotonicity theorem of Waugh et al. (2009), need it.
        """
        n = game.n_cards
        r1 = np.asarray(round1)
        r2 = np.asarray(round2)
        if r1.shape != (n,) or r2.shape != (n, n):
            raise ValueError("round1 must have one label per card and round2 one per (board, card)")
        valid = ~np.eye(n, dtype=bool)
        _, m1 = np.unique(r1, return_inverse=True)
        _, inv = np.unique(r2[valid], return_inverse=True)
        m2 = np.zeros((n, n), dtype=np.int64)
        m2[valid] = inv
        k1, k2 = int(m1.max()) + 1, int(inv.max()) + 1
        first_of = np.broadcast_to(m1[None, :], (n, n))[valid]
        for g in range(k2):
            if np.unique(first_of[inv == g]).size != 1:
                raise ValueError(f"abstraction {name!r} has imperfect recall: a round-2 bucket spans round-1 buckets")
        oh1 = np.zeros((n, k1))
        oh1[np.arange(n), m1] = 1.0
        oh2 = np.zeros((n * n, k2))
        flat = np.flatnonzero(valid.ravel())
        oh2[flat, inv] = 1.0
        rep1 = np.array([np.flatnonzero(m1 == g)[0] for g in range(k1)])
        rep2 = np.array([flat[np.flatnonzero(inv == g)[0]] for g in range(k2)])
        return Abstraction(name, (m1.astype(np.int64), m2), (k1, k2), (oh1, oh2), (rep1, rep2))

    @property
    def infosets(self) -> int:
        """Information sets of one player: 3 decision nodes in round 1, 15 in round 2."""
        return 3 * self.sizes[0] + 15 * self.sizes[1]

    def refines(self, other: Abstraction) -> bool:
        """True if every bucket of ``self`` lies inside one bucket of ``other``, in both rounds."""
        valid = ~np.eye(self.maps[0].size, dtype=bool)
        for mine, theirs in ((self.maps[0], other.maps[0]), (self.maps[1][valid], other.maps[1][valid])):
            for g in np.unique(mine):
                if np.unique(theirs[mine == g]).size != 1:
                    return False
        return True


def full(game: Leduc) -> Abstraction:
    """The null abstraction after the lossless merge of suits: own rank, then own rank and public rank."""
    r = game.rank()
    return Abstraction.build(game, "FULL", r, r[None, :] * game.ranks + r[:, None])


def cards(game: Leduc) -> Abstraction:
    """The null abstraction with suits kept: every card and every (card, public card) is its own bucket."""
    n = game.n_cards
    c = np.arange(n)
    return Abstraction.build(game, "CARDS", c, c[None, :] * n + c[:, None])


def partition_name(partition: Sequence[int], symbols: str | None = None) -> str:
    """'JQ.K' for (0, 0, 1) with symbols 'JQK'; '01.2' without. Blocks in order of their lowest rank."""
    blocks: dict[int, list[int]] = {}
    for rank, g in enumerate(partition):
        blocks.setdefault(int(g), []).append(rank)
    ordered = sorted(blocks.values(), key=lambda b: b[0])
    if symbols is None:
        return ".".join(",".join(str(r) for r in b) for b in ordered)
    return ".".join("".join(symbols[r] for r in b) for b in ordered)


def pair_nopair(game: Leduc, partition: Sequence[int], name: str | None = None) -> Abstraction:
    """Waugh et al.'s (2009) card abstraction: a partition of the private ranks, and pair or no pair.

    ``partition[rank]`` is the bucket of a private rank. In round 2 the player
    also learns whether the public card pairs its own, and nothing else about it.
    """
    if len(partition) != game.ranks:
        raise ValueError("the partition needs one bucket per rank")
    r = game.rank()
    p = np.asarray(partition)[r]
    paired = (r[None, :] == r[:, None]).astype(np.int64)
    if name is None:
        name = partition_name(partition, "JQK" if game.ranks == 3 else None)
    return Abstraction.build(game, name, p, 2 * p[None, :] + paired)


# ---------- the public tree ----------


class _Tree:
    """Terminal payoffs of the public tree in vector form, for one distribution over deals."""

    def __init__(self, game: Leduc, weights: np.ndarray | None = None) -> None:
        self.game = game
        n = game.n_cards
        w = game.deal_weights() if weights is None else np.asarray(weights, dtype=np.float64)
        if w.shape != (n, n, n):
            raise ValueError("weights must be indexed [c0, c1, b]")
        sign = game.showdown_sign()
        # K[i][b, own card, other card]: probability of the deal, from player i's side.
        k0 = np.ascontiguousarray(w.transpose(2, 0, 1))
        k1 = np.ascontiguousarray(w.transpose(2, 1, 0))
        self._deal = (k0, k1)
        self._show = (k0 * sign, k1 * -sign.transpose(0, 2, 1))
        self._deal1 = (k0.sum(axis=0), k1.sum(axis=0))  # round 1: the public card is not out yet
        self._ones = np.ones(n)

    def _after(self, i: int, rnd: int, h: str, a: str, start: float, reach_o: np.ndarray):
        """What follows action ``a`` at betting node ``h``.

        Returns ("value", v) at a fold or a showdown, with v the counterfactual
        value to player i per own state; ("round2", commit) when round 1 ends
        without a fold; ("node", h + a) otherwise.
        """
        seq = h + a
        if a == "f":
            lost = start + BETS[rnd] * (seq.count("r") - 1)  # the folder never matched the last bet
            sign = -1.0 if PLAYER[h] == i else 1.0
            if rnd == 0:
                return "value", sign * lost * (self._deal1[i] @ reach_o)
            return "value", sign * lost * np.einsum("bij,bj->bi", self._deal[i], reach_o)
        if seq in ROUND_ENDS:
            commit = start + BETS[rnd] * seq.count("r")
            if rnd == 0:
                return "round2", commit
            return "value", commit * np.einsum("bij,bj->bi", self._show[i], reach_o)
        return "node", seq


Profile = dict[Key, np.ndarray]  # per decision node: action probabilities per state, [c, a] or [b, c, a]


class Evaluator(_Tree):
    """Expected value and best response in the game with these deal weights (the full game by default).

    A best response picks an action per (own card, public card, betting):
    the information sets of the unabstracted game, suits included.
    """

    def _walk(self, i: int, rnd: int, h1: str | None, h: str, start: float, reach_o: np.ndarray,
              profile: Profile, best: bool) -> np.ndarray:
        p = PLAYER[h]
        sigma = profile[(h1, h)]
        vals = []
        for k, a in enumerate(ACTIONS[h]):
            ro = reach_o if p == i else reach_o * sigma[..., k]
            kind, x = self._after(i, rnd, h, a, start, ro)
            if kind == "round2":
                n = self.game.n_cards
                x = self._walk(i, 1, h + a, "", x, np.broadcast_to(ro, (n, n)), profile, best).sum(axis=0)
            elif kind == "node":
                x = self._walk(i, rnd, h1, x, start, ro, profile, best)
            vals.append(x)
        if p != i:
            return sum(vals)
        if best:
            return np.maximum.reduce(vals)
        return sum(sigma[..., k] * v for k, v in enumerate(vals))

    def value(self, profile: Profile, player: int = 0) -> float:
        """Expected payoff of ``player`` when both follow ``profile``."""
        return float(self._walk(player, 0, None, "", ANTE, self._ones, profile, best=False).sum())

    def best_response(self, player: int, profile: Profile) -> float:
        """The most ``player`` can win against the other player's part of ``profile``."""
        return float(self._walk(player, 0, None, "", ANTE, self._ones, profile, best=True).sum())

    def exploitability(self, profile: Profile) -> float:
        """NashConv / 2, in chips per hand: the mean of the two best-response gains."""
        return 0.5 * (self.best_response(0, profile) + self.best_response(1, profile))


class Solver(_Tree):
    """CFR+ where player p sees the game through ``abstractions[p]``.

    Regret matching+ at every abstract information set, alternating updates,
    and the average strategy weighted by the iteration number (Tammelin 2014).
    A bucket's counterfactual value is the sum over its member states, so with
    the null abstraction this is CFR+ on the game itself.
    """

    def __init__(self, game: Leduc, abs0: Abstraction, abs1: Abstraction,
                 weights: np.ndarray | None = None) -> None:
        super().__init__(game, weights)
        self.abstractions = (abs0, abs1)
        self.t = 0
        self.regret: dict[Key, np.ndarray] = {}
        self.strategy_sum: dict[Key, np.ndarray] = {}
        for key in decision_keys():
            h1, h = key
            shape = (self.abstractions[PLAYER[h]].sizes[0 if h1 is None else 1], len(ACTIONS[h]))
            self.regret[key] = np.zeros(shape)
            self.strategy_sum[key] = np.zeros(shape)

    @staticmethod
    def _normalize(q: np.ndarray) -> np.ndarray:
        s = q.sum(axis=1, keepdims=True)
        return np.where(s > 0, q / np.where(s > 0, s, 1.0), 1.0 / q.shape[1])

    def _walk(self, i: int, rnd: int, h1: str | None, h: str, start: float,
              reach_i: np.ndarray, reach_o: np.ndarray) -> np.ndarray:
        p = PLAYER[h]
        key = (h1, h)
        ab = self.abstractions[p]
        table = self._normalize(self.regret[key])
        sigma = table[ab.maps[rnd]]
        vals = []
        for k, a in enumerate(ACTIONS[h]):
            ri = reach_i * sigma[..., k] if p == i else reach_i
            ro = reach_o if p == i else reach_o * sigma[..., k]
            kind, x = self._after(i, rnd, h, a, start, ro)
            if kind == "round2":
                n = self.game.n_cards
                x = self._walk(i, 1, h + a, "", x, np.broadcast_to(ri, (n, n)), np.broadcast_to(ro, (n, n))).sum(axis=0)
            elif kind == "node":
                x = self._walk(i, rnd, h1, x, start, ri, ro)
            vals.append(x)
        if p != i:
            return sum(vals)
        v = sum(sigma[..., k] * x for k, x in enumerate(vals))
        # Own reach is the same for every state of a bucket (perfect recall): read it off one member.
        own = reach_i.reshape(-1)[ab.rep[rnd]]
        self.strategy_sum[key] += self.t * own[:, None] * table
        regret = np.stack([x - v for x in vals], axis=-1).reshape(-1, len(vals))
        self.regret[key] = np.maximum(self.regret[key] + ab.onehot[rnd].T @ regret, 0.0)
        return v

    def run(self, iterations: int) -> Solver:
        for _ in range(iterations):
            self.t += 1
            for i in (0, 1):
                self._walk(i, 0, None, "", ANTE, self._ones, self._ones)
        return self

    def average(self) -> Profile:
        """The average strategy of both players, lifted to the states of the full game."""
        out: Profile = {}
        for key, s in self.strategy_sum.items():
            h1, h = key
            out[key] = self._normalize(s)[self.abstractions[PLAYER[h]].maps[0 if h1 is None else 1]]
        return out


def uniform_profile(game: Leduc) -> Profile:
    """Every legal action with equal probability everywhere."""
    n = game.n_cards
    out: Profile = {}
    for key in decision_keys():
        h1, h = key
        k = len(ACTIONS[h])
        out[key] = np.full((n, k) if h1 is None else (n, n, k), 1.0 / k)
    return out


# ---------- the abstraction pipeline, through harness.clustering ----------


def strength_histograms(game: Leduc, bins: int = 256) -> sp.csr_matrix:
    """Each card's histogram of round-2 hand strength over the public cards (one row per card).

    Hand strength is the chance of winning plus half the chance of tying
    against a uniformly random opponent card, the feature of the
    distribution-aware abstractions of Johanson et al. (2013). The histogram
    is the card's next-round distribution, the counterpart of a context's
    next-byte counts, and has the same shape (256 ordered bins), so the
    clustering code takes it as it is. Integer arithmetic throughout.
    """
    n = game.n_cards
    s = game.strength()
    out = np.zeros((n, bins), dtype=np.int64)
    for c in range(n):
        for b in range(n):
            if b == c:
                continue
            others = [o for o in range(n) if o not in (c, b)]
            twice = sum(2 if s[b, c] > s[b, o] else 1 if s[b, c] == s[b, o] else 0 for o in others)
            out[c, min(twice * bins // (2 * len(others)), bins - 1)] += 1
    return sp.csr_matrix(out)


def rank_partition(game: Leduc, k: int, distance: str = "emd_byte", seed: int = 0) -> tuple[int, ...]:
    """A partition of the ranks into k buckets by k-means on the hand-strength histograms.

    Runs ``harness.clustering.group_contexts`` on the cards: its lossless
    pre-pass merges cards with identical histograms, which is the suit
    isomorphism (GameShrink's lossless abstraction), and k-means with the
    1-D EMD then groups the ranks, as in Johanson et al. (2013). Buckets are
    numbered by their lowest rank.
    """
    from harness.clustering import GroupingConfig, group_contexts, lossless_prepass

    counts = strength_histograms(game)
    points = lossless_prepass(counts)
    if points.n != game.ranks or any(points.members[2 * r] != points.members[2 * r + 1] for r in range(game.ranks)):
        raise RuntimeError("the lossless pre-pass did not reduce the cards to their ranks")
    contexts = [bytes([c]) for c in range(game.n_cards)]
    labels = group_contexts(contexts, counts, GroupingConfig("kmeans", distance, k=k, seed=seed))
    by_rank = labels[::2]
    order: dict[int, int] = {}
    for g in by_rank:
        order.setdefault(int(g), len(order))
    part = tuple(order[int(g)] for g in by_rank)
    if len(order) != k:
        raise RuntimeError(f"k-means returned {len(order)} buckets for k = {k}")
    return part
