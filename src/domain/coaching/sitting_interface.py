"""The sitting interface a type's tools and services open and close sittings through (COACHING_PLATFORM_RFC §5.3.2).
Pure: a protocol and its answer. The kernel's tool opens no sitting: a type's opener raises one here and the kernel's
`SittingService` answers; composition injects it into the type's services, and a type reaches it through
`src/domain/coaching/api.py`.

Every call names the run it belongs to (`CoachingRun`: whose programme, when, by whom), since a type's handlers are
bound to one run. An answer is a `SittingAnswer`, or a sentence saying why nothing was done, which the type's tool
passes on to the coach. What each call does to the open sitting, the pointer and the line is the table of
`sittings.py`.

Beside the four that change something, `standing` tells a type's opener where the course stands (the line that comes
next, stamped with the plan it is of, which the type cannot do itself), `look` what an open sitting holds so far, and
`feed` adds record fields to it while it is open: what a type's own ledger did in it is then on the record whoever
closes it, a pause and the day's end too. `amend` adds to the one closed sitting its caller names by key: what belongs to
that sitting may come days later, when another of the same line, or of the same day, has been held.

**A sitting's plan** (`sitting_plan.py`) comes with its opening when the box declares one, and `change_plan` adds parts to
it or leaves some out while the sitting is open. The type's tool carries the piece of schema the kernel gives and hands
it on as it came; `known` is what the type vouches for: ids of its own ledgers that a part may name.

This module holds one protocol and its answers' shapes, waiving the one-public-class rule (RFC §4.1).

Public interface:
    SittingAnswer(record, opened, view, pointer)
    SittingStanding(today, status, bound_for, sittings, pointer, lines) with .active, .open_now, .last, .next, .at(line)
    SittingInterface.open, .close, .report, .amend, .settle, .standing, .look, .feed, .change_plan
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Collection, Mapping, Optional, Protocol, Tuple, Union

from .extension.boxes import SittingView
from .names import SittingStatus
from .records import SittingLine, SittingRecord
from .run import CoachingRun
from .status import ProgrammeStatus
from .store_calls import PointerMark
from .write_rules import line_unit


@dataclass(frozen=True)
class SittingAnswer:
    """What a call did: the sitting as stored; `opened`, whether this call wrote it as a new one (False: it was open
    already, and an opener that did not open it leaves its close to whoever did; the record holds the plan that stands,
    and the one sent with it only when it had none and the line is its own); at a close, an amendment and a late
    report, the `view` its rule judged (what the outcome rests on, for the type to say what is still missing), and the
    `pointer` when the call moved it (its line None: none is left)."""

    record: SittingRecord
    opened: bool = False
    view: Optional[SittingView] = None
    pointer: Optional[PointerMark] = None


# What is added to a record: its fields, or what gives them from those it holds.
Added = Union[Mapping[str, Any], Callable[[Mapping[str, Any]], Mapping[str, Any]]]


@dataclass(frozen=True)
class SittingStanding:
    """Where a box stands on the run's client day `today`: the programme's `status` that day, the step it is
    `bound_for` ("" before any), the box's `sittings` of the last weeks, oldest first, the `pointer`, and the `lines` of
    the unit plan it stands in, in order (none before a unit plan was ever in force), with its `outline`, a line's
    fields each, and `plan_day`, the client day that version was saved on (None with no plan)."""

    today: date
    status: str
    bound_for: str = ""
    sittings: Tuple[SittingRecord, ...] = ()
    pointer: Optional[PointerMark] = None
    lines: Tuple[str, ...] = ()
    outline: Tuple[Mapping[str, Any], ...] = ()
    plan_day: Optional[date] = None

    @property
    def active(self) -> bool:
        return self.status == ProgrammeStatus.ACTIVE.value

    @property
    def open_now(self) -> Optional[SittingRecord]:
        """Today's open sitting."""
        return next((s for s in self.sittings
                     if s.status is SittingStatus.OPEN and s.performed_on == self.today), None)

    @property
    def last(self) -> Optional[SittingRecord]:
        """The latest sitting, whatever its day and status."""
        return self.sittings[-1] if self.sittings else None

    @property
    def next(self) -> Optional[SittingLine]:
        """The line that comes next, stamped; None when none is left, or no unit plan is in force."""
        return self.at(self.pointer.line) if self.pointer is not None and self.pointer.line is not None else None

    def at(self, line: str) -> Optional[SittingLine]:
        """The line `line` of the plan the pointer stands in, stamped; None when that plan holds no such line."""
        if self.pointer is None or line not in self.lines:
            return None
        return SittingLine(self.pointer.plan, self.pointer.version, line_unit(line), self.pointer.attempt, line)


