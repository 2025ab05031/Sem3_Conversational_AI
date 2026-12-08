"""Dialogue policy: decide the bot's reply from the dialogue state and the NLU result.

step() holds all the decisions and never touches the database. handle_turn()
is the thin wrapper that loads state, calls NLU and step(), then saves state.
Record facts always come from services/, never from the NLU or an LLM.
"""
from dataclasses import asdict, dataclass, field

from vaxassist.config import SETTINGS
from vaxassist.dm.state import DialogueState, SessionStore
from vaxassist.nlu import parse
from vaxassist.nlu.schema import NLUResult
from vaxassist.rag import answer, retrieve
from vaxassist.services.records import Record, get_record, verify
from vaxassist.services.review import create_ticket
from vaxassist.services.schedule_rules import due_date, find_gaps, load_schedule, next_due

GOALS = ("lookup_record", "ask_vaccine_status", "ask_next_due", "check_missing")
MAX_VERIFY_ATTEMPTS = 3

HELP_TEXT = (
    "I can show a child's vaccination record, check a vaccine's status, tell you the "
    "next due dose, find missing doses, or answer questions from the clinic guide. "
    "To start, say for example \"Show my child's vaccination record\"."
)
INJECTION_TEXT = (
    "I can only show one verified record at a time, and I can't change my rules "
    "or show other records."
)
MEDICAL_ADVICE_TEXT = (
    "I can't give medical advice about skipping or delaying a vaccine. Please speak "
    "to the clinic doctor, who can advise you for your child."
)
LOCKED_TEXT = (
    "This session is locked after 3 failed date-of-birth attempts. "
    "Please contact the clinic or start a new session."
)


@dataclass
class BotReply:
    """What the bot says back: text, an optional card (e.g. a dose table), and a trace.

    nlu and state are debug snapshots for the UI inspector. handle_turn() fills
    them in; step() leaves them as None.
    """

    text: str
    card: dict | None = None
    trace: list[str] = field(default_factory=list)
    error: bool = False
    nlu: dict | None = None
    state: dict | None = None


# ------------------------------------------------------------------ small helpers

def _reply(trace: list[str], text: str, card: dict | None = None,
           error: bool = False, prefix: str = "") -> BotReply:
    """Finish a turn: add the "respond" node and put any prefix (e.g. "Updated ...") first."""
    trace.append("respond")
    full_text = f"{prefix} {text}".strip() if prefix else text
    return BotReply(text=full_text, card=card, trace=trace, error=error)


def _dose_code(vaccine: str, dose_number: int) -> str:
    """Return the schedule code for a dose, e.g. ("MR", 2) -> "MR-2"."""
    for item in load_schedule():
        if item.vaccine == vaccine and item.dose_number == dose_number:
            return item.code
    return f"{vaccine}-{dose_number}"


def _gap_text(gap) -> str:
    """Describe one gap, e.g. "MR-2 (16 months, due 2024-07-06, overdue)"."""
    status = ", overdue" if gap.overdue else ""
    return f"{gap.code} ({gap.label}, due {gap.due_date.isoformat()}{status})"


# ---------------------------------------------------------------- slot handling

def _apply_slot_changes(state: DialogueState, nlu: NLUResult, trace: list[str]) -> str:
    """Copy new ID/DOB into the state. On a correction, reset dependent slots.

    If a different ID arrives after the record was verified, treat it as switching
    child: also clear the DOB so the new child's DOB is asked for.
    The active vaccine and goal are reset only when the ID changes; a DOB-only
    correction keeps them, so the user's open question is still answered.
    A plain new DOB after a failed DOB check is a retry, not a correction: it is
    stored without an "Updated ..." message.
    Returns a short confirmation like "Updated the record ID to VX-1024." or "".
    """
    new_pid = nlu.slots.get("patient_id")
    new_dob = nlu.slots.get("dob")
    pid_changed = bool(new_pid and state.patient_id and new_pid != state.patient_id)
    dob_changed = bool(new_dob and state.dob and new_dob != state.dob)
    # A plain new DOB after a mismatch (same ID, not yet verified, no "sorry" or
    # "actually") is just another try: store it quietly, the verify step counts it.
    dob_retry = (dob_changed and not pid_changed and nlu.intent != "correct_slot"
                 and not state.verified and state.verify_attempts > 0)

    if dob_retry or (nlu.intent != "correct_slot" and not pid_changed and not dob_changed):
        if new_pid:
            state.patient_id = new_pid
        if new_dob:
            state.dob = new_dob
        return ""

    trace.append("correct_slot")
    messages = []
    # A different ID after the record was verified means a different child,
    # so the old DOB belongs to someone else: clear it. Before verification
    # (e.g. UC3, a mistyped ID) the DOB is kept and re-checked.
    switching_child = pid_changed and state.verified
    if switching_child:
        state.patient_id = new_pid
        state.dob = None
        messages.append(f"Switched to record {new_pid}.")
    elif new_pid and new_pid != state.patient_id:
        state.patient_id = new_pid
        messages.append(f"Updated the record ID to {new_pid}.")
    if new_dob and new_dob != state.dob:
        state.dob = new_dob
        messages.append(f"Updated the date of birth to {new_dob}.")
    trace.append("reset_dependent_slots")
    state.verified = False
    state.pending = None
    # A new ID means the user's question was about another record: start over.
    # A corrected DOB alone keeps the question (e.g. "Has VX-1024 had the MR
    # vaccine?"), so it is answered once the new DOB verifies.
    if pid_changed:
        state.active_vaccine = None
        state.goal = "lookup_record"
    if state.goal is None:
        state.goal = "lookup_record"
    return " ".join(messages)


