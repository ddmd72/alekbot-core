"""CommandConfirmationPort — what a command confirmed by code does with its code, from the pasted command and from its
confirm button alike (decision `confirm_command_button.md`)."""
from abc import ABC, abstractmethod
from typing import Callable, Optional, Tuple

from src.domain.confirm_command import ConfirmationResult, Family
from src.domain.ui_messages import UIMessage


class CommandConfirmationPort(ABC):

    @property
    @abstractmethod
    def families(self) -> Tuple[Family, ...]:
        """The command families this confirmation answers (`("memory", "save")`): the first two words of the command,
        without the `$`."""

    @abstractmethod
    async def confirm(
        self, user_id: str, account_id: str, code: str, session_id: str, strings: Callable[[UIMessage], str],
        channel_id: Optional[str] = None,
    ) -> ConfirmationResult:
        """Confirm the owner's `code` and answer as the command does, in the language of `strings` (raw UI strings; the
        confirmation fills their fields). `session_id` is the chat session of the channel the confirmation came from,
        `channel_id` that channel when known (a project's workroom keeps its history in the project session).

        An expected refusal is a result (not found, refused); an unexpected error is logged and answered as the
        family's "unavailable" reply with the button kept, as the command answers it. Never raises."""
