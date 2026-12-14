"""OwnerInboxShowingPurge: starts the purge clock of a digest showing once every item it showed is final (VOICE_NOTES_RFC
§15): a showing is the record that lets a reply find its items and a redraw find its messages, so it lives while any of its
items is open and for `PURGE_AFTER_FINAL` after the last one ends.

It is asked from two places: the redraw after a decision (`settle`), and the item type's final hook (`item_final`), which is
the one path every end of an item takes, including those no surface decided (the tick's expiry).
"""
from datetime import datetime, timezone
from typing import Callable

from ..domain.owner_inbox_delivery import InboxShowing, ShowingKind
from ..domain.owner_inbox_policy import PURGE_AFTER_FINAL
from ..ports.owner_inbox_delivery_ledger import InboxDeliveryLedger
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..utils.logger import logger


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OwnerInboxShowingPurge:
    def __init__(self, store: OwnerInboxRepository, ledger: InboxDeliveryLedger,
                 clock: Callable[[], datetime] = _utcnow) -> None:
        self._store = store
        self._ledger = ledger
        self._clock = clock

    async def settle(self, showing: InboxShowing) -> bool:
        """Start `showing`'s purge clock when every item of it is final or gone; True when it was started."""
        if showing.kind is not ShowingKind.DIGEST or showing.purge_after is not None:
            return False
        for item_id in showing.item_ids:
            item = await self._store.get(item_id)
            if item is not None and not item.is_final:
                return False
        await self._ledger.set_purge_after(showing.showing_id, self._clock() + PURGE_AFTER_FINAL)
        return True

    async def item_final(self, item_id: str) -> None:
        """An item became final: settle every showing that showed it. Never raises (logged): a lost clock leaves the
        record until a later redraw settles it."""
        try:
            for showing in await self._ledger.showing_item(item_id):
                await self.settle(showing)
        except Exception as exc:
            logger.error(f"❌ [OwnerInboxLedger] id={item_id[:8]} the purge clock was not started: {type(exc).__name__}")
