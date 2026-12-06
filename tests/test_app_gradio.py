"""Tests for the Gradio Space app (app.py). No network and no server: helpers are called directly."""
from dataclasses import replace

import gradio as gr

import app
from vaxassist.dm.state import SessionStore

RECORD_CARD = {
    "type": "record", "record_id": "VX-1024", "name": "Aarav M.", "dob": "2023-03-14",
    "doses": [{"code": "BCG", "vaccine": "BCG", "dose_number": 1, "date": "2023-03-14",
               "lot": "SYN-BCG-0311"}],
}
GUIDE_CARD = {
    "type": "guide", "citation": "§5 Immunization desk hours",
    "hits": [{"citation": "§5 Immunization desk hours", "score": 3.91},
             {"citation": "§6 Several vaccines in one visit", "score": 0.5}],
}


def test_new_session_ids_are_unique():
    first, second = app.new_session_id(), app.new_session_id()
    assert first.startswith("hf-") and first != second


def test_demo_records_table_lists_all_three():
    table = app.demo_records_markdown()
    for pid, dob in app.DEMO_RECORDS:
        assert f"| {pid} | {dob} |" in table


def test_record_card_becomes_a_dose_table():
    text = app.record_card_markdown(RECORD_CARD)
    assert "**VX-1024 · Aarav M. · DOB 2023-03-14**" in text
    assert "| Code | Vaccine | Dose | Date | Lot |" in text
    assert "| BCG | BCG | 1 | 2023-03-14 | SYN-BCG-0311 |" in text


def test_guide_card_shows_citation_and_hits():
    text = app.guide_card_markdown(GUIDE_CARD)
    assert "**Source:** §5 Immunization desk hours" in text
    assert "§6 Several vaccines in one visit (0.5)" in text


def test_guide_card_without_answer_says_not_found():
    text = app.guide_card_markdown({"type": "guide", "citation": None, "hits": []})
    assert text == "**Source:** not found in the clinic guide"


def test_card_markdown_handles_missing_and_unknown_cards():
    assert app.card_markdown(None) == ""
    assert app.card_markdown({"type": "something-else"}) == ""
    assert "Lot" in app.card_markdown(RECORD_CARD)


def test_bot_message_puts_card_under_text():
    assert app.bot_message("Hello", None) == "Hello"
    assert app.bot_message("Found it.", GUIDE_CARD).startswith("Found it.\n\n**Source:**")


def test_run_turn_uses_the_dialogue_manager(tmp_path):
    store = SessionStore(tmp_path / "state.sqlite")
    app.run_turn("t1", "Show record VX-1024", store)
    result = app.run_turn("t1", "2023-03-14", store)
    assert "| Code | Vaccine | Dose | Date | Lot |" in result["message"]
    assert result["trace"].startswith("nlu → guard")
    assert result["nlu"]["intent"] == "provide_slot"
    assert result["state"]["verified"] is True


def test_respond_appends_both_messages_and_clears_box(monkeypatch):
    fake = {"message": "Please type a message.", "trace": "nlu → guard → respond",
            "nlu": {"intent": "empty"}, "state": {"turn": 1}}
    monkeypatch.setattr(app, "run_turn", lambda session_id, text: fake)
    history, box, trace, nlu, state = app.respond("", [], "hf-test")
    assert history == [{"role": "user", "content": "(empty message)"},
                       {"role": "assistant", "content": "Please type a message."}]
    assert (box, trace, nlu, state) == ("", "nlu → guard → respond", {"intent": "empty"}, {"turn": 1})


def test_reset_session_gives_new_id_and_clears_everything():
    session_id, history, box, trace, nlu, state = app.reset_session()
    assert session_id.startswith("hf-")
    assert (history, box, trace, nlu, state) == ([], "", "", None, None)


def test_space_storage_redirects_tickets_only_on_a_space(monkeypatch, tmp_path):
    original = app.policy.create_ticket
    app.prepare_space_storage()                       # local run: nothing changes
    assert app.policy.create_ticket is original

    space_settings = replace(app.SETTINGS, on_space=True, state_dir=tmp_path / "state")
    monkeypatch.setattr(app, "SETTINGS", space_settings)
    monkeypatch.setattr(app.policy, "create_ticket", original)   # restored after the test
    app.prepare_space_storage()
    assert (tmp_path / "state").is_dir()
    assert app.policy.create_ticket.keywords["path"] == tmp_path / "state" / "tickets.json"


def test_build_demo_returns_blocks():
    assert isinstance(app.build_demo(), gr.Blocks)
