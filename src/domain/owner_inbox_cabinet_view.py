"""What the Cabinet's Inbox tab shows of the owner inbox (VOICE_NOTES_RFC §9.8): the list of notes with their status.

Waived on purpose (one view concept, several small types): `CabinetStatus` is a note's status as the tab names it and
`status_of` the one rule that maps an item's state to it; `CabinetInboxEntry` is one item as the tab reads it;
`CabinetProcessResult` is what the tab's service answers to "Process now"; `BoxRunState`, `BoxRun` and `box_run` are a
box's run as the tab shows it, derived from the stored schedule state; `CabinetBox` is one box (a registered type) with it.

Statuses (§9.8): **new** (`pending`: waiting for its run, with the type's next scheduled run, or none under a schedule on
no clock), **processing** (`received`: being prepared), **handed** (`done`: handed to the bot, with when), **failed**
(with the step and Retry). A discarded (empty) note and an expired one are listed nowhere.

A box's run (`box_run`, derived, never stored): **running** while the run lock is held (with the progress the run
reported, if any); **queued** while the owner's Process now is fresher than `QUEUED_FOR` and no run holds the lock (a
task that never starts stops showing after that); **interrupted** when a lock ended without the run's end being recorded
(no `last_result` finished after the run's start); else **idle**.

Public interface:
    CabinetStatus, status_of, CabinetInboxEntry, CabinetProcessResult
    QUEUED_FOR, BoxRunState, BoxRun, box_run(schedule, now) -> BoxRun, CabinetBox
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Mapping, Optional, Tuple

from .owner_inbox import RUN_LOCK_FOR, InboxRunSummary, InboxScheduleState, OwnerInboxState

QUEUED_FOR = timedelta(minutes=10)      # a Process now whose task has not taken the lock shows "queued" this long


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


class BoxRunState(str, Enum):
    IDLE = "idle"
    QUEUED = "queued"                   # asked for, its task not running yet
    RUNNING = "running"                 # the run lock is held
    INTERRUPTED = "interrupted"         # a run's lock ended without its end recorded (the run died)


@dataclass(frozen=True)
class BoxRun:
    """A box's run now. `requested_at` is set when queued; `started_at` (the lock's start), `done` and `total` (the
    progress the run reported; None when its type reports none) when running or interrupted."""
    state: BoxRunState
    requested_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    done: Optional[int] = None
    total: Optional[int] = None


def box_run(schedule: Optional[InboxScheduleState], now: datetime) -> BoxRun:
    """The box's run at `now`, from its stored schedule state (None: the box never received anything: idle)."""
    if schedule is None:
        return BoxRun(BoxRunState.IDLE)
    lock_until = schedule.lock_until
    started = lock_until - RUN_LOCK_FOR if lock_until is not None else None
    if lock_until is not None and lock_until >= now:
        return BoxRun(BoxRunState.RUNNING, started_at=started, done=schedule.run_done, total=schedule.run_total)
    requested = schedule.requested_at
    if requested is not None and now - requested < QUEUED_FOR:
        return BoxRun(BoxRunState.QUEUED, requested_at=requested)
    last = schedule.last_result
    if started is not None and (last is None or last.finished_at < started):
        return BoxRun(BoxRunState.INTERRUPTED, started_at=started, done=schedule.run_done, total=schedule.run_total)
    return BoxRun(BoxRunState.IDLE)


@dataclass(frozen=True)
class CabinetBox:
    """One box (a registered type, in registration order) as the tab shows it: its run now, the last run that had items
    (`last_result`, None before the first) and `last_run_at`, the last run that finished its work (the fallback for a
    box whose runs predate `last_result`)."""
    type_id: str
    run: BoxRun
    last_result: Optional[InboxRunSummary] = None
    last_run_at: Optional[datetime] = None
