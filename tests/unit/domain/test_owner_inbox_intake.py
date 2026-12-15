"""The owner inbox intake's shared pieces (`domain/owner_inbox_intake.py`): the liberal reading of the records a call
sent, the caps' own rule and the per-connection source id."""
import json

import pytest

from src.domain.owner_inbox_intake import IntakeCaps, connection_source_id, records_sent

INVOICE = {"source_id": "FA-0137", "occurred_at": "2026-09-15", "text": "FA-0137 249,00 EUR"}


@pytest.mark.parametrize("raw,expected", [
    ([INVOICE, INVOICE], (INVOICE, INVOICE)),
    (INVOICE, (INVOICE,)),
    (json.dumps([INVOICE]), (INVOICE,)),
    (json.dumps(INVOICE), (INVOICE,)),
    ("FA-0137 249,00 EUR", ("FA-0137 249,00 EUR",)),
    ("  ", ()),
    (None, ()),
    ([], ()),
])
def test_whatever_was_sent_is_read_as_records(raw, expected):
    assert records_sent(raw).records == expected


@pytest.mark.parametrize("caps", [(0, 10, 20), (5, 10, 10), (5, 10, 9)])
def test_every_cap_is_positive_and_the_box_cap_exceeds_the_connection_cap(caps):
    with pytest.raises(ValueError):
        IntakeCaps(*caps)


def test_a_source_id_is_namespaced_by_its_connection():
    assert connection_source_id("g1", "FA-0137") != connection_source_id("g2", "FA-0137")
