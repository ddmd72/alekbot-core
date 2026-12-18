"""The owner inbox's item and its life (docs/10_rfcs/VOICE_NOTES_RFC.md §9.2, §9.3, §9.5, §7.3).

Waived on purpose (one concept, several small types): `OwnerInboxItem` is one stored item with its state
(`OwnerInboxState`) and the step that failed it (`InboxStep`); `InboxTransition` is one precondition write; the pure
transition functions below build them; `InboxScheduleState` is the stored `(user, type)` schedule state and
`InboxRunSummary` the last run's result it keeps; `PrepareDiscard` and `HandOutcome` are what a type's `prepare` and
`hand` answer; `ReceiveOutcome`, `RetryOutcome`, `SendOutcome`, `InboxRunContext`, `InboxRunResult` and
`InboxTickReport` are what a receipt, a retry, a single send, a run and a tick answer.

Named the owner inbox to keep it apart from the project inbox (`project_inbox.py`), a project's queue of things to read.

Life (§9.3): `received` -> (`prepare`, at once) -> `pending` (new, waiting for its run) -> (`hand`, on the owner's
schedule, or at once on `$inbox` / the Cabinet's Process now) -> `done` (handed). What "hand on" means is the type's
own policy (`InboxItemTypePort.hand`, §9.4); the core knows no type. `prepare` may end an item `discarded` by the type's own rule
(an empty recording). A failed step leaves the state and counts an attempt; at `MAX_ATTEMPTS` the item is `failed` with
the step's name, and a retry puts it back where that step starts. A hand-over that did not start is not the items'
failure: they stay `pending`, no attempt is counted, and the schedule's run is retried (`InboxScheduleState.failed_runs`).
A `failed` item expires after the type's `expire_days`, counted from its failure; any open item (received, pending,
failed) of a type with a `pending_keep` expires that long after it happened (`occurred_at`). A type handed on only by the
owner's press (`press_only`) has its items handed one at a time (`send_one`), never by a run. `done`, `discarded` and
`expired` are final: a final item carries `purge_after` (then + the type's `purge_after_final`), an open item never does.

Every transition is a precondition write on `(state, state_at)` (`InboxTransition`): the store writes the new item only
while the stored one is still in the state it entered at the instant the transition was computed from, so a run, a
retry and the tick never overwrite each other.

Ids: the item's id is derived from `(user, type, source id)` (`item_id_for`), so a second upload of one source id finds
the first item, and after the item is purged its tombstone, which keeps the id and the body hash until `ID_KEEP` after
receipt (§7.3, §15). Logs use `label`, the id's first 8 characters, never a payload.

Public interface:
    MAX_ATTEMPTS, ID_KEEP, STUCK_AFTER, RUN_LOCK_FOR, SEND_LOCK_FOR, RUN_MAX_ITEMS
    OwnerInboxState, FINAL_STATES, OPEN_STATES, InboxStep, STEP_STATE, ReceiveOutcome, RetryOutcome, SendOutcome
    OwnerInboxItem, InboxTransition, IllegalTransition, InboxScheduleState, InboxRunSummary, PrepareDiscard,
    HandOutcome, InboxRunContext, InboxRunResult, InboxTickReport
    item_id_for(user_id, type_id, source_id) -> str
    received_item(...) -> OwnerInboxItem
    prepared / prepare_discarded / handed / expired / attempt_failed / retried -> InboxTransition
"""
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Awaitable, Callable, Dict, FrozenSet, Mapping, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_ATTEMPTS = 3                        # a step that fails this many times sets `failed` (§10.7)
ID_KEEP = timedelta(days=90)            # an item's id (the item, or its tombstone) is kept this long after receipt (§7.3)
STUCK_AFTER = timedelta(minutes=15)     # three ticks: a `received` item older is re-enqueued (§9.5)
# A run lock expires after the Cloud Tasks dispatch deadline (a dead run frees it): a run holds its type's hand-over,
# which may be a whole background turn, inside the run task's 30-minute deadline.
RUN_LOCK_FOR = timedelta(minutes=30)
# A single send (`send_one`, one item handed on while the owner waits for the answer) holds the same lock for less: a
# send is one hand-over of one item, seconds; a process that died mid-send frees the type's next press this soon.
SEND_LOCK_FOR = timedelta(minutes=5)
RUN_MAX_ITEMS = 50                      # the default of a type's `run_max_items`: pending items one run hands on
_LABEL_LENGTH = 8


class OwnerInboxState(str, Enum):
    RECEIVED = "received"       # stored; being prepared
    PENDING = "pending"         # prepared: new, waiting for its run
    DONE = "done"               # handed on by the type's `hand`
    DISCARDED = "discarded"     # ended by the type's own rule at prepare (an empty recording)
    EXPIRED = "expired"         # a failed item nobody retried
    FAILED = "failed"


