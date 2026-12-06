from datetime import date

from vaxassist.services.records import get_record, load_records, normalise_pid, verify


def test_load_records_reads_all_three():
    records = load_records()
    assert sorted(records) == ["VX-1024", "VX-1042", "VX-2210"]


def test_record_found():
    record = get_record("VX-1024")
    assert record is not None
    assert record.name == "Aarav M."
    assert record.dob == date(2023, 3, 14)
    assert len(record.doses) == 7


def test_record_not_found():
    assert get_record("VX-9999") is None


def test_invalid_id_returns_none():
    assert get_record("PAT-101") is None


def test_normalised_id():
    assert get_record("vx 1024").record_id == "VX-1024"
    assert get_record("vx1024").record_id == "VX-1024"


def test_normalise_pid_rejects_bad_ids():
    assert normalise_pid("VX-12") is None
    assert normalise_pid("") is None


def test_verify_true():
    assert verify("VX-1042", "2021-08-02") is True
    assert verify("vx 1042", date(2021, 8, 2)) is True


def test_verify_false():
    assert verify("VX-1042", "2021-08-03") is False   # wrong DOB
    assert verify("VX-9999", "2021-08-02") is False   # unknown ID
    assert verify("VX-1042", "02/08/2021") is False   # bad format
