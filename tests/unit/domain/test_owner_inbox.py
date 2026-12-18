"""The owner inbox item's life (VOICE_NOTES_RFC §9.3, §7.3): the pure transitions, the precondition each carries, the
refusals of a transition its state does not take, attempts and the `failed` state, and the item's own consistency."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from src.domain.owner_inbox import (
    MAX_ATTEMPTS,
    IllegalTransition,
    InboxStep,
    OwnerInboxItem,
    OwnerInboxState,
    HandOutcome,
    attempt_failed,
    expired,
    handed,
    item_id_for,
    prepare_discarded,
    prepared,
    received_item,
    retried,
)

UTC = timezone.utc
AT = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
LATER = AT + timedelta(hours=1)
RETAIN = timedelta(days=30)
S = OwnerInboxState


def received() -> OwnerInboxItem:
    return received_item(user_id="u1", account_id="a1", type_id="voice_note", source_id="n1", body_hash="h1",
                         payload={"blob": "owner-inbox/u1/voice_note/n1.vnote"}, occurred_at=AT - timedelta(minutes=5),
                         now=AT)


def pending() -> OwnerInboxItem:
    return prepared(received(), {"text": "Call Peter about the Coimbra weekend"}, AT).item


def failed_at(step: InboxStep, item: OwnerInboxItem) -> OwnerInboxItem:
    for _ in range(MAX_ATTEMPTS):
        item = attempt_failed(item, step, f"{step.value}: RuntimeError", LATER).item
    return item


def test_the_item_id_is_one_per_user_type_and_source_id():
    ids = {item_id_for("u1", "voice_note", "n1"), item_id_for("u2", "voice_note", "n1"),
           item_id_for("u1", "memory_submission", "n1"), item_id_for("u1", "voice_note", "n2")}
    assert len(ids) == 4 and item_id_for("u1", "voice_note", "n1") in ids


def test_failed_attempts_count_and_the_cap_sets_failed_with_the_step():
    once = attempt_failed(received(), InboxStep.PREPARE, "prepare: RuntimeError", LATER)
    assert once.item.state is S.RECEIVED and once.item.attempts == 1 and once.item.error == "prepare: RuntimeError"

    item = failed_at(InboxStep.PREPARE, received())
    assert item.state is S.FAILED and item.failed_step is InboxStep.PREPARE and item.attempts == MAX_ATTEMPTS


@pytest.mark.parametrize("step, make, back_to", [
    (InboxStep.PREPARE, received, S.RECEIVED),
])
def test_retry_puts_a_failed_item_back_where_its_step_starts(step, make, back_to):
    item = retried(failed_at(step, make()), LATER).item

    assert item.state is back_to and item.attempts == 0 and item.failed_step is None and item.error is None


@pytest.mark.parametrize("name, attempt", [
    ("prepare a pending item", lambda: prepared(pending(), {}, LATER)),
    ("a failed prepare of a pending item", lambda: attempt_failed(pending(), InboxStep.PREPARE, "x", LATER)),
    ("retry an item that did not fail", lambda: retried(pending(), LATER)),
])
def test_a_transition_its_state_does_not_take_is_refused(name, attempt):
    with pytest.raises(IllegalTransition):
        attempt()


@pytest.mark.parametrize("changes", [
    {"purge_after": LATER},                                                  # an open item never carries one
    {"state": S.DONE},                                                       # a final one always does
    {"state": S.FAILED},                                                     # a failed item names its step
])
def test_an_inconsistent_item_does_not_build(changes):
    with pytest.raises(ValidationError):
        OwnerInboxItem.model_validate({**received().model_dump(), **changes})


# ------------------------------------------------------------------------------------------------ phase 2: hand-over

def test_the_happy_path_is_received_pending_then_done_by_the_hand_over_with_purge_after():
    step = handed(pending(), "wake:voice_notes_wake:k1", LATER, RETAIN)

    assert (step.expect_state, step.expect_state_at) == (S.PENDING, AT)
    done = step.item
    assert done.state is S.DONE and done.state_at == LATER and done.effect_ref == "wake:voice_notes_wake:k1"
    assert done.purge_after == LATER + RETAIN and done.is_final


def test_a_discard_at_prepare_ends_a_received_item_discarded_and_final():
    step = prepare_discarded(received(), LATER, RETAIN)

    assert (step.expect_state, step.expect_state_at) == (S.RECEIVED, AT)
    assert step.item.state is S.DISCARDED and step.item.purge_after == LATER + RETAIN


def test_only_a_failed_item_expires_and_it_loses_its_failed_step():
    gone = expired(failed_at(InboxStep.PREPARE, received()), LATER + timedelta(days=90), RETAIN).item

    assert gone.state is S.EXPIRED and gone.failed_step is None
    assert gone.purge_after == LATER + timedelta(days=90) + RETAIN


@pytest.mark.parametrize("name, attempt", [
    ("hand over a received item", lambda: handed(received(), None, LATER, RETAIN)),
    ("hand over a done item", lambda: handed(handed(pending(), None, AT, RETAIN).item, None, LATER, RETAIN)),
    ("discard a pending item at prepare", lambda: prepare_discarded(pending(), LATER, RETAIN)),
    # reviewer edit, lesson calls in the owner inbox (critics' synthesis: `expired` reused with a widened precondition):
    # any open item may now expire (test_any_open_item_expires_and_becomes_final); what expiry still refuses is a final
    # item, so the pending/received cases are replaced by the final states a done item does not already cover
    ("expire a discarded item", lambda: expired(prepare_discarded(received(), AT, RETAIN).item, LATER, RETAIN)),
    ("expire an expired item", lambda: expired(expired(received(), AT, RETAIN).item, LATER, RETAIN)),
])
def test_a_hand_over_discard_or_expiry_its_state_does_not_take_is_refused(name, attempt):
    with pytest.raises(IllegalTransition):
        attempt()


def test_a_hand_over_that_did_not_start_hands_no_item():
    assert HandOutcome.not_started() == HandOutcome(False, {})
    assert HandOutcome.handed({"i1": "ref"}).refs == {"i1": "ref"}
    with pytest.raises(ValueError):
        HandOutcome(False, {"i1": "ref"})


def test_a_hand_over_keeps_the_types_read_note_on_the_handed_item_and_a_note_names_a_handed_item_only():
    noted = handed(pending(), "2026-10-20-0700", LATER, RETAIN, read_note="encrypted").item
    plain = handed(pending(), "2026-10-20-0700", LATER, RETAIN).item
    assert (noted.state, noted.read_note) == (S.DONE, "encrypted") and plain.read_note is None
    outcome = HandOutcome.handed({"i1": "b", "i2": "b"}, {"i2": "letter_refused"})
    assert outcome.notes == {"i2": "letter_refused"} and HandOutcome.handed({"i1": "b"}).notes == {}
    with pytest.raises(ValueError):
        HandOutcome.handed({"i1": "b"}, {"i2": "letter_refused"})


@pytest.mark.parametrize("make", [received, pending, lambda: failed_at(InboxStep.PREPARE, received())],
                         ids=["received", "pending", "failed"])
def test_any_open_item_expires_and_becomes_final(make):
    gone = expired(make(), LATER + timedelta(days=7), timedelta(days=1)).item

    assert gone.state is S.EXPIRED and gone.failed_step is None and gone.is_final
    assert gone.purge_after == LATER + timedelta(days=8)


def test_a_final_item_never_expires():
    with pytest.raises(IllegalTransition):
        expired(handed(pending(), None, AT, RETAIN).item, LATER, RETAIN)


def test_an_item_a_hand_over_left_out_names_why_and_is_never_also_handed():
    outcome = HandOutcome.handed({"i1": "ref"}, left={"i2": "no_project"})

    assert outcome.left == {"i2": "no_project"} and outcome.refs == {"i1": "ref"}
    with pytest.raises(ValueError):
        HandOutcome.handed({"i1": "ref"}, left={"i1": "failed"})