FINAL_STATES: FrozenSet[OwnerInboxState] = frozenset(
    {OwnerInboxState.DONE, OwnerInboxState.DISCARDED, OwnerInboxState.EXPIRED})
OPEN_STATES: FrozenSet[OwnerInboxState] = frozenset(set(OwnerInboxState) - FINAL_STATES)


class InboxStep(str, Enum):
    PREPARE = "prepare"         # the only step that fails an item: a hand-over that did not start fails no item (§9.3)


STEP_STATE: Mapping[InboxStep, OwnerInboxState] = {
    InboxStep.PREPARE: OwnerInboxState.RECEIVED,
}


class ReceiveOutcome(str, Enum):
    CREATED = "created"         # a new item, `received`
    DUPLICATE = "duplicate"     # the source id is known with the same body hash: nothing written
    CONFLICT = "conflict"       # the source id is known with another body hash: nothing written (a sender bug)


class RetryOutcome(str, Enum):
    """The answer to the owner's retry of an item (the Cabinet's Retry)."""
    RETRIED = "retried"         # back where its failed step starts; that step is enqueued
    STALE = "stale"             # not failed (any more): nothing done
    NOT_FOUND = "not_found"
    OTHER_USER = "other_user"


class SendOutcome(str, Enum):
    """The answer to the owner's press on one item (`OwnerInboxService.send_one`): what happened to that one item."""
    SENT = "sent"                   # handed on by this press
    ALREADY_SENT = "already_sent"   # handed on before (an earlier press, Lelik's flag): nothing done again
    BUSY = "busy"                   # another send or run of the type holds its run lock: nothing done, press again
    NOT_FOUND = "not_found"         # no such item of the owner's, or it is gone (expired, discarded, failed)
    NO_PROJECT = "no_project"       # the type left it out: there is nowhere to hand it (it stays new)
    FAILED = "failed"               # the hand-over failed or did not start (it stays new; press again)
    LOCKED = "locked"               # the owner's account is locked: nothing done


class OwnerInboxItem(BaseModel):
    """One stored item (§9.2). `payload` is the type's own and opaque to the inbox."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    item_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    account_id: str = Field(min_length=1)
    type_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    body_hash: str = Field(min_length=1)
    received_at: datetime
    occurred_at: datetime
    state: OwnerInboxState
    state_at: datetime                          # when the item entered its state (the precondition's second half)
    payload: Dict[str, Any] = Field(default_factory=dict)
    effect_ref: Optional[str] = None            # what the type's hand-over made (its own reference)
    attempts: int = Field(default=0, ge=0)
    error: Optional[str] = None
    failed_step: Optional[InboxStep] = None
    purge_after: Optional[datetime] = None
    # Why a handed item was not (fully) read, as a code the Cabinet localises (the letter's own, else its first unread
    # attachment's: `inbox_secretary.read_note`), written at the hand-over from `HandOutcome.notes`. None: read, or
    # unknown (an item handed before the field existed); the Cabinet then shows no mark.
    read_note: Optional[str] = None

    @model_validator(mode="after")
    def _consistent(self) -> "OwnerInboxItem":
        if (self.state in FINAL_STATES) != (self.purge_after is not None):
            raise ValueError("purge_after is set exactly when the item is final")
        if (self.state is OwnerInboxState.FAILED) != (self.failed_step is not None):
            raise ValueError("failed_step is set exactly when the item is failed")
        return self

    @property
    def label(self) -> str:
        return self.item_id[:_LABEL_LENGTH]

    @property
    def is_final(self) -> bool:
        return self.state in FINAL_STATES


class IllegalTransition(ValueError):
    """A transition asked of an item whose state does not take it."""


@dataclass(frozen=True)
class InboxTransition:
    """One precondition write: store `item` only while the stored item is still `expect_state`, entered at
    `expect_state_at`."""
    item_id: str
    expect_state: OwnerInboxState
    expect_state_at: datetime
    item: OwnerInboxItem


@dataclass(frozen=True)
class InboxRunSummary:
    """What a run that had items did, kept on its schedule state until the next such run (the Cabinet shows it):
    `handed` items handed on, `not_read` of those with a read note (`OwnerInboxItem.read_note`), `left` the run's items
    still pending after it (left out by the type, or not reached when the run raised). A run with nothing to do writes
    none, so it never hides the last result."""
    finished_at: datetime
    handed: int
    not_read: int
    left: int


@dataclass(frozen=True)
class InboxScheduleState:
    """The `(user, type)` schedule state (§9.5): created with the first item of the pair. `due_at` is the next scheduled
    run (None: the type runs on no clock), `last_run_at` the last run that finished its work, the run lock is held by
    `run_id` until `lock_until`, and `failed_runs` counts the runs in a row whose hand-over did not start (reset by a run
    that finished its work): the tick retries while it is above 0 and names the retry by it, because a task name dedupes
    for about an hour (repo trap). `skill_seeded_at` is the instant a type's default skill was seeded for the user (§10.2
    step 3), `skill_seed_refusal` the reason when the seed was refused: the core stores both and never interprets them;
    only a type that seeds a default skill (the voice note, an envelope box: `OwnerInboxSkillSeed`) reads and writes
    them, so an owner-deleted skill is not seeded again.

    The run as the Cabinet shows it (never read by the schedule): `requested_at` is the owner's Process now whose task
    was enqueued and has not taken the lock yet (taking the lock clears it); `run_done` of `run_total` is the progress
    the holding run reported (cleared when a run takes the lock; a type that reports none leaves them None);
    `last_result` is the last run that had items (`InboxRunSummary`). A run's start is not stored: it is
    `lock_until - RUN_LOCK_FOR`."""
    user_id: str
    account_id: str
    type_id: str
    created_at: datetime
    due_at: Optional[datetime] = None
    last_run_at: Optional[datetime] = None
    run_id: Optional[str] = None
    lock_until: Optional[datetime] = None
    failed_runs: int = 0
    skill_seeded_at: Optional[datetime] = None
    skill_seed_refusal: Optional[str] = None
    requested_at: Optional[datetime] = None
    run_done: Optional[int] = None
    run_total: Optional[int] = None
    last_result: Optional[InboxRunSummary] = None

    @property
    def anchor(self) -> datetime:
        """What the next scheduled run counts from: the last run, else the schedule's creation."""
        return self.last_run_at or self.created_at


