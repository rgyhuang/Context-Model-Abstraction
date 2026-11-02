"""The 25-file evaluation set (Calgary + Canterbury): the single source of truth.

Files are downloaded by scripts/get_data.sh, which also checks their SHA-256
against scripts/data_manifest.sha256. Note that Calgary `pic` and Canterbury
`ptt5` are byte-identical (same SHA-256), so averages over all 25 files count
that image twice.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Reported separately from text files (see CLAUDE.md, Evaluation protocol).
BINARY_NAMES = frozenset({"geo", "obj1", "obj2", "pic", "kennedy.xls", "ptt5", "sum"})


@dataclass(frozen=True)
class CorpusFile:
    """One evaluation file."""

    corpus: str  # "calgary" or "canterbury"
    name: str  # file name, e.g. "book1"
    relpath: str  # path relative to the repo root, e.g. "data/calgary/book1"
    kind: str  # "text" or "binary"
    size: int  # published size in bytes

    def path(self, root: Path = REPO_ROOT) -> Path:
        """Absolute location under `root` (the repo root)."""
        return Path(root) / self.relpath


def _entries(corpus: str, sizes: dict[str, int]) -> list[CorpusFile]:
    return [
        CorpusFile(
            corpus=corpus,
            name=name,
            relpath=f"data/{corpus}/{name}",
            kind="binary" if name in BINARY_NAMES else "text",
            size=sizes[name],
        )
        for name in sorted(sizes)
    ]


_CALGARY_SIZES = {
    "bib": 111261,
    "book1": 768771,
    "book2": 610856,
    "geo": 102400,
    "news": 377109,
    "obj1": 21504,
    "obj2": 246814,
    "paper1": 53161,
    "paper2": 82199,
    "pic": 513216,
    "progc": 39611,
    "progl": 71646,
    "progp": 49379,
    "trans": 93695,
}
_CANTERBURY_SIZES = {
    "alice29.txt": 152089,
    "asyoulik.txt": 125179,
    "cp.html": 24603,
    "fields.c": 11150,
    "grammar.lsp": 3721,
    "kennedy.xls": 1029744,
    "lcet10.txt": 426754,
    "plrabn12.txt": 481861,
    "ptt5": 513216,
    "sum": 38240,
    "xargs.1": 4227,
}

# Calgary then Canterbury, alphabetical within each.
FILES: tuple[CorpusFile, ...] = tuple(
    _entries("calgary", _CALGARY_SIZES) + _entries("canterbury", _CANTERBURY_SIZES)
)

# Large-file runs for finalists only; not part of the 25-file grid.
ENWIK_FILES: tuple[CorpusFile, ...] = (
    CorpusFile("enwik8", "enwik8", "data/enwik8/enwik8", "text", 10**8),
    CorpusFile("enwik8", "enwik7", "data/enwik8/enwik7", "text", 10**7),
)


def check_present(entries: Sequence[CorpusFile], root: Path = REPO_ROOT) -> None:
    """Raise FileNotFoundError unless every entry exists under `root` with its published size."""
    problems = []
    for f in entries:
        p = f.path(root)
        if not p.is_file():
            problems.append(f"{f.relpath}: missing")
        elif p.stat().st_size != f.size:
            problems.append(f"{f.relpath}: size {p.stat().st_size}, expected {f.size}")
    if problems:
        shown = "\n  ".join(problems[:5])
        more = f"\n  ... and {len(problems) - 5} more" if len(problems) > 5 else ""
        raise FileNotFoundError(
            f"{len(problems)} corpus file(s) missing or wrong under {Path(root) / 'data'}:\n"
            f"  {shown}{more}\nRun scripts/get_data.sh to download and verify them."
        )


def corpus_files(root: Path = REPO_ROOT) -> list[CorpusFile]:
    """The 25 evaluation files in a fixed order, after checking they are present."""
    entries = list(FILES)
    check_present(entries, root)
    return entries
