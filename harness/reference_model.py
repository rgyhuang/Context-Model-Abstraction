"""Independent reference implementation of the ctc context model.

Written only from the specification in CLAUDE.md ("Model", "Evaluation
protocol") without looking at the Rust crate, so that the two can cross-check
each other. Clarity over speed: standard library only, plain dicts, no tricks.
This is the unreduced model (``--reduce none``) and the ``depth:d`` baseline;
it implements no game-abstraction method itself, it only pins down the
learner those methods are measured with.

The model, with D = ``order``:

* Alphabet: bytes 0..255. Order -1 is the uniform base p(x) = 1/256.
* The order-d context of position t (0-indexed) is ``data[t-d:t]``, oldest
  byte first. It exists only when t >= d.
* Witten-Bell blending without exclusions (PPM method C). For a context s with
  counts n_s(x), total N_s, u_s distinct symbols and parent s' (s without its
  oldest byte, i.e. the order d-1 context):

      p_s(x) = (n_s(x) + u_s * p_s'(x)) / (N_s + u_s),   and p_s = p_s' if N_s = 0.

  A context that does not exist yet (t < d) is skipped, which is the same as
  N_s = 0.
* A table shared by several order-D contexts (a group) blends with an escape
  count e_g in place of u: p_s(x) = (n_g(x) + e_g * p_s'(x)) / (N_g + e_g).
  e_g starts at the sum over the group's members of u_s in the prefix and
  grows by one whenever the group table gains a symbol after the split. For an
  unshared table e_g = u_s, so the formula above is unchanged.
* The model's prediction is the blend p at order min(D, t) with the coder's
  floor folded in: p'(x) = (1 - 2^-8) * p(x) + 2^-16. It is the coder's
  quantizer (one of 2^16 units for every byte, the rest in proportion to p)
  written as a probability, so no byte costs more than 16 bits. ``blend``
  returns p, ``distribution`` and ``code_lengths`` use p'.
* Byte t is coded with -log2 p'(x_t) bits, and only then counted: n_s(x_t) += 1
  in the context s of every existing order 0..min(D, t).
* ``split_pos = floor(split * n)`` computed in float64; the prefix is the bytes
  t < split_pos and the suffix the bytes t >= split_pos.
"""

import math
from fractions import Fraction

ALPHABET_SIZE = 256
# The coder's floor: every byte gets at least 1 of 2^FLOOR_BITS units.
FLOOR_BITS = 16


def _check_order(order):
    if not isinstance(order, int) or isinstance(order, bool) or order < 0:
        raise ValueError(f"order must be a non-negative int, got {order!r}")


def floored(p, exact=False):
    """The coder's floor folded into a probability: (1 - 2^-8) * p + 2^-16.

    Maps 0 to 2^-16, 1/256 to itself and 1 to 1 - 255/2^16; 256 values that
    sum to 1 still sum to 1. With ``exact=True`` ``p`` and the result are
    ``fractions.Fraction``s.
    """
    one = Fraction(1) if exact else 1.0
    floor = one / (1 << FLOOR_BITS)
    return (one - ALPHABET_SIZE * floor) * p + floor


def context_at(data, t, d):
    """The order-d context of position t: the d bytes before t, oldest first."""
    if t < d:
        raise ValueError(f"order-{d} context does not exist at position {t}")
    return bytes(data[t - d : t])


def count_tables(data, end, order):
    """Counts of every order 0..order built from the bytes ``data[0:end]``.

    Returns a list indexed by order d of dicts {context bytes: {symbol: count}}.
    Each position t < end adds one count to the context of every existing
    order 0..min(order, t).
    """
    _check_order(order)
    tables = [{} for _ in range(order + 1)]
    for t in range(end):
        x = data[t]
        for d in range(min(order, t) + 1):
            counts = tables[d].setdefault(context_at(data, t, d), {})
            counts[x] = counts.get(x, 0) + 1
    return tables