@dataclass(frozen=True)
class PrepareDiscard:
    """A type's `prepare` ending the item `discarded` by its own rule (an empty recording); `reason` is logged."""
    reason: str


@dataclass(frozen=True)
class HandOutcome:
    """What a type's `hand` answers. Started: `refs` maps each item handed on to a reference to what was made; those
    items become `done`, an item left out stays `pending` for the next run; `notes` maps a handed item that was not
    (fully) read to its read-note code (`OwnerInboxItem.read_note`); `left` maps an item left out to why, as a code the
    owner's press answers with (`no_project`; anything else is a failure). Not started (`started` False, `refs` empty):
    nothing changes and the schedule's run is retried (§9.5)."""
    started: bool
    refs: Mapping[str, Optional[str]] = field(default_factory=dict)
    notes: Mapping[str, str] = field(default_factory=dict)
    left: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.started and self.refs:
            raise ValueError("a hand-over that did not start hands no item")
        if not set(self.notes) <= set(self.refs):
            raise ValueError("a read note belongs to an item handed on")
        if set(self.left) & set(self.refs):
            raise ValueError("an item is either handed on or left out")

    @classmethod
    def handed(cls, refs: Mapping[str, Optional[str]], notes: Optional[Mapping[str, str]] = None,
               left: Optional[Mapping[str, str]] = None) -> "HandOutcome":
        return cls(True, dict(refs), dict(notes or {}), dict(left or {}))

    @classmethod
    def not_started(cls) -> "HandOutcome":
        return cls(False)


async def _no_progress(done: int, total: int) -> None:
    return None


@dataclass(frozen=True)
class InboxRunContext:
    """What a type's `hand` gets besides the items: whose run, the owner's zone, the run's clock, and `progress`, which
    a type that works item by item may call with how many of how many it has done (the Cabinet shows "N of M"). The
    inbox's callback never raises (a failed write is logged); the default does nothing."""
    user_id: str
    account_id: str
    zone: str
    now: datetime
    progress: Callable[[int, int], Awaitable[None]] = field(default=_no_progress, compare=False, repr=False)


@dataclass(frozen=True)
class InboxRunResult:
    """One run over one user's types. `handed`: items handed on in this run (now `done`); `not_started`: types whose
    hand-over did not start or raised (their items stay `pending`, the run is retried); `locked`: types whose run lock
    another run held (nothing run); `errors`: types not registered, or handed on only by the owner's press (nothing
    run)."""
    user_id: str
    handed: Tuple[OwnerInboxItem, ...] = ()
    not_started: Tuple[str, ...] = ()
    locked: Tuple[str, ...] = ()
    errors: Tuple[str, ...] = ()


@dataclass(frozen=True)
class InboxTickReport:
    """What one tick did: run tasks enqueued (scheduled or retried), failed items expired, items re-enqueued (stuck),
    items purged, and the pairs whose handling raised (logged)."""
    runs: int = 0
    expired: int = 0
    requeued: int = 0
    purged: int = 0
    errors: int = 0


