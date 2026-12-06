---
title: VaxAssist
emoji: 💉
colorFrom: blue
colorTo: green
sdk: gradio
sdk_version: 6.33.0
app_file: app.py
python_version: 3.12.12
pinned: false
short_description: Multi-turn vaccination records assistant (synthetic data)
---

# VaxAssist: Vaccination Records Assistant

Student project (Conversational AI, S1-26_AIMLCZG521, Group 7). A multi-turn assistant that
verifies a synthetic child record by record ID and date of birth, answers follow-up questions
(vaccine status, next due dose), applies corrections, flags missing or overdue doses for a mock
staff review, and answers clinic-guide questions with a section citation.

- **Try it:** record `VX-1024` with DOB `2023-03-14`, `VX-1042` / `2021-08-02`, or `VX-2210` / `2026-08-20`.
- **How it works:** a plain-Python dialogue manager; rule-based NLU with Google Gemini as an optional
  second parser (`NLU_MODE=llm`); record facts always come from the synthetic data, never from the LLM;
  BM25 retrieval over a mock clinic guide.
- **Settings** (Space variables): `NLU_MODE`, `LLM_PROVIDER`, `LLM_MODEL`, `LLM_TEMPERATURE`, `TODAY`;
  secret: `GEMINI_API_KEY`. Without a key the app runs in rules mode.
- Session state and review tickets are kept in `/tmp` and are lost when the Space restarts.

Synthetic data for a student project. Not medical advice.
