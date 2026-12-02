"""SlackChannelInfoAdapter at the SDK boundary (docs/how_to/ADAPTER_WIRE_TESTING.md): a fake `AsyncWebClient` records the
`conversations.info` call and answers the payload shapes Slack sends; the mapping to `ChannelInfo` and the fail-closed
errors are pinned."""
import logging
from typing import Any, Dict, List

import pytest
from slack_sdk.errors import SlackApiError

from src.adapters.slack.channel_info_adapter import SlackChannelInfoAdapter
from src.domain.chat_channel import ChannelInfo, ChannelVisibility


class Client:
    def __init__(self, channel: Dict[str, Any] = None, error: Dict[str, Any] = None) -> None:
        self.channel = channel
        self.error = error
        self.calls: List[Dict[str, Any]] = []

    async def conversations_info(self, **kwargs: Any) -> Dict[str, Any]:
        self.calls.append(kwargs)
        if self.error is not None:
            raise SlackApiError("error", self.error)
        return {"ok": True, "channel": self.channel}


V = ChannelVisibility


@pytest.mark.parametrize("payload, visibility, shared", [
    ({"is_channel": True, "num_members": 7}, V.PUBLIC, False),
    ({"is_channel": True, "is_private": True, "num_members": 7}, V.PRIVATE, False),
    ({"is_group": True, "num_members": 7}, V.PRIVATE, False),
    ({"is_im": True, "num_members": 7}, V.DM, False),
    ({"is_mpim": True, "is_private": True, "num_members": 7}, V.GROUP_DM, False),
    ({"is_private": True, "is_ext_shared": True, "num_members": 7}, V.PRIVATE, True),
    ({"is_private": True, "is_pending_ext_shared": True, "num_members": 7}, V.PRIVATE, True),
    ({"is_channel": True, "is_shared": True, "num_members": 7}, V.PUBLIC, True),
], ids=["public", "private", "legacy-group", "im", "mpim", "ext-shared", "pending-share", "shared"])
async def test_the_payload_maps_to_the_channel_info(payload, visibility, shared):
    client = Client({"id": "C0PROJ1", **payload})
    assert await SlackChannelInfoAdapter(client).describe("C0PROJ1") == ChannelInfo("C0PROJ1", visibility, shared, 7)
    assert client.calls == [{"channel": "C0PROJ1", "include_num_members": True}]


async def test_a_channel_without_a_member_count_raises_and_a_dm_does_not():
    with pytest.raises(ValueError, match="no member count"):
        await SlackChannelInfoAdapter(Client({"is_private": True})).describe("C0PROJ1")
    assert (await SlackChannelInfoAdapter(Client({"is_im": True})).describe("D0DM1")).member_count == 0


async def test_a_missing_scope_is_logged_with_the_scope_and_re_raised(caplog):
    client = Client(error={"ok": False, "error": "missing_scope", "needed": "groups:read"})
    with caplog.at_level(logging.ERROR), pytest.raises(SlackApiError):
        await SlackChannelInfoAdapter(client).describe("C0PROJ1")
    assert "needed scope: groups:read" in caplog.text and "C0PROJ1" in caplog.text


async def test_an_unknown_channel_is_logged_and_re_raised(caplog):
    client = Client(error={"ok": False, "error": "channel_not_found"})
    with caplog.at_level(logging.ERROR), pytest.raises(SlackApiError):
        await SlackChannelInfoAdapter(client).describe("C0GONE")
    assert "conversations.info failed for C0GONE: channel_not_found" in caplog.text