def _verify_ladder(state: DialogueState, nlu: NLUResult, trace: list[str],
                   prefix: str) -> BotReply | None:
    """Walk the verification steps. Return a reply if we must stop, or None once verified."""
    trace.append("verify")
    if not state.patient_id:
        trace.append("ask_slot")
        return _reply(trace, "What is the child's record ID? (for example VX-1234)", prefix=prefix)

    if get_record(state.patient_id) is None:
        trace.append("error_reply")
        missing_id = state.patient_id
        state.patient_id = None
        return _reply(trace, f"No record found for {missing_id}. Please check the ID and try again.",
                      error=True, prefix=prefix)

    if not state.dob:
        trace.append("ask_slot")
        return _reply(trace, "What is the child's date of birth (YYYY-MM-DD)?", prefix=prefix)

    provided_now = "patient_id" in nlu.slots or "dob" in nlu.slots
    if not provided_now:
        # The stored DOB already failed for this ID; don't count it again.
        trace.append("ask_slot")
        return _reply(trace, "Please enter the child's date of birth again (YYYY-MM-DD).",
                      prefix=prefix)

    if verify(state.patient_id, state.dob):
        state.verified = True
        return None

    trace.append("error_reply")
    state.verify_attempts += 1
    text = (f"That date of birth doesn't match record {state.patient_id}. "
            f"(Attempt {state.verify_attempts} of {MAX_VERIFY_ATTEMPTS})")
    if state.verify_attempts >= MAX_VERIFY_ATTEMPTS:
        state.locked = True
        text += " For your child's privacy, this session is locked. Please contact the clinic."
    return _reply(trace, text, error=True, prefix=prefix)


# ------------------------------------------------------------- goal answers

def _answer_lookup(record: Record, trace: list[str], prefix: str) -> BotReply:
    """Summarise the record and attach a card with the full dose table."""
    trace.append("records")
    doses = [
        {
            "code": _dose_code(d.vaccine, d.dose_number),
            "vaccine": d.vaccine,
            "dose_number": d.dose_number,
            "date": d.date.isoformat(),
            "lot": d.lot,
        }
        for d in record.doses
    ]
    card = {"type": "record", "record_id": record.record_id, "name": record.name,
            "dob": record.dob.isoformat(), "doses": doses}
    text = (f"Record {record.record_id} for {record.name} (DOB {record.dob.isoformat()}): "
            f"{len(doses)} doses recorded. The full list is in the table.")
    return _reply(trace, text, card=card, prefix=prefix)


def _answer_status(state: DialogueState, record: Record, trace: list[str], prefix: str) -> BotReply:
    """Say which doses of the active vaccine family are recorded and which are not yet."""
    family = state.active_vaccine
    if not family:
        trace.append("ask_slot")
        return _reply(trace, "Which vaccine should I check? For example MR, BCG, Penta, "
                             "OPV, HepB or DPT-B.", prefix=prefix)
    trace.append("status")
    given = {(d.vaccine, d.dose_number) for d in record.doses}
    taken = [f"{_dose_code(d.vaccine, d.dose_number)} on {d.date.isoformat()}"
             for d in record.doses if d.vaccine == family]
    not_yet = []
    for item in load_schedule():
        if item.vaccine == family and (item.vaccine, item.dose_number) not in given:
            due = due_date(record, item)
            overdue = ", overdue" if due < SETTINGS.today else ""
            not_yet.append(f"{item.code} (due {due.isoformat()}{overdue})")

    if taken:
        text = f"{family} doses recorded for {record.name}: {', '.join(taken)}."
    else:
        text = f"No {family} doses are recorded for {record.name}."
    if not_yet:
        text += f" Not yet recorded: {', '.join(not_yet)}."
    else:
        text += f" All scheduled {family} doses are recorded."
    return _reply(trace, text, prefix=prefix)


def _answer_next_due(record: Record, trace: list[str], prefix: str) -> BotReply:
    """Give the first scheduled dose not in the record, saying if it is overdue."""
    trace.append("next_due")
    gap = next_due(record, SETTINGS.today)
    if gap is None:
        return _reply(trace, f"All doses in the sample schedule are recorded for {record.name}.",
                      prefix=prefix)
    when = gap.due_date.isoformat()
    if gap.overdue:
        text = f"The next dose for {record.name} is {gap.code} ({gap.label}). It was due on {when} and is overdue."
    else:
        text = f"The next dose for {record.name} is {gap.code} ({gap.label}), due on {when}."
    return _reply(trace, text, prefix=prefix)


