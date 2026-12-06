from fastapi import FastAPI, HTTPException
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from vaccination_agent import REVIEW_QUEUE, MockEHRService, app as langgraph_app

api = FastAPI(
    title="VaxTrack-AI Vaccination Records API",
    description="Callable REST interface for the LangGraph Vaccination Records Assistant.",
    version="1.0.0",
)


class ChatRequest(BaseModel):
    thread_id: str = Field(..., min_length=1, examples=["session-101"])
    message: str = Field(..., min_length=1, max_length=1000, examples=["Check records for PAT-101"])


class ChatResponse(BaseModel):
    thread_id: str
    intent: str
    verified_patient_id: str | None
    reply: str


@api.get("/health")
def health_check():
    return {"status": "ok", "service": "VaxTrack-AI"}


@api.post("/chat", response_model=ChatResponse)
def chat_endpoint(payload: ChatRequest):
    clean_msg = payload.message.strip()
    if not clean_msg:
        raise HTTPException(status_code=400, detail="Message cannot be empty or whitespace.")

    config = {"configurable": {"thread_id": payload.thread_id}}
    try:
        result = langgraph_app.invoke({"messages": [HumanMessage(content=clean_msg)]}, config=config)
        return ChatResponse(
            thread_id=payload.thread_id,
            intent=result.get("current_intent", "unknown"),
            verified_patient_id=result.get("verified_patient_id"),
            reply=result["messages"][-1].content,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Agent execution error: {str(exc)}")


@api.get("/records/{patient_id}")
def get_synthetic_record(patient_id: str):
    record = MockEHRService.get_patient(patient_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Patient ID '{patient_id}' not found.")
    return record


@api.get("/tickets")
def list_review_tickets():
    return {"count": len(REVIEW_QUEUE), "tickets": REVIEW_QUEUE}

