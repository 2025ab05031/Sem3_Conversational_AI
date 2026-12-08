from vaxassist.rag import retrieve


def test_printed_copy_section():
    hits = retrieve("How do I get a printed copy of the record?")
    assert hits[0].section.number == 7


def test_travel_section():
    hits = retrieve("Do you give travel vaccines?")
    assert hits[0].section.number == 8
