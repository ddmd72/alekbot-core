"""MemorySaveConfirmation — `$memory save CODE` and its confirm button (MEMORY_FACT_CONFIRMATION_RFC, decision
`confirm_command_button.md`).

`MemoryFactService.confirm` appends the confirmed facts to history as one user/model pair (so the consolidator reads them
as the owner's own statement), the chat session of the channel the confirmation came from as the fallback when the
draft names none, and deletes the draft only after that; a failed append keeps it for a retry. Answers:
- saved: `MEMORY_SAVED` with the count, the button gone;
- no such draft (wrong, expired or used code): `MEMORY_DRAFT_NOT_FOUND`, the button gone;
- an unexpected error (logged): `MEMORY_UNAVAILABLE`, the button kept (the draft is still there to retry).

The typed command checks the code's shape before it calls here (`ConversationHandler`)."""
from typing import TYPE_CHECKING, Callable, Optional, Tuple

from ...domain.confirm_command import MEMORY_SAVE, ConfirmationResult, Family
from ...domain.exceptions import MemoryDraftNotFound
from ...domain.ui_messages import UIMessage
from ...ports.command_confirmation_port import CommandConfirmationPort
from ...utils.logger import logger

if TYPE_CHECKING:
    from ..memory_fact_service import MemoryFactService


class MemorySaveConfirmation(CommandConfirmationPort):

    def __init__(self, memory_facts: "MemoryFactService") -> None:
        self._memory_facts = memory_facts

    @property
    def families(self) -> Tuple[Family, ...]:
        return (MEMORY_SAVE,)

    async def confirm(
        self, user_id: str, account_id: str, code: str, session_id: str, strings: Callable[[UIMessage], str],
        channel_id: Optional[str] = None,
    ) -> ConfirmationResult:
        try:
            count = await self._memory_facts.confirm(user_id, code, fallback_session_id=session_id)
        except MemoryDraftNotFound as e:
            logger.info("ℹ️ [MemorySave] no draft %r for user %s: %s", code, user_id[:8], e)
            return ConfirmationResult(strings(UIMessage.MEMORY_DRAFT_NOT_FOUND).format(code=code))
        except Exception as e:
            # The service deletes the draft only after the append, so it is still there to retry.
            logger.error("❌ [MemorySave] save %r failed for user %s: %s", code, user_id[:8], e, exc_info=True)
            return ConfirmationResult(strings(UIMessage.MEMORY_UNAVAILABLE), keep_button=True)
        return ConfirmationResult(strings(UIMessage.MEMORY_SAVED).format(count=count))
