from datetime import date

import pytest

from vaxassist.config import SETTINGS
from vaxassist.services.records import get_record
from vaxassist.services.review import create_ticket, list_tickets
from vaxassist.services.schedule_rules import find_gaps

TODAY = date(2026, 12, 3)


@pytest.fixture
def tickets_file(tmp_path):
    """A temporary tickets file, so tests never touch data/tickets.json."""
    return tmp_path / "tickets.json"


def test_ticket_lists_gap_vaccines(tickets_file):
    gaps = find_gaps(get_record("VX-1024"), TODAY)
    ticket = create_ticket("VX-1024", gaps, path=tickets_file)
    assert ticket.patient_id == "VX-1024"
    assert ticket.items == ["MR-2", "DPT-B1"]
    assert ticket.status == "pending review"
    assert ticket.created_on == SETTINGS.today


def test_ticket_ids_increase(tickets_file):
    year = SETTINGS.today.year
    gaps = find_gaps(get_record("VX-2210"), TODAY)
    first = create_ticket("VX-2210", gaps, path=tickets_file)
    second = create_ticket("VX-2210", gaps, path=tickets_file)
    assert first.ticket_id == f"RV-{year}-0001"
    assert second.ticket_id == f"RV-{year}-0002"


def test_list_tickets_survives_reload(tickets_file):
    assert list_tickets(tickets_file) == []
    gaps = find_gaps(get_record("VX-1024"), TODAY)
    ticket = create_ticket("VX-1024", gaps, path=tickets_file)
    assert list_tickets(tickets_file) == [ticket]


def test_no_gaps_raises(tickets_file):
    with pytest.raises(ValueError):
        create_ticket("VX-1042", [], path=tickets_file)
