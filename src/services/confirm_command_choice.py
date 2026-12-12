"""ConfirmCommandChoice — a press of the Slack confirm button on the message of a command confirmed by code
(`$memory save`, `$skill save`, `$drive-notes erase[-all]`): the same confirmation as the pasted command (decision
`confirm_command_button.md`).

The button is the `confirm_command` binding of the shared interactive-message mechanism: the Slack route queues the
press, `InteractiveChoiceService` resolves the clicker through IAM (an unknown or locked user stops there, nothing done)
and hands the choice here with the resolved user. The binding's id names the owner (his platform user id) and the
command (`domain.confirm_command.binding_id`).

1. An unparsable binding or a family no confirmation answers: WARNING, None (nothing done, nothing shown).
2. Owner check: the clicker's platform user id must be the owner's in the binding. Another user's press (a shared
   channel) is None: nothing confirmed, nothing shown on the owner's message.
3. The confirmation is the family's `CommandConfirmationPort.confirm`, the command's own call, with the chat session of
   the channel the button sits in (`<user_id>:<channel_id>`) and the owner's UI strings; its answer is the note shown in
   place of the button, and the button stays only when the result keeps it (the code still works later).

A failed language read raises before anything is written, so the worker task is retried (`InteractiveChoiceService`'s
rule); a confirmation never raises (an unexpected error is its "unavailable" answer, button kept).
"""
from typing import Mapping, Optional

from ..domain.choice_outcome import ChoiceOutcome
from ..domain.confirm_command import (
    BUTTON_LABELS, CONFIRM_COMMAND_KIND, Family, confirm_button_message, parse_binding_id,
)
from ..domain.interactive_choice import InteractiveChoice
from ..domain.messaging import session_id_for
from ..domain.ui_messages import UIMessage
from ..ports.choice_handler_port import ChoiceHandlerPort
from ..ports.command_confirmation_port import CommandConfirmationPort
from ..ports.language_service_port import LanguageServicePort
from ..ports.localization_port import LocalizationPort
from ..utils.logger import logger


class ConfirmCommandChoice(ChoiceHandlerPort):

    def __init__(self, confirmations: Mapping[Family, CommandConfirmationPort], language: LanguageServicePort,
                 localization: LocalizationPort) -> None:
        self._confirmations = dict(confirmations)
        self._language = language
        self._localization = localization

    @property
    def kind(self) -> str:
        return CONFIRM_COMMAND_KIND

    async def handle(self, choice: InteractiveChoice, user_id: str, account_id: str) -> Optional[ChoiceOutcome]:
        parsed = parse_binding_id(choice.binding.id)
        if parsed is None:
            logger.warning(f"[ConfirmCommand] button user={user_id[:8]}: an unparsable binding; ignored")
            return None
        owner, command = parsed
        if choice.platform_user_id != owner:
            logger.info(f"[ConfirmCommand] button user={user_id[:8]} {command.family}: not the clicker's message; "
                        "ignored")
            return None
        confirmation = self._confirmations.get(command.family)
        label = BUTTON_LABELS.get(command.family)
        if confirmation is None or label is None:
            logger.warning(f"[ConfirmCommand] button user={user_id[:8]}: no confirmation for {command.family}; ignored")
            return None
        lang = await self._language.resolve_ui_language(user_id)

        def strings(message: UIMessage) -> str:
            return self._localization.get_ui_string(lang, message)

        message = confirm_button_message(owner, command, strings(label))
        channel_id = choice.message_ref.channel_id
        result = await confirmation.confirm(user_id, account_id, command.code, session_id_for(user_id, channel_id),
                                            strings, channel_id=channel_id)
        logger.info(f"[ConfirmCommand] button user={user_id[:8]} {command.family}: answered "
                    f"keep_button={result.keep_button}")
        return ChoiceOutcome(message=message, note=result.text, keep_options=result.keep_button)
