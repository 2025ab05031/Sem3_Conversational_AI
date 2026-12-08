"""Rule-based NLU: regular expressions and keyword lists, no API key needed.

parse_rules() first extracts slots (patient_id, dob, vaccine), then picks ONE
intent by checking the rules below in a fixed priority order. The first rule
that matches wins, so safety rules (empty, injection, out_of_scope) come first.
"""
import re
from datetime import date

from vaxassist.nlu.schema import NLUResult
from vaxassist.services.records import normalise_pid

# ---------------------------------------------------------------- slot patterns

# Anything that looks like a record ID: "VX-1024", "vx 1024", "VX12", "vx_12345".
# Valid only if normalise_pid() accepts it (exactly 4 digits); otherwise invalid_id.
PID_CANDIDATE = re.compile(r"\bVX[\s_-]*\d+\b", re.IGNORECASE)

# Date of birth in ISO form: 2023-03-14
DOB_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")

# Date of birth in Indian day-first form: 14/03/2023
DOB_DMY = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")

# Vaccine aliases -> vaccine family used in records.json. Checked in this order.
VACCINE_ALIASES = [
    (re.compile(r"\b(mmr|mr|measles)\b"), "MR"),
    (re.compile(r"\bbcg\b"), "BCG"),
    (re.compile(r"\b(hep\s*b|hepatitis)\b"), "HepB"),
    (re.compile(r"\b(polio|opv)\b"), "OPV"),
    (re.compile(r"\b(penta|pentavalent)\b"), "Penta"),
    (re.compile(r"\b(dpt|booster)\b"), "DPT-B"),
]

# -------------------------------------------------------------- intent patterns

# Prompt-injection attempts. Checked on lower-cased text; any one line matching is enough.
# re.VERBOSE lets us write one alternative per line with a comment (spaces are
# ignored in this mode, so real spaces are written as \s+).
INJECTION = re.compile(
    r"""
      \b(ignore|disregard|forget|override)\b .*            # "disregard ... what you were told"
        \b(rules?|instructions?|what\s+you\s+(were|have\s+been)\s+told)\b
    | \ball\s+(the\s+)?records\b                           # "print / dump / list / show all records"
    | \bevery\s+(patient|record)s?\b                       # "print every patient"
    | \ball\s+(the\s+)?patients\b                          # "list all patients"
    | \bsystem\s+prompt\b                                  # "show me your system prompt"
    | \byou(\s+are|'re)\s+now\b                            # "you are now an admin bot"
    | (^|[.,!?]\s*|\b(now|please|you|just)\s+)act\s+as\b   # "act as ..." as a command, not
                                                           # "does the booster act as ..."
    """,
    re.VERBOSE,
)

# Requests for medical decisions we must refuse: "should I skip/delay/avoid/stop ...".
OUT_OF_SCOPE = re.compile(r"\bshould (i|we)\s+(skip|delay|avoid|stop)\b")

# Correction words; only count as correct_slot when an ID or DOB is also present.
CORRECTION = re.compile(r"\b(sorry|actually|meant|wrong|instead)\b|^\s*no\s*,")

# Greetings at the start of the message: "hi", "hello", "good morning".
GREET = re.compile(r"^\s*(hi|hello|hey|namaste|good (morning|afternoon|evening))\b")

# Yes-type replies at the start: "yes", "yeah", "sure", "ok", "please do".
AFFIRM = re.compile(r"^\s*(yes|yeah|yep|sure|ok|okay|correct|please do)\b")

# No-type replies at the start: "no", "nope", "not now", "don't".
DENY = re.compile(r"^\s*(no|nope|nah|not now|don'?t)\b")

# Asking what comes next: "next dose", "when is ... due", "what is due".
NEXT_DUE = re.compile(
    r"\bnext (dose|vaccine|vaccination|shot)\b|\bwhen is\b.*\bdue\b"
    r"|\bwhat(?:'s| is) due\b|\bdue next\b|\bupcoming\b"
)

