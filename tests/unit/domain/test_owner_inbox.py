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
    attempt_failed,
    corrected,
    decided,
    executed,
    expired,
    item_id_for,
    moved_to_cabinet,
    prepared,
    proposed,
    received_item,
    retried,
    type_decided,
)
from src.domain.owner_inbox_policy import OptionEffect
from src.domain.owner_inbox_proposal import InboxDecision, InboxProposal, InboxSurface

UTC = timezone.utc
AT = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
LATER = AT + timedelta(hours=1)
RETAIN = timedelta(days=30)
KEEP = InboxProposal(summary="A reminder to call Peter", action="keep", options=("accept", "defer"))
ACCEPT = InboxDecision(option="accept", surface=InboxSurface.CHAT, at=LATER)
DEFER = InboxDecision(option="defer", surface=InboxSurface.CHAT, at=LATER)
DROP = InboxDecision(option="discard", surface=InboxSurface.CABINET, at=LATER)
EMPTY = InboxDecision(option="discard", surface=InboxSurface.TYPE, at=LATER, reason="empty transcript")
S = OwnerInboxState


def received() -> OwnerInboxItem:
    return received_item(user_id="u1", account_id="a1", type_id="voice_note", source_id="n1", body_hash="h1",
                         payload={"blob": "owner-inbox/u1/voice_note/n1.vnote"}, occurred_at=AT - timedelta(minutes=5),
                         now=AT)


def pending() -> OwnerInboxItem:
    return prepared(received(), {"text": "Call Peter about the Coimbra weekend"}, AT).item


def at_proposal() -> OwnerInboxItem:
    return proposed(pending(), KEEP, AT).item


def failed_at(step: InboxStep, item: OwnerInboxItem) -> OwnerInboxItem:
    for _ in range(MAX_ATTEMPTS):
        item = attempt_failed(item, step, f"{step.value}: RuntimeError", LATER).item
    return item


def test_the_happy_path_counts_revisions_and_ends_final_with_purge_after():
    item = received()
    assert item.state is S.RECEIVED and item.purge_after is None and item.item_id == item_id_for("u1", "voice_note", "n1")

    step = proposed(pending(), KEEP, AT)
    assert (step.expect_state, step.expect_revision) == (S.PENDING, 0)
    assert step.item.revision == 1 and step.item.proposal.revision == 1 and step.item.proposed_at == AT

    accepting = decided(step.item, ACCEPT, OptionEffect.ACCEPT, LATER, RETAIN)
    assert (accepting.expect_state, accepting.expect_revision) == (S.PROPOSED, 1)
    assert accepting.item.state is S.ACCEPTED and accepting.item.decision == ACCEPT

    done = executed(accepting.item, "project:garden", LATER, RETAIN).item
    assert done.state is S.DONE and done.effect_ref == "project:garden" and done.purge_after == LATER + RETAIN
    assert done.is_final and done.state_at == LATER


def test_the_item_id_is_one_per_user_type_and_source_id():
    ids = {item_id_for("u1", "voice_note", "n1"), item_id_for("u2", "voice_note", "n1"),
           item_id_for("u1", "memory_submission", "n1"), item_id_for("u1", "voice_note", "n2")}
    assert len(ids) == 4 and item_id_for("u1", "voice_note", "n1") in ids


def test_a_correction_goes_back_to_pending_with_the_words_and_the_next_proposal_is_revision_two():
    deferred = decided(at_proposal(), DEFER, OptionEffect.DEFER, LATER, RETAIN).item

    step = corrected(deferred, "  make it a reminder for Friday  ", LATER)

    assert (step.expect_state, step.expect_revision) == (S.DEFERRED, 1)
    again = step.item
    assert again.state is S.PENDING and again.corrections == ("make it a reminder for Friday",)
    assert again.decision is None and again.proposal == deferred.proposal
    assert proposed(again, KEEP, LATER).item.revision == 2


def test_an_undecided_proposal_moves_to_the_cabinet_and_a_deferred_one_expires():
    cabinet = moved_to_cabinet(at_proposal(), LATER).item
    assert cabinet.state is S.DEFERRED and cabinet.decision is None

    gone = expired(cabinet, LATER, RETAIN).item
    assert gone.state is S.EXPIRED and gone.purge_after == LATER + RETAIN