class SittingInterface(Protocol):
    async def open(self, run: CoachingRun, box: str, origin: str, line: Union[SittingLine, str],
                   performed_on: date, plan: Optional[Mapping[str, Any]] = None,
                   known: Collection[str] = (),
                   record: Optional[Mapping[str, Any]] = None) -> Union[SittingAnswer, str]:
        """The box's open record, fed or new, or why none opens. `plan`: what the coach sent as the sitting's plan; `record`:
        the fields a new record has from its first write (one that was open keeps its own: `feed` adds to it)."""

    async def close(self, run: CoachingRun, box: str, closer: str,
                    record_fields: Mapping[str, Any],
                    still: Optional[Callable[[SittingRecord], bool]] = None) -> Union[SittingAnswer, str]:
        """The box's open record, closed with what the coach reports, or why there is none to close. `still`: what must hold
        of the stored record at the instant of the close; when it does not, nothing is closed."""

    async def report(self, run: CoachingRun, box: str, closer: str, performed_on: date,
                     record_fields: Mapping[str, Any], why: str, origin: str,
                     line: Union[SittingLine, str], of_line: bool = False) -> Union[SittingAnswer, str]:
        """A client day's latest record of the box, amended, or closed while it is open; a new record of that day when
        there is none; or why it is refused. `of_line`: the report names its line, so only a record of `line` is
        its own, and a day that has none of it gets a new one."""

    async def amend(self, run: CoachingRun, box: str, key: str, record_fields: Added, why: str) -> Union[SittingAnswer, str]:
        """The closed record `key` of the box with `record_fields` added (a function gives them from what the record holds), judged again with the evidence of this turn; or
        why it is refused: there is no such record, or it is open."""

    async def settle(self, run: CoachingRun) -> Tuple[SittingRecord, ...]:
        """The sittings closed because their client day ended."""

    async def standing(self, run: CoachingRun, box: str) -> SittingStanding:
        """Where the box stands on the run's client day."""

    async def look(self, run: CoachingRun, record: SittingRecord) -> SittingView:
        """What the open sitting `record` holds now, as its rule would see it."""

    async def nameable(self, run: CoachingRun, box: str, line: Union[SittingLine, str],
                       known: Collection[str] = ()) -> Tuple[str, ...]:
        """The ids the plan of a sitting on `line` may name (`nameable.py`), with those the type vouches for (`known`): for
        what a type writes beside the plan, so that both take the same."""

    async def feed(self, run: CoachingRun, box: str,
                   add: Callable[[Mapping[str, Any]], Mapping[str, Any]]) -> Union[SittingAnswer, str]:
        """The box's open record with the fields `add` gives for what it holds (merged onto it, in one transaction);
        it stays open and nothing is judged. Or why there is none to feed."""

    async def change_plan(self, run: CoachingRun, box: str, change: Mapping[str, Any],
                          known: Collection[str] = ()) -> Union[SittingAnswer, str]:
        """The box's open record with `change` under its plan (or with it as the plan, when the sitting has none yet);
        the record as it is for a change made already. Or why it is refused."""
