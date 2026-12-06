# UC4 – Missing doses and review ticket

- **Mode:** llm
- **LLM model:** gemini-3.6-flash
- **TODAY (fixed app date):** 2026-12-03
- **Git commit:** `5b8d065e0f0f254f5c2e93a60b4e770c432d70e4`
- **Goal reached:** yes

## Turn 1
**User:** Is anything missing?

**Bot:** What is the child's record ID? (for example VX-1234)

- intent: `check_missing` · source: `llm`
- trace: nlu → guard → verify → ask_slot → respond

## Turn 2
**User:** VX-1024

**Bot:** What is the child's date of birth (YYYY-MM-DD)?

- intent: `provide_slot` · source: `llm`
- trace: nlu → guard → verify → ask_slot → respond

## Turn 3
**User:** 2023-03-14

**Bot:** Aarav M. is missing: MR-2 (16 months, due 2024-07-06, overdue); DPT-B1 (16 months, due 2024-07-06, overdue). Shall I flag these for staff review?

- intent: `provide_slot` · source: `llm`
- trace: nlu → guard → verify → gap_rules → ask_confirm → respond

## Turn 4
**User:** Yes, please flag it

**Bot:** Flagged for staff review. Ticket RV-2026-0001 lists MR-2, DPT-B1 (status: pending review).

- intent: `affirm` · source: `llm`
- trace: nlu → guard → create_ticket → respond
