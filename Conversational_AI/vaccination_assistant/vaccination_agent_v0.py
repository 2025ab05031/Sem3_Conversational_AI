import uuid
from datetime import datetime
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

# ==========================================
# 1. SYNTHETIC VACCINATION DATABASE
# ==========================================
SYNTHETIC_RECORDS = {
    "PAT-101": {
        "patient_id": "PAT-101",
        "name": "Aarav Sharma",
        "dob": "1994-05-12",
        "administered": [
            {"vaccine": "MMR", "dose": "2 of 2", "date": "2001-08-19", "lot": "MM902"},
            {"vaccine": "Hepatitis B", "dose": "3 of 3", "date": "2012-03-10", "lot": "HB441"},
            {"vaccine": "COVID-19 (Pfizer)", "dose": "Booster", "date": "2023-11-04", "lot": "CV118"},
        ],
        "missing_required": ["Tdap (Tetanus booster)"],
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

# In-memory audit log for flagged records
REVIEW_QUEUE = []


# ==========================================
# 2. AGENT TOOLS
# ==========================================
@tool
def lookup_vaccination_record(patient_id: str) -> dict:
    """Look up a synthetic vaccination record by Patient ID (e.g., PAT-101)."""
    clean_id = patient_id.strip().upper()
    record = SYNTHETIC_RECORDS.get(clean_id)
    if not record:
        return {
            "status": "not_found",
            "message": f"No synthetic record found for Patient ID '{clean_id}'. Valid demo IDs: PAT-101, PAT-102, PAT-103.",
        }
    return {"status": "found", "record": record}


@tool
def flag_missing_entry(
    patient_id: str,
    vaccine_name: str,
    reason: str,
    reported_date: str = "Not provided",
) -> dict:
    """Flag a missing or unrecorded vaccination entry in a patient's record for human coordinator review."""
    clean_id = patient_id.strip().upper()
    if clean_id not in SYNTHETIC_RECORDS:
        return {"status": "error", "message": f"Cannot flag entry: Patient ID '{clean_id}' does not exist."}

    ticket_id = f"REV-{uuid.uuid4().hex[:5].upper()}"
    ticket = {
        "ticket_id": ticket_id,
        "patient_id": clean_id,
        "patient_name": SYNTHETIC_RECORDS[clean_id]["name"],
        "vaccine_name": vaccine_name,
        "reported_date": reported_date,
        "reason": reason,
        "created_at": datetime.now().isoformat(),
        "status": "Pending Coordinator Review",
    }
    REVIEW_QUEUE.append(ticket)
    return {"status": "flagged", "ticket": ticket}


tools = [lookup_vaccination_record, flag_missing_entry]

# ==========================================
# 3. LANGGRAPH STATE & NODES
# ==========================================
SYSTEM_PROMPT = """You are a precise, helpful Vaccination Records Assistant.
Your three core responsibilities are:
1. Look up synthetic vaccination records using `lookup_vaccination_record`.
2. Answer follow-up questions strictly grounded in the retrieved record data (dates, lot numbers, doses, missing entries).
3. Flag missing or discrepant entries for human review using `flag_missing_entry`.

Strict Guardrails:
- IDENTITY FIRST: Never disclose record details until the user provides a Patient ID. If they haven't given one, politely ask for it.
- NO HALLUCINATION: Only state facts returned by the tools. If a lot number, date, or vaccine is not in the record, say it is not listed.
- NO MEDICAL ADVICE: Do not recommend treatments, diagnose symptoms, or give clinical advice. Direct clinical questions to a licensed healthcare provider.
- PROACTIVE FLAGGING: Whenever a record shows `missing_required` vaccines—or when a user mentions receiving a shot that isn't on file—proactively offer to flag that entry for review. Confirm the vaccine name and reason before calling `flag_missing_entry`.
"""


class AgentState(TypedDict):
    messages: Annotated[list, add_messages]


llm = ChatOpenAI(model="gpt-4o-mini", temperature=0).bind_tools(tools)


def assistant_node(state: AgentState):
    messages = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
    response = llm.invoke(messages)
    return {"messages": [response]}


def should_continue(state: AgentState) -> Literal["tools", END]:
    last_message = state["messages"][-1]
    if last_message.tool_calls:
        return "tools"
    return END


# ==========================================
# 4. BUILD & COMPILE GRAPH
# ==========================================
workflow = StateGraph(AgentState)
workflow.add_node("assistant", assistant_node)
workflow.add_node("tools", ToolNode(tools))

workflow.add_edge(START, "assistant")
workflow.add_conditional_edges("assistant", should_continue, ["tools", END])
workflow.add_edge("tools", "assistant")

# MemorySaver keeps conversation history across follow-up turns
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

