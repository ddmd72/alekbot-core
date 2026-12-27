"""What a run's end hands on (`kernel_hooks.py`): two collaborators of hook 1, each a coroutine function bound by
composition, bounded in time and passed over when it fails; and what the second of them, the plan run, waits for.

Public interface:
    KeepState, PlanAhead, PlanHeld
    AtRunEnd(state, plan_ahead, plan_held)
"""
from dataclasses import dataclass
from datetime import date
from typing import Awaitable, Callable, Optional

from ...domain.coaching.plan_due import PlanDue
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.sitting_state import StateStep

KeepState = Callable[[CoachingRun, Optional[str], bool], Awaitable[StateStep]]
# (user, slug, the trigger's key, the record the need rests on or "") -> whether a run was queued
PlanAhead = Callable[[str, str, str, str], Awaitable[bool]]
# (user, slug, package, the session's generation, the client day, what is due, the session's first own turn) -> whether it
# waits for a reading
PlanHeld = Callable[[str, str, str, int, date, PlanDue, int], Awaitable[bool]]


@dataclass(frozen=True)
class AtRunEnd:
    """`state`: the sitting service's `keep_state` (None: no answer key is declared for it). `plan_ahead`: the plan run
    queue's `start` (None: the chat plans, COACHING_PLATFORM_RFC §5.4.8). `plan_held`: the same queue's `held`, asked
    at a chat's start in which a plan is due (None: none waits)."""

    state: Optional[KeepState] = None
    plan_ahead: Optional[PlanAhead] = None
    plan_held: Optional[PlanHeld] = None
