"""The `money_transaction` box's record format (`parse_money_record`) and its declaration: what a record becomes, what
refuses it whole, and that the box is outside data that is stored only. The refusals the door answers are covered end
to end in `tests/unit/composition/test_inbox_intake_mcp_setup.py`; here the normalisation is pinned.

The records are the hardware shop's invoice `FA-0137` (Ferretería El Tornillo Feliz, 249,00 EUR, 15/09/2026) and a
Kindle (89 EUR), card `**** 0000`.
"""
import pytest

from src.composition.owner_inbox_types import OWNER_INBOX_TYPES, intake_specs
from src.domain.money_transaction import (
    MONEY_TRANSACTION_INTAKE,
    MONEY_TRANSACTION_POLICY,
    MONEY_TRANSACTION_TYPE_ID,
    RECORD_MAX_CHARS,
    parse_money_record,
)
from src.domain.owner_inbox_intake import RecordRefused, record_body_hash
from src.domain.owner_inbox_policy import InboxSchedule, Provenance

KINDLE = {"source_id": 137, "occurred_at": "2026-10-27T01:00:00+01:00", "amount": -89, "currency": " eur ",
          "account": "**** 0000", "text": "  Kindle, 89 EUR, card **** 0000  ", "counterparty": "",
          "category": "books"}


def test_a_record_is_normalised_and_unknown_or_empty_fields_are_dropped():
    record = parse_money_record(KINDLE)
    assert record.source_id == "137"
    assert record.occurred_at.isoformat() == "2026-10-27T00:00:00+00:00"
    assert dict(record.payload) == {"source_id": "137", "occurred_at": "2026-10-27T00:00:00+00:00",
                                    "text": "Kindle, 89 EUR, card **** 0000", "amount": "-89", "currency": "EUR",
                                    "account": "**** 0000"}
    assert record.body_hash == record_body_hash(record.payload)


def test_a_date_without_a_zone_is_read_as_utc_and_the_same_record_hashes_the_same():
    invoice = {"source_id": "FA-0137", "occurred_at": "2026-09-15", "amount": "249.00", "text": "FA-0137 249,00 EUR"}
    first, again = parse_money_record(invoice), parse_money_record(dict(invoice))
    assert first.occurred_at.isoformat() == "2026-09-15T00:00:00+00:00" and first.payload["amount"] == "249.00"
    assert first.body_hash == again.body_hash
    assert parse_money_record(dict(invoice, text="FA-0137 249,00 EUR IVA incluido")).body_hash != first.body_hash


@pytest.mark.parametrize("change,reason", [
    ({"source_id": None}, "source_id_missing"),
    ({"occurred_at": "15/09/2026"}, "occurred_at_format"),
    ({"text": "   "}, "text_missing"),
    ({"text": ["Kindle"]}, "text_not_text"),
    ({"amount": "89,00"}, "amount_format"),
    ({"amount": "NaN"}, "amount_format"),
    ({"currency": "EU"}, "currency_format"),
    ({"account": "ZZ07 0000 1111 2222"}, "account_not_masked"),
    ({"source_id": "x" * 201}, "source_id_too_long"),
    ({"description": "x" * (RECORD_MAX_CHARS + 1)}, "too_large"),
])
def test_a_record_outside_the_format_is_refused_whole_with_a_code_and_no_content(change, reason):
    with pytest.raises(RecordRefused) as refused:
        parse_money_record({**KINDLE, **change})
    assert refused.value.reason == reason


def test_the_box_is_registered_stored_only_and_holds_outside_data():
    assert MONEY_TRANSACTION_POLICY.settings.schedule is InboxSchedule.ON_DEMAND
    assert MONEY_TRANSACTION_POLICY.invariants.provenance is Provenance.OUTSIDE
    assert MONEY_TRANSACTION_POLICY.invariants.store_only is True
    assert intake_specs() == {MONEY_TRANSACTION_TYPE_ID: MONEY_TRANSACTION_INTAKE}
    assert MONEY_TRANSACTION_INTAKE.caps.per_box_per_day > MONEY_TRANSACTION_INTAKE.caps.per_connection_per_day


def test_a_box_whose_type_holds_the_owners_words_is_refused():
    [voice] = [r for r in OWNER_INBOX_TYPES if r.type_id == "voice_note"]
    with pytest.raises(ValueError):
        MONEY_TRANSACTION_INTAKE.check_policy(voice.policy)
