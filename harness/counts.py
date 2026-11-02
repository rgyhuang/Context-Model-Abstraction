"""Read `ctc counts` TSVs and read/write `group:FILE.tsv` grouping files.

Counts format (fixed contract with ctc/src/counts.rs):
  - one line per context, no header, fields separated by one tab;
  - field 1: the context bytes in lowercase hex, oldest byte first ("" for order 0);
  - then one `SS:C` field per next byte seen: SS = byte as 2 lowercase hex digits,
    C = count in decimal (>= 1), symbols ascending;
  - lines sorted by context bytes; all contexts have the same length.

Groups format: one line per context, `<context hex>\\t<group id decimal>`,
sorted by context.
"""

from __future__ import annotations

import operator
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import scipy.sparse as sp

_HEX = re.compile(r"(?:[0-9a-f]{2})*")
_SYM = re.compile(r"([0-9a-f]{2}):([0-9]+)")
_DEC = re.compile(r"0|[1-9][0-9]*")
_INT64_MAX = np.iinfo(np.int64).max


@dataclass
class Counts:
    """Next-byte counts for one order's contexts: row i of `counts` belongs to `contexts[i]`."""

    contexts: list[bytes]
    counts: sp.csr_matrix  # shape (n_ctx, 256), int64, no explicit zeros

    def __post_init__(self) -> None:
        if self.counts.shape != (len(self.contexts), 256):
            raise ValueError(
                f"counts shape {self.counts.shape} != ({len(self.contexts)}, 256)"
            )

    @property
    def n_ctx(self) -> int:
        return len(self.contexts)

    @property
    def order(self) -> int | None:
        """Context length in bytes, or None if there are no contexts."""
        return len(self.contexts[0]) if self.contexts else None

    def totals(self) -> np.ndarray:
        """N_s: total count per context (int64)."""
        return np.asarray(self.counts.sum(axis=1), dtype=np.int64).ravel()

    def distinct(self) -> np.ndarray:
        """u_s: number of distinct next bytes per context (int64)."""
        return np.diff(self.counts.indptr).astype(np.int64)


def _lines(path: Path) -> Iterator[tuple[int, str]]:
    """Yield (line number, line without its newline); reject non-ASCII and blank lines."""
    with open(path, "rb") as f:
        for lineno, raw in enumerate(f, 1):
            if raw.endswith(b"\n"):
                raw = raw[:-1]
            try:
                line = raw.decode("ascii")
            except UnicodeDecodeError:
                raise ValueError(f"{path}:{lineno}: non-ASCII bytes") from None
            if not line:
                raise ValueError(f"{path}:{lineno}: blank line")
            yield lineno, line


def _context(path: Path, lineno: int, field: str, prev: bytes | None) -> bytes:
    """Parse a context hex field and check its length and order against the previous one."""
    if not _HEX.fullmatch(field):
        raise ValueError(f"{path}:{lineno}: bad context hex {field!r}")
    ctx = bytes.fromhex(field)
    if prev is not None:
        if len(ctx) != len(prev):
            raise ValueError(
                f"{path}:{lineno}: context length {len(ctx)} != {len(prev)} on earlier lines"
            )
        if ctx == prev:
            raise ValueError(f"{path}:{lineno}: duplicate context {field}")
        if ctx < prev:
            raise ValueError(f"{path}:{lineno}: context {field} out of sorted order")
    return ctx


def load_counts(path: str | Path) -> Counts:
    """Load and strictly validate a `ctc counts` TSV."""
    path = Path(path)
    contexts: list[bytes] = []
    indptr = [0]
    indices: list[int] = []
    data: list[int] = []
    prev: bytes | None = None
    for lineno, line in _lines(path):
        fields = line.split("\t")
        ctx = _context(path, lineno, fields[0], prev)
        if len(fields) == 1:
            raise ValueError(f"{path}:{lineno}: context {fields[0]} has no symbols")
        last_sym = -1
        for field in fields[1:]:
            m = _SYM.fullmatch(field)
            if m is None:
                raise ValueError(f"{path}:{lineno}: bad symbol field {field!r}")
            sym = int(m.group(1), 16)
            count = int(m.group(2))
            if sym == last_sym:
                raise ValueError(f"{path}:{lineno}: duplicate symbol {m.group(1)}")
            if sym < last_sym:
                raise ValueError(f"{path}:{lineno}: symbol {m.group(1)} out of ascending order")
            if count == 0:
                raise ValueError(f"{path}:{lineno}: zero count for symbol {m.group(1)}")
            if m.group(2)[0] == "0":
                raise ValueError(f"{path}:{lineno}: count {m.group(2)!r} has a leading zero")
            if count > _INT64_MAX:
                raise ValueError(f"{path}:{lineno}: count {count} overflows int64")
            indices.append(sym)
            data.append(count)
            last_sym = sym
        contexts.append(ctx)
        indptr.append(len(indices))
        prev = ctx
    matrix = sp.csr_matrix(
        (
            np.asarray(data, dtype=np.int64),
            np.asarray(indices, dtype=np.int32),
            np.asarray(indptr, dtype=np.int64),
        ),
        shape=(len(contexts), 256),
    )
    return Counts(contexts=contexts, counts=matrix)


