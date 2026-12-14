"""OwnerInboxChoice: a press of a button on an owner inbox digest (VOICE_NOTES_RFC §9.6).

The button's binding is `owner_inbox:<item id>.<revision>` and its option id the decision's name (`item_binding`). The
Slack route queued the press and `InteractiveChoiceService` resolved the clicker to one of our users; the decision is made
for THAT user (the core refuses another user's item itself: nothing in the binding names an owner), through
`OwnerInboxDecisions`, which redraws every message that showed the item, this one included. So the handler has nothing of
its own to show: it answers None and `InteractiveChoiceService` redraws nothing.
"""
from typing import TYPE_CHECKING, Optional

from ..domain.choice_outcome import ChoiceOutcome
from ..domain.interactive_choice import InteractiveChoice
from ..domain.owner_inbox_digest import OWNER_INBOX_KIND, parse_item_binding_id
from ..domain.owner_inbox_proposal import InboxSurface
from ..ports.choice_handler_port import ChoiceHandlerPort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .owner_inbox_decisions import OwnerInboxDecisions


class OwnerInboxChoice(ChoiceHandlerPort):
    def __init__(self, decisions: "OwnerInboxDecisions") -> None:
        self._decisions = decisions

    @property
    def kind(self) -> str:
        return OWNER_INBOX_KIND

    async def handle(self, choice: InteractiveChoice, user_id: str, account_id: str) -> Optional[ChoiceOutcome]:
        parsed = parse_item_binding_id(choice.binding.id)
        if parsed is None:
            logger.warning(f"[OwnerInbox] user={user_id[:8]} a press with a malformed binding; ignored")
            return None
        item_id, revision = parsed
        outcome = await self._decisions.decide(item_id, revision, choice.option_id, InboxSurface.CHAT, user_id=user_id)
        logger.info(f"[OwnerInbox] user={user_id[:8]} id={item_id[:8]} press {choice.option_id}: {outcome.kind.value}")
        return None
