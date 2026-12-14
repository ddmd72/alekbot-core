"""The owner inbox's item and its life (docs/10_rfcs/VOICE_NOTES_RFC.md §9.2, §9.3, §9.5, §7.3).

Waived on purpose (one concept, several small types): `OwnerInboxItem` is one stored item with its state
(`OwnerInboxState`) and the step that failed it (`InboxStep`); `InboxTransition` is one precondition write; the pure
transition functions below build them; `InboxScheduleState` is the stored `(user, type)` schedule state; `ReceiveOutcome`,
`InboxRunContext`, `InboxRunResult` and `InboxTickReport` are what a receipt, a processing run and a tick answer.

Named the owner inbox to keep it apart from the project inbox (`project_inbox.py`), a project's queue of things to read.

Life (§9.3): `received` -> (`prepare`, at once) -> `pending` -> (`process`, on the type's schedule) -> `proposed` -> the
owner decides: `accepted` -> (`execute`) -> `done`; or `deferred` (the Cabinet, still decidable); or `discarded`. An
undecided proposal becomes `deferred` by itself after `to_cabinet_days`; a deferred one `expired` after `expire_days`.
A correction moves `proposed` or `deferred` back to `pending` with the owner's words appended. A type may decide an item
itself where its rules allow (an empty transcript at prepare, a triage discard at process): the item ends `discarded`
with the type's option and reason. A failed step leaves the state and counts an attempt; at `MAX_ATTEMPTS` the item is
`failed` with the step's name, and the `retry` decision puts it back where that step starts. `done`, `discarded` and
`expired` are final: a final item carries `purge_after` (then + the type's `purge_after_final`), an open item never does.

Every transition is a precondition write on `(state, revision)` (`InboxTransition`): the store writes the new item only
while the stored one is still in the state and at the revision the transition was computed from, so a press, a reply,
a sweep and the Cabinet never overwrite each other. `revision` is the number of proposals the item has had.

Ids: the item's id is derived from `(user, type, source id)` (`item_id_for`), so a second upload of one source id finds
the first item, and after the item is purged its tombstone, which keeps the id and the body hash until `ID_KEEP` after
receipt (§7.3, §15). Logs use `label`, the id's first 8 characters, never a payload.

Public interface:
    MAX_ATTEMPTS, ID_KEEP, STUCK_AFTER, RUN_LOCK_FOR, RUN_MAX_ITEMS
    OwnerInboxState, FINAL_STATES, DECIDABLE_STATES, InboxStep, STEP_STATE, ReceiveOutcome
    OwnerInboxItem, InboxTransition, IllegalTransition, InboxScheduleState, InboxRunContext, InboxRunResult,
    InboxTickReport
    item_id_for(user_id, type_id, source_id) -> str
    received_item(...) -> OwnerInboxItem
    prepared / proposed / type_decided / decided / corrected / moved_to_cabinet / expired / executed /
    attempt_failed / retried -> InboxTransition
"""
import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, FrozenSet, Mapping, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .owner_inbox_policy import OptionEffect
from .owner_inbox_proposal import InboxDecision, InboxProposal

MAX_ATTEMPTS = 3                        # a step that fails this many times sets `failed` (§10.7)
ID_KEEP = timedelta(days=90)            # an item's id (the item, or its tombstone) is kept this long after receipt (§7.3)
STUCK_AFTER = timedelta(minutes=15)     # three ticks: a `received` or `accepted` item older is re-enqueued (§9.5)
RUN_LOCK_FOR = timedelta(minutes=30)    # a run lock expires after the Cloud Tasks dispatch deadline (a dead run frees it)
RUN_MAX_ITEMS = 50                      # pending items one run hands to `process`; the rest wait for the next run
_LABEL_LENGTH = 8


class OwnerInboxState(str, Enum):
    RECEIVED = "received"
    PENDING = "pending"
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    DONE = "done"
    DEFERRED = "deferred"
    DISCARDED = "discarded"
    EXPIRED = "expired"
    FAILED = "failed"


FINAL_STATES: FrozenSet[OwnerInboxState] = frozenset(
    {OwnerInboxState.DONE, OwnerInboxState.DISCARDED, OwnerInboxState.EXPIRED})
DECIDABLE_STATES: FrozenSet[OwnerInboxState] = frozenset({OwnerInboxState.PROPOSED, OwnerInboxState.DEFERRED})


class InboxStep(str, Enum):
    PREPARE = "prepare"
    PROCESS = "process"
    EXECUTE = "execute"


