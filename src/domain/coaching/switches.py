"""The kernel's switches (COACHING_PLATFORM_RFC §5.5.6; kernel concept §7). Pure: stdlib only.

Each switch is a field of the frozen `Switches` with its default, its id (the name a text uses, `day.ladder`) and its
reader (`code`, a parameter; `text`, a criterion the coach applies, carried by the summary's "policies in force", so
a text never holds a number that can drift). A type's overrides are a Python mapping in its domain package
(`POLICY_OVERRIDES`), applied once at startup by `resolve`, which refuses an unknown name (`dataclasses.replace`).

A switch lands with its reader. The ones here are read by the kernel's pure rules today; the concept's others
(PP-1 and PP-3 to PP-7 for the return, `review.due`, PP-27, PP-31, ...) land with the PRs that read them, with the concept's
defaults (P19, P21, P22); PP-13's count landed with the day plan's scheduling question (P13), PP-2's days with
the sitting rule (P16c). `contacts.limit_one`
(PP-33) is a text switch: it lands with the kernel text that names it; the day plan's re-ask under a limit of one is
code's own and reads the client's limit, not a switch.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Tuple

from .names import DailyMessage

CODE, TEXT = "code", "text"


def _switch(default: Any, id: str, reader: str) -> Any:
    return field(default=default, metadata={"id": id, "reader": reader})


@dataclass(frozen=True)
class Switches:
    day_cutoff_hour: int = _switch(4, "day.cutoff_hour", CODE)               # the client day's boundary (§5.4.1)
    day_ladder: Tuple[int, int] = _switch((3, 7), "day.ladder", CODE)        # smaller after 3 silent days, the comeback on day 7
    day_daily_message: str = _switch(DailyMessage.ON.value, "day.daily_message", CODE)       # PP-40: on · lighter · off
    # The day's message waits until the client has written nothing for this long (`day_hold.py`).
    day_quiet_minutes: int = _switch(30, "day.quiet_minutes", CODE)
    # From this hour of the client's day on no day's message goes out (`client_day.message_until`).
    day_latest_hour: int = _switch(22, "day.latest_hour", CODE)
    pause_open_message_days: int = _switch(30, "pause.open_message", CODE)  # PP-9's note, start + 30 days
    # The practice of a pause comes on every such day of it (`day_plan.py`). The common coaching text and `DAY_HEADER`
    # say "every third day" in words: a type that sets another number needs them to say it too.
    pause_practice_every: int = _switch(3, "pause.practice_every", CODE)
    # PP-13: the scheduling question after this many agreed sitting days missed in a row, once per gap (§5.4.6).
    sittings_missed_question: int = _switch(2, "sittings.missed_question", CODE)
    # PP-2: from this many days away on, a conclusion waits for new evidence, and a line begun before is gone over
    # again (§5.3.2). Below it a line in progress is taken up as it was left.
    return_line_only_below: int = _switch(29, "return.line_only_below", CODE)


def resolve(overrides: Mapping[str, Any]) -> Switches:
    """The kernel's defaults with a type's overrides; a name that is no switch raises `TypeError`."""
    return replace(Switches(), **dict(overrides))

