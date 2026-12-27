"""The day message (COACHING_PLATFORM_RFC §5.4.1 step 3, §5.4.6): the day plan's row composed through the type's box,
and the event the day task hands to the run it starts. Pure: stdlib and domain.

- **The composing box:** the first box, in the order the type declares them, whose `compose` gives lines for the
  plan. None gives lines: the day sends nothing, unless it carries the sitting offer, which goes alone. A step may let the
  practice rest (`StepUse.rests`): no box is asked then, and the message is the day's own lines, or the welcome or comeback
  its row names.
- **The event:** the kernel's header (`day_message_texts.DAY_HEADER`) and the lines: the row in one word, the box's
  lines, on the ladder's smaller day that it is one, then the day lines, each led by its kind word. A value the coach wrote (the next line's `what`) is quoted
  through `signal_value`, as data.
- **Read back** (`day_message_of`): the run the event starts is another call, which holds the event and not the plan. What
  its cards and sections need of the day, the row and the day lines, is read from the event's own lines, so the day is
  planned once and what a card says of it is what the message was told.

Public interface:
    DayMessage(row, lines, smaller) .small       the row and the day lines of the event a run carries
    composed(descriptor, facts, plan) -> tuple of lines
    day_event(plan, lines, sitting) -> (header, lines)
    day_message_of(lines) -> Optional[DayMessage]           None for lines that are no day event's
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final, List, Mapping, Optional, Sequence, Tuple

from ..code_signal import SIGNAL_VALUE_MAX, cut_at_word, signal_value
from . import day_message_texts as texts
from .day_plan import DayLine, DayPlan, DayRow, SittingDay
from .descriptor import TypeDescriptor
from .facts import Facts
from .step_at_work import rests_now


@dataclass(frozen=True)
class DayMessage:
    """What the event of a day's message says of the day."""

    row: DayRow
    lines: Tuple[DayLine, ...] = ()
    smaller: bool = False

    @property
    def small(self) -> bool:
        """Whether the message is one small thing: on the way back, in a pause, or to a client gone quiet."""
        return self.smaller or self.row is not DayRow.PRACTICE


# How each line of the kernel's own begins: the text of its template up to the first value.
_ROWS: Final[Mapping[str, DayRow]] = {texts.ROW_LINE.format(row=row.value.replace("_", " ")): row for row in DayRow}
_STARTS: Final[Mapping[DayLine, str]] = {
    DayLine.SITTING_OFFER: texts.OFFER_BARE_LINE,
    DayLine.SCHEDULING_QUESTION: texts.SCHEDULING_LINE.partition("{")[0], DayLine.RE_ASK: texts.RE_ASK_LINE}


def composed(descriptor: TypeDescriptor, facts: Facts, plan: DayPlan) -> Tuple[str, ...]:
    """The lines of the first declared box whose `compose` gives any for `plan`; while the practice rests (`Rests`), its text
    alone on a day that speaks without any (`DayPlan.speaks`), and none on any other."""
    resting = rests_now(descriptor, facts).practice
    if resting:
        return (resting,) if plan.speaks else ()
    for box in descriptor.boxes:
        lines = tuple(line for line in box.compose(facts, plan) if line and line.strip())
        if lines:
            return lines
    return ()


def _day_line(line: DayLine, sitting: SittingDay) -> str:
    if line is DayLine.SITTING_OFFER:
        if sitting.next_line:
            return texts.OFFER_LINE.format(what=signal_value(cut_at_word(sitting.next_line, SIGNAL_VALUE_MAX)))
        return texts.OFFER_INSTEAD_LINE.format(instead=sitting.instead) if sitting.instead else texts.OFFER_BARE_LINE
    if line is DayLine.SCHEDULING_QUESTION:
        return texts.SCHEDULING_LINE.format(missed=sitting.missed_in_a_row)
    return texts.RE_ASK_LINE


def day_event(plan: DayPlan, lines: Tuple[str, ...], sitting: SittingDay) -> Tuple[str, Tuple[str, ...]]:
    """The header and the lines of the day run's event (module docstring)."""
    row = plan.row.value.replace("_", " ")
    out = [texts.ROW_LINE.format(row=row), *lines, *([texts.QUIET_LINE] if plan.smaller else []),
           *(_day_line(line, sitting) for line in plan.lines)]
    return texts.DAY_HEADER, tuple(out)


def day_message_of(lines: Sequence[str]) -> Optional[DayMessage]:
    """The row and the day lines of `day_event`'s lines; the day lines are the last ones, after the type's own."""
    row = _ROWS.get(lines[0]) if lines else None
    if row is None:
        return None
    found: List[DayLine] = []
    for line in reversed(lines[1:]):
        kind = next((kind for kind, start in _STARTS.items() if line.startswith(start)), None)
        if kind is None:
            break
        found.insert(0, kind)
    before = lines[-1 - len(found)]
    return DayMessage(row, tuple(found), smaller=before == texts.QUIET_LINE)
