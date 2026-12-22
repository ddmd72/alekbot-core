"""The day plan: the one row of a client day's daily message (COACHING_PLATFORM_RFC §5.4.6). Pure.

Checked in order: `nothing` (stopped; daily message off) · `welcome` (the `resumes_on` day of a dated span, not active
since) · `pause_note` (start + 30 days of an open span whose kind has `open_note` on, contact unsaid) ·
`pause_practice` (paused, the kind and their word allow practice) · `nothing` (paused otherwise; past the ladder) ·
`comeback` (silence exactly the ladder's day) · `practice`. The kernel chooses the row; the type's box composes the
practice rows' content (`Box.compose`), the ladder's "smaller" included. On an agreed sitting day with a next line and
no sitting yet, the practice row carries the sitting offer. A `lighter` daily message sends only on a sitting day or
when the provider says `content_due`.

What the client set for the daily message and what their sitting day holds come in as values (`daily_message`,
`SittingDay`): the stored fields of `availability` and `agreed_dates` they are read from are not named by the RFC yet,
so the reader that builds them (`sitting_day.py`, P13) lands with those names. The scheduling question (PP-13) and the
re-ask under a limit of one (PP-33) land with it.

Public interface:
    DayRow, DayLine, SittingDay, DayPlan
    plan_day(facts, switches, kinds, start_on, daily_message, sitting) -> DayPlan
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from typing import Mapping, Optional, Tuple

from .breaks import PauseSpan
from .extension.vocabulary import BreakKind
from .facts import Facts
from .ladder import LadderStep, ladder_step, silence
from .names import Contact, Practice, SpanKind
from .status import ProgrammeStatus, current_span, programme_status
from .switches import Switches

LIGHTER, OFF = "lighter", "off"


class DayRow(str, Enum):
    NOTHING = "nothing"
    WELCOME = "welcome"
    PAUSE_NOTE = "pause_note"
    PAUSE_PRACTICE = "pause_practice"
    COMEBACK = "comeback"
    PRACTICE = "practice"


class DayLine(str, Enum):
    SITTING_OFFER = "sitting_offer"


@dataclass(frozen=True)
class SittingDay:
    """What a client day holds for sittings (`sitting_day(facts)`, §5.4.6): agreed today, a sitting today, the next
    line of the unit plan in force (no ids), the agreed days missed in a row."""

    agreed_today: bool = False
    sat_today: bool = False
    next_line: Optional[str] = None
    missed_in_a_row: int = 0


@dataclass(frozen=True)
class DayPlan:
    row: DayRow
    lines: Tuple[DayLine, ...] = ()
    smaller: bool = False
    span: Optional[PauseSpan] = None


def _welcome(facts: Facts) -> bool:
    day = facts.day
    for span in facts.spans:
        if span.span_kind is SpanKind.PAUSE and span.resumes_on == day and span.ended_on in (None, day):
            if not any(d >= day for d in facts.contact_days):
                return True
    return False


def plan_day(facts: Facts, switches: Switches, kinds: Mapping[str, BreakKind], start_on: date,
             daily_message: Optional[str], sitting: SittingDay) -> DayPlan:
    day = facts.day
    message = daily_message or switches.day_daily_message
    status = programme_status(facts.spans, day)
    if status is ProgrammeStatus.STOPPED or message == OFF:
        return DayPlan(DayRow.NOTHING)
    if _welcome(facts):
        return DayPlan(DayRow.WELCOME)
    if status is ProgrammeStatus.PAUSED:
        span = current_span(facts.spans, day)
        kind = kinds.get(span.break_kind) if span else None
        if span is not None and kind is not None:
            if (span.is_open and kind.open_note and span.contact is Contact.UNSAID
                    and day == span.start + timedelta(days=switches.pause_open_message_days)):
                return DayPlan(DayRow.PAUSE_NOTE, span=span)
            if span.practice is Practice.A_LITTLE:
                return DayPlan(DayRow.PAUSE_PRACTICE, span=span)
        return DayPlan(DayRow.NOTHING, span=span)
    step = ladder_step(silence(day, facts.contact_days, facts.spans, start_on), switches.day_ladder)
    if step is LadderStep.QUIET:
        return DayPlan(DayRow.NOTHING)
    if step is LadderStep.COMEBACK:
        return DayPlan(DayRow.COMEBACK)
    if message == LIGHTER and not (sitting.agreed_today or facts.type_facts.content_due):
        return DayPlan(DayRow.NOTHING)
    offer = sitting.agreed_today and sitting.next_line is not None and not sitting.sat_today
    return DayPlan(DayRow.PRACTICE, lines=(DayLine.SITTING_OFFER,) if offer else (),
                   smaller=step is LadderStep.SMALLER)
