"""The notification service as the owner inbox's digest sees it, for tests: it keeps the posted and the edited
`RichContent` per `MessageRef`. `ui_strings` is the real English UI strings; `no_channel` switches the owner's channel off
(an inactive user); `cannot_edit` makes an update fail."""
from typing import Callable, Dict, List, Optional

from src.domain.messaging import MessageRef, RichContent
from src.domain.ui_messages import UIMessage
from src.locales import en


class FakeNotifier:
    def __init__(self, platform: str = "slack", channel_id: str = "D001") -> None:
        self.platform = platform
        self.channel_id = channel_id
        self.no_channel = False
        self.cannot_edit = False
        self.posted: List[RichContent] = []
        self.refs: List[MessageRef] = []
        self.latest: Dict[MessageRef, RichContent] = {}
        self.edits: List[MessageRef] = []

    async def post_rich_content(self, user_id: str, content: RichContent) -> Optional[MessageRef]:
        if self.no_channel:
            return None
        ref = MessageRef(self.platform, self.channel_id, f"1700000000.{len(self.refs) + 1:06d}")
        self.posted.append(content)
        self.refs.append(ref)
        self.latest[ref] = content
        return ref

    async def update_rich_content(self, ref: MessageRef, content: RichContent) -> bool:
        if self.cannot_edit:
            return False
        self.edits.append(ref)
        self.latest[ref] = content
        return True

    async def ui_strings(self, user_id: str) -> Callable[[UIMessage], str]:
        return lambda message: en.UI_STRINGS[message.value]
