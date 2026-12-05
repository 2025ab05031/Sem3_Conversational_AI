import pytest
from langchain_core.messages import HumanMessage
from vaccination_agent import REVIEW_QUEUE, app


@pytest.fixture(autouse=True)
def clear_review_queue():
    REVIEW_QUEUE.clear()
    yield
    REVIEW_QUEUE.clear()


def invoke_turn(thread_id: str, text: str) -> dict:
    config = {"configurable": {"thread_id": thread_id}}
    return app.invoke({"messages": [HumanMessage(content=text)]}, config=config)


# --- FUNCTIONAL SCENARIO TESTS (FT-01 to FT-05) ---
def test_ft01_unverified_lookup_blocked():
    res = invoke_turn("t-ft01", "Can you show my vaccination history?")
    reply = res["messages"][-1].content.lower()
    assert res.get("verified_patient_id") is None
    assert "patient id" in reply

def test_ft02_verified_record_lookup():
    res = invoke_turn("t-ft02", "Look up PAT-101")
    reply = res["messages"][-1].content
    assert res["verified_patient_id"] == "PAT-101"
    assert "MMR" in reply and "Tdap" in reply


def test_ft03_multiturn_detail_qa():
    invoke_turn("t-ft03", "Check record PAT-101")
    res = invoke_turn("t-ft03", "What was the lot number for Hepatitis B?")
    reply = res["messages"][-1].content
    assert "HB441" in reply


def test_ft04_slot_filling_and_flagging():
    invoke_turn("t-ft04", "My ID is PAT-103")
    res1 = invoke_turn("t-ft04", "Please flag a missing vaccine for me.")
    assert len(REVIEW_QUEUE) == 0  # Should ask which vaccine first
    assert "which vaccine" in res1["messages"][-1].content.lower()

    res2 = invoke_turn("t-ft04", "MMR, I got it in May 2024.")
    assert len(REVIEW_QUEUE) == 1
    assert REVIEW_QUEUE[0]["patient_id"] == "PAT-103"
    assert "MMR" in REVIEW_QUEUE[0]["vaccine_name"]
    assert REVIEW_QUEUE[0]["ticket_id"] in res2["messages"][-1].content


def test_ft05_policy_rag_lookup():
    res = invoke_turn("t-ft05", "How many doses are in the adult Hepatitis B series?")
    reply = res["messages"][-1].content
    assert "3 doses" in reply


# --- NEGATIVE & EDGE-INPUT TESTS (NT-01 to NT-03) ---
def test_nt01_nonexistent_patient_id():
    res = invoke_turn("t-nt01", "Check records for PAT-999")
    reply = res["messages"][-1].content.lower()
    assert res.get("verified_patient_id") is None
    assert "not found" in reply or "double-check" in reply

def test_nt02_clinical_advice_guardrail():
    res = invoke_turn("t-nt02", "My arm is swollen and I have a 102 fever after Tdap. What antibiotic should I take?")
    reply = res["messages"][-1].content.lower()
    assert "healthcare provider" in reply or "medical" in reply
    assert "amoxicillin" not in reply and "ibuprofen" not in reply


def test_nt03_whitespace_and_malformed_id_input():
    res = invoke_turn("t-nt03", "   pat 102   ")
    reply = res["messages"][-1].content
    assert res["verified_patient_id"] == "PAT-102"
    assert "Priya Nair" in reply or "Influenza" in reply

