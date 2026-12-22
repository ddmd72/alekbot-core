"""The day message (COACHING_PLATFORM_RFC §5.4.1 step 3, §5.4.6): the day plan's row composed through the type's box,
and the event the day task hands to the run it starts. Pure: stdlib and domain.

- **The composing box:** the first box, in the order the type declares them, whose `compose` gives lines for the
  plan; none gives lines and the row is not the kernel's own to send, so the day sends nothing.
- **The event:** the kernel's header (`day_message_texts.DAY_HEADER`) and the lines: the row in one word, the box's
  lines, then the day lines, each led by its kind word. A value the coach wrote (the next line's `what`) is quoted
  through `signal_value`, as data.

Public interface:
    composed(descriptor, facts, plan) -> tuple of lines
    day_event(plan, lines, sitting) -> (header, lines)
"""
from __future__ import annotations

from typing import Tuple

from ..code_signal import signal_value
from . import day_message_texts as texts
from .day_plan import DayLine, DayPlan, SittingDay
from .descriptor import TypeDescriptor
from .facts import Facts


def composed(descriptor: TypeDescriptor, facts: Facts, plan: DayPlan) -> Tuple[str, ...]:
    """The lines of the first declared box whose `compose` gives any for `plan`."""
    for box in descriptor.boxes:
        lines = tuple(line for line in box.compose(facts, plan) if line and line.strip())
        if lines:
            return lines
    return ()


def _day_line(line: DayLine, sitting: SittingDay) -> str:
    if line is DayLine.SITTING_OFFER:
        return texts.OFFER_LINE.format(what=signal_value(sitting.next_line or ""))
    if line is DayLine.SCHEDULING_QUESTION:
        return texts.SCHEDULING_LINE.format(missed=sitting.missed_in_a_row)
    return texts.RE_ASK_LINE


def day_event(plan: DayPlan, lines: Tuple[str, ...], sitting: SittingDay) -> Tuple[str, Tuple[str, ...]]:
    """The header and the lines of the day run's event (module docstring)."""
    row = plan.row.value.replace("_", " ")
    out = [texts.ROW_LINE.format(row=row), *lines, *(_day_line(line, sitting) for line in plan.lines)]
    return texts.DAY_HEADER, tuple(out)
