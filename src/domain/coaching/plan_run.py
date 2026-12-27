"""The plan run's mark (COACHING_PLATFORM_RFC §5.4.8): one small document of a programme (`coaching_current/_plan_run`)
that says whether a run of the coach's own is making the next plan, so that the chat does not plan beside it and two
tasks do not plan at once. Operational, no record: nothing about the client is read from it, and each state has a
lifetime, so a run that died with its process stops holding anything by itself. Pure: stdlib only.

| State | Who writes it | How long it counts as under way |
|---|---|---|
| `waiting` | whoever queues the task (`PlanRunQueue`), and the task between two of its tries | `WAITING_FOR` |
| `running` | the task that took it | `RUNNING_FOR` |
| `done` | the task: the plan is there, or nothing was to be done; or the plan waits for a reading, and then `cause` stands | not |
| `failed` | the task after its last try | not; the need it names (`cause`) is not run again: the chat plans, as it does whenever no run is under way |

Public interface:
    RunState, PlanRunMark(state, at, task, cause)
    under_way(mark, now) -> bool
    queued(mark, now, task, cause) -> PlanRunMark | None        None: another's is under way, or the runs of this need, or of this task, failed
    taken(mark, now, task, cause, state=RUNNING) -> PlanRunMark | None     None: another task's is under way
    left(mark, now, task, state, cause) -> PlanRunMark | None   None: the mark is another task's by now
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Final, Optional

WAITING_FOR: Final[timedelta] = timedelta(minutes=5)        # the wait before a run, and the queue's own between two tries
RUNNING_FOR: Final[timedelta] = timedelta(minutes=10)       # ample room for a run that writes two plans


class RunState(str, Enum):
    WAITING = "waiting"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class PlanRunMark:
    state: str
    at: datetime
    task: str
    cause: str = ""


def under_way(mark: Optional[PlanRunMark], now: datetime) -> bool:
    if mark is None:
        return False
    lasts = {RunState.WAITING.value: WAITING_FOR, RunState.RUNNING.value: RUNNING_FOR}.get(mark.state)
    return lasts is not None and now - mark.at < lasts


def queued(mark: Optional[PlanRunMark], now: datetime, task: str, cause: str = "") -> Optional[PlanRunMark]:
    if mark is not None and mark.task == task and mark.state == RunState.WAITING.value:
        return PlanRunMark(mark.state, now, task, cause or mark.cause)      # its own: whoever wrote it may have queued no task
    if under_way(mark, now):
        return None
    if mark is not None and mark.state == RunState.FAILED.value and (mark.task == task or cause and mark.cause == cause):
        return None
    return PlanRunMark(RunState.WAITING.value, now, task, cause)


def taken(mark: Optional[PlanRunMark], now: datetime, task: str, cause: str = "",
          state: RunState = RunState.RUNNING) -> Optional[PlanRunMark]:
    """The task's own mark, a try of its own that died included, or a free one, in its hand."""
    if mark is not None and mark.task != task and under_way(mark, now):
        return None
    return PlanRunMark(state.value, now, task, cause)


def left(mark: Optional[PlanRunMark], now: datetime, task: str, state: RunState,
         cause: str = "") -> Optional[PlanRunMark]:
    return PlanRunMark(state.value, now, task, cause) if mark is not None and mark.task == task else None
