"""What a run's end hands on (`kernel_hooks.py`): two collaborators of hook 1, each a coroutine function bound by
composition, bounded in time and passed over when it fails.

Public interface:
    KeepState, PlanAhead
    AtRunEnd(state, plan_ahead)
"""
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from ...domain.coaching.run import CoachingRun
from ...domain.coaching.sitting_state import StateStep

KeepState = Callable[[CoachingRun, Optional[str], bool], Awaitable[StateStep]]
# (user, slug, the trigger's key, the record the need rests on or "") -> whether a run was queued
PlanAhead = Callable[[str, str, str, str], Awaitable[bool]]


@dataclass(frozen=True)
class AtRunEnd:
    """`state`: the sitting service's `keep_state` (None: no answer key is declared for it). `plan_ahead`: the plan run
    queue's `start` (None: the chat plans, COACHING_PLATFORM_RFC §5.4.8)."""

    state: Optional[KeepState] = None
    plan_ahead: Optional[PlanAhead] = None
