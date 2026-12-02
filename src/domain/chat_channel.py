"""What a chat platform says about one channel (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.6): who can read it and how
many members it has. `$project` reads it before binding a channel, so a project's workroom is never a public channel, a
group conversation or a channel shared outside the owner's workspace.

The module holds one enum and its record on purpose, waiving the one-public-class rule.
"""
from dataclasses import dataclass
from enum import Enum


class ChannelVisibility(str, Enum):
    """Who can find and read the channel: anyone in the workspace, its members only, or a direct conversation."""
    PUBLIC = "public"
    PRIVATE = "private"
    DM = "dm"
    GROUP_DM = "group_dm"


@dataclass(frozen=True)
class ChannelInfo:
    """One channel as the platform describes it now."""
    channel_id: str
    visibility: ChannelVisibility
    shared_outside: bool        # shared with another organisation or workspace, or an invitation to share pending
    member_count: int           # every member the platform counts, the owner and the bot included (people and apps)

    def others(self) -> int:
        """The members besides the owner and the bot."""
        return max(0, self.member_count - 2)
