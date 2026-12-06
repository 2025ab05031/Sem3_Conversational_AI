# UC5 – Clinic guide questions

- **Mode:** rules
- **LLM model:** none (rules mode)
- **TODAY (fixed app date):** 2026-12-03
- **Git commit:** `1fa977b7bf2eae85ab93a03df9961274c2f40eca`
- **Goal reached:** yes

## Turn 1
**User:** What should I do if a dose was missed?

**Bot:** According to the clinic guide, §1 Missed dose: Missing a dose does not mean restarting the whole schedule. Book the next available slot and the nurse will plan the catch-up doses.

- intent: `faq` · source: `rules`
- trace: nlu → guard → retrieve → grounded_answer → respond

## Turn 2
**User:** When is the desk open?

**Bot:** According to the clinic guide, §5 Immunization desk hours: The immunization desk is open Monday to Saturday, from 9:00 to 13:00. It is closed on Sundays and public holidays.

- intent: `faq` · source: `rules`
- trace: nlu → guard → retrieve → grounded_answer → respond