STEP_STATE: Mapping[InboxStep, OwnerInboxState] = {
    InboxStep.PREPARE: OwnerInboxState.RECEIVED,
    InboxStep.PROCESS: OwnerInboxState.PENDING,
    InboxStep.EXECUTE: OwnerInboxState.ACCEPTED,
}


class ReceiveOutcome(str, Enum):
    CREATED = "created"         # a new item, `received`
    DUPLICATE = "duplicate"     # the source id is known with the same body hash: nothing written
    CONFLICT = "conflict"       # the source id is known with another body hash: nothing written (a sender bug)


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
    state_at: datetime                          # when the item entered its state
    revision: int = Field(default=0, ge=0)
    payload: Dict[str, Any] = Field(default_factory=dict)
    proposal: Optional[InboxProposal] = None
    proposed_at: Optional[datetime] = None      # when the current proposal was stored
    corrections: Tuple[str, ...] = ()
    decision: Optional[InboxDecision] = None
    effect_ref: Optional[str] = None
    attempts: int = Field(default=0, ge=0)
    error: Optional[str] = None
    failed_step: Optional[InboxStep] = None
    purge_after: Optional[datetime] = None

    @model_validator(mode="after")
    def _consistent(self) -> "OwnerInboxItem":
        if (self.state in FINAL_STATES) != (self.purge_after is not None):
            raise ValueError("purge_after is set exactly when the item is final")
        if (self.state is OwnerInboxState.FAILED) != (self.failed_step is not None):
            raise ValueError("failed_step is set exactly when the item is failed")
        if self.proposal is not None and (self.proposal.revision != self.revision or self.proposed_at is None):
            raise ValueError("the stored proposal carries the item's revision and its time")
        if self.state in DECIDABLE_STATES and self.proposal is None:
            raise ValueError("a decidable item carries its proposal")
        if self.state in (OwnerInboxState.ACCEPTED, OwnerInboxState.DONE) and self.decision is None:
            raise ValueError("an accepted item carries its decision")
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
    """One precondition write: store `item` only while the stored item is still `expect_state` at `expect_revision`."""
    item_id: str
    expect_state: OwnerInboxState
    expect_revision: int
    item: OwnerInboxItem


@dataclass(frozen=True)
class InboxScheduleState:
    """The `(user, type)` schedule state (§9.5): created with the first item of the pair. `due_at` is the next scheduled
    run (None: the type runs on no clock), `last_run_at` the last run that finished, the run lock is held by `run_id`
    until `lock_until`, and `execute_due_at` is when a batched type's accepted items run."""
    user_id: str
    account_id: str
    type_id: str
    created_at: datetime
    due_at: Optional[datetime] = None
    last_run_at: Optional[datetime] = None
    run_id: Optional[str] = None
    lock_until: Optional[datetime] = None
    execute_due_at: Optional[datetime] = None

    @property
    def anchor(self) -> datetime:
        """What the next scheduled run counts from: the last run, else the schedule's creation."""
        return self.last_run_at or self.created_at


@dataclass(frozen=True)
class InboxRunContext:
    """What a type's `process` gets besides the items: whose run, the owner's zone, the run's clock."""
    user_id: str
    account_id: str
    zone: str
    now: datetime


@dataclass(frozen=True)
class InboxRunResult:
    """One run over one user's types. `proposed`: items that got a new proposal in this run (what the digest shows);
    `decided`: items the type decided itself; `failed`: items that reached `failed` in this run; `locked`: types whose
    run lock another run held (nothing processed); `errors`: types whose `process` raised (attempts counted)."""
    user_id: str
    proposed: Tuple[OwnerInboxItem, ...] = ()
    decided: Tuple[OwnerInboxItem, ...] = ()
    failed: Tuple[OwnerInboxItem, ...] = ()
    locked: Tuple[str, ...] = ()
    errors: Tuple[str, ...] = ()


@dataclass(frozen=True)
class InboxTickReport:
    """What one tick did: process and execute tasks enqueued, items moved to the Cabinet, expired, re-enqueued
    (stuck), items purged, and the pairs or items whose handling raised (logged)."""
    runs: int = 0
    executions: int = 0
    to_cabinet: int = 0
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
    return InboxTransition(item.item_id, item.state, item.revision, moved)


def _final(state: OwnerInboxState, now: datetime, retain: timedelta) -> Dict[str, Any]:
    return {"state": state, "state_at": now, "purge_after": now + retain}


