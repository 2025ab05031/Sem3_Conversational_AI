"""Retrieval over the mock clinic guide: retrieve() finds sections, answer() quotes the best one.

The answer is always the guide's own text with a section citation; nothing is generated.
"""
from dataclasses import dataclass

from vaxassist.rag.index import Section, get_index

# Minimum BM25 score for the top section to count as an answer.
# Calibrated on this 6-section guide with 10 on-topic and 7 off-topic questions:
#   on-topic top scores were 2.08 to 5.86 (lowest: "My baby has a fever"),
#   off-topic top scores were 0.00 to 1.27 (highest: "Is it safe to eat before?",
#   which only matched the common word "before").
# 1.5 sits in the gap, so one weak word can't produce an answer but one strong
# word ("bring", "dose") can. Re-check it if the guide text changes.
MIN_SCORE = 1.5

NOT_FOUND_TEXT = "I couldn't find that in the clinic guide. Please ask at the immunization desk."


@dataclass(frozen=True)
class Hit:
    """One retrieved section and its BM25 score."""

    section: Section
    score: float


@dataclass(frozen=True)
class Answer:
    """The reply text and its citation (None when nothing relevant was found)."""

    text: str
    citation: str | None


def retrieve(query: str, k: int = 3) -> list[Hit]:
    """Return the k best-scoring sections for the query, highest score first."""
    index = get_index()
    scored = zip(index.sections, index.scores(query))
    ranked = sorted(scored, key=lambda pair: pair[1], reverse=True)
    return [Hit(section=section, score=score) for section, score in ranked[:k]]


def answer(query: str, hits: list[Hit]) -> Answer:
    """Quote the top section with its citation, or say it's not in the guide.

    query is not used to write the text (no generation); it is kept so the
    signature matches CLAUDE.md and an LLM answerer could use it later.
    """
    if not hits or hits[0].score < MIN_SCORE:
        return Answer(text=NOT_FOUND_TEXT, citation=None)
    top = hits[0].section
    return Answer(text=f"According to the clinic guide, {top.citation}: {top.text}",
                  citation=top.citation)
