import uuid
import streamlit as st
from langchain_core.messages import HumanMessage

# Import the compiled LangGraph app and shared review queue
from vaccination_agent import REVIEW_QUEUE, app

st.set_page_config(page_title="Vaccination Records Assistant", page_icon="💉", layout="wide")

# ==========================================
# 1. SESSION STATE INITIALIZATION
# ==========================================
if "thread_id" not in st.session_state:
    st.session_state.thread_id = f"web-{uuid.uuid4().hex[:8]}"

if "chat_history" not in st.session_state:
    st.session_state.chat_history = [
        {
            "role": "assistant",
            "content": "Hello! I can look up your synthetic vaccination record, answer questions about your doses, or flag missing entries for review. Please share your **Patient ID** (e.g., `PAT-101`) to begin.",
        }
    ]

# ==========================================
# 2. SIDEBAR: DEMO IDS & LIVE REVIEW QUEUE
# ==========================================
with st.sidebar:
    st.header("📋 Demo Controls")
    st.markdown("**Available Synthetic IDs:**")
    st.code("PAT-101 (Missing Tdap)\nPAT-102 (Up to date)\nPAT-103 (Multiple missing)", language="text")

    if st.button("🔄 Start New Session", use_container_width=True):
        st.session_state.thread_id = f"web-{uuid.uuid4().hex[:8]}"
        st.session_state.chat_history = [
            {
                "role": "assistant",
                "content": "Session reset. Please share a **Patient ID** to look up a record.",
            }
        ]
        st.rerun()

    st.divider()
    st.header(f"🚩 Flagged Review Queue ({len(REVIEW_QUEUE)})")

    if not REVIEW_QUEUE:
        st.info("No missing entries flagged yet.")
    else:
        for ticket in reversed(REVIEW_QUEUE):
            with st.expander(f"{ticket['ticket_id']} • {ticket['patient_id']}", expanded=True):
                st.write(f"**Patient:** {ticket['patient_name']}")
                st.write(f"**Vaccine:** {ticket['vaccine_name']}")
                st.write(f"**Reported Date:** {ticket['reported_date']}")
                st.write(f"**Reason:** {ticket['reason']}")
                st.caption(f"Status: {ticket['status']}")

# ==========================================
# 3. MAIN CHAT INTERFACE
# ==========================================
st.title("💉 Vaccination Records Assistant")
st.caption("Powered by LangGraph • Synthetic Data Demo")

# Render existing messages
for msg in st.session_state.chat_history:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# Handle new user input
if user_prompt := st.chat_input("Ask about a record or report a missing vaccine..."):
    # Display user message immediately
    st.session_state.chat_history.append({"role": "user", "content": user_prompt})
    with st.chat_message("user"):
        st.markdown(user_prompt)

    # Invoke LangGraph agent with persistent thread_id
    config = {"configurable": {"thread_id": st.session_state.thread_id}}
    with st.chat_message("assistant"):
        with st.spinner("Checking records..."):
            result = app.invoke({"messages": [HumanMessage(content=user_prompt)]}, config=config)
            assistant_reply = result["messages"][-1].content
            st.markdown(assistant_reply)

    st.session_state.chat_history.append({"role": "assistant", "content": assistant_reply})
    # Rerun to immediately refresh the sidebar Review Queue if a tool was triggered
    st.rerun()

