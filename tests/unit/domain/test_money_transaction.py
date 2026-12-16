"""The `money_transaction` box's declaration: the box is outside data that never wakes the bot and is read daily by the
inbox secretary, accepts the seven kinds and recommends text first and a PDF or an image last."""
from datetime import time, timedelta

import pytest

from src.composition.owner_inbox_types import OWNER_INBOX_TYPES, intake_specs
from src.domain.money_transaction import (
    MONEY_TRANSACTION_INTAKE,
    MONEY_TRANSACTION_POLICY,
    MONEY_TRANSACTION_TYPE_ID,
)
from src.domain.attachment_kind import AttachmentKind
from src.domain.owner_inbox_policy import InboxSchedule, Provenance


def test_the_box_is_registered_runs_daily_at_seven_never_wakes_the_bot_and_holds_outside_data():
    # reviewer edit, inbox secretary (design E.7): the box is no longer store-only on demand; the secretary reads it
    # daily at 07:00, at most 20 envelopes a run, a handed item is kept 60 days (the identity window), a failed one
    # still expires after 30 (the media bucket's rule), and the box never wakes the bot
    assert MONEY_TRANSACTION_POLICY.settings.schedule is InboxSchedule.DAILY
    assert MONEY_TRANSACTION_POLICY.settings.run_times == (time(7, 0),)
    assert MONEY_TRANSACTION_POLICY.settings.expire_days == 30
    assert MONEY_TRANSACTION_POLICY.invariants.provenance is Provenance.OUTSIDE
    assert MONEY_TRANSACTION_POLICY.invariants.wakes_bot is False
    assert MONEY_TRANSACTION_POLICY.invariants.run_max_items == 20
    assert MONEY_TRANSACTION_POLICY.invariants.purge_after_final == timedelta(days=60)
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
