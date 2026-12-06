import uuid
from datetime import datetime
from typing import Annotated, Literal, Optional, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

# ==========================================
# 1. MOCK SERVICES & SYNTHETIC DATA
# ==========================================
REVIEW_QUEUE = []


class MockEHRService:
    """Simulates an external Electronic Health Record (EHR) and Ticketing API."""

    _RECORDS = {
        "PAT-101": {
            "patient_id": "PAT-101",
            "name": "Aarav Sharma",
            "dob": "1994-05-12",
            "administered": [
                {"vaccine": "MMR", "dose": "2 of 2", "date": "2001-08-19", "lot": "MM902"},
                {"vaccine": "Hepatitis B", "dose": "3 of 3", "date": "2012-03-10", "lot": "HB441"},
                {"vaccine": "COVID-19 (Pfizer)", "dose": "Booster", "date": "2023-11-04", "lot": "CV118"},
            ],
            "missing_required": ["Tdap"],
        },
        "PAT-102": {
            "patient_id": "PAT-102",
            "name": "Priya Nair",
            "dob": "1988-11-23",
            "administered": [
                {"vaccine": "Tdap", "dose": "Booster", "date": "2022-06-15", "lot": "TD773"},
                {"vaccine": "Influenza", "dose": "Annual", "date": "2025-10-02", "lot": "FL510"},
            ],
            "missing_required": [],
        },
        "PAT-103": {
            "patient_id": "PAT-103",
            "name": "Rohan Verma",
            "dob": "2000-02-08",
            "administered": [
                {"vaccine": "Hepatitis B", "dose": "1 of 3", "date": "2020-01-14", "lot": "HB109"},
            ],
            "missing_required": ["Hepatitis B (Doses 2 & 3)", "MMR", "Tdap"],
        },
    }

    @classmethod
    def get_patient(cls, patient_id: str) -> Optional[dict]:
        return cls._RECORDS.get(patient_id.strip().upper())

    @classmethod
    def create_review_ticket(
        cls, patient_id: str, vaccine_name: str, reason: str, reported_date: str = "Not specified"
    ) -> dict:
        patient = cls.get_patient(patient_id)
        ticket = {
            "ticket_id": f"REV-{uuid.uuid4().hex[:5].upper()}",
            "patient_id": patient_id,
            "patient_name": patient["name"] if patient else "Unknown",
            "vaccine_name": vaccine_name,
            "reported_date": reported_date,
            "reason": reason,
            "created_at": datetime.now().isoformat(),
            "status": "Pending Coordinator Review",
        }
        REVIEW_QUEUE.append(ticket)
        return ticket


class MockPolicyRetriever:
    """Simulates a RAG knowledge base of official immunization schedule rules."""

    _DOCS = [
        {
            "topic": "tdap tetanus booster",
            "content": "Tdap Policy: Adults require one Tdap dose if never received, followed by a Td or Tdap booster every 10 years.",
        },
        {
            "topic": "hepatitis b hep b doses",
            "content": "Hepatitis B Policy: Standard adult series consists of 3 doses (0, 1, and 6 months). Incomplete series should be resumed without restarting.",
        },
        {
            "topic": "mmr measles mumps rubella",
            "content": "MMR Policy: Adults born after 1957 need at least 1 documented dose, or 2 doses separated by at least 28 days for high-risk settings.",
        },
        {
            "topic": "influenza flu annual",
            "content": "Influenza Policy: One annual dose is recommended every fall/winter season for all individuals aged 6 months and older.",
        },
    ]

    @classmethod
    def retrieve(cls, query: str) -> str:
        query_tokens = set(query.lower().split())
        matches = [
            doc["content"]
            for doc in cls._DOCS
            if query_tokens.intersection(set(doc["topic"].split()))
        ]
        return "\n".join(matches) if matches else "No specific schedule guideline matched."


# ==========================================
# 2. INTENT CLASSIFIER SCHEMA & STATE
# ==========================================
class IntentClassification(BaseModel):
    intent: Literal[
        "lookup_record",
        "record_qa",
        "flag_missing",
        "policy_question",
        "greeting_or_help",
        "out_of_scope",
    ] = Field(description="Primary user intent.")
    extracted_patient_id: Optional[str] = Field(
        default=None, description="Patient ID if mentioned (e.g., PAT-101)."
    )
    extracted_vaccine: Optional[str] = Field(
        default=None, description="Vaccine name if mentioned (e.g., Tdap, MMR, Hepatitis B)."
    )
    extracted_date: Optional[str] = Field(
        default=None, description="Approximate date if user reports receiving a missing vaccine."
    )
    flag_reason: Optional[str] = Field(
        default=None, description="Reason for flagging if user requests a review."
    )


class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    verified_patient_id: Optional[str]
    current_intent: str
    pending_vaccine: Optional[str]
    pending_date: Optional[str]
    retrieved_context: str


llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
classifier_llm = llm.with_structured_output(IntentClassification)


