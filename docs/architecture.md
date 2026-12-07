# VaxAssist – architecture

Group 7, Conversational AI (S1-26_AIMLCZG521), Assignment 1, Project #7: Vaccination Records Assistant.
Everything below is taken from the code on `main` (`vaxassist/`). Synthetic data only; not medical advice.

## 1. Pipeline (one user turn)

```mermaid
flowchart TD
    UI["Streamlit UI<br/>app/ui_streamlit.py<br/>send()"] -->|"POST /chat {session_id, text}"| API["FastAPI<br/>app/api.py<br/>chat()"]
    API --> HT["dm.handle_turn(session_id, text, store)<br/>dm/policy.py"]
    HT --> LOAD["SessionStore.load(session_id)<br/>dm/state.py · SQLite state.sqlite"]
    LOAD --> NLU

    subgraph NLU["nlu.parse(text, mode) · nlu/__init__.py"]
        R["1. parse_rules(text)<br/>rule_parser.py (always first)"] --> SAFE{"intent in<br/>empty / injection /<br/>out_of_scope<br/>or mode = rules?"}
        SAFE -->|"yes"| RULES_OUT["return rules result<br/>source = rules"]
        SAFE -->|"no (llm mode)"| LLM["2. llm_parser.parse_llm(text)<br/>Gemini gemini-3.6-flash<br/>JSON schema, temperature 0,<br/>hard deadline LLM_TIMEOUT_S"]
        LLM -->|"valid JSON + intent<br/>(slots checked against text)"| LLM_OUT["return LLM result<br/>source = llm"]
        LLM -->|"any error / 429 /<br/>timeout / bad output"| FB_OUT["return rules result<br/>source = rules-fallback"]
    end

    NLU --> STEP

    subgraph STEP["step(state, nlu, text) · dm/policy.py (no DB access)"]
        G["1. Guards: empty → 'Please type a message' ·<br/>locked → LOCKED_TEXT · injection / out_of_scope → safe refusal ·<br/>greet → help"]
        G --> P["2. pending == confirm_flag?<br/>affirm → create_ticket · deny → nothing flagged"]
        P --> F["3. intent == faq → rag.retrieve(text, k=3)<br/>→ rag.answer() with § citation (BM25)"]
        F --> S["4. invalid_id → format error ·<br/>_apply_slot_changes(): copy ID/DOB,<br/>on correction reset dependent slots ·<br/>set goal / active_vaccine"]
        S --> V["5. _verify_ladder(): ask ID → get_record (not found?) →<br/>ask DOB → verify(pid, dob) → attempt n of 3 → lock"]
        V --> A["6. _answer_goal() via services/:<br/>lookup → record card · status → doses of one family ·<br/>next_due() · find_gaps() → ask to flag"]
    end

    STEP --> SAVE["state.turn += 1 · add_history()<br/>SessionStore.save(state)"]
    SAVE --> RESP["BotReply(text, card, trace, error, nlu, state)<br/>→ ChatResponse + latency_ms"]
    RESP -->|"JSON"| SHOW["UI renders reply, card,<br/>trace and state inspector"]

    SVC[("services/<br/>records.json · schedule.json · tickets.json")] -.-> V
    SVC -.-> A
    RAG[("rag/<br/>vaccine_guide.md · BM25 index")] -.-> F
```

A rendered copy is in `docs/architecture.png` (made with `npx @mermaid-js/mermaid-cli`).

## 2. Module interfaces (exact public signatures from the code)

