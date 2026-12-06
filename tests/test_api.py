import pytest
from fastapi.testclient import TestClient

from vaxassist.app.api import app, get_store
from vaxassist.config import SETTINGS
from vaxassist.dm.state import SessionStore


@pytest.fixture
def client(tmp_path):
    """A test client whose sessions go to a temporary SQLite file."""
    store = SessionStore(tmp_path / "api.sqlite")
    app.dependency_overrides[get_store] = lambda: store
    yield TestClient(app)
    app.dependency_overrides.clear()


def chat(client, text, session_id="t1"):
    response = client.post("/chat", json={"session_id": session_id, "text": text})
    assert response.status_code == 200
    return response.json()


def test_health(client):
    data = client.get("/health").json()
    assert data == {"status": "ok", "nlu_mode": SETTINGS.nlu_mode, "model": SETTINGS.llm_model}


def test_chat_uc1_over_three_requests(client):
    assert "record ID" in chat(client, "Show my son's vaccination record")["text"]
    assert "date of birth" in chat(client, "VX-1024")["text"]
    data = chat(client, "2023-03-14")
    assert "Aarav M." in data["text"]
    assert data["card"]["record_id"] == "VX-1024"
    assert data["state"]["verified"] is True
    assert data["nlu"]["slots"] == {"dob": "2023-03-14"}
    assert data["latency_ms"] >= 0
    assert data["trace"][-1] == "respond"


def test_chat_empty_text_is_error(client):
    data = chat(client, "")
    assert data["error"] is True
    assert data["text"] == "Please type a message."


def test_tickets_returns_list(client):
    assert isinstance(client.get("/tickets").json(), list)
