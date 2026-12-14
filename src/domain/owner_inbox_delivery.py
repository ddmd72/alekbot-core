"""The owner inbox's delivery ledger record (VOICE_NOTES_RFC §9.6, §14).

One `InboxShowing` per POSTED MESSAGE: a digest (its numbered entries) or a picker (its numbered rows). It is what lets a
reply to that message be matched to the items it showed (`by_message`) and every message that showed an item be redrawn
after a decision (`showing_item`).

`purge_after` of a digest showing is None while any of its items is open; once every item of it is final (or gone) the
redraw, or the item's final hook, sets it to the final time + `PURGE_AFTER_FINAL`. A picker's is `shown_at` +
`PICKER_KEEP`: nothing else ends it.

Waived on purpose (one concept): the record and its two entry kinds.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field

from .messaging import MessageRef

PICKER_KEEP = timedelta(days=30)


class ShowingKind(str, Enum):
    DIGEST = "digest"
    PICKER = "picker"


@dataclass(frozen=True)
class ShownEntry:
    """One numbered item of a digest as it was shown: `revision` is the proposal's (the one a press or a reply quotes)."""
    number: int
    item_id: str
    revision: int
    type_id: str
    failed: bool = False
    cut: bool = False       # shown with its lines cut: a number never accepts it


@dataclass(frozen=True)
class ShownRow:
    """One numbered row of a picker: the type it runs."""
    number: int
    type_id: str


class InboxShowing(BaseModel):
    model_config = ConfigDict(frozen=True)

    showing_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    account_id: str = Field(min_length=1)
    kind: ShowingKind
    ref: MessageRef
    shown_at: datetime
    entries: Tuple[ShownEntry, ...] = ()
    summary_lines: Tuple[str, ...] = ()
    more_line: str = ""
    header_count: int = 0       # what the digest's header counted when it was posted: entries, summary counts, the rest
    rows: Tuple[ShownRow, ...] = ()
    purge_after: Optional[datetime] = None

    @property
    def item_ids(self) -> Tuple[str, ...]:
        return tuple(entry.item_id for entry in self.entries)
