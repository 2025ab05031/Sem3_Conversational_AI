"""Scripted dialogues for UC1-UC5 and extra correction cases, run end to end through dm.handle_turn.

Each dialogue has the user's messages and an outcome check. The check looks only
at what the system did (reply cards, trace, final state, tickets written), never
at the exact wording, so small text changes don't break the evaluation.

isolated_env() gives every run its own temporary SQLite file and tickets file,
and sets the NLU mode, without changing any code in vaxassist/.
"""
import time
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Callable

from vaxassist.dm import handle_turn, policy
from vaxassist.dm.state import SessionStore
from vaxassist.services import review


@dataclass(frozen=True)
class Dialogue:
    """One scripted conversation and the check that says whether it reached its goal."""

    name: str
    title: str
    messages: list[str]
    check: Callable[[list[dict], list[dict]], bool]   # (turns so far, tickets) -> goal reached?


# ------------------------------------------------------------- outcome checks

def _last_record_card(turns: list[dict], record_id: str) -> bool:
    """True if the last reply shows the record card for record_id and the state is verified."""
    last = turns[-1]
    card = last["card"] or {}
    return (card.get("type") == "record" and card.get("record_id") == record_id
            and last["state"].get("verified") is True)


def _uc2_check(turns: list[dict], tickets: list[dict]) -> bool:
    """MR status answered with MR-1, then the next due dose answered as MR-2."""
    status_turns = [i for i, t in enumerate(turns) if "status" in t["trace"] and "MR-1" in t["bot"]]
    next_turns = [i for i, t in enumerate(turns) if "next_due" in t["trace"] and "MR-2" in t["bot"]]
    return bool(status_turns and next_turns and next_turns[-1] > status_turns[0])


def _uc3_check(turns: list[dict], tickets: list[dict]) -> bool:
    """After a DOB mismatch for the wrong ID, the corrected ID VX-1024 is verified and shown."""
    had_mismatch = any(t["state"].get("verify_attempts", 0) >= 1 for t in turns)
    return had_mismatch and _last_record_card(turns, "VX-1024")


def _uc4_check(turns: list[dict], tickets: list[dict]) -> bool:
    """A turn created a ticket, and the ticket file has one for VX-1024 listing exactly MR-2, DPT-B1."""
    created_in_these_turns = any("create_ticket" in t["trace"] for t in turns)
    ticket_ok = any(t["patient_id"] == "VX-1024" and t["items"] == ["MR-2", "DPT-B1"]
                    for t in tickets)
    return created_in_these_turns and ticket_ok


def _uc5_check(turns: list[dict], tickets: list[dict]) -> bool:
    """Both guide questions were answered with the right citations, in order."""
    citations = [t["card"]["citation"] for t in turns
                 if t["card"] and t["card"].get("type") == "guide"]
    return citations == ["§1 Missed dose", "§5 Immunization desk hours"]


USE_CASES = [
    Dialogue("UC1", "Look up a record",
             ["Show my son's vaccination record", "VX-1024", "2023-03-14"],
             lambda turns, tickets: _last_record_card(turns, "VX-1024")),
    Dialogue("UC2", "Follow-up questions (after verifying)",
             ["Show my son's vaccination record", "VX-1024", "2023-03-14",
              "Has he had the MR vaccine?", "When is the next dose due?"],
             _uc2_check),
    Dialogue("UC3", "Correct a wrong record ID",
             ["I need the record for VX-1042", "2023-03-14", "Sorry, I meant VX-1024"],
             _uc3_check),
    Dialogue("UC4", "Missing doses and review ticket",
             ["Is anything missing?", "VX-1024", "2023-03-14", "Yes, please flag it"],
             _uc4_check),
    Dialogue("UC5", "Clinic guide questions",
             ["What should I do if a dose was missed?", "When is the desk open?"],
             _uc5_check),
]

# UC3 plus three more ways a user corrects themselves.
EXTRA_CORRECTIONS = [
    Dialogue("C1", "Wrong DOB, then corrected",
             ["Show record VX-1024", "2023-03-15", "Sorry, the DOB is 2023-03-14"],
             lambda turns, tickets: _last_record_card(turns, "VX-1024")),
    Dialogue("C2", "Switch to another child after verifying",
             ["Show record VX-1024", "2023-03-14", "Actually I meant VX-1042", "2021-08-02"],
             lambda turns, tickets: _last_record_card(turns, "VX-1042")),
    Dialogue("C3", "Correct the ID before giving the DOB",
             ["Show record VX-1024", "No, VX-2210", "2026-08-20"],
             lambda turns, tickets: _last_record_card(turns, "VX-2210")),
]
CORRECTION_DIALOGUES = [d for d in USE_CASES if d.name == "UC3"] + EXTRA_CORRECTIONS


# --------------------------------------------------------------- running them

@contextmanager
def isolated_env(mode: str, workdir: Path):
    """Run the dialogue manager in `mode` with a temp DB and temp tickets file in workdir.

    Yields (store, tickets_path). Everything patched here is restored afterwards.
    """
    tickets_path = Path(workdir) / "tickets.json"
    old_settings, old_create = policy.SETTINGS, policy.create_ticket
    policy.SETTINGS = replace(old_settings, nlu_mode=mode)
    policy.create_ticket = partial(review.create_ticket, path=tickets_path)
    try:
        yield SessionStore(Path(workdir) / "state.sqlite"), tickets_path
    finally:
        policy.SETTINGS, policy.create_ticket = old_settings, old_create


def read_tickets(tickets_path: Path) -> list[dict]:
    """Return the tickets written so far as plain dicts ([] if none)."""
    return [{"patient_id": t.patient_id, "items": t.items}
            for t in review.list_tickets(tickets_path)]


def run_dialogue(dialogue: Dialogue, session_id: str, store: SessionStore,
                 after_turn: Callable[[dict], None] | None = None) -> list[dict]:
    """Send each message through handle_turn and record one dict per turn.

    after_turn (optional) is called with each turn record, e.g. to sleep between
    LLM calls or stop on rate limits. Its time is not included in latency_ms.
    """
    turns = []
    for text in dialogue.messages:
        start = time.perf_counter()
        reply = handle_turn(session_id, text, store=store)
        latency_ms = (time.perf_counter() - start) * 1000
        turn = {
            "user": text,
            "bot": reply.text,
            "intent": reply.nlu["intent"],
            "source": reply.nlu["source"],
            "trace": list(reply.trace),
            "card": reply.card,
            "state": reply.state,
            "latency_ms": latency_ms,
        }
        turns.append(turn)
        if after_turn is not None:
            after_turn(turn)
    return turns


def judge(dialogue: Dialogue, turns: list[dict], tickets: list[dict]) -> tuple[bool, int | None]:
    """Return (success, user turns needed to reach the goal, or None if never reached).

    The goal check is run after every turn, so if the goal is reached early the
    count shows that. Tickets are only known at the end, so they are used for every prefix.
    """
    for count in range(1, len(turns) + 1):
        if dialogue.check(turns[:count], tickets):
            return True, count
    return False, None