| Module (owner) | Public function / class | Signature | What it does |
|---|---|---|---|
| `vaxassist/config.py` (M1) | `load_settings` | `load_settings() -> Settings` | Reads `.env` / environment once; falls back to `rules` mode if no usable Gemini key. Exposed as `SETTINGS`. |
| `vaxassist/app/api.py` (M1) | `chat` | `POST /chat`: `chat(request: ChatRequest, store: SessionStore = Depends(get_store)) -> ChatResponse` | One dialogue turn; adds `latency_ms`. |
| | `health` | `GET /health`: `health() -> HealthResponse` | `status`, `nlu_mode`, `model`. |
| | `tickets` | `GET /tickets`: `tickets() -> list[TicketOut]` | All review tickets, oldest first. |
| | `get_store` | `get_store() -> SessionStore` | FastAPI dependency; tests override it with a temp DB. |
| `vaxassist/dm/policy.py` (M1) | `handle_turn` | `handle_turn(session_id: str, text: str, store: SessionStore \| None = None) -> BotReply` | Load state → `nlu.parse` → `step` → save state. The only DM entry point the app calls. |
| | `step` | `step(state: DialogueState, nlu: NLUResult, text: str = "") -> BotReply` | All dialogue decisions; mutates `state`; no database access. |
| | `BotReply` | `BotReply(text: str, card: dict \| None = None, trace: list[str] = [], error: bool = False, nlu: dict \| None = None, state: dict \| None = None)` | Reply text, optional card (record table / guide hits), node trace, debug snapshots. |
| `vaxassist/dm/state.py` (M1) | `DialogueState` | see section 3 | Per-session memory. `to_dict() -> dict`, `from_dict(data: dict) -> DialogueState`, `add_history(user_text: str, bot_text: str) -> None`. |
| | `SessionStore` | `SessionStore(db_path: Path \| None = None)`; `load(session_id: str) -> DialogueState`; `save(state: DialogueState) -> None` | One SQLite row per session (`sessions(session_id, state_json, updated_at)`). |
| `vaxassist/nlu/__init__.py` (M2) | `parse` | `parse(text: str, mode: str) -> NLUResult` | Rules first; safety intents final; Gemini in `llm` mode; `rules-fallback` on any LLM failure. |
| `vaxassist/nlu/schema.py` (M2) | `NLUResult` | `NLUResult(intent: str, slots: dict = {}, invalid_id: bool = False, source: str = "rules")` | Shared NLU output. |
| `vaxassist/nlu/rule_parser.py` (M2) | `parse_rules` | `parse_rules(text: str) -> NLUResult` | Regex slot extraction + priority-ordered intent rules. |
| | `extract_slots` | `extract_slots(text: str) -> tuple[dict, bool]` | `patient_id`, `dob` (ISO or DD/MM/YYYY), `vaccine`; plus `invalid_id`. |
| `vaxassist/nlu/llm_parser.py` (M2) | `parse_llm` | `parse_llm(text: str, client=None) -> NLUResult` | One Gemini call (structured JSON, temperature 0) under `call_with_deadline`; raises on any problem. |
| | `validate_output` | `validate_output(data, text: str) -> NLUResult` | Rejects unknown intents; drops slots whose digits/year are not in the user text (anti-hallucination). |
| | `call_with_deadline` | `call_with_deadline(func, timeout_s: float)` | Hard timeout in a worker thread. |
| | `get_client` / `build_config` / `describe_error` | `get_client() -> genai.Client`; `build_config() -> types.GenerateContentConfig`; `describe_error(exc: Exception) -> str` | Client with no retries; generation config; key-free error line for logs. |
| `vaxassist/services/records.py` (M3) | `get_record` | `get_record(pid: str, path: Path = RECORDS_FILE) -> Record \| None` | Look up a synthetic record by ID. |
| | `verify` | `verify(pid: str, dob: str \| date, path: Path = RECORDS_FILE) -> bool` | ID + DOB match. |
| | `normalise_pid` / `load_records` | `normalise_pid(pid: str) -> str \| None`; `load_records(path: Path = RECORDS_FILE) -> dict[str, Record]` | `"vx 1024"` → `"VX-1024"`; load `records.json`. |
| `vaxassist/services/schedule_rules.py` (M3) | `find_gaps` | `find_gaps(record: Record, today: date) -> list[Gap]` | Scheduled doses already due but not recorded. |
| | `next_due` | `next_due(record: Record, today: date) -> Gap \| None` | First scheduled dose not in the record. |
| | `load_schedule` / `due_date` | `load_schedule(path: Path = SCHEDULE_FILE) -> list[ScheduleItem]`; `due_date(record: Record, item: ScheduleItem) -> date` | Sample schedule; DOB + due age. |
| `vaxassist/services/review.py` (M3) | `create_ticket` | `create_ticket(pid: str, gaps: list[Gap], path: Path = TICKETS_FILE) -> Ticket` | Mock "pending review" ticket (`RV-<year>-<nnnn>`); `ValueError` if no gaps. |
| | `list_tickets` | `list_tickets(path: Path = TICKETS_FILE) -> list[Ticket]` | All tickets from `data/tickets.json`. |
| `vaxassist/rag/__init__.py` (M4) | `retrieve` | `retrieve(query: str, k: int = 3) -> list[Hit]` | BM25 top-k guide sections. |
| | `answer` | `answer(query: str, hits: list[Hit]) -> Answer` | Quotes the top section with its `§` citation if score ≥ `MIN_SCORE` (1.5), else "not found". No generation. |
| `vaxassist/rag/index.py` (M4) | `get_index` / `load_sections` / `tokenize` | `get_index() -> GuideIndex`; `load_sections(path: Path = GUIDE_FILE) -> list[Section]`; `tokenize(text: str) -> list[str]` | Cached `BM25Okapi` index over the 6 guide sections. |
| `vaxassist/app/ui_streamlit.py` (M4) | `send` / `main` | `send(text: str) -> None`; `main() -> None` | Chat UI; posts to `/chat`, shows cards, trace and state inspector. |

