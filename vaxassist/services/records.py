"""Synthetic vaccination records: load them from data/records.json, look one up, verify DOB.
# is used to find patient records and verify the date of birth.
This is the only place record facts come from. The LLM never supplies them.
"""
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from vaxassist.config import SETTINGS

RECORDS_FILE = SETTINGS.data_dir / "records.json"

# "VX-1024", "vx1024", "vx 1024", "Vx_1024" -> group(1) = "1024"
_PID_PATTERN = re.compile(r"^\s*VX[\s_-]*(\d{4})\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Dose:
    """One administered dose, e.g. Penta dose 2 given on 2023-05-23."""

    vaccine: str
    dose_number: int
    date: date
    lot: str


@dataclass(frozen=True)
class Record:
    """One child's synthetic vaccination record."""

    record_id: str
    name: str
    dob: date
    doses: tuple[Dose, ...]


def normalise_pid(pid: str) -> str | None:
    """Turn user-typed IDs like "vx 1024" or "vx1024" into "VX-1024".

    Returns None if the text is not a valid ID (VX followed by exactly 4 digits).
    """
    match = _PID_PATTERN.match(pid or "")
    if match is None:
        return None
    return f"VX-{match.group(1)}"


def _dose_from_dict(raw: dict) -> Dose:
    """Build a Dose from one JSON dose entry."""
    return Dose(
        vaccine=raw["vaccine"],
        dose_number=int(raw["dose_number"]),
        date=date.fromisoformat(raw["date"]),
        lot=raw["lot"],
    )


def _record_from_dict(raw: dict) -> Record:
    """Build a Record (with its doses) from one JSON record entry."""
    doses = tuple(_dose_from_dict(d) for d in raw["doses"])
    return Record(
        record_id=raw["record_id"],
        name=raw["name"],
        dob=date.fromisoformat(raw["dob"]),
        doses=doses,
    )


def load_records(path: Path = RECORDS_FILE) -> dict[str, Record]:
    """Read the records file and return a dict of record_id -> Record."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    records = {}
    for raw in data["records"]:
        record = _record_from_dict(raw)
        records[record.record_id] = record
    return records


def get_record(pid: str, path: Path = RECORDS_FILE) -> Record | None:
    """Return the record for this ID, or None if the ID is invalid or not found."""
    clean_id = normalise_pid(pid)
    if clean_id is None:
        return None
    return load_records(path).get(clean_id)


def verify(pid: str, dob: str | date, path: Path = RECORDS_FILE) -> bool:
    """Return True only if the record exists and its date of birth matches.

    dob may be a date or an ISO string "YYYY-MM-DD". A badly formatted
    string counts as a mismatch (False), not a crash.
    """
    record = get_record(pid, path)
    if record is None:
        return False
    if isinstance(dob, str):
        try:
            dob = date.fromisoformat(dob.strip())
        except ValueError:
            return False
    return record.dob == dob