# ==========================================
# 3. GRAPH NODES (CLASSIFIER -> DM -> RAG -> RESPONSE)
# ==========================================
def intent_classifier_node(state: AgentState) -> dict:
    """Classifies user intent and extracts structured slots."""
    recent_msgs = state["messages"][-4:]
    prompt = [
        SystemMessage(
            content="Classify the user's latest message in the context of a Vaccination Records Assistant. Extract Patient IDs (PAT-XXX), vaccine names, dates, and flag reasons if present."
        )
    ] + recent_msgs
    result: IntentClassification = classifier_llm.invoke(prompt)

    updates = {"current_intent": result.intent}
    if result.extracted_patient_id:
        updates["verified_patient_id"] = result.extracted_patient_id.strip().upper()
    if result.extracted_vaccine:
        updates["pending_vaccine"] = result.extracted_vaccine
    if result.extracted_date:
        updates["pending_date"] = result.extracted_date
    return updates


def dialogue_manager_node(state: AgentState) -> dict:
    """Deterministic state machine enforcing verification gates, retrieval, and mock service calls."""
    intent = state.get("current_intent", "greeting_or_help")
    patient_id = state.get("verified_patient_id")
    user_text = state["messages"][-1].content
    context_blocks = []

    # 1. Handle out-of-scope / medical diagnosis requests immediately
    if intent == "out_of_scope":
        return {
            "retrieved_context": "GUARDRAIL_TRIGGERED: User asked an out-of-scope or clinical medical advice question. Politely decline and advise consulting a licensed healthcare provider."
        }

    # 2. Retrieve policy guidelines if relevant
    policy_text = MockPolicyRetriever.retrieve(f"{user_text} {state.get('pending_vaccine', '')}")
    context_blocks.append(f"Retrieved Immunization Guidelines:\n{policy_text}")

    # 3. Enforce Identity Verification Gate for record-dependent intents
    if intent in {"lookup_record", "record_qa", "flag_missing"}:
        if not patient_id:
            return {
                "retrieved_context": "ACTION_REQUIRED: No Patient ID on file for this session. Ask the user to provide their Patient ID (e.g., PAT-101) before accessing records."
            }

        record = MockEHRService.get_patient(patient_id)
        if not record:
            return {
                "verified_patient_id": None,
                "retrieved_context": f"ERROR: Patient ID '{patient_id}' not found in Mock EHR. Ask the user to double-check their ID (Demo IDs: PAT-101, PAT-102, PAT-103).",
            }

        context_blocks.append(f"Verified EHR Record for {patient_id}:\n{record}")

        # 4. Execute Mock EHR Flagging Workflow if slots are complete
        if intent == "flag_missing":
            vaccine = state.get("pending_vaccine")
            if not vaccine:
                context_blocks.append(
                    "SLOT_MISSING: User wants to flag a missing entry, but did not specify which vaccine. Ask which vaccine needs review."
                )
            else:
                ticket = MockEHRService.create_review_ticket(
                    patient_id=patient_id,
                    vaccine_name=vaccine,
                    reason=user_text,
                    reported_date=state.get("pending_date") or "Not specified",
                )
                context_blocks.append(f"TICKET_CREATED: {ticket}")
                return {
                    "pending_vaccine": None,
                    "pending_date": None,
                    "retrieved_context": "\n\n".join(context_blocks),
                }

    return {"retrieved_context": "\n\n".join(context_blocks)}


def response_generator_node(state: AgentState) -> dict:
    """Generates a grounded, conversational response strictly from Dialogue Manager context."""
    sys_prompt = f"""You are a helpful, accurate Vaccination Records Assistant.
Follow the Dialogue Manager instructions and ground your response strictly in the provided context.
Do not invent record details or give medical diagnoses.
If TICKET_CREATED is present in the context, you MUST include the exact ticket_id (e.g., REV-XXXXX) in your response.

--- DIALOGUE MANAGER & RETRIEVAL CONTEXT ---
{state.get('retrieved_context', '')}
"""
    messages = [SystemMessage(content=sys_prompt)] + state["messages"][-6:]
    response: AIMessage = llm.invoke(messages)
    return {"messages": [response]}

# ==========================================
# 4. COMPILE GRAPH
# ==========================================
workflow = StateGraph(AgentState)

workflow.add_node("intent_classifier", intent_classifier_node)
workflow.add_node("dialogue_manager", dialogue_manager_node)
workflow.add_node("response_generator", response_generator_node)
workflow.add_edge(START, "intent_classifier")
workflow.add_edge("intent_classifier", "dialogue_manager")
workflow.add_edge("dialogue_manager", "response_generator")
workflow.add_edge("response_generator", END)
memory = MemorySaver()
app = workflow.compile(checkpointer=memory)


# ==========================================
# 5. INTERACTIVE CLI LOOP
# ==========================================
if __name__ == "__main__":
    config = {"configurable": {"thread_id": "session-001"}}
    print("Vaccination Records Assistant initialized. (Type 'quit' to exit, 'queue' to view flagged tickets)\n")

    while True:
        user_input = input("You: ").strip()
        if not user_input:
            continue
        if user_input.lower() == "quit":
            break
        if user_input.lower() == "queue":
            print("\n--- Flagged Review Queue ---")
            print(REVIEW_QUEUE if REVIEW_QUEUE else "No flagged entries yet.")
            print("----------------------------\n")
            continue

        result = app.invoke({"messages": [HumanMessage(content=user_input)]}, config=config)
        print(f"\nAssistant: {result['messages'][-1].content}\n")

