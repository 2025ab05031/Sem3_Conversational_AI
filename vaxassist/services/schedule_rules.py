"""Compare a child's record against the sample schedule (data/schedule.json).

Sample schedule only, not medical guidance. "today" is always passed in by the
caller (from SETTINGS.today), so results are the same on every run.
"""
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from vaxassist.config import SETTINGS
from vaxassist.services.records import Record

SCHEDULE_FILE = SETTINGS.data_dir / "schedule.json"


@dataclass(frozen=True)
class ScheduleItem:
    """One dose in the sample schedule, e.g. Penta-2 due at 70 days ("10 weeks")."""

    code: str
    vaccine: str
    dose_number: int
    due_age_days: int
    label: str


@dataclass(frozen=True)
class Gap:
    """A scheduled dose that is not in the child's record.

    overdue is True when the due date is already in the past (before today).
    """

    code: str
    vaccine: str
    dose_number: int
    label: str
    due_date: date
    overdue: bool


def load_schedule(path: Path = SCHEDULE_FILE) -> list[ScheduleItem]:
    """Read the schedule file and return its items in schedule order."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = []
    for raw in data["doses"]:
        item = ScheduleItem(
            code=raw["code"],
            vaccine=raw["vaccine"],
            dose_number=int(raw["dose_number"]),
            due_age_days=int(raw["due_age_days"]),
            label=raw["label"],
        )
        items.append(item)
    return items


def due_date(record: Record, item: ScheduleItem) -> date:
    """Return the date this dose is due for this child: date of birth + due age in days."""
    return record.dob + timedelta(days=item.due_age_days)


def _given_doses(record: Record) -> set[tuple[str, int]]:
    """Return the (vaccine, dose_number) pairs already in the record."""
    return {(dose.vaccine, dose.dose_number) for dose in record.doses}


def _make_gap(record: Record, item: ScheduleItem, today: date) -> Gap:
    """Build a Gap for a missing schedule item, working out its due date and overdue flag."""
    due = due_date(record, item)
    return Gap(
        code=item.code,
        vaccine=item.vaccine,
        dose_number=item.dose_number,
        label=item.label,
        due_date=due,
        overdue=due < today,
    )


def find_gaps(record: Record, today: date) -> list[Gap]:
    """Return doses that are due by today (due date <= today) but not in the record.

    The list keeps schedule order. Doses due in the future are not gaps yet.
    """
    given = _given_doses(record)
    gaps = []
    for item in load_schedule():
        if (item.vaccine, item.dose_number) in given:
            continue
        if due_date(record, item) <= today:
            gaps.append(_make_gap(record, item, today))
    return gaps


def next_due(record: Record, today: date) -> Gap | None:
    """Return the first schedule dose not in the record, or None if the schedule is complete.

    It may be overdue (check gap.overdue) or still in the future.
    """
    given = _given_doses(record)
    for item in load_schedule():
        if (item.vaccine, item.dose_number) not in given:
            return _make_gap(record, item, today)
    return None
