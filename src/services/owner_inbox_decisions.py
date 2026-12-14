"""OwnerInboxDecisions: the seam every surface decides through (VOICE_NOTES_RFC §9.6: "redraw after any decision").

A decision from a digest's button, a reply to it, or the Cabinet goes through `service.decide`; this class adds the one
thing the frozen core does not do: every message that showed the item is redrawn afterwards (the outcome of the decision
in place of its buttons, the other entries untouched). A surface that decided through `OwnerInboxService` directly would
leave a digest showing buttons for an item that is already decided, so none does.

The Cabinet calls `decide` with `InboxSurface.CABINET`; the chat's click and reply paths with `InboxSurface.CHAT`.
"""
from typing import TYPE_CHECKING

from ..domain.owner_inbox_proposal import DecisionKind, DecisionOutcome, InboxSurface

if TYPE_CHECKING:
    from .owner_inbox_digest_service import OwnerInboxDigestService
    from .owner_inbox_service import OwnerInboxService


class OwnerInboxDecisions:
    def __init__(self, service: "OwnerInboxService", digests: "OwnerInboxDigestService") -> None:
        self._service = service
        self._digests = digests

    async def decide(self, item_id: str, revision: int, option: str, surface: InboxSurface, *,
                     user_id: str) -> DecisionOutcome:
        """`OwnerInboxService.decide`, then a redraw of every message that showed the item when the decision applied or
        was stale (another surface had decided: the message is brought up to date). The outcome is returned unchanged;
        a refusal redraws nothing."""
        outcome = await self._service.decide(item_id, revision, option, surface, user_id=user_id)
        if outcome.kind in (DecisionKind.APPLIED, DecisionKind.STALE):
            await self._digests.redraw(item_id)
        return outcome
