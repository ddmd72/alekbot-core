"""What the Cabinet's Inbox tab shows of an owner inbox item and the one rule for its controls (VOICE_NOTES_RFC §9.8).

Waived on purpose (one view concept, several small types): `CabinetInboxEntry` is one item as the tab reads it,
`CabinetAnswerResult` / `CabinetAnswer` is what the tab's service answers to a decision, and `cabinet_controls` is the
rule that says which controls an item carries. `CabinetWaitingGroup` / `CabinetWaitingItem` are one type's items that
arrived and are not processed yet (`received`, `pending`), with the type's next scheduled run; `CabinetProcessResult` is
what the tab's service answers to "process now".

Phase 1 has no correction control: the tab offers the type's accepting options, Discard, and Retry on a failed item.
`defer` is never offered here (a deferred item already waits in this tab; "to the Cabinet" is moot).

Public interface:
    CabinetInboxEntry, CabinetAnswerResult, CabinetAnswer, cabinet_controls,
    CabinetWaitingItem, CabinetWaitingGroup, CabinetProcessResult
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional, Tuple

from .owner_inbox import OwnerInboxItem, OwnerInboxState
from .owner_inbox_policy import RETRY_OPTION, InboxInvariants, OptionEffect


@dataclass(frozen=True)
class CabinetInboxEntry:
    """One item as the tab shows it: `lines` are the type's own rendering (plain text), `controls` the option names the
    owner may press, in order."""
    item_id: str
    type_id: str
    state: str
    revision: int
    received_at: datetime
    occurred_at: datetime
    state_at: datetime
    lines: Tuple[str, ...]
    controls: Tuple[str, ...]
    decision_option: Optional[str] = None
    decision_surface: Optional[str] = None
    failed_step: Optional[str] = None


class CabinetAnswerResult(str, Enum):
    APPLIED = "applied"
    STALE = "stale"
    NOT_FOUND = "not_found"
    OTHER_USER = "other_user"
    INVALID = "invalid"


@dataclass(frozen=True)
class CabinetAnswer:
    """The tab's answer to a decision: its result, the item's state after it when it applied, and a short reason for
    INVALID (a log and body key, never text for the owner)."""
    result: CabinetAnswerResult
    state: Optional[str] = None
    reason: str = ""


@dataclass(frozen=True)
class CabinetWaitingItem:
    """One item that arrived and is not processed yet: no lines (a `received` item has no prepared text) and no
    controls (nothing is proposed to decide)."""
    item_id: str
    state: str
    received_at: datetime
    occurred_at: datetime


@dataclass(frozen=True)
class CabinetWaitingGroup:
    """One type's waiting items, newest received first. `next_run_at` is the type's next scheduled run for this owner,
    the stored schedule state's `due_at` that `$inbox status` reads too; None when the type runs on no clock (`on_demand`,
    `immediate`, or a schedule the tick has not computed yet)."""
    type_id: str
    next_run_at: Optional[datetime]
    items: Tuple[CabinetWaitingItem, ...]


class CabinetProcessResult(str, Enum):
    STARTED = "started"             # the type's processing run is queued
    NOTHING = "nothing"             # no item of the type is ready to process: nothing queued
    UNKNOWN_TYPE = "unknown_type"   # not a registered type
    NOT_STARTED = "not_started"     # the run could not be queued (logged)


def cabinet_controls(item: OwnerInboxItem, invariants: InboxInvariants) -> Tuple[str, ...]:
    """The controls an item carries in the Cabinet.

    Proposed or deferred: every option its proposal offers whose effect is not DEFER, in order, then the type's DISCARD
    options not already listed. Failed: `retry`, then the DISCARD options. Any other state: none."""
    discards = tuple(o.name for o in invariants.options if o.effect is OptionEffect.DISCARD)
    if item.state in (OwnerInboxState.PROPOSED, OwnerInboxState.DEFERRED):
        offered = item.proposal.options if item.proposal is not None else ()
        listed = tuple(name for name in offered
                       if (option := invariants.option(name)) is not None and option.effect is not OptionEffect.DEFER)
        return listed + tuple(name for name in discards if name not in listed)
    if item.state is OwnerInboxState.FAILED:
        return (RETRY_OPTION,) + discards
    return ()