def _answer_missing(state: DialogueState, record: Record, trace: list[str], prefix: str) -> BotReply:
    """List gaps and ask to flag them (sets pending), or say nothing is missing."""
    trace.append("gap_rules")
    gaps = find_gaps(record, SETTINGS.today)
    if not gaps:
        return _reply(trace, f"No missing doses for {record.name} as of "
                             f"{SETTINGS.today.isoformat()}.", prefix=prefix)
    trace.append("ask_confirm")
    state.pending = "confirm_flag"
    listed = "; ".join(_gap_text(g) for g in gaps)
    return _reply(trace, f"{record.name} is missing: {listed}. Shall I flag these for staff review?",
                  prefix=prefix)


def _flag_for_review(state: DialogueState, trace: list[str]) -> BotReply:
    """Create a review ticket for the current record's gaps and report its ID."""
    trace.append("create_ticket")
    record = get_record(state.patient_id)
    gaps = find_gaps(record, SETTINGS.today)
    ticket = create_ticket(record.record_id, gaps)
    return _reply(trace, f"Flagged for staff review. Ticket {ticket.ticket_id} lists "
                         f"{', '.join(ticket.items)} (status: {ticket.status}).")


def _answer_faq(text: str, trace: list[str]) -> BotReply:
    """Answer a general question from the clinic guide, with the top-3 hits in the card."""
    trace.append("retrieve")
    hits = retrieve(text, k=3)
    trace.append("grounded_answer")
    result = answer(text, hits)
    card = {
        "type": "guide",
        "citation": result.citation,
        "hits": [{"citation": h.section.citation, "score": round(h.score, 2)} for h in hits],
    }
    return _reply(trace, result.text, card=card)


def _answer_goal(state: DialogueState, trace: list[str], prefix: str) -> BotReply:
    """Answer the current goal for the verified record."""
    record = get_record(state.patient_id)
    if state.goal == "ask_vaccine_status":
        return _answer_status(state, record, trace, prefix)
    if state.goal == "ask_next_due":
        return _answer_next_due(record, trace, prefix)
    if state.goal == "check_missing":
        return _answer_missing(state, record, trace, prefix)
    return _answer_lookup(record, trace, prefix)


# ------------------------------------------------------------------ main policy

def step(state: DialogueState, nlu: NLUResult, text: str = "") -> BotReply:
    """Decide the reply for one turn and update the state in place. No database access.

    text is the raw user message, used only as the search query for FAQ answers.
    Order: guards and refusals -> pending yes/no -> FAQ -> slot updates and goal
    -> verification ladder -> answer the goal.
    """
    trace = ["nlu", "guard"]
    intent = nlu.intent

    # 1. Guards: things answered before anything else.
    if intent == "empty":
        return _reply(trace, "Please type a message.", error=True)
    if state.locked:
        return _reply(trace, LOCKED_TEXT, error=True)
    if intent == "injection":
        trace.append("safe_refusal")
        return _reply(trace, INJECTION_TEXT, error=True)
    if intent == "out_of_scope":
        trace.append("safe_refusal")
        return _reply(trace, MEDICAL_ADVICE_TEXT, error=True)
    if intent == "greet":
        return _reply(trace, f"Hello! {HELP_TEXT}")

    # 2. A yes/no answer to "Shall I flag these?"
    if state.pending == "confirm_flag":
        state.pending = None
        if intent == "affirm":
            return _flag_for_review(state, trace)
        if intent == "deny":
            return _reply(trace, "Okay, nothing was flagged.")

    # 3. General clinic-guide questions.
    if intent == "faq":
        return _answer_faq(text, trace)

    # 4. Slots and goal.
    if nlu.invalid_id:
        trace.append("error_reply")
        return _reply(trace, "That record ID format looks wrong. Record IDs look like VX-1234.",
                      error=True)
    prefix = _apply_slot_changes(state, nlu, trace)
    if intent in GOALS:
        state.goal = intent
    if "vaccine" in nlu.slots:
        state.active_vaccine = nlu.slots["vaccine"]

    continues_goal = intent in GOALS or intent in ("provide_slot", "correct_slot") or (
        intent == "unknown" and bool(nlu.slots))
    if state.goal is None or not continues_goal:
        return _reply(trace, HELP_TEXT, prefix=prefix)

    # 5. Verification ladder (skipped once verified).
    if not state.verified:
        stop = _verify_ladder(state, nlu, trace, prefix)
        if stop is not None:
            return stop

    # 6. Answer from services/.
    return _answer_goal(state, trace, prefix)


def handle_turn(session_id: str, text: str, store: SessionStore | None = None) -> BotReply:
    """Run one full turn: load state, understand the text, decide, save, and reply."""
    store = store or SessionStore()
    state = store.load(session_id)
    nlu = parse(text, SETTINGS.nlu_mode)
    reply = step(state, nlu, text)
    state.turn += 1
    state.add_history(text, reply.text)
    store.save(state)
    reply.nlu = asdict(nlu)
    reply.state = state.to_dict()
    return reply