Data classes returned by services: `Record(record_id, name, dob, doses)`, `Dose(vaccine, dose_number, date, lot)`,
`Gap(code, vaccine, dose_number, label, due_date, overdue)`, `Ticket(ticket_id, patient_id, items, created_on, status)`,
`Hit(section, score)`, `Answer(text, citation)`.

Note: `handle_turn` has one extra optional argument (`store`) compared with the CLAUDE.md interface
`dm.handle_turn(session_id, text)`; it defaults to the real SQLite store, so the agreed call still works.
`BotReply` also carries `error`, `nlu` and `state` for the UI inspector.

## 3. DialogueState fields (`vaxassist/dm/state.py`)

| Field | Type (default) | Meaning |
|---|---|---|
| `session_id` | `str` | Key of the SQLite row; one conversation. |
| `patient_id` | `str \| None` (`None`) | Record ID slot (`VX-` + 4 digits), cleared if the record is not found. |
| `dob` | `str \| None` (`None`) | Date-of-birth slot as `YYYY-MM-DD`; cleared when the user switches child. |
| `verified` | `bool` (`False`) | True once `verify(patient_id, dob)` succeeded; reset by any correction. |
| `goal` | `str \| None` (`None`) | What the user wants: `lookup_record`, `ask_vaccine_status`, `ask_next_due` or `check_missing`. |
| `active_vaccine` | `str \| None` (`None`) | Vaccine family for status questions (MR, BCG, HepB, OPV, Penta, DPT-B); reset on correction. |
| `pending` | `str \| None` (`None`) | Yes/no question the bot is waiting on; only `"confirm_flag"` (flag gaps for review). |
| `verify_attempts` | `int` (`0`) | Failed DOB checks so far. |
| `locked` | `bool` (`False`) | True after 3 failed DOB checks; every later turn gets `LOCKED_TEXT`. |
| `turn` | `int` (`0`) | Number of turns handled in this session. |
| `history` | `list[dict]` (`[]`) | Last 6 `{user, bot}` turns (`MAX_HISTORY = 6`); for the inspector, not used in decisions. |

## 4. Data flow

The Streamlit UI sends each message with a per-browser `session_id` to `POST /chat`; it never imports the
dialogue manager. `chat()` calls `dm.handle_turn`, which loads the session's `DialogueState` from SQLite
(a fresh state if the session is new) and calls `nlu.parse`. The rule parser always runs first; empty,
injection and medical-advice (`out_of_scope`) messages are decided by rules only and never reach the LLM. In
`llm` mode other messages go to Gemini (`gemini-3.6-flash`, temperature 0, JSON schema output, hard deadline
`LLM_TIMEOUT_S` = 6 s); the answer is validated and any slot whose digits or year do not occur in the user's
text is dropped, and on any failure the rules result is used (`source = rules-fallback`). The NLU only labels
the message: `step()` then applies the policy in a fixed order (guards → pending yes/no → FAQ → slot updates
and corrections → verification ladder → answer) and every record fact (doses, gaps, next due date, ticket ID)
comes from `services/` reading `data/records.json` and `data/schedule.json` with the fixed date
`SETTINGS.today`; guide answers are quoted verbatim from `data/vaccine_guide.md` by BM25 with a section
citation. The updated state (turn count, last 6 turns) is saved back to SQLite, review tickets go to
`data/tickets.json`, and the API returns the reply text, an optional card, the node trace, the NLU result, the
state snapshot and the measured latency, which the UI renders in the chat and in its inspector panel.
