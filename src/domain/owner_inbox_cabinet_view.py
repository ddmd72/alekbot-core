"""What the Cabinet's Inbox tab shows of the owner inbox (VOICE_NOTES_RFC §9.8): the list of notes with their status.

Waived on purpose (one view concept, several small types): `CabinetStatus` is a note's status as the tab names it and
`status_of` the one rule that maps an item's state to it; `CabinetInboxEntry` is one item as the tab reads it;
`CabinetProcessResult` is what the tab's service answers to "Process now".

Statuses (§9.8): **new** (`pending`: waiting for its run, with the type's next scheduled run, or none under a schedule on
no clock), **processing** (`received`: being prepared), **handed** (`done`: handed to the bot, with when), **failed**
(with the step and Retry). A discarded (empty) note and an expired one are listed nowhere.

Public interface:
    CabinetStatus, status_of, CabinetInboxEntry, CabinetProcessResult
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Mapping, Optional, Tuple

from .owner_inbox import OwnerInboxState


class CabinetStatus(str, Enum):
    NEW = "new"
    PROCESSING = "processing"
    HANDED = "handed"
    FAILED = "failed"


_STATUS: Mapping[OwnerInboxState, CabinetStatus] = {
    OwnerInboxState.PENDING: CabinetStatus.NEW,
    OwnerInboxState.RECEIVED: CabinetStatus.PROCESSING,
    OwnerInboxState.DONE: CabinetStatus.HANDED,
    OwnerInboxState.FAILED: CabinetStatus.FAILED,
}
LISTED_STATES = frozenset(_STATUS)


def status_of(state: OwnerInboxState) -> Optional[CabinetStatus]:
    """The tab's status of an item in `state`; None for an item the tab never lists (discarded, expired)."""
    return _STATUS.get(state)


@dataclass(frozen=True)
class CabinetInboxEntry:
    """One item as the tab shows it. `lines` are the type's own rendering (plain text, shown literally: for a voice note
    its local recording time, length, a cut-short mark, the transcript and its file). `status_at` is when the item
    entered its status (handed: when it was handed). `schedule` is the type's effective schedule for this owner
    (`daily`, `interval`, `immediate`, `on_demand`) and `next_run_at` its next scheduled run (None: on no clock, or not
    computed yet); both are set for a new item only. `failed_step` names the step a failed item stopped at."""
    item_id: str
    type_id: str
    status: CabinetStatus
    occurred_at: datetime
    received_at: datetime
    status_at: datetime
    lines: Tuple[str, ...]
    schedule: Optional[str] = None
    next_run_at: Optional[datetime] = None
    failed_step: Optional[str] = None


class CabinetProcessResult(str, Enum):
    STARTED = "started"             # the type's run is queued
    NOTHING = "nothing"             # no item of the type is new: nothing queued
    UNKNOWN_TYPE = "unknown_type"   # not a registered type
    NOT_STARTED = "not_started"     # the run could not be queued (logged)