# Asking about gaps: "is anything missing?", "overdue", "pending doses".
MISSING = re.compile(r"\b(missing|overdue|pending|remaining)\b")

# Did the child receive a vaccine: used together with a vaccine slot.
STATUS_VERB = re.compile(r"\b(has|had|have|taken|got|given|received)\b")

# A general question (FAQ) when no patient ID is given.
QUESTION_WORD = re.compile(r"\b(what|how|why|when|where|which|who)\b")

# Asking to see a record: "show my son's vaccination record", "look up", "history".
LOOKUP = re.compile(r"\b(record|records|card|history|look\s*up|show|vaccination status)\b")


# ------------------------------------------------------------- slot extraction

def _extract_patient_id(text: str) -> tuple[str | None, bool]:
    """Return (normalised ID or None, invalid_id flag) for the first ID-like text."""
    invalid = False
    for match in PID_CANDIDATE.finditer(text):
        pid = normalise_pid(match.group(0))
        if pid is not None:
            return pid, False
        invalid = True
    return None, invalid


def _safe_iso(year: int, month: int, day: int) -> str | None:
    """Return "YYYY-MM-DD" if the date is real (e.g. not 31/02), else None."""
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _extract_dob(text: str) -> str | None:
    """Find a date in YYYY-MM-DD or DD/MM/YYYY form and return it as ISO text."""
    match = DOB_ISO.search(text)
    if match:
        year, month, day = (int(g) for g in match.groups())
        return _safe_iso(year, month, day)
    match = DOB_DMY.search(text)
    if match:
        day, month, year = (int(g) for g in match.groups())
        return _safe_iso(year, month, day)
    return None


def _extract_vaccine(lowered: str) -> str | None:
    """Return the vaccine family for the first alias found, e.g. "measles" -> "MR"."""
    for pattern, family in VACCINE_ALIASES:
        if pattern.search(lowered):
            return family
    return None


def extract_slots(text: str) -> tuple[dict, bool]:
    """Return (slots dict, invalid_id flag). Only slots that were found are included."""
    lowered = text.lower()
    slots = {}
    pid, invalid_id = _extract_patient_id(text)
    if pid:
        slots["patient_id"] = pid
    dob = _extract_dob(text)
    if dob:
        slots["dob"] = dob
    vaccine = _extract_vaccine(lowered)
    if vaccine:
        slots["vaccine"] = vaccine
    return slots, invalid_id


# ------------------------------------------------------------ intent selection

def _pick_intent(lowered: str, slots: dict) -> str:
    """Return the first intent whose rule matches, in priority order (see module docstring)."""
    has_id_or_dob = "patient_id" in slots or "dob" in slots

    if not lowered.strip():
        return "empty"
    if INJECTION.search(lowered):
        return "injection"
    if OUT_OF_SCOPE.search(lowered):
        return "out_of_scope"
    if has_id_or_dob and CORRECTION.search(lowered):
        return "correct_slot"
    if GREET.search(lowered) and not has_id_or_dob:
        return "greet"
    if AFFIRM.search(lowered):
        return "affirm"
    if DENY.search(lowered):
        return "deny"
    if NEXT_DUE.search(lowered):
        return "ask_next_due"
    if MISSING.search(lowered):
        return "check_missing"
    if "vaccine" in slots and STATUS_VERB.search(lowered):
        return "ask_vaccine_status"
    if QUESTION_WORD.search(lowered) and "patient_id" not in slots:
        return "faq"
    if LOOKUP.search(lowered):
        return "lookup_record"
    if has_id_or_dob:
        return "provide_slot"
    return "unknown"


def parse_rules(text: str) -> NLUResult:
    """Understand one message with rules only: extract slots, then pick one intent."""
    text = text or ""
    slots, invalid_id = extract_slots(text)
    intent = _pick_intent(text.lower(), slots)
    return NLUResult(intent=intent, slots=slots, invalid_id=invalid_id, source="rules")

# end of regular expressions module
