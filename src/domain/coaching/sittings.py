"""The sitting rule, applied (COACHING_PLATFORM_RFC §5.3.2; ruling 12; kernel concept §4.4). Pure: stdlib and domain.

The kernel's tool opens no sitting: a type's opener reaches the sitting interface (P11), which decides here.
- **Open.** The box's open record is fed by a second opener while it is open; otherwise a new record with the next
  sequence number of that box on that client day (an intake's trial and a first lesson on one evening are
  `<day>:<box>:1` and `<day>:<box>:2`). Refused while the programme is not active. One record open per box.
- **Close.** The box's `outcome(line, written)` decides the outcome and `record(line, written)` what was done.
- **A pause starting today** closes the day's open sittings with outcome `partial`.
- **Settle** closes every sitting still open from a client day that ended, with the box's outcome rule (`day_end`).
- **A late report** amends that day's latest record of the box, or opens and closes a new one when there is none. An
  amendment (`Amendment(on, at, actor, record, why)`) is checked against its box's record fields, and the coach's
  needs a reason (I10); the coach's re-runs the box's outcome rule over what the sitting now holds (which ends a
  `sitting_outcome_unknown` due), code's keeps the outcome.
- **The pointer** moves only by the box's `advance(pointer, outcome, record)`, and only to a line of the unit plan in
  force.

Public interface:
    Feed(key), NewSitting(key, seq), Amend(key)
    open_decision(sittings, box, performed_on, active) -> Feed | NewSitting | str
    closed(record, rule, closer, written, at) -> SittingRecord
    settle(sittings, today, rules, at, written=None) -> tuple of closed records
    close_for_pause(sittings, day, at) -> tuple of closed records
    late_report(sittings, box, performed_on) -> Amend | NewSitting
    amendment_problems(amendment, box) -> tuple of problems
    amended(record, box, amendment, written) -> SittingRecord | tuple of problems
    advance(rule, pointer, outcome, record, lines_in_force) -> Optional[str]
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Iterable, Mapping, Optional, Tuple, Union

from .extension.boxes import Box, SittingRule, Written
from .extension.vocabulary import field_problems
from .ids import sitting_key
from .merge import merge_fields
from .names import Actor, KernelCloser, Outcome, SittingStatus
from .records import Amendment, SittingRecord

NOT_ACTIVE = "a sitting opens only while the programme is active"


@dataclass(frozen=True)
class Feed:
    key: str


@dataclass(frozen=True)
class NewSitting:
    key: str
    seq: int


@dataclass(frozen=True)
class Amend:
    key: str


def _of(sittings: Iterable[SittingRecord], box: str, day: date) -> Tuple[SittingRecord, ...]:
    return tuple(s for s in sittings if s.box == box and s.performed_on == day)


def _new(sittings: Iterable[SittingRecord], box: str, day: date) -> NewSitting:
    seq = max((s.seq for s in _of(sittings, box, day)), default=0) + 1
    return NewSitting(sitting_key(day, box, seq), seq)


def open_decision(sittings: Tuple[SittingRecord, ...], box: str, performed_on: date,
                  active: bool) -> Union[Feed, NewSitting, str]:
    if not active:
        return NOT_ACTIVE
    open_now = next((s for s in sittings if s.box == box and s.status is SittingStatus.OPEN), None)
    if open_now is not None:
        return Feed(open_now.envelope.id)
    return _new(sittings, box, performed_on)


def closed(record: SittingRecord, rule: SittingRule, closer: str, written: Written, at: datetime) -> SittingRecord:
    return replace(record, status=SittingStatus.CLOSED, closed_at=at, closed_by=closer,
                   outcome=rule.outcome(record.line, written), record=rule.record(record.line, written))


def settle(sittings: Tuple[SittingRecord, ...], today: date, rules: Mapping[str, SittingRule], at: datetime,
           written: Optional[Mapping[str, Written]] = None) -> Tuple[SittingRecord, ...]:
    """The records `settle(today)` closes: every sitting still open from a client day before `today`."""
    written = written or {}
    return tuple(closed(s, rules[s.box], KernelCloser.DAY_END.value, written.get(s.envelope.id, ()), at)
                 for s in sittings if s.status is SittingStatus.OPEN and s.performed_on < today)


def close_for_pause(sittings: Tuple[SittingRecord, ...], day: date, at: datetime) -> Tuple[SittingRecord, ...]:
    """The day's open sittings, closed `partial` by a pause span starting that day (in the span's transaction)."""
    return tuple(replace(s, status=SittingStatus.CLOSED, closed_at=at, closed_by=KernelCloser.PAUSE.value,
                         outcome=Outcome.PARTIAL)
                 for s in sittings if s.status is SittingStatus.OPEN and s.performed_on == day)


def late_report(sittings: Tuple[SittingRecord, ...], box: str, performed_on: date) -> Union[Amend, NewSitting]:
    """Where a report of a past client day lands: that day's latest record of the box, or a new one."""
    day_records = _of(sittings, box, performed_on)
    if day_records:
        return Amend(max(day_records, key=lambda s: s.seq).envelope.id)
    return _new(sittings, box, performed_on)


def amendment_problems(amendment: Amendment, box: Box) -> Tuple[str, ...]:
    """What is wrong with `amendment` against its box: nothing added, a field outside the box's record fields or not of
    its kind, a coach amendment with no reason."""
    problems = [] if amendment.record else ["an amendment adds at least one field"]
    problems.extend(field_problems(box.record_fields, amendment.record))
    if amendment.actor is Actor.COACH_TURN and not amendment.why.strip():
        problems.append("a coach amendment needs its why")
    return tuple(problems)


def amended(record: SittingRecord, box: Box, amendment: Amendment,
            written: Written) -> Union[SittingRecord, Tuple[str, ...]]:
    """`record` with `amendment` added, or why it is refused. `written` is everything the sitting holds now, the late
    report's items included: a coach amendment's outcome is the box's rule over it."""
    if record.status is SittingStatus.OPEN:
        return ("an open sitting is fed, not amended",)
    problems = amendment_problems(amendment, box)
    if problems:
        return problems
    outcome = record.outcome
    if amendment.actor is Actor.COACH_TURN and box.rule is not None:
        outcome = box.rule.outcome(record.line, written)
    return replace(record, record=merge_fields(record.record, amendment.record), outcome=outcome,
                   amendments=record.amendments + (amendment,))


def advance(rule: SittingRule, pointer: Optional[str], outcome: Outcome, record: Mapping[str, object],
            lines_in_force: Tuple[str, ...]) -> Optional[str]:
    """The next line: the box's choice when it is a line of the unit plan in force, else the pointer unmoved."""
    proposed = rule.advance(pointer, outcome, dict(record))
    return proposed if proposed in lines_in_force else pointer
