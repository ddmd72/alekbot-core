"""The `$inbox` picker's names and its delivery ledger record (VOICE_NOTES_RFC §9.7, §14).

One `InboxShowing` per posted picker: its numbered rows, one per item type. It is what lets a reply to that message
(Telegram, where the picker is numbered rows) and a press of its OK (Slack) be matched to the types it showed. A
showing's `purge_after` is `shown_at` + `PICKER_KEEP`: nothing else ends it.

`OWNER_INBOX_PICK_KIND` is the picker's binding kind (`owner_inbox_pick:<showing id>`); `TYPE_NAMES` the types' names in
the owner's UI language (an unlisted type shows its id).

Waived on purpose (one concept): the record, its row and the picker's names.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Mapping, Tuple

from pydantic import BaseModel, ConfigDict, Field

from .messaging import MessageRef
from .ui_messages import UIMessage

PICKER_KEEP = timedelta(days=30)
OWNER_INBOX_PICK_KIND = "owner_inbox_pick"

TYPE_NAMES: Mapping[str, UIMessage] = {
    "voice_note": UIMessage.OWNER_INBOX_TYPE_VOICE_NOTE,
    "money_transaction": UIMessage.OWNER_INBOX_TYPE_MONEY_TRANSACTION,
}


@dataclass(frozen=True)
class ShownRow:
    """One numbered row of a picker: the type it runs."""
    number: int
    type_id: str


class InboxShowing(BaseModel):
    """A posted picker."""
    model_config = ConfigDict(frozen=True)

    showing_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    account_id: str = Field(min_length=1)
    ref: MessageRef
    shown_at: datetime
    rows: Tuple[ShownRow, ...] = ()
    purge_after: datetime
