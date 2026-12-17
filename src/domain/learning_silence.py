"""The silence ladder of a Learning project (alek-ops `designs/learning_language_method.md` P18; decision
`learning_silence_ladder.md`). Pure: stdlib and domain.

What it is for: a learner who goes quiet is neither buried in reminders nor forgotten. Code counts the silence and
shapes what the learning clock sends; the model writes the messages (the `lang-comeback` skill) and keeps the return
mode as a dated entry of the profile's `modes` (the method's "active modes"). Code stores no state for any of it: every
value here is computed, when it is asked, from what is already stored.

Activity is the latest of three stored facts: the learner's latest owner turn stored in the project
(`ProjectSessionState.last_finished_owner_turn_started_at`, read in the learner's zone), the latest call with the voice
tutor sent to this project (its file kept under `calls/`, written by code with the `tutor_call` origin and named by the
call's start in the learner's zone, `call_text_markdown.call_project_file_day`) and the day of the latest call bound to
this project, sent or not, that code records on the project's clock when the call ends
(`LearningClockState.last_call_on`). `project_last_active_day` is that day, the one reading of it: the clock, due_today
and the learner's return (`run_events`, a Learning run's `quiet_days`) all take it. No stored owner turn and no call:
no known activity, and the ladder does not run.

On the learner's day D, with the last active day L (`quiet_days` = D - L):
- the round: after `CUT_AFTER_FULL_DAYS` full days with no activity (D - L - 1 >= 2) it is cut to the `CUT_ROUND_CAP`
  most needed words (P18: two days of drills missed, come back with the fifteen most needed and spread the rest); else
  `ROUND_CAP`. The clock and `due_today` both take it from `round_cap`, so they agree;
- on the day the silence reaches `QUIET_DAYS` (D - L == 7) the clock's task is the comeback line and there is no round
  (`ClockStep.COMEBACK`; P18: seven days of silence, one short message). The clock's daily round is not a "task" of
  P18's "three tasks unanswered", so only the day count applies;
- past it (D - L > 7) the clock sends nothing at all until the learner is active again (`ClockStep.NONE`; P18: do not
  layer reminders). The exact day is the once-per-stretch rule, with nothing stored: a clock that misses that day gives
  that stretch no comeback line.

The learner's return after the silence is the run-start event `owner_returns`: a Learning run fires it when the
learner writes after `QUIET_DAYS` or more silent days counted here (`run_events.OWNER_RETURN_GAP_DAYS_BY_TYPE` is this
number), so a learner who kept calling is never met as returning.

Public interface:
    CUT_AFTER_FULL_DAYS, CUT_ROUND_CAP, QUIET_DAYS
    ClockStep                                         what the clock does on a day: ROUND, COMEBACK or NONE
    call_days(slug, entries) -> list[date]            the start days of the calls kept in the project's `calls/`
    last_active_day(owner_turn_at, timezone, call_days) -> Optional[date]
    project_last_active_day(project, timezone, entries) -> Optional[date]    the three facts of a project, together
    quiet_days(last_active, day) -> int               D - L; 0 with no known activity
    round_cap(last_active, day) -> int
    clock_step(last_active, day) -> ClockStep
"""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Final, Iterable, List, Optional, Sequence

from .call_text_markdown import call_project_file_day
from .local_time import local_date
from .project import Project
from .tutor_call_review_texts import TUTOR_CALL_ORIGIN, is_call_file_path
from .word_schedule import ROUND_CAP
from .workspace import WorkspaceEntry

CUT_AFTER_FULL_DAYS: Final[int] = 2
CUT_ROUND_CAP: Final[int] = 15
QUIET_DAYS: Final[int] = 7


class ClockStep(str, Enum):
    """What the learning clock does on a learner day: the round, the comeback line instead of it, or nothing."""
    ROUND = "round"
    COMEBACK = "comeback"
    NONE = "none"


def call_days(slug: str, entries: Sequence[WorkspaceEntry]) -> List[date]:
    """The start days of the calls sent to project `slug`, from the live files code kept directly in its `calls/`
    folder (origin `tutor_call`); a file of another origin or name is not a call."""
    days = []
    for entry in entries:
        if not entry.live or entry.origin != TUTOR_CALL_ORIGIN or not is_call_file_path(slug, entry.path):
            continue
        day = call_project_file_day(entry.path.rsplit("/", 1)[-1])
        if day is not None:
            days.append(day)
    return days


def last_active_day(owner_turn_at: Optional[datetime], timezone: str, calls: Iterable[date]) -> Optional[date]:
    """The learner's last active day: the later of the stored owner turn's day in `timezone` and the latest call day;
    None when there is neither."""
    days = list(calls)
    if owner_turn_at is not None:
        days.append(local_date(owner_turn_at, timezone))
    return max(days) if days else None


def project_last_active_day(project: Project, timezone: str, entries: Sequence[WorkspaceEntry]) -> Optional[date]:
    """The learner's last active day in `project` (module docstring): its stored owner turn, the calls kept in its
    `calls/` folder (`entries`, the folder's listing) and the day of the latest bound call its clock records."""
    calls = call_days(project.slug, entries)
    if project.clock is not None and project.clock.last_call_on is not None:
        calls.append(project.clock.last_call_on)
    return last_active_day(project.session.last_finished_owner_turn_started_at, timezone, calls)


def quiet_days(last_active: Optional[date], day: date) -> int:
    """The learner days from the last active day to `day` (D - L); 0 with no known activity or activity on `day`."""
    if last_active is None:
        return 0
    return max((day - last_active).days, 0)


def round_cap(last_active: Optional[date], day: date) -> int:
    """How many words the round of `day` takes: `CUT_ROUND_CAP` after `CUT_AFTER_FULL_DAYS` full days with no
    activity, else `ROUND_CAP`."""
    full_silent_days = quiet_days(last_active, day) - 1
    return CUT_ROUND_CAP if full_silent_days >= CUT_AFTER_FULL_DAYS else ROUND_CAP


def clock_step(last_active: Optional[date], day: date) -> ClockStep:
    """The clock's step on `day`: the comeback line on the day the silence reaches `QUIET_DAYS`, nothing past it,
    else the round."""
    quiet = quiet_days(last_active, day)
    if quiet == QUIET_DAYS:
        return ClockStep.COMEBACK
    if quiet > QUIET_DAYS:
        return ClockStep.NONE
    return ClockStep.ROUND
