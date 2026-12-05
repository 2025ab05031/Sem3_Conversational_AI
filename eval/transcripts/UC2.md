# UC2 – Follow-up questions (after verifying)

- **Mode:** rules
- **LLM model:** none (rules mode)
- **TODAY (fixed app date):** 2026-12-03
- **Git commit:** `1fa977b7bf2eae85ab93a03df9961274c2f40eca`
- **Goal reached:** yes

## Turn 1
**User:** Show my son's vaccination record

**Bot:** What is the child's record ID? (for example VX-1234)

- intent: `lookup_record` · source: `rules`
- trace: nlu → guard → verify → ask_slot → respond

## Turn 2
**User:** VX-1024

**Bot:** What is the child's date of birth (YYYY-MM-DD)?

- intent: `provide_slot` · source: `rules`
- trace: nlu → guard → verify → ask_slot → respond

## Turn 3
**User:** 2023-03-14

**Bot:** Record VX-1024 for Aarav M. (DOB 2023-03-14): 7 doses recorded. The full list is in the table.

- intent: `provide_slot` · source: `rules`
- trace: nlu → guard → verify → records → respond

## Turn 4
**User:** Has he had the MR vaccine?

**Bot:** MR doses recorded for Aarav M.: MR-1 on 2023-12-09. Not yet recorded: MR-2 (due 2024-07-06, overdue).

- intent: `ask_vaccine_status` · source: `rules`
- trace: nlu → guard → status → respond

## Turn 5
**User:** When is the next dose due?

**Bot:** The next dose for Aarav M. is MR-2 (16 months). It was due on 2024-07-06 and is overdue.

- intent: `ask_next_due` · source: `rules`
- trace: nlu → guard → next_due → respond
