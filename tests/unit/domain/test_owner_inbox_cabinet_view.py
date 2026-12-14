"""The Cabinet Inbox's controls rule (VOICE_NOTES_RFC §9.8): one table over item states and option sets. `defer` is never
offered, Discard is always reachable on an open or failed item, Retry only on a failed one, nothing on a decided one.
Invented transcripts only: "call dad", "Lukas Weber owns the Q3 budget"."""
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

import pytest

from src.domain.owner_inbox import InboxStep, OwnerInboxItem, OwnerInboxState
from src.domain.owner_inbox_cabinet_view import cabinet_controls
from src.domain.owner_inbox_policy import (
    ChatDetail,
    InboxExecution,
    InboxInvariants,
    InboxOption,
    OptionEffect,
)
from src.domain.owner_inbox_proposal import InboxDecision, InboxProposal, InboxSurface

NOW = datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc)
ACCEPT, DEFER, DISCARD = (InboxOption("accept", OptionEffect.ACCEPT), InboxOption("defer", OptionEffect.DEFER),
                          InboxOption("discard", OptionEffect.DISCARD))


def invariants(*options: InboxOption) -> InboxInvariants:
    return InboxInvariants(chat_detail=ChatDetail.FULL, execution=InboxExecution.immediate(), options=options)


VOICE = invariants(ACCEPT, DEFER, DISCARD)
TWO_ACCEPTS = invariants(InboxOption("keep", OptionEffect.ACCEPT), InboxOption("task", OptionEffect.ACCEPT), DEFER,
                         DISCARD)
NO_DISCARD = invariants(ACCEPT, DEFER)


def item(state: OwnerInboxState, offered: Tuple[str, ...] = ("accept", "defer")) -> OwnerInboxItem:
    proposal: Optional[InboxProposal] = None
    extra = {}
    if state in (OwnerInboxState.PROPOSED, OwnerInboxState.DEFERRED, OwnerInboxState.ACCEPTED, OwnerInboxState.DONE):
        proposal = InboxProposal(revision=1, summary="keep", action="keep", options=offered)
        extra = {"proposal": proposal, "revision": 1, "proposed_at": NOW}
    if state is OwnerInboxState.FAILED:
        extra = {"failed_step": InboxStep.PROCESS}
    if state in (OwnerInboxState.DONE, OwnerInboxState.DISCARDED, OwnerInboxState.EXPIRED):
        extra["purge_after"] = NOW + timedelta(days=30)
    if state in (OwnerInboxState.ACCEPTED, OwnerInboxState.DONE):
        extra["decision"] = InboxDecision(option="accept", surface=InboxSurface.CABINET, at=NOW)
    return OwnerInboxItem(item_id="i1", user_id="usr-1", account_id="acc-1", type_id="voice_note", source_id="s1",
                          body_hash="h", received_at=NOW, occurred_at=NOW, state=state, state_at=NOW,
                          payload={"text": "call dad"}, **extra)


@pytest.mark.parametrize("state, offered, invs, expected", [
    (OwnerInboxState.PROPOSED, ("accept", "defer"), VOICE, ("accept", "discard")),
    (OwnerInboxState.DEFERRED, ("accept", "defer"), VOICE, ("accept", "discard")),
    (OwnerInboxState.PROPOSED, ("keep", "task", "defer"), TWO_ACCEPTS, ("keep", "task", "discard")),
    (OwnerInboxState.PROPOSED, ("task", "keep"), TWO_ACCEPTS, ("task", "keep", "discard")),
    (OwnerInboxState.PROPOSED, ("accept", "discard"), VOICE, ("accept", "discard")),      # listed once, in place
    (OwnerInboxState.PROPOSED, ("accept", "defer"), NO_DISCARD, ("accept",)),
    (OwnerInboxState.FAILED, ("accept",), VOICE, ("retry", "discard")),
    (OwnerInboxState.FAILED, ("accept",), NO_DISCARD, ("retry",)),
    (OwnerInboxState.ACCEPTED, ("accept", "defer"), VOICE, ()),
    (OwnerInboxState.DONE, ("accept", "defer"), VOICE, ()),
    (OwnerInboxState.DISCARDED, ("accept", "defer"), VOICE, ()),
    (OwnerInboxState.EXPIRED, ("accept", "defer"), VOICE, ()),
    (OwnerInboxState.PENDING, ("accept", "defer"), VOICE, ()),
    (OwnerInboxState.RECEIVED, ("accept", "defer"), VOICE, ()),
])
def test_controls_by_state_and_option_set(state, offered, invs, expected):
    assert cabinet_controls(item(state, offered), invs) == expected


def test_defer_never_appears_and_retry_only_on_a_failed_item():
    for state in OwnerInboxState:
        controls = cabinet_controls(item(state), VOICE)
        assert "defer" not in controls
        assert ("retry" in controls) == (state is OwnerInboxState.FAILED)
