"""The day plan: the one row of a client day's daily message (COACHING_PLATFORM_RFC §5.4.6). Pure.

Checked in order: `nothing` (stopped; daily message off; a sitting of today, open or closed) · `welcome` (the `resumes_on` day of a dated span, not active
since) · `pause_note` (start + 30 days of an open span whose kind has `open_note` on, contact unsaid) ·
`pause_practice` (paused, the kind and their word allow practice, they did not ask not to be written to, and it is a day for it, below) · `nothing` (paused otherwise; past the ladder) ·
`comeback` (silence exactly the ladder's day) · `practice`. The kernel chooses the row; the type's box composes the
practice rows' content (`Box.compose`), the ladder's "smaller" included. A `lighter` daily message sends only on a
sitting day or when the provider says `content_due`.

The practice of a pause comes every third day (`pause.practice_every`), on its third, sixth and ninth day and so on:
a client who goes away asks for quiet, and a message a day is none. On the last day of a pause there is none, since the
welcome comes the next morning. What they asked for goes first: `off` and `do_not_write` send nothing, a limit holds, and
a daily message set to `on` for this pause, in the turn that told of it or later, keeps it on every day, the last too
(`_asked_daily`). An `on` from before spoke of ordinary days. A pause made longer or shorter is still the one first told,
so the wish holds: `told` is the entry's first record, since the value in force carries the day of its last change.

A day that had its sitting gets no message: a second call on one evening is one too many, and what is due waits for the
next day.

The practice row carries the day's lines, in this order:
- the **sitting offer**: an agreed sitting day. With no line ahead (a unit just over, no plan yet) it says what stands
  instead. It is reason enough for the message
  (`DayPlan.invites`): the coach is told that agreed days come back by themselves, so a day on which the type has no
  practice to give is not silent;
- the **scheduling question** (PP-13, `sittings.missed_question`): the first client day after the agreed sitting day
  that brings the days missed in a row to the switch's count, and only with a next line, so it is asked once per gap;
- the **re-ask** (PP-33): under a contact limit of one, the daily message is the one unprompted message of the day,
  so it also carries what the coach would otherwise ask apart.

What the client set for the daily message (`availability`'s `daily_message` part) and their limit (its `limit` part),
and what their sitting day holds, come in as values (`daily_message`, `limit`, `SittingDay`), built by the fixed reader
(`EngineReader`) and `sitting_day.py`, which read the store.

Public interface:
    DayRow, DayLine, SittingDay, DayPlan
    plan_day(facts, switches, kinds, start_on, daily_message, sitting, limit=None, told=None) -> DayPlan
        `told`: the first record of the pause under way (module docstring); left out, the value in force
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from typing import Mapping, Optional, Tuple

from .breaks import PauseSpan, span_end
from .extension.vocabulary import BreakKind
from .facts import Facts
from .ladder import LadderStep, ladder_step, silence
from .names import AVAILABILITY, PAUSES, Contact, DailyMessage, Practice, SpanKind
from .records import ValueRecord
from .status import ProgrammeStatus, current_span, programme_status
from .switches import Switches

LIGHTER, OFF = DailyMessage.LIGHTER.value, DailyMessage.OFF.value


class DayRow(str, Enum):
    NOTHING = "nothing"
    WELCOME = "welcome"
    PAUSE_NOTE = "pause_note"
    PAUSE_PRACTICE = "pause_practice"
    COMEBACK = "comeback"
    PRACTICE = "practice"


class DayLine(str, Enum):
    SITTING_OFFER = "sitting_offer"
    SCHEDULING_QUESTION = "scheduling_question"
    RE_ASK = "re_ask"


@dataclass(frozen=True)
class SittingDay:
    """What a client day holds for sittings (`sitting_day(facts)`, §5.4.6): agreed today, a sitting today, the next
    line of the unit plan in force (no ids; empty when it does not say what it is about; None with no line ahead, and `instead` says in a few words what stands
    in its place), the agreed days missed in a row and the days since the latest of them."""

    agreed_today: bool = False
    sat_today: bool = False
    next_line: Optional[str] = None
    missed_in_a_row: int = 0
    since_missed: Optional[int] = None
    instead: str = ""


@dataclass(frozen=True)
class DayPlan:
    row: DayRow
    lines: Tuple[DayLine, ...] = ()
    smaller: bool = False
    span: Optional[PauseSpan] = None

    @property
    def invites(self) -> bool:
        return DayLine.SITTING_OFFER in self.lines

    @property
    def speaks(self) -> bool:
        """Whether the day has something to say with no practice in it: a line of its own, or a row that is a greeting."""
        return bool(self.lines) or self.row in (DayRow.WELCOME, DayRow.COMEBACK)


def _welcome(facts: Facts) -> bool:
    day = facts.day
    for span in facts.spans:
        if span.span_kind is SpanKind.PAUSE and span.resumes_on == day and span.ended_on in (None, day):
            if not any(d >= day for d in facts.contact_days):
                return True
    return False


def _lines(switches: Switches, sitting: SittingDay, limit: Optional[int]) -> Tuple[DayLine, ...]:
    lines = []
    if sitting.agreed_today:
        lines.append(DayLine.SITTING_OFFER)
    if (sitting.next_line is not None and sitting.missed_in_a_row == switches.sittings_missed_question
            and sitting.since_missed == 1):
        lines.append(DayLine.SCHEDULING_QUESTION)
    if limit == 1:
        lines.append(DayLine.RE_ASK)
    return tuple(lines)


def _asked_daily(facts: Facts, span: PauseSpan, told: Optional[ValueRecord]) -> bool:
    """Whether the client asked for the daily message in this pause (module docstring)."""
    asked, told = facts.value(AVAILABILITY, "daily_message"), told or facts.value(PAUSES, span.id)
    if asked is None or told is None or asked.fields.get("value") != DailyMessage.ON.value:
        return False
    one_turn = asked.envelope.turn is not None and told.envelope.turn is not None \
        and asked.envelope.turn.id == told.envelope.turn.id
    return one_turn or asked.envelope.at >= told.envelope.at


def _practice_day(facts: Facts, span: PauseSpan, every: int, told: Optional[ValueRecord]) -> bool:
    if _asked_daily(facts, span, told):
        return True
    return ((facts.day - span.start).days + 1) % every == 0 and span_end(span) != facts.day + timedelta(days=1)


def plan_day(facts: Facts, switches: Switches, kinds: Mapping[str, BreakKind], start_on: date,
             daily_message: Optional[str], sitting: SittingDay, limit: Optional[int] = None,
             told: Optional[ValueRecord] = None) -> DayPlan:
    day = facts.day
    message = daily_message or switches.day_daily_message
    status = programme_status(facts.spans, day)
    if status is ProgrammeStatus.STOPPED or message == OFF or sitting.sat_today:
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
            if (span.practice is Practice.A_LITTLE and span.contact is not Contact.DO_NOT_WRITE
                    and _practice_day(facts, span, switches.pause_practice_every, told)):
                return DayPlan(DayRow.PAUSE_PRACTICE, span=span)
        return DayPlan(DayRow.NOTHING, span=span)
    step = ladder_step(silence(day, facts.contact_days, facts.spans, start_on), switches.day_ladder)
    if step is LadderStep.QUIET:
        return DayPlan(DayRow.NOTHING)
    if step is LadderStep.COMEBACK:
        return DayPlan(DayRow.COMEBACK)
    if message == LIGHTER and not (sitting.agreed_today or facts.type_facts.content_due):
        return DayPlan(DayRow.NOTHING)
    return DayPlan(DayRow.PRACTICE, lines=_lines(switches, sitting, limit), smaller=step is LadderStep.SMALLER)
