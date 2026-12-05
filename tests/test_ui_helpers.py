"""Tests for the UI's pure helper functions (the Streamlit page itself is checked by hand)."""
from vaxassist.app.ui_streamlit import SCENARIOS, button_label, dose_rows, hit_rows, trace_path


def test_trace_path():
    assert trace_path(["nlu", "guard", "respond"]) == "nlu → guard → respond"


def test_dose_rows_from_record_card():
    card = {"type": "record", "doses": [
        {"code": "BCG", "vaccine": "BCG", "dose_number": 1, "date": "2023-03-14", "lot": "L1"}]}
    assert dose_rows(card) == [{"Dose": "BCG", "Date": "2023-03-14", "Lot": "L1"}]


def test_dose_rows_ignores_other_cards():
    assert dose_rows(None) == []
    assert dose_rows({"type": "guide", "hits": []}) == []


def test_hit_rows_from_guide_card():
    card = {"type": "guide", "hits": [{"citation": "§1 Missed dose", "score": 3.53}]}
    assert hit_rows(card) == [{"Section": "§1 Missed dose", "BM25 score": 3.53}]


def test_button_label_names_empty_message():
    assert button_label("") == "(empty message)"
    assert button_label("VX-1024") == '"VX-1024"'


def test_scenarios_cover_uc1_to_uc5_and_edges():
    names = list(SCENARIOS)
    assert [n[:3] for n in names[:5]] == ["UC1", "UC2", "UC3", "UC4", "UC5"]
    assert "" in SCENARIOS["Edge cases"]
