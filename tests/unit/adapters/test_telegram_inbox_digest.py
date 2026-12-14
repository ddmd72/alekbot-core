"""Telegram posts the owner inbox digest literally and edits it literally (VOICE_NOTES_RFC §9.6)."""
import pytest
from unittest.mock import AsyncMock, MagicMock

from telegram import Bot

from src.adapters.telegram.response_channel import TelegramResponseChannel
from src.domain.messaging import MessageRef, RichContent
from tests.support.owner_inbox_digest_samples import content, digest, entry


def _channel():
    bot = AsyncMock(spec=Bot)
    bot.send_message.return_value = MagicMock(message_id=555)
    return TelegramResponseChannel(bot=bot, chat_id=1001), bot


async def test_the_digest_goes_out_as_literal_text_and_the_ref_is_returned():
    channel, bot = _channel()
    ref = await channel.send_rich_content(content(digest(entries=(entry(1, lines=("*bold* _x_ `y`",)),))), thread_id="7")
    assert ref == MessageRef("telegram", "1001", "555")
    kwargs = bot.send_message.await_args.kwargs
    assert kwargs["parse_mode"] is None
    assert "message_thread_id" not in kwargs or kwargs["message_thread_id"] is None
    assert "*bold* _x_ `y`" in kwargs["text"]
    assert "1 · Voice notes · 08:30" in kwargs["text"]


async def test_the_text_fits_the_platforms_message_length():
    channel, bot = _channel()
    big = digest(count=1, entries=(entry(1, lines=("z" * 9000,)),))
    await channel.send_rich_content(content(big))
    assert len(bot.send_message.await_args.kwargs["text"]) <= channel.max_message_length


async def test_the_edit_is_literal_too():
    channel, bot = _channel()
    await channel.update_rich_content("555", content())
    kwargs = bot.edit_message_text.await_args.kwargs
    assert kwargs["parse_mode"] is None
    assert kwargs["message_id"] == 555 and kwargs["chat_id"] == 1001
    assert len(kwargs["text"]) <= channel.max_message_length


async def test_a_failed_edit_is_raised():
    channel, bot = _channel()
    bot.edit_message_text.side_effect = RuntimeError("gone")
    with pytest.raises(RuntimeError):
        await channel.update_rich_content("555", content())


async def test_only_a_digest_can_be_updated():
    channel, _ = _channel()
    with pytest.raises(NotImplementedError):
        await channel.update_rich_content("1", RichContent(content_type="table", data={}, fallback_text="x"))


async def test_a_long_entry_cut_to_fit_offers_no_accept_while_a_short_one_keeps_it():
    channel, bot = _channel()
    await channel.send_rich_content(content(digest(count=2, entries=(entry(1), entry(2, lines=("z" * 9000,))))))
    text = bot.send_message.await_args.kwargs["text"]
    first, second = text.split("\n\n")[1:3]
    assert "— Accept  To Cabinet" in first
    assert "— To Cabinet" in second and "Accept" not in second
