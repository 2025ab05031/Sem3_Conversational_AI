from langchain_core.messages import HumanMessage
from vaccination_agent import REVIEW_QUEUE, app


def run_turn(thread_id: str, user_text: str):
    config = {"configurable": {"thread_id": thread_id}}
    result = app.invoke({"messages": [HumanMessage(content=user_text)]}, config=config)
    print(f"User:      {user_text}")
    print(f"Intent:    {result.get('current_intent')} | Verified ID: {result.get('verified_patient_id')}")
    print(f"Assistant: {result['messages'][-1].content}\n")


if __name__ == "__main__":
    print("=== TRANSCRIPT 1: Unverified Lookup (Identity Gate) ===")
    run_turn("demo-uc1", "Hi, can you check which vaccinations I am missing?")

    print("=== TRANSCRIPT 2: Verified Record Lookup & Gap Summary ===")
    run_turn("demo-uc2", "Please look up records for PAT-101.")

    print("=== TRANSCRIPT 3: Multi-Turn Detail Q&A (State Persistence) ===")
    run_turn("demo-uc2", "What was the lot number and date for my MMR dose?")

    print("=== TRANSCRIPT 4: Slot-Filling & Missing Entry Flagging ===")
    run_turn("demo-uc2", "Can you flag my missing shot?")
    run_turn("demo-uc2", "Tdap. I received it at a local clinic in January 2025.")

    print("=== TRANSCRIPT 5: Schedule Policy RAG & Medical Guardrail ===")
    run_turn("demo-uc5", "How often do adults need a Tdap booster?")
    run_turn("demo-uc5", "I have a fever after my shot, what medicine should I take?")

    print("=== AUDIT QUEUE SNAPSHOT ===")
    print(REVIEW_QUEUE)

