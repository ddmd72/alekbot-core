"""`$help` delivers the command reference as a Markdown file, not a chat message that adapters truncate."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.language import LanguageCode
from src.domain.messaging import MessageContext
from src.domain.settings import ConsolidationSettings
from src.domain.ui_messages import UIMessage
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.services.localization_service import LocalizationService

_LOC = LocalizationService(FileLocalizationAdapter())


def _text(lang: str, message: UIMessage) -> str:
    return _LOC.get_ui_string(LanguageCode.from_str(lang), message)


def _handler() -> ConversationHandler:
    return ConversationHandler(
        coordinator=MagicMock(), agent_factory=MagicMock(),
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        localization=_LOC, commands=CommandServices(), channel_binding_service=None)


def _channel(send_file_error: Exception | None = None) -> MagicMock:
    channel = MagicMock()
    channel.send_message = AsyncMock()
    channel.send_file = AsyncMock(side_effect=send_file_error)
    return channel


async def _run_help(channel: MagicMock, lang: str) -> None:
    context = MessageContext(text="$help", session_id="user-1:C-chat", user_id="user-1",
                             account_id="acct-1", language=lang, attachments=[],
                             metadata={"platform": "slack", "channel": "C-chat"})
    await _handler().handle_command("help", context, channel)


@pytest.mark.parametrize("lang", ["uk", "en", "fr", "es"])
async def test_help_sends_one_markdown_file_and_no_chat_message(lang):
    channel = _channel()
    await _run_help(channel, lang)
    channel.send_file.assert_awaited_once()
    kwargs = channel.send_file.await_args.kwargs
    assert kwargs["filename"] == "commands.md"
    assert kwargs["content"] == _text(lang, UIMessage.COMMANDS_HELP).encode("utf-8")
    assert kwargs["title"] == _text(lang, UIMessage.COMMANDS_HELP_TITLE)
    channel.send_message.assert_not_awaited()


async def test_help_falls_back_to_the_text_when_the_file_fails():
    channel = _channel(RuntimeError("upload failed"))
    await _run_help(channel, "en")
    channel.send_message.assert_awaited_once()
    assert channel.send_message.await_args.args[0] == _text("en", UIMessage.COMMANDS_HELP)


@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
def test_commands_help_is_markdown_not_chat_markup(lang):
    text = _text(lang, UIMessage.COMMANDS_HELP)
    assert text.startswith("# ")
    assert "•" not in text
    assert not [ln for ln in text.splitlines() if ln.startswith("*")]
