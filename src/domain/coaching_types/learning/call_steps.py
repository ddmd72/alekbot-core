"""The task of an intake's call as the coach wrote it (COACHING_PLATFORM_RFC §5.6.2). Pure: stdlib and domain.

An intake finds out what the learner can do, by typing in its meetings and aloud in the calls that follow them. The coach
writes what a call goes through while the meeting is on, from what it left open: one text in steps, in the form the skill
`coach-call-brief` gives. Code holds it to being there and to its length and reads nothing of its inside.

It stands on the record of its meeting (`STEPS_FIELD`). It is no sheet (`lesson_sheet.py`): no lesson waits for its call, and
none owes one for it. The one written last in the intake under way is what every call of that intake plays, read, dropped or
broken off, until a newer one is written; one of an earlier intake is never played, and with none a call has the fixed tasks
(`call_course.INTAKE_TASKS`).

A meeting's text is written while it is open, or added to it afterwards as an amendment, which has its own instant. So the
last one is that of the open meeting, else the one added or closed with last. That holds since a text sent for another meeting
while the open one has its own takes the place of that one (`stands_open`). Which intake a text belongs to goes by the same
instant and never by the meeting's day: one may be added to a meeting told of later, from before the intake began.

Public interface:
    STEPS_FIELD, STEPS_MAX                        the field of the record, also the tool's parameter; characters of the text
    of_intake(line, bound_for) -> bool            whether a sitting on `line` is a meeting of an intake that is going on
    stands_open(meeting) -> bool                  whether an open meeting has a text, which no text of another one outlives
    steps_in_force(sittings, began) -> str        the text a call plays; `began`: when the intake under way began; "" for none
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Final, Optional, Sequence, Tuple

from ...coaching.api import TRIAL_LINE, SittingRecord

STEPS_FIELD: Final[str] = "call_steps"
STEPS_MAX: Final[int] = 3000
_INTAKE: Final[str] = "intake"


def of_intake(line: Any, bound_for: str) -> bool:
    return line == TRIAL_LINE and bound_for == _INTAKE


def _added(meeting: SittingRecord) -> Optional[datetime]:
    return max((a.at for a in meeting.amendments if STEPS_FIELD in a.record), default=None)


def _written(meeting: SittingRecord) -> Tuple[bool, datetime]:
    return meeting.closed_at is None, _added(meeting) or meeting.closed_at or meeting.opened_at


def stands_open(meeting: SittingRecord) -> bool:
    return meeting.closed_at is None and bool(meeting.record.get(STEPS_FIELD))


def steps_in_force(sittings: Sequence[SittingRecord], began: datetime) -> str:
    held = [s for s in sittings if s.record.get(STEPS_FIELD) and _written(s) > (False, began)]
    return str(max(held, key=_written).record[STEPS_FIELD]) if held else ""
