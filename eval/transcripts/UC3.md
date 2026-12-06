# UC3 – Correct a wrong record ID

- **Mode:** llm
- **LLM model:** gemini-3.6-flash
- **TODAY (fixed app date):** 2026-12-03
- **Git commit:** `5b8d065e0f0f254f5c2e93a60b4e770c432d70e4`
- **Goal reached:** yes

## Turn 1
**User:** I need the record for VX-1042

**Bot:** What is the child's date of birth (YYYY-MM-DD)?

- intent: `lookup_record` · source: `llm`
- trace: nlu → guard → verify → ask_slot → respond

## Turn 2
**User:** 2023-03-14

**Bot:** That date of birth doesn't match record VX-1042. (Attempt 1 of 3)

- intent: `provide_slot` · source: `llm`
- trace: nlu → guard → verify → error_reply → respond

## Turn 3
**User:** Sorry, I meant VX-1024

**Bot:** Updated the record ID to VX-1024. Record VX-1024 for Aarav M. (DOB 2023-03-14): 7 doses recorded. The full list is in the table.

- intent: `correct_slot` · source: `llm`
- trace: nlu → guard → correct_slot → reset_dependent_slots → verify → records → respond