def blend(data, t, order, exact=False):
    """The full 256-way Witten-Bell blend for byte t, before the floor.

    ``t`` may be anything in 0..len(data) (t = len(data) predicts the byte after
    the end). The counts are rebuilt from scratch on every call, so this is slow
    (O(t * D)), but it shares no bookkeeping with ``code_lengths``.
    With ``exact=True`` the probabilities are ``fractions.Fraction``s.
    """
    data = bytes(data)
    _check_order(order)
    if not 0 <= t <= len(data):
        raise ValueError(f"position {t} outside 0..{len(data)}")
    tables = count_tables(data, t, order)
    base = Fraction(1, ALPHABET_SIZE) if exact else 1.0 / ALPHABET_SIZE
    p = [base] * ALPHABET_SIZE  # order -1
    for d in range(min(order, t) + 1):
        counts = tables[d].get(context_at(data, t, d), {})
        total = sum(counts.values())
        distinct = len(counts)
        if total == 0:
            continue  # p_s = p_parent
        p = [
            (counts.get(x, 0) + distinct * p[x]) / (total + distinct)
            for x in range(ALPHABET_SIZE)
        ]
    return p


def distribution(data, t, order, exact=False):
    """The model's full 256-way prediction for byte t: ``floored(blend)``."""
    return [floored(p, exact) for p in blend(data, t, order, exact)]


class _Table:
    """Next-byte counts of one context, with its total and escape count."""

    __slots__ = ("counts", "total", "escape")

    def __init__(self):
        self.counts = {}
        self.total = 0
        self.escape = 0  # how many times a symbol was novel here

    def add(self, x):
        if x not in self.counts:
            self.escape += 1
        self.counts[x] = self.counts.get(x, 0) + 1
        self.total += 1


def code_lengths(data, order):
    """Per-byte code lengths -log2 p'(x_t) in bits, computed incrementally.

    Only the coded byte's probability is needed, so each position walks the
    chain of contexts from order 0 up to min(order, t), floors the result,
    then updates them.
    """
    data = bytes(data)
    _check_order(order)
    tables = [{} for _ in range(order + 1)]
    bits = []
    for t, x in enumerate(data):
        contexts = [context_at(data, t, d) for d in range(min(order, t) + 1)]
        p = 1.0 / ALPHABET_SIZE  # order -1
        for d, ctx in enumerate(contexts):
            table = tables[d].get(ctx)
            if table is None or table.total == 0:
                continue  # p_s = p_parent
            distinct = len(table.counts)
            p = (table.counts.get(x, 0) + distinct * p) / (table.total + distinct)
        bits.append(-math.log2(floored(p)))
        for d, ctx in enumerate(contexts):
            tables[d].setdefault(ctx, _Table()).add(x)
    return bits


def code_lengths_reduced(data, order, split_pos, build):
    """Per-byte code lengths when order D is reduced at the split (CLAUDE.md, Model).

    ``build(top)`` is called once, at position ``split_pos``, with the order-D
    tables {context: _Table} built from the prefix. It returns the new
    {context: _Table}, where contexts of a group share one _Table object, and
    whether contexts first seen afterwards get their own tables (``grow``).

    Before the split nothing is reduced. Afterwards a context absent from the
    structure backs off to order D-1, a grouped context reads and updates its
    group's table, and its parent is still its own order D-1 context, because
    the parent is looked up from the context's own bytes. Every table blends
    with its escape count, which only differs from its distinct symbols when
    the table is shared.
    """
    data = bytes(data)
    _check_order(order)
    tables = [{} for _ in range(order + 1)]
    grow = True
    bits = []
    for t, x in enumerate(data):
        if t == split_pos:
            tables[order], grow = build(tables[order])
        contexts = [context_at(data, t, d) for d in range(min(order, t) + 1)]
        p = 1.0 / ALPHABET_SIZE  # order -1
        for d, ctx in enumerate(contexts):
            table = tables[d].get(ctx)
            if table is None or table.total == 0:
                continue  # p_s = p_parent
            e = table.escape
            p = (table.counts.get(x, 0) + e * p) / (table.total + e)
        bits.append(-math.log2(floored(p)))
        for d, ctx in enumerate(contexts):
            if d == order and not grow and ctx not in tables[order]:
                continue  # frozen: no new order-D contexts
            tables[d].setdefault(ctx, _Table()).add(x)
    return bits


def freeze(top):
    """``none-frozen``: keep the prefix's tables, add no new contexts."""
    return top, False


