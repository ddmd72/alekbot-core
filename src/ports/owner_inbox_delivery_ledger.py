from abc import ABC, abstractmethod
from typing import Optional

from ..domain.messaging import MessageRef
from ..domain.owner_inbox_delivery import InboxShowing


class InboxDeliveryLedger(ABC):
    """The owner inbox's delivery ledger (VOICE_NOTES_RFC §9.7, §14): one `InboxShowing` per posted `$inbox` picker
    with its numbered rows. It answers which picker a reply or a press belongs to. Backend errors propagate."""

    @abstractmethod
    async def record(self, showing: InboxShowing) -> None:
        """Store `showing`, creating it or replacing the one with its `showing_id`."""

    @abstractmethod
    async def get(self, showing_id: str) -> Optional[InboxShowing]:
        """The picker, or None."""

    @abstractmethod
    async def by_message(self, user_id: str, ref: MessageRef) -> Optional[InboxShowing]:
        """The picker posted as the message `ref`; None for an unknown message and for another user's."""
