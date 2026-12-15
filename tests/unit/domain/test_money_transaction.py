"""The `money_transaction` box's declaration: the box is outside data that is stored only, accepts the seven kinds and
recommends text first and a PDF or an image last."""
import pytest

from src.composition.owner_inbox_types import OWNER_INBOX_TYPES, intake_specs
from src.domain.money_transaction import (
    MONEY_TRANSACTION_INTAKE,
    MONEY_TRANSACTION_POLICY,
    MONEY_TRANSACTION_TYPE_ID,
)
from src.domain.attachment_kind import AttachmentKind
from src.domain.owner_inbox_policy import InboxSchedule, Provenance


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


def test_the_box_accepts_the_seven_kinds_and_recommends_text_before_a_pdf_or_an_image():
    assert set(MONEY_TRANSACTION_INTAKE.accepted) == set(AttachmentKind)
    first, statement, last = MONEY_TRANSACTION_INTAKE.recommended
    assert "envelope's text" in first.what and "Markdown" in statement.what and "CSV" in statement.what
    assert "PDF" in last.what and "recognition" in last.why
