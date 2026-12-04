"""Inbox items for tests of the project inbox (docs/10_rfcs/PROJECT_INBOX_RFC.md): one builder, so the store kit, the
turn path and Smart's tests hand the same shape around. Examples from the invented universe: the garden-shed project
and its roofing felt."""
from datetime import datetime, timezone
from typing import Any

from src.domain.project_inbox import (
    InboxAddressee,
    InboxItem,
    InboxSource,
    InboxSourceKind,
    InboxWhose,
    inbox_item_id,
)

T0 = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
SLUG = "garden-shed"


def inbox_item(text: str = "The roofing felt (10 m²) is ordered; it arrives on Friday.", *, user_id: str = "u1",
               slug: str = SLUG, sender_turn: str = "chat:turn-1", created_at: datetime = T0,
               source: InboxSourceKind = InboxSourceKind.MAIN_CHAT, source_ref: str = "",
               quote: str = "", file_ref: Any = None, account_id: str = "acc-1") -> InboxItem:
    """A `new` item; `quote` makes it the owner's words (a background source is always the sender's judgement)."""
    whose = InboxWhose.OWNER_WORDS if quote else InboxWhose.SENDER_JUDGEMENT
    return InboxItem(
        item_id=inbox_item_id(sender_turn, slug, quote, text), user_id=user_id, account_id=account_id,
        addressee=InboxAddressee(ref=slug), source=InboxSource(kind=source, ref=source_ref, turn_id=sender_turn),
        whose=whose, quoted_owner_words=quote, text=text, file_ref=file_ref, created_at=created_at)
