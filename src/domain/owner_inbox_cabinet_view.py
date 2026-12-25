"""What the Cabinet's Inbox tab shows of the owner inbox (VOICE_NOTES_RFC §9.8): the list of notes with their status.

Waived on purpose (one view concept, several small types): `CabinetStatus` is a note's status as the tab names it and
`status_of` the one rule that maps an item's state to it; `InboxCard` (with `InboxCardFile`, `InboxCardLine`,
`Speaker`, `SenderKind` and `card_title`) is what a type renders of an item, structured, so the page reads fields and
parses no text;
`CabinetInboxEntry` is one item as the tab reads it;
`CabinetProcessResult` is what the tab's service answers to "Process now"; `BoxRunState`, `BoxRun` and `box_run` are a
box's run as the tab shows it, derived from the stored schedule state; `CabinetBox` is one box (a registered type) with
it, and whether its items go on only on the owner's press (`press_only`: no Process now, no schedule, one Send per item).

Statuses (§9.8): **new** (`pending`: waiting for its run, with the type's next scheduled run, or none under a schedule on
no clock), **processing** (`received`: being prepared), **handed** (`done`: handed to the bot, with when), **failed**
(with the step and Retry). A discarded (empty) note and an expired one are listed nowhere.

A box's run (`box_run`, derived, never stored): **running** while the run lock is held (with the progress the run
reported, if any); **queued** while the owner's Process now is fresher than `QUEUED_FOR` and no run holds the lock (a
task that never starts stops showing after that); **interrupted** when a lock ended without the run's end being recorded
(no `last_result` finished after the run's start); else **idle**.

An item's card (`InboxItemTypePort.render`): `title` (one line), `text` (the lines the page shows, in order), `files`
(name, kind, size in bytes), who sent it (`sender` and `sender_kind`: an app connected by OAuth, or a program holding
the owner's inbox key, whose `sender` is the key's label joined at view time; None: recorded by the owner, a voice
note), a voice note's or a call's `duration_s`, a voice note's `cut_short` and verbatim `file`, and a call's `lines`
(who spoke, `Speaker`, and what was said, in order; the page names the speaker in the UI language and never a language) and the name of the
`course` it belongs to, in the UI language.
An empty `title` is one the type has not made (yet): the page shows its own line for the type. All of it is the
sender's or the type's text, shown escaped.

Public interface:
    SenderKind, InboxCardFile, Speaker, InboxCardLine, InboxCard, card_title(line) -> str
    CabinetStatus, status_of, CabinetInboxEntry, CabinetProcessResult
    QUEUED_FOR, BoxRunState, BoxRun, box_run(schedule, now) -> BoxRun, CabinetBox
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Mapping, Optional, Tuple

from .owner_inbox import RUN_LOCK_FOR, InboxRunSummary, InboxScheduleState, OwnerInboxState

QUEUED_FOR = timedelta(minutes=10)      # a Process now whose task has not taken the lock shows "queued" this long
TITLE_MAX = 80                          # a card's title is cut here, at a word where one is near


class SenderKind(str, Enum):
    APP = "app"                         # an app the owner connected by OAuth: `sender` is its name
    KEY = "key"                         # a program holding an inbox key: `sender` is the key's label (None: deleted)


@dataclass(frozen=True)
class InboxCardFile:
    """One file of an item: its name as sent, its kind (`attachment_kind` value) and size in bytes (None: unknown)."""
    name: str
    kind: str
    size: Optional[int] = None


class Speaker(str, Enum):
    OWNER = "owner"                     # the owner (the learner on a lesson call)
    LELIK = "lelik"                     # the voice companion


@dataclass(frozen=True)
class InboxCardLine:
    """One line of a call: who said it and what was said."""
    who: Speaker
    text: str


@dataclass(frozen=True)
class InboxCard:
    """What a type renders of an item for the Cabinet (module docstring). `key_connection` is the inbox key's
    connection id an item sent with a key names, for the label join; it never leaves the server."""
    title: str
    text: Tuple[str, ...] = ()
    files: Tuple[InboxCardFile, ...] = ()
    sender: Optional[str] = None
    sender_kind: Optional[SenderKind] = None
    key_connection: Optional[str] = None
    duration_s: Optional[float] = None
    cut_short: bool = False
    file: Optional[str] = None
    lines: Tuple[InboxCardLine, ...] = ()
    course: Optional[str] = None


def card_title(line: str) -> str:
    """A card's title from its first line: whole up to `TITLE_MAX` characters, else cut at the last word that fits
    (mid-word when the first word is longer) with an ellipsis."""
    line = " ".join(line.split())
    if len(line) <= TITLE_MAX:
        return line
    head = line[:TITLE_MAX]
    space = head.rfind(" ")
    return (head[:space] if space > TITLE_MAX // 2 else head).rstrip() + "\u2026"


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
    """One item as the tab shows it. `card` is the type's structured rendering (None: its render failed; the page still
    lists the item). `status_at` is when the item entered its status (handed: when it was handed). `schedule` is the
    type's effective schedule for this owner (`daily`, `interval`, `immediate`, `on_demand`) and `next_run_at` its next
    scheduled run (None: on no clock, or not computed yet); both are set for a new item only. `failed_step` names the
    step a failed item stopped at. `read_note` is why a handed item was not (fully) read, as a code the page localises
    (None: read, or unknown)."""
    item_id: str
    type_id: str
    status: CabinetStatus
    occurred_at: datetime
    received_at: datetime
    status_at: datetime
    card: Optional[InboxCard] = None
    schedule: Optional[str] = None
    next_run_at: Optional[datetime] = None
    failed_step: Optional[str] = None
    read_note: Optional[str] = None


class CabinetProcessResult(str, Enum):
    STARTED = "started"             # the type's run is queued
    NOTHING = "nothing"             # no item of the type is new: nothing queued
    UNKNOWN_TYPE = "unknown_type"   # not a registered type
    NOT_STARTED = "not_started"     # the run could not be queued (logged)
    PRESS_ONLY = "press_only"       # the type's items go on only one at a time, on the owner's press: nothing queued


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
    box whose runs predate `last_result`). `press_only`: the box's items go on only on the owner's press on one item
    (`InboxInvariants.press_only`): it has no Process now and no schedule."""
    type_id: str
    run: BoxRun
    last_result: Optional[InboxRunSummary] = None
    last_run_at: Optional[datetime] = None
    press_only: bool = False