def prune_count(m):
    """``prune-count:m``: drop contexts seen fewer than m times; add no new ones."""

    def build(top):
        return {c: t for c, t in top.items() if t.total >= m}, False

    return build


def grouped(groups, grow=False, partial=False):
    """``group:`` with ``groups`` = {context: group id}: pool each group's counts.

    With ``partial`` (``+partial``) prefix contexts that ``groups`` omits are
    dropped, as in ``prune_count``; everything listed must be in the prefix.
    """

    def build(top):
        if partial:
            if not set(groups) <= set(top):
                raise ValueError("group map lists contexts absent from the prefix")
        elif set(groups) != set(top):
            raise ValueError("group map must cover exactly the prefix's contexts")
        shared = {}
        result = {}
        for ctx in sorted(groups):
            table = shared.setdefault(groups[ctx], _Table())
            for x, c in top[ctx].counts.items():
                table.counts[x] = table.counts.get(x, 0) + c
                table.total += c
            table.escape += len(top[ctx].counts)  # e_g = sum of the members' u_s
            result[ctx] = table
        return result, grow

    return build


def split_position(n, split):
    """floor(split * n) with split a float64 in [0, 1]."""
    split = float(split)
    if not 0.0 <= split <= 1.0:
        raise ValueError(f"split must be in [0, 1], got {split!r}")
    return int(math.floor(split * n))


def effective_order(reduce, order):
    """The model order a ``--reduce`` spec runs at (only ``none`` and ``depth:d``)."""
    _check_order(order)
    if reduce == "none":
        return order
    if reduce.startswith("depth:"):
        d = int(reduce[len("depth:") :])
        if d < 0:
            raise ValueError(f"depth must be >= 0, got {reduce!r}")
        return min(d, order)
    raise NotImplementedError(f"reference model has no reduce spec {reduce!r}")


def prefix_counts(data, order, split):
    """Order-``order`` counts from the prefix.

    Returns {context bytes: {next byte: count}} over the pairs
    (data[t-order:t], data[t]) with order <= t < split_pos.
    """
    data = bytes(data)
    _check_order(order)
    end = split_position(len(data), split)
    counts = {}
    for t in range(order, end):
        table = counts.setdefault(context_at(data, t, order), {})
        table[data[t]] = table.get(data[t], 0) + 1
    return counts


def counts_tsv(counts):
    """Render ``prefix_counts`` output in the ``ctc counts`` TSV format.

    No header; one line per context, sorted by context bytes. Field 1 is the
    context as lowercase hex, oldest byte first (empty for order 0); then one
    tab-separated ``SS:C`` field per symbol (SS = 2 lowercase hex digits,
    C = decimal count), symbols ascending. Every line ends with "\\n"; no
    contexts gives the empty string.
    """
    lines = []
    for ctx in sorted(counts):
        fields = [ctx.hex()]
        for sym, c in sorted(counts[ctx].items()):
            if c < 1:
                raise ValueError(f"count {c} < 1 for context {ctx.hex()}")
            fields.append(f"{sym:02x}:{c}")
        lines.append("\t".join(fields) + "\n")
    return "".join(lines)


def evaluate(data, order, split, reduce="none", file=None, seed=None):
    """The metrics ``ctc eval --json`` reports, except ``runtime_s``.

    ``n_ctx`` counts distinct order-``order`` contexts (the --order value, also
    under ``depth:d``) that were followed by at least one byte in the prefix.
    """
    data = bytes(data)
    n = len(data)
    split_pos = split_position(n, split)
    bits = code_lengths(data, effective_order(reduce, order))
    prefix_bits = math.fsum(bits[:split_pos])
    suffix_bits = math.fsum(bits[split_pos:])
    return {
        "file": file,
        "order": order,
        "split": float(split),
        "reduce": reduce,
        "seed": seed,
        "n_bytes": n,
        "split_pos": split_pos,
        "prefix_bits": prefix_bits,
        "suffix_bits": suffix_bits,
        "total_bits": math.fsum(bits),
        "heldout_bpb": suffix_bits / (n - split_pos) if n > split_pos else None,
        "n_ctx": len(prefix_counts(data, order, split)),
    }
