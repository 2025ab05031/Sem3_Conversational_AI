"""Load the mock clinic guide (data/vaccine_guide.md) and build a BM25 keyword index over it."""
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

from vaxassist.config import SETTINGS

GUIDE_FILE = SETTINGS.data_dir / "vaccine_guide.md"

# A section heading looks like: "## §1 Missed dose"
HEADING = re.compile(r"^##\s*§(\d+)\s+(.+?)\s*$")

# Words so common they say nothing about which section is meant.
STOPWORDS = {
    "a", "an", "and", "are", "at", "be", "can", "do", "does", "for", "from", "how",
    "i", "if", "in", "is", "it", "me", "my", "of", "on", "or", "should", "the",
    "to", "was", "what", "when", "where", "which", "who", "why", "will", "with", "you",
    # Words found in almost every user question here, so they can't pick a section.
    "child", "s", "please", "tell", "about", "get", "has", "have", "there",
}


def _singular(word: str) -> str:
    """Very simple plural rule so "Sundays" matches "Sunday": drop one final "s".

    Only for words longer than 3 letters not ending in "ss" (so "class" stays).
    """
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


@dataclass(frozen=True)
class Section:
    """One numbered section of the guide, e.g. number=1, title="Missed dose"."""

    number: int
    title: str
    text: str

    @property
    def citation(self) -> str:
        """Return the citation label, e.g. "§1 Missed dose"."""
        return f"§{self.number} {self.title}"


def load_sections(path: Path = GUIDE_FILE) -> list[Section]:
    """Split the guide into sections at each "## §N Title" heading.

    Lines before the first heading (the title and disclaimer) are skipped.
    """
    sections = []
    number, title, lines = None, None, []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = HEADING.match(line)
        if match:
            if number is not None:
                sections.append(Section(number, title, " ".join(lines).strip()))
            number, title, lines = int(match.group(1)), match.group(2), []
        elif number is not None and line.strip():
            lines.append(line.strip())
    if number is not None:
        sections.append(Section(number, title, " ".join(lines).strip()))
    return sections


def tokenize(text: str) -> list[str]:
    """Lowercase, keep only letters and digits, drop stopwords, make plurals singular.

    "What should I do if a dose was missed?" -> ["dose", "missed"]
    """
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [_singular(w) for w in words if w not in STOPWORDS]


class GuideIndex:
    """The guide's sections plus a BM25 index over each section's title + text."""

    def __init__(self, sections: list[Section]) -> None:
        """Tokenize every section and build the BM25 index."""
        self.sections = sections
        corpus = [tokenize(f"{s.title} {s.text}") for s in sections]
        self.bm25 = BM25Okapi(corpus)

    def scores(self, query: str) -> list[float]:
        """Return one BM25 score per section for this query (same order as sections)."""
        return [float(s) for s in self.bm25.get_scores(tokenize(query))]


@lru_cache(maxsize=1)
def get_index() -> GuideIndex:
    """Build the index once from the guide file and reuse it afterwards."""
    return GuideIndex(load_sections())