def prepared(item: OwnerInboxItem, payload: Mapping[str, Any], now: datetime) -> InboxTransition:
    """`received` -> `pending` with the prepared payload."""
    _require(item, frozenset({OwnerInboxState.RECEIVED}), "prepared")
    return _move(item, state=OwnerInboxState.PENDING, state_at=now, payload=dict(payload), attempts=0, error=None)


def proposed(item: OwnerInboxItem, proposal: InboxProposal, now: datetime) -> InboxTransition:
    """`pending` -> `proposed`: the next revision's proposal."""
    _require(item, frozenset({OwnerInboxState.PENDING}), "proposed")
    revision = item.revision + 1
    return _move(item, state=OwnerInboxState.PROPOSED, state_at=now, revision=revision,
                 proposal=proposal.model_copy(update={"revision": revision}), proposed_at=now, attempts=0,
                 error=None)


def type_decided(item: OwnerInboxItem, decision: InboxDecision, now: datetime, retain: timedelta) -> InboxTransition:
    """`received` (at prepare) or `pending` (at process) -> `discarded` by the type's own decision."""
    _require(item, frozenset({OwnerInboxState.RECEIVED, OwnerInboxState.PENDING}), "a type's decision")
    return _move(item, decision=decision, **_final(OwnerInboxState.DISCARDED, now, retain))


def decided(item: OwnerInboxItem, decision: InboxDecision, effect: OptionEffect, now: datetime,
            retain: timedelta) -> InboxTransition:
    """The owner's decision: `proposed` or `deferred` -> `accepted` / `discarded`; `proposed` -> `deferred`; `failed` ->
    `discarded`."""
    if effect is OptionEffect.DEFER:
        _require(item, frozenset({OwnerInboxState.PROPOSED}), "defer")
        return _move(item, state=OwnerInboxState.DEFERRED, state_at=now, decision=decision)
    if effect is OptionEffect.ACCEPT:
        _require(item, DECIDABLE_STATES, "accept")
        return _move(item, state=OwnerInboxState.ACCEPTED, state_at=now, decision=decision, attempts=0, error=None)
    _require(item, DECIDABLE_STATES | {OwnerInboxState.FAILED}, "discard")
    return _move(item, decision=decision, failed_step=None, **_final(OwnerInboxState.DISCARDED, now, retain))


def corrected(item: OwnerInboxItem, text: str, now: datetime) -> InboxTransition:
    """`proposed` or `deferred` -> `pending` with the owner's words appended (the next run proposes again)."""
    _require(item, DECIDABLE_STATES, "a correction")
    if not text.strip():
        raise IllegalTransition("a correction carries the owner's words")
    return _move(item, state=OwnerInboxState.PENDING, state_at=now, corrections=item.corrections + (text.strip(),),
                 decision=None, attempts=0, error=None)


def moved_to_cabinet(item: OwnerInboxItem, now: datetime) -> InboxTransition:
    """`proposed` -> `deferred` by itself, after `to_cabinet_days` with no decision."""
    _require(item, frozenset({OwnerInboxState.PROPOSED}), "the move to the Cabinet")
    return _move(item, state=OwnerInboxState.DEFERRED, state_at=now)


def expired(item: OwnerInboxItem, now: datetime, retain: timedelta) -> InboxTransition:
    """`deferred` -> `expired` after `expire_days`; a `failed` item too, counted from when it failed (a note nobody
    retried does not keep its blob and transcript forever, VOICE_NOTES_RFC §6.3)."""
    _require(item, frozenset({OwnerInboxState.DEFERRED, OwnerInboxState.FAILED}), "expiry")
    return _move(item, failed_step=None, **_final(OwnerInboxState.EXPIRED, now, retain))


def executed(item: OwnerInboxItem, effect_ref: Optional[str], now: datetime, retain: timedelta) -> InboxTransition:
    """`accepted` -> `done` with what the execution made."""
    _require(item, frozenset({OwnerInboxState.ACCEPTED}), "execution")
    return _move(item, effect_ref=effect_ref, attempts=0, error=None, **_final(OwnerInboxState.DONE, now, retain))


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
    """`failed` -> the state its failed step starts from, attempts cleared (the `retry` decision)."""
    _require(item, frozenset({OwnerInboxState.FAILED}), "retry")
    step = item.failed_step
    if step is None:                        # unreachable: the model's validator makes a failed item name its step
        raise IllegalTransition("a failed item names its step")
    return _move(item, state=STEP_STATE[step], state_at=now, attempts=0, error=None, failed_step=None)
