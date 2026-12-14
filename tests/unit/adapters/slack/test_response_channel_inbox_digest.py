"""Slack posts the owner inbox digest and redraws it (VOICE_NOTES_RFC §9.6): the ref it returns is the answer's channel."""
import pytest
from unittest.mock import AsyncMock

from src.adapters.slack.response_channel import SlackResponseChannel
from src.domain.language import LanguageCode
from src.domain.messaging import MessageRef, RichContent
from tests.support.owner_inbox_digest_samples import content


def _channel(channel_id: str = "U001") -> SlackResponseChannel:
    client = AsyncMock()
    client.chat_postMessage.return_value = {"ok": True, "channel": "D001", "ts": "1700000000.000100"}
    return SlackResponseChannel(client, channel_id, "token", language=LanguageCode.EN)


async def test_the_digest_is_posted_as_blocks_and_the_ref_names_the_dm_the_answer_reports():
    channel = _channel("U001")
    ref = await channel.send_rich_content(content())
    assert ref == MessageRef("slack", "D001", "1700000000.000100")
    call = channel.client.chat_postMessage.await_args.kwargs
    assert call["channel"] == "U001"
    assert call["thread_ts"] is None
    assert [b["type"] for b in call["blocks"]][:3] == ["section", "section", "actions"]
    assert "1 · Voice notes · 08:30" in call["text"]


async def test_update_rich_content_calls_chat_update_with_the_ts_and_the_blocks():
    channel = _channel("D001")
    await channel.update_rich_content("1700000000.000100", content())
    call = channel.client.chat_update.await_args.kwargs
    assert call["channel"] == "D001" and call["ts"] == "1700000000.000100"
    assert call["blocks"][0]["text"]["text"] == "Your inbox: 2 to decide"
    assert "Voice notes" in call["text"]


async def test_a_slack_error_on_update_is_raised():
    channel = _channel("D001")
    channel.client.chat_update.side_effect = RuntimeError("boom")
    with pytest.raises(RuntimeError):
        await channel.update_rich_content("1700000000.000100", content())


async def test_only_a_digest_can_be_updated():
    with pytest.raises(NotImplementedError):
        await _channel().update_rich_content("1.1", RichContent(content_type="table", data={}, fallback_text="x"))
