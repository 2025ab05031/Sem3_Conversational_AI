"""FastAPI backend: the only way the UI talks to the assistant.

Run:  uvicorn vaxassist.app.api:app --port 8000
"""
import time
from datetime import date

from fastapi import Depends, FastAPI
from pydantic import BaseModel

from vaxassist.config import SETTINGS
from vaxassist.dm.policy import handle_turn
from vaxassist.dm.state import SessionStore
from vaxassist.services.review import list_tickets

app = FastAPI(title="VaxAssist API", description="Synthetic data only. Not medical advice.")


# ------------------------------------------------------------------ models

class ChatRequest(BaseModel):
    """One user message in a session."""

    session_id: str
    text: str


class ChatResponse(BaseModel):
    """The bot's reply plus debug info for the UI inspector."""

    text: str
    card: dict | None
    trace: list[str]
    error: bool
    nlu: dict
    state: dict
    latency_ms: float


class HealthResponse(BaseModel):
    """Basic status: is the API up, which NLU mode, which LLM model id is configured."""

    status: str
    nlu_mode: str
    model: str


class TicketOut(BaseModel):
    """One review ticket as shown in the UI queue."""

    ticket_id: str
    patient_id: str
    items: list[str]
    created_on: date
    status: str


# ------------------------------------------------------------------ routes

def get_store() -> SessionStore:
    """Return the session store. Tests replace this with a temporary database."""
    return SessionStore()


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, store: SessionStore = Depends(get_store)) -> ChatResponse:
    """Run one dialogue turn and report how long it took in milliseconds."""
    start = time.perf_counter()
    reply = handle_turn(request.session_id, request.text, store)
    latency_ms = (time.perf_counter() - start) * 1000
    return ChatResponse(
        text=reply.text,
        card=reply.card,
        trace=reply.trace,
        error=reply.error,
        nlu=reply.nlu,
        state=reply.state,
        latency_ms=round(latency_ms, 2),
    )


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Report that the API is running, with the NLU mode and configured model id."""
    return HealthResponse(status="ok", nlu_mode=SETTINGS.nlu_mode, model=SETTINGS.llm_model)


@app.get("/tickets", response_model=list[TicketOut])
def tickets() -> list[TicketOut]:
    """Return all saved review tickets, oldest first."""
    return [
        TicketOut(ticket_id=t.ticket_id, patient_id=t.patient_id, items=t.items,
                  created_on=t.created_on, status=t.status)
        for t in list_tickets()
    ]