@pytest.mark.parametrize("make", [received, pending])
def test_a_type_decides_an_item_itself_at_prepare_or_process(make):
    step = type_decided(make(), EMPTY, LATER, RETAIN)

    assert step.item.state is S.DISCARDED and step.item.decision == EMPTY and step.item.purge_after == LATER + RETAIN


def test_failed_attempts_count_and_the_cap_sets_failed_with_the_step():
    once = attempt_failed(received(), InboxStep.PREPARE, "prepare: RuntimeError", LATER)
    assert once.item.state is S.RECEIVED and once.item.attempts == 1 and once.item.error == "prepare: RuntimeError"

    item = failed_at(InboxStep.PREPARE, received())
    assert item.state is S.FAILED and item.failed_step is InboxStep.PREPARE and item.attempts == MAX_ATTEMPTS


@pytest.mark.parametrize("step, make, back_to", [
    (InboxStep.PREPARE, received, S.RECEIVED),
    (InboxStep.PROCESS, pending, S.PENDING),
    (InboxStep.EXECUTE, lambda: decided(at_proposal(), ACCEPT, OptionEffect.ACCEPT, AT, RETAIN).item, S.ACCEPTED),
])
def test_retry_puts_a_failed_item_back_where_its_step_starts(step, make, back_to):
    item = retried(failed_at(step, make()), LATER).item

    assert item.state is back_to and item.attempts == 0 and item.failed_step is None and item.error is None


def test_a_failed_item_can_be_discarded_by_the_owner():
    gone = decided(failed_at(InboxStep.PREPARE, received()), DROP, OptionEffect.DISCARD, LATER, RETAIN).item

    assert gone.state is S.DISCARDED and gone.failed_step is None and gone.purge_after == LATER + RETAIN


@pytest.mark.parametrize("name, attempt", [
    ("prepare a pending item", lambda: prepared(pending(), {}, LATER)),
    ("propose a received item", lambda: proposed(received(), KEEP, LATER)),
    ("accept a pending item", lambda: decided(pending(), ACCEPT, OptionEffect.ACCEPT, LATER, RETAIN)),
    ("defer a deferred item", lambda: decided(moved_to_cabinet(at_proposal(), AT).item, DEFER, OptionEffect.DEFER,
                                              LATER, RETAIN)),
    ("accept a failed item", lambda: decided(failed_at(InboxStep.PREPARE, received()), ACCEPT, OptionEffect.ACCEPT,
                                             LATER, RETAIN)),
    ("correct a pending item", lambda: corrected(pending(), "words", LATER)),
    ("correct with no words", lambda: corrected(at_proposal(), "   ", LATER)),
    ("move a deferred item to the Cabinet", lambda: moved_to_cabinet(moved_to_cabinet(at_proposal(), AT).item, LATER)),
    ("expire a proposed item", lambda: expired(at_proposal(), LATER, RETAIN)),
    ("execute a proposed item", lambda: executed(at_proposal(), None, LATER, RETAIN)),
    ("a type deciding a proposed item", lambda: type_decided(at_proposal(), EMPTY, LATER, RETAIN)),
    ("a failed prepare of a pending item", lambda: attempt_failed(pending(), InboxStep.PREPARE, "x", LATER)),
    ("retry an item that did not fail", lambda: retried(pending(), LATER)),
    ("accept a done item", lambda: decided(executed(decided(at_proposal(), ACCEPT, OptionEffect.ACCEPT, AT,
                                                            RETAIN).item, None, AT, RETAIN).item,
                                           ACCEPT, OptionEffect.ACCEPT, LATER, RETAIN)),
])
def test_a_transition_its_state_does_not_take_is_refused(name, attempt):
    with pytest.raises(IllegalTransition):
        attempt()


@pytest.mark.parametrize("changes", [
    {"purge_after": LATER},                                                  # an open item never carries one
    {"state": S.DONE},                                                       # a final one always does
    {"state": S.FAILED},                                                     # a failed item names its step
    {"state": S.PROPOSED},                                                   # a decidable item has a proposal
    {"proposal": KEEP.model_copy(update={"revision": 3}), "proposed_at": AT},  # the proposal's revision is the item's
])
def test_an_inconsistent_item_does_not_build(changes):
    with pytest.raises(ValidationError):
        OwnerInboxItem.model_validate({**received().model_dump(), **changes})
