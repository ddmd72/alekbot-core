"""`$guide` delivers the user guide of the context's language as a Markdown file ending with a link to its page."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.messaging import MessageContext
from src.domain.settings import ConsolidationSettings
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.locales.user_guide import available_languages, guide_for
from src.services.localization_service import LocalizationService

_LOC = LocalizationService(FileLocalizationAdapter())
_PAGE = "https://bot.example.test/cabinet/help/guide"


def _handler(page_url=_PAGE) -> ConversationHandler:
    return ConversationHandler(
        coordinator=MagicMock(), agent_factory=MagicMock(),
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        localization=_LOC, commands=CommandServices(guide_page_url=page_url), channel_binding_service=None)


def _channel(send_file_error: Exception | None = None) -> MagicMock:
    channel = MagicMock()
    channel.send_message = AsyncMock()
    channel.send_file = AsyncMock(side_effect=send_file_error)
    return channel


async def _run(handler: ConversationHandler, channel: MagicMock, lang: str) -> None:
    context = MessageContext(text="$guide", session_id="user-1:C-chat", user_id="user-1",
                             account_id="acct-1", language=lang, attachments=[],
                             metadata={"platform": "slack", "channel": "C-chat"})
    await handler.handle_command("guide", context, channel)


@pytest.mark.parametrize("lang", available_languages())
async def test_guide_sends_one_file_with_the_guide_and_the_page_link(lang):
    channel = _channel()
    await _run(_handler(), channel, lang)
    channel.send_file.assert_awaited_once()
    kwargs = channel.send_file.await_args.kwargs
    guide = guide_for(lang)
    text = kwargs["content"].decode("utf-8")
    assert kwargs["filename"] == "guide.md"
    assert kwargs["title"] == guide.title
    assert guide.title in text
    for section in guide.sections:
        assert section.title in text
    assert f"{_PAGE}?lang={lang}" in text.strip().splitlines()[-1]
    channel.send_message.assert_not_awaited()


async def test_an_unknown_language_gets_the_english_guide():
    channel = _channel()
    await _run(_handler(), channel, "xx")
    assert channel.send_file.await_args.kwargs["title"] == guide_for("en").title


async def test_without_a_wired_page_the_file_has_no_link_line():
    channel = _channel()
    await _run(_handler(page_url=None), channel, "en")
    text = channel.send_file.await_args.kwargs["content"].decode("utf-8")
    assert "/cabinet/help/guide" not in text
    assert "http" not in text.strip().splitlines()[-1]


async def test_guide_falls_back_to_the_text_when_the_file_fails():
    channel = _channel(RuntimeError("upload failed"))
    await _run(_handler(), channel, "en")
    channel.send_message.assert_awaited_once()
    sent = channel.send_message.await_args.args[0]
    assert guide_for("en").title in sent
    assert "?lang=en" in sent
