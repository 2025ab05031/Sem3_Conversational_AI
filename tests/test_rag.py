import pytest

from vaxassist.rag import MIN_SCORE, NOT_FOUND_TEXT, answer, retrieve
from vaxassist.rag.index import load_sections, tokenize


def test_load_sections_parses_eight_sections():
    sections = load_sections()
    assert [s.number for s in sections] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert sections[0].title == "Missed dose"
    assert sections[0].citation == "§1 Missed dose"
    assert "not medical guidance" not in sections[0].text   # disclaimer is not a section


def test_tokenize_drops_stopwords_and_punctuation():
    assert tokenize("What should I do if a dose was missed?") == ["dose", "missed"]


def test_tokenize_makes_plurals_singular():
    assert tokenize("Sundays vaccines class") == ["sunday", "vaccine", "class"]


@pytest.mark.parametrize(
    "query, citation",
    [
        ("What should I do if a dose was missed?", "§1 Missed dose"),
        ("Is mild fever after vaccination normal?", "§2 Fever after vaccination"),
        ("When is the desk open?", "§5 Immunization desk hours"),
    ],
)
def test_answer_cites_right_section(query, citation):
    hits = retrieve(query)
    result = answer(query, hits)
    assert result.citation == citation
    assert result.text.startswith(f"According to the clinic guide, {citation}: ")


def test_off_topic_not_found():
    query = "What is the capital of France?"
    result = answer(query, retrieve(query))
    assert result.text == NOT_FOUND_TEXT
    assert result.citation is None


def test_retrieve_returns_k_hits_best_first():
    hits = retrieve("When is the desk open?", k=3)
    assert len(hits) == 3
    assert hits[0].score >= hits[1].score >= hits[2].score


def test_weak_single_word_match_is_below_threshold():
    # Only the common word "before" matches §4, so this must not be answered.
    hits = retrieve("Is it safe to eat before?")
    assert 0 < hits[0].score < MIN_SCORE


def test_answer_with_no_hits_is_not_found():
    assert answer("anything", []).citation is None
