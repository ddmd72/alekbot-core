"""OwnerInboxPickChoice: the OK press of the `$inbox` picker on Slack (VOICE_NOTES_RFC §9.7).

The binding is `owner_inbox_pick:<showing id>`; the ticked rows arrive as `choice.selected` (the checkboxes' values, the
kinds' ids). The picker's showing must be the clicker's own and a picker (anything else is ignored). The ticked rows that
are rows of that picker run at once (`OwnerInboxChat.run_picked`, which redraws the picker itself); with none the picker
keeps its controls and says to pick one. A stale picker runs whatever is pending now. The handler shows nothing of its own
(it answers None), so `InteractiveChoiceService` redraws nothing.
"""
from typing import TYPE_CHECKING, Optional

from ..domain.choice_outcome import ChoiceOutcome
from ..domain.interactive_choice import InteractiveChoice
from ..domain.owner_inbox_delivery import ShowingKind
from ..domain.owner_inbox_digest import OWNER_INBOX_PICK_KIND
from ..domain.ui_messages import UIMessage
from ..ports.choice_handler_port import ChoiceHandlerPort
from ..ports.owner_inbox_delivery_ledger import InboxDeliveryLedger
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_inbox_chat import OwnerInboxChat
    from .owner_inbox_digest_service import OwnerInboxDigestService


class OwnerInboxPickChoice(ChoiceHandlerPort):
    def __init__(self, chat: "OwnerInboxChat", ledger: InboxDeliveryLedger, digests: "OwnerInboxDigestService") -> None:
        self._chat = chat
        self._ledger = ledger
        self._digests = digests

    @property
    def kind(self) -> str:
        return OWNER_INBOX_PICK_KIND

    async def handle(self, choice: InteractiveChoice, user_id: str, account_id: str) -> Optional[ChoiceOutcome]:
        picker = await self._ledger.get(choice.binding.id)
        if picker is None or picker.kind is not ShowingKind.PICKER or picker.user_id != user_id:
            logger.info(f"[OwnerInbox] user={user_id[:8]} a picker press that is not this user's picker; ignored")
            return None
        ticked = [row.type_id for row in picker.rows if row.type_id in choice.selected]
        if not ticked:
            strings = await self._digests.strings(user_id)
            await self._chat.keep_picker(user_id, picker, strings(UIMessage.OWNER_INBOX_PICKER_PICK_ONE))
            return None
        await self._chat.run_picked(user_id, account_id, ticked, picker)
        return None
