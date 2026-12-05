# UC1 – Look up a record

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