def item_id_for(user_id: str, type_id: str, source_id: str) -> str:
    """The item's document id: one item per source id, type and user (§7.3)."""
    joined = "\x1f".join((user_id, type_id, source_id))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:32]


def received_item(*, user_id: str, account_id: str, type_id: str, source_id: str, body_hash: str,
                  payload: Mapping[str, Any], occurred_at: datetime, now: datetime) -> OwnerInboxItem:
    """A new item as `receive` stores it."""
    return OwnerInboxItem(
        item_id=item_id_for(user_id, type_id, source_id), user_id=user_id, account_id=account_id, type_id=type_id,
        source_id=source_id, body_hash=body_hash, received_at=now, occurred_at=occurred_at,
        state=OwnerInboxState.RECEIVED, state_at=now, payload=dict(payload),
    )


def _require(item: OwnerInboxItem, allowed: FrozenSet[OwnerInboxState], what: str) -> None:
    if item.state not in allowed:
        raise IllegalTransition(f"{what} does not apply to a {item.state.value} item")


def _move(item: OwnerInboxItem, **changes: Any) -> InboxTransition:
    # Validated again (`model_copy` would skip the validator): a transition never builds an inconsistent item.
    moved = OwnerInboxItem.model_validate({**item.model_dump(), **changes})
    return InboxTransition(item.item_id, item.state, item.state_at, moved)


def _final(state: OwnerInboxState, now: datetime, retain: timedelta) -> Dict[str, Any]:
    return {"state": state, "state_at": now, "purge_after": now + retain}


def prepared(item: OwnerInboxItem, payload: Mapping[str, Any], now: datetime) -> InboxTransition:
    """`received` -> `pending` with the prepared payload."""
    _require(item, frozenset({OwnerInboxState.RECEIVED}), "prepared")
    return _move(item, state=OwnerInboxState.PENDING, state_at=now, payload=dict(payload), attempts=0, error=None)


def prepare_discarded(item: OwnerInboxItem, now: datetime, retain: timedelta) -> InboxTransition:
    """`received` -> `discarded` by the type's own rule at prepare."""
    _require(item, frozenset({OwnerInboxState.RECEIVED}), "a discard at prepare")
    return _move(item, attempts=0, error=None, **_final(OwnerInboxState.DISCARDED, now, retain))


def handed(item: OwnerInboxItem, effect_ref: Optional[str], now: datetime, retain: timedelta,
           read_note: Optional[str] = None) -> InboxTransition:
    """`pending` -> `done`: the item was handed on; `effect_ref` names what the hand-over made, `read_note` why it was
    not (fully) read (None: read)."""
    _require(item, frozenset({OwnerInboxState.PENDING}), "a hand-over")
    return _move(item, effect_ref=effect_ref, attempts=0, error=None, read_note=read_note,
                 **_final(OwnerInboxState.DONE, now, retain))


def expired(item: OwnerInboxItem, now: datetime, retain: timedelta) -> InboxTransition:
    """An open item -> `expired`. The service decides when: a `failed` one after the type's `expire_days`, counted from
    when it failed (a note nobody retried does not keep its blob and transcript forever, VOICE_NOTES_RFC §6.3); any
    open one of a type with a `pending_keep` that long after it happened. A final item does not expire."""
    _require(item, OPEN_STATES, "expiry")
    return _move(item, failed_step=None, **_final(OwnerInboxState.EXPIRED, now, retain))


def attempt_failed(item: OwnerInboxItem, step: InboxStep, error: str, now: datetime) -> InboxTransition:
    """One more failed attempt of `step`; at `MAX_ATTEMPTS` the item becomes `failed` with the step's name. The item
    must be in the state the step starts from."""
    _require(item, frozenset({STEP_STATE[step]}), f"a failed {step.value}")
    attempts = item.attempts + 1
    if attempts >= MAX_ATTEMPTS:
        return _move(item, state=OwnerInboxState.FAILED, state_at=now, attempts=attempts, error=error,
                     failed_step=step)
    return _move(item, attempts=attempts, error=error)


def retried(item: OwnerInboxItem, now: datetime) -> InboxTransition:
    """`failed` -> the state its failed step starts from, attempts cleared (the owner's retry)."""
    _require(item, frozenset({OwnerInboxState.FAILED}), "retry")
    step = item.failed_step
    if step is None:                        # unreachable: the model's validator makes a failed item name its step
        raise IllegalTransition("a failed item names its step")
    return _move(item, state=STEP_STATE[step], state_at=now, attempts=0, error=None, failed_step=None)
