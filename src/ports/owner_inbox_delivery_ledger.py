from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional

from ..domain.messaging import MessageRef
from ..domain.owner_inbox_delivery import InboxShowing


class InboxDeliveryLedger(ABC):
    """The owner inbox's delivery ledger (VOICE_NOTES_RFC §9.6, §14): one `InboxShowing` per posted message (a digest with
    its numbered entries, or a picker with its numbered rows). It answers two questions: which showing a reply belongs to
    (`by_message`), and which messages showed an item and so need a redraw after a decision (`showing_item`). Backend errors
    propagate."""

    @abstractmethod
    async def record(self, showing: InboxShowing) -> None:
        """Store `showing`, creating it or replacing the one with its `showing_id`."""

    @abstractmethod
    async def get(self, showing_id: str) -> Optional[InboxShowing]:
        """The showing, or None."""

    @abstractmethod
    async def by_message(self, user_id: str, ref: MessageRef) -> Optional[InboxShowing]:
        """The showing posted as the message `ref`; None for an unknown message and for another user's."""

    @abstractmethod
    async def showing_item(self, item_id: str) -> List[InboxShowing]:
        """Every showing that showed the item."""

    @abstractmethod
    async def set_purge_after(self, showing_id: str, at: datetime) -> None:
        """Start the showing's purge clock: it is deleted once `at` has passed. A showing that is gone is left alone."""
