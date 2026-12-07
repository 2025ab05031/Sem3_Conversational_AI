# Development rules used with the AI coding assistant

Group 7, Conversational AI (S1-26_AIMLCZG521), Assignment 1, Project #7: Vaccination Records Assistant.
Deadline 11 Dec 2026. Every member must be able to explain and re-run every line they commit.

## What we are building
A multi-turn assistant that:
1. verifies a synthetic child record by record ID (`VX-` + 4 digits) and date of birth,
2. answers follow-up questions using context (vaccine status, next due dose),
3. applies user corrections (wrong ID or DOB → update slot, reset dependent slots, re-verify),
4. flags missing/overdue doses against a sample schedule and creates a mock review ticket,
5. answers questions from a mock clinic guide (BM25) with a section citation.
Errors: invalid ID, record not found, DOB mismatch (lock after 3), medical-advice refusal,
prompt-injection refusal, empty input. Synthetic data only. No medical advice.

## Hard rules
- Plain Python. Do NOT use LangChain, LangGraph or any agent framework.
- LLM only in `vaxassist/nlu/llm_parser.py`: Google Gemini API (google-genai SDK) via nlu/llm_parser.py, structured output, temperature 0.
  Record facts never come from the LLM; they come from `services/`.
- The app must run with `NLU_MODE=rules` and no API key.
- Read settings only via `vaxassist/config.py` (`SETTINGS`). Use `SETTINGS.today`, never `date.today()`.
- Work one block at a time. Touch only the files of the current block.
- Never write or commit code in another member's module (see owners below).
  Exception: on branch `prashant-demo` only (M1's reference demo for the team meeting),
  all blocks may be built, including other members' modules, and committed as M1.
  In the final project each member rewrites or extends their own module on their own
  branch and merges it through a PR.
- Every new function gets a docstring and at least one pytest test. Run `pytest -q` before finishing.
- Keep code simple: standard library first, small functions, type hints, no clever one-liners.
- After each change, explain in plain words what changed and why, so the owner can explain it in a viva.
- Never put keys, real names or real patient data in code, tests, logs or commits.
- Do not add Co-Authored-By or AI attribution lines to commit messages.

## Owners
| Path | Owner |
|---|---|
| `vaxassist/config.py`, `vaxassist/dm/`, `vaxassist/app/api.py`, `eval/` | M1 (Prashant) |
| `vaxassist/nlu/` | M2 |
| `vaxassist/services/`, `data/records.json`, `data/schedule.json`, `data/generate_synthetic.py` | M3 |
| `vaxassist/rag/`, `data/vaccine_guide.md`, `vaxassist/app/ui_streamlit.py` | M4 |

## Interfaces (keep these signatures)
- `nlu.parse(text: str, mode: str) -> NLUResult(intent, slots: dict, invalid_id: bool, source: str)`
- `services.records.get_record(pid) -> Record | None`, `verify(pid, dob) -> bool`
- `services.schedule_rules.find_gaps(record, today) -> list[Gap]`, `next_due(record, today) -> Gap | None`
- `services.review.create_ticket(pid, gaps) -> Ticket`
- `rag.retrieve(query, k=3) -> list[Hit]`, `rag.answer(query, hits) -> Answer(text, citation)`
- `dm.handle_turn(session_id, text) -> BotReply(text, card, trace)`

## Intents
lookup_record, ask_vaccine_status, ask_next_due, check_missing, correct_slot, provide_slot,
affirm, deny, faq, greet, out_of_scope, injection, empty, unknown.
