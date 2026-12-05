from datetime import date

from vaxassist.services.records import get_record
from vaxassist.services.schedule_rules import due_date, find_gaps, load_schedule, next_due

TODAY = date(2026, 12, 3)


def codes(gaps):
    return [gap.code for gap in gaps]


def test_load_schedule_in_order():
    schedule = load_schedule()
    assert len(schedule) == 9
    assert schedule[0].code == "BCG"
    assert schedule[-1].code == "DPT-B1"


def test_due_date_is_dob_plus_days():
    record = get_record("VX-2210")
    penta2 = next(item for item in load_schedule() if item.code == "Penta-2")
    assert due_date(record, penta2) == date(2026, 10, 29)


def test_vx1024_gaps():
    assert codes(find_gaps(get_record("VX-1024"), TODAY)) == ["MR-2", "DPT-B1"]


def test_vx1042_has_no_gaps():
    assert find_gaps(get_record("VX-1042"), TODAY) == []


def test_vx2210_gaps():
    # MR-1 (due 2027-05-17) is in the future, so it is not a gap yet.
    assert codes(find_gaps(get_record("VX-2210"), TODAY)) == ["Penta-2", "Penta-3"]


def test_next_due_vx1024_is_mr2_and_overdue():
    gap = next_due(get_record("VX-1024"), TODAY)
    assert gap.code == "MR-2"
    assert gap.overdue is True


def test_next_due_none_when_complete():
    assert next_due(get_record("VX-1042"), TODAY) is None


def test_next_due_in_future_is_not_overdue():
    # Before Penta-2's due date (2026-10-29), Kabir's next dose is not overdue.
    gap = next_due(get_record("VX-2210"), date(2026, 10, 15))
    assert gap.code == "Penta-2"
    assert gap.overdue is False