def _check_sorted(contexts: Sequence[bytes]) -> None:
    """Raise ValueError unless sorted contexts are distinct and of one length."""
    for a, b in zip(contexts, contexts[1:]):
        if a == b:
            raise ValueError(f"duplicate context {a.hex()}")
        if len(a) != len(b):
            raise ValueError(f"contexts of different lengths: {a.hex()!r}, {b.hex()!r}")


def write_counts(path: str | Path, contexts: Sequence[bytes], counts: sp.spmatrix) -> None:
    """Write counts (row i for contexts[i]) in the `ctc counts` TSV format, sorted by context."""
    csr = sp.csr_matrix(counts, dtype=np.int64, copy=True)
    if csr.shape != (len(contexts), 256):
        raise ValueError(f"counts shape {csr.shape} != ({len(contexts)}, 256)")
    csr.sum_duplicates()  # also sorts the symbols within each row
    csr.eliminate_zeros()
    if (csr.data < 0).any():
        raise ValueError("negative count")
    order = sorted(range(len(contexts)), key=lambda i: bytes(contexts[i]))
    ctxs = [bytes(contexts[i]) for i in order]
    _check_sorted(ctxs)
    lines = []
    for i, ctx in zip(order, ctxs):
        lo, hi = csr.indptr[i], csr.indptr[i + 1]
        if lo == hi:
            raise ValueError(f"context {ctx.hex()} has no symbols")
        syms = "".join(f"\t{s:02x}:{c}" for s, c in zip(csr.indices[lo:hi], csr.data[lo:hi]))
        lines.append(ctx.hex() + syms + "\n")
    Path(path).write_text("".join(lines), encoding="ascii")


def write_groups(path: str | Path, contexts: Sequence[bytes], group_ids: Sequence[int]) -> None:
    """Write a `group:FILE.tsv` file: `<context hex>\\t<group id>` per line, sorted by context."""
    if len(contexts) != len(group_ids):
        raise ValueError(f"{len(contexts)} contexts but {len(group_ids)} group ids")
    pairs = []
    for ctx, g in zip(contexts, group_ids):
        gid = operator.index(g)  # accepts Python and numpy ints, rejects floats
        if gid < 0:
            raise ValueError(f"negative group id {gid} for context {bytes(ctx).hex()}")
        pairs.append((bytes(ctx), gid))
    pairs.sort()
    _check_sorted([c for c, _ in pairs])
    Path(path).write_text("".join(f"{c.hex()}\t{g}\n" for c, g in pairs), encoding="ascii")


def load_groups(path: str | Path) -> tuple[list[bytes], np.ndarray]:
    """Load and strictly validate a groups file: (contexts, int64 group ids), in file order."""
    path = Path(path)
    contexts: list[bytes] = []
    ids: list[int] = []
    prev: bytes | None = None
    for lineno, line in _lines(path):
        fields = line.split("\t")
        if len(fields) != 2:
            raise ValueError(f"{path}:{lineno}: expected 2 fields, got {len(fields)}")
        ctx = _context(path, lineno, fields[0], prev)
        if not _DEC.fullmatch(fields[1]):
            raise ValueError(f"{path}:{lineno}: bad group id {fields[1]!r}")
        gid = int(fields[1])
        if gid > _INT64_MAX:
            raise ValueError(f"{path}:{lineno}: group id {gid} overflows int64")
        contexts.append(ctx)
        ids.append(gid)
        prev = ctx
    return contexts, np.asarray(ids, dtype=np.int64)
