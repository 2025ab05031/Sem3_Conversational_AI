# Iteration 0 – LangGraph prototype (archived)

First prototype (LangGraph + OpenAI) by a team member, kept as design history.
It has its own pytest suite (8 tests, which call the OpenAI API) and an ID gate
before showing a record, a FastAPI wrapper and a Streamlit UI.

It was replaced by an explicit plain-Python state machine (`vaxassist/`) because:
- the "verification" checks only that the patient ID exists; the date of birth is never compared with the record;
- there is no correction handling (a new ID simply overwrites the old one; no slot reset or re-verification);
- there is no rules mode: `ChatOpenAI` is created at import time, so nothing runs without an OpenAI API key;
- our project rules (CLAUDE.md) say plain Python, no agent frameworks such as LangGraph.

The group documents that were in `Documents/` (D1–D5, AI_Disclosure) and the
assignment PDF were moved to `docs/`. Files here are unchanged; their history
is kept (`git log --follow archive/iteration0_langgraph/<file>`).
