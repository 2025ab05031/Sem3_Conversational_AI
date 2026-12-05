"""Mock review tickets for missing or overdue doses.

Tickets are saved in data/tickets.json (git-ignored) so they survive restarts.
This is a mock: no real clinic system is contacted.
"""
import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from vaxassist.config import SETTINGS
from vaxassist.services.schedule_rules import Gap

TICKETS_FILE = SETTINGS.data_dir / "tickets.json"
PENDING = "pending review"


@dataclass(frozen=True)
class Ticket:
    """One review request: which child, which doses, when it was raised, its status."""

    ticket_id: str
    patient_id: str
    items: list[str]
    created_on: date
    status: str


def _ticket_to_dict(ticket: Ticket) -> dict:
    """Turn a Ticket into a JSON-friendly dict (the date becomes "YYYY-MM-DD")."""
    data = asdict(ticket)
    data["created_on"] = ticket.created_on.isoformat()
    return data


def _ticket_from_dict(raw: dict) -> Ticket:
    """Turn one saved JSON entry back into a Ticket."""
    return Ticket(
        ticket_id=raw["ticket_id"],
        patient_id=raw["patient_id"],
        items=list(raw["items"]),
        created_on=date.fromisoformat(raw["created_on"]),
        status=raw["status"],
    )


def list_tickets(path: Path = TICKETS_FILE) -> list[Ticket]:
    """Return all saved tickets, oldest first. No file yet means no tickets."""
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return [_ticket_from_dict(raw) for raw in data]


def _save_tickets(tickets: list[Ticket], path: Path) -> None:
    """Write the full ticket list to the JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump([_ticket_to_dict(t) for t in tickets], f, indent=2)


def _next_ticket_id(tickets: list[Ticket], year: int) -> str:
    """Return the next ID for this year, e.g. RV-2026-0001, then RV-2026-0002."""
    prefix = f"RV-{year}-"
    numbers = [int(t.ticket_id[len(prefix):]) for t in tickets if t.ticket_id.startswith(prefix)]
    next_number = max(numbers, default=0) + 1
    return f"{prefix}{next_number:04d}"


def create_ticket(pid: str, gaps: list[Gap], path: Path = TICKETS_FILE) -> Ticket:
    """Create and save a "pending review" ticket listing the gap codes (e.g. ["MR-2", "DPT-B1"]).

    Raises ValueError if there are no gaps, because there is nothing to review.
    """
    if not gaps:
        raise ValueError("No gaps to review; ticket not created.")
    tickets = list_tickets(path)
    today = SETTINGS.today
    ticket = Ticket(
        ticket_id=_next_ticket_id(tickets, today.year),
        patient_id=pid,
        items=[gap.code for gap in gaps],
        created_on=today,
        status=PENDING,
    )
    tickets.append(ticket)
    _save_tickets(tickets, path)
    return ticket
