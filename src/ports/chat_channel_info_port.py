"""Port: what a chat platform says about one channel (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.6)."""
from abc import ABC, abstractmethod

from ..domain.chat_channel import ChannelInfo


class ChatChannelInfoPort(ABC):
    """One channel's visibility, sharing and member count, read from the platform.

    Justified as a port: a system boundary (Slack `conversations.info`) with an in-memory substitute in the service
    tests. Only Slack implements it: a project channel is a Slack channel.
    """

    @abstractmethod
    async def describe(self, channel_id: str) -> ChannelInfo:
        """What the platform says about the channel now; never cached. Errors propagate (the caller refuses
        fail-closed): a missing permission, an unknown channel, a channel the bot is not in, a network error."""
