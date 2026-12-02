"""SlackChannelInfoAdapter — one channel as Slack describes it (`conversations.info`), for `$project`'s bind checks
(docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.6).

Scopes: `channels:read` (a public channel), `groups:read` (a private one), `mpim:read` / `im:read` (a group or direct
conversation). A missing scope is `SlackApiError` `missing_scope`: logged with the scope Slack names, then re-raised,
so the caller refuses the bind (fail closed).
"""
from typing import Any

from slack_sdk.errors import SlackApiError

from ...domain.chat_channel import ChannelInfo, ChannelVisibility
from ...ports.chat_channel_info_port import ChatChannelInfoPort
from ...utils.logger import logger


class SlackChannelInfoAdapter(ChatChannelInfoPort):
    """`ChatChannelInfoPort` over the Slack `AsyncWebClient`. First match decides the visibility: `is_im` → DM,
    `is_mpim` → group DM, `is_private` or the legacy `is_group` → private, else public. `shared_outside` is any of
    `is_ext_shared` (Slack Connect), `is_pending_ext_shared` and `is_shared` (also a channel shared with another
    workspace of an Enterprise organisation: refused too, fail closed). `num_members` counts people and apps; a channel
    reported without it raises (a count is never invented)."""

    def __init__(self, client: Any) -> None:
        self._client = client

    async def describe(self, channel_id: str) -> ChannelInfo:
        try:
            resp = await self._client.conversations_info(channel=channel_id, include_num_members=True)
        except SlackApiError as e:
            error = e.response.get("error") if e.response is not None else None
            needed = e.response.get("needed") if e.response is not None and error == "missing_scope" else None
            if needed:
                logger.error("[ChannelInfo] conversations.info failed for %s: %s (needed scope: %s)",
                             channel_id, error, needed)
            else:
                logger.error("[ChannelInfo] conversations.info failed for %s: %s", channel_id, error)
            raise
        channel = resp["channel"]
        if channel.get("is_im"):
            visibility = ChannelVisibility.DM
        elif channel.get("is_mpim"):
            visibility = ChannelVisibility.GROUP_DM
        elif channel.get("is_private") or channel.get("is_group"):
            visibility = ChannelVisibility.PRIVATE
        else:
            visibility = ChannelVisibility.PUBLIC
        shared = bool(channel.get("is_ext_shared") or channel.get("is_pending_ext_shared") or channel.get("is_shared"))
        members = channel.get("num_members")
        if members is None and visibility is not ChannelVisibility.DM:
            raise ValueError(f"conversations.info for {channel_id} returned no member count")
        return ChannelInfo(channel_id=channel_id, visibility=visibility, shared_outside=shared,
                           member_count=int(members or 0))
