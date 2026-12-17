"""Which code events a project run starts with, decided from plain facts (owner's triggers, 2026-12-07). Pure: stdlib
and domain.

The pilot (`infrastructure/playbook_pilot.py`, `begin`) gathers the facts from what the run already carries (its
origin, whether the owner's message started it, the generation, the stored session, the context) and points each
event's entries (`moment_index.event_paths`: the project type's own variant, else the general entries). No service
learns about the playbook: the code that starts a run never names an event.

- worker result: the run `notify` starts for an outside worker's final task (`WORKER_RESULT_RUN_ORIGIN`);
- after a fold: the first run of a generation above 0 (the pilot decides it from storage, else from process memory);
- project opened: the project's first owner run: generation 0 and no owner turn ever stored. A reminder or a worker's
  result that runs first does not fire it; the first owner turn does. Unknown storage fires nothing;
- owner returns: an owner run whose previous stored owner turn (across generations) started `owner_return_gap` or more
  before now. No stored owner turn, or none known, fires nothing. The gap is the project type's own where it has one
  (`owner_return_gap_days`): a Learning learner is met as returning after a week, the point where an adult's language
  practice starts to slip, not after the two weeks a piece of work can rest;
- many items: the run takes in `many_items_min` or more separate outside items at its start
  (`run_inputs.outside_item_count`).

Each event fires at most once per run: the answer is a set, returned in the enum's order so the pointers render stably.

Public interface:
    DEFAULT_OWNER_RETURN_GAP_DAYS, DEFAULT_MANY_ITEMS_MIN, OWNER_RETURN_GAP_DAYS_BY_TYPE
    owner_return_gap_days(project_type, default) -> int
    RunEventFacts
    events_for_run(facts, *, owner_return_gap=, many_items_min=) -> tuple[PlaybookEvent, ...]
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from types import MappingProxyType
from typing import Final, Mapping, Optional, Set

from .moment_vocabulary import ContourType
from .playbook import WORKER_RESULT_RUN_ORIGIN, PlaybookEvent

DEFAULT_OWNER_RETURN_GAP_DAYS: Final[int] = 14
DEFAULT_MANY_ITEMS_MIN: Final[int] = 5
# A project type's own owner-return gap, in days; it is not moved by the general knob (the pilot's
# OWNER_RETURN_GAP_DAYS), which sets the default for the other types.
OWNER_RETURN_GAP_DAYS_BY_TYPE: Final[Mapping[ContourType, int]] = MappingProxyType({ContourType.LEARNING: 7})


def owner_return_gap_days(project_type: str, default: int) -> int:
    """The owner-return gap of a run of `project_type`: the type's own when it has one, else `default`."""
    for kind, days in OWNER_RETURN_GAP_DAYS_BY_TYPE.items():
        if kind.value == project_type:
            return days
    return default


@dataclass(frozen=True)
class RunEventFacts:
    """What the run carries, as the event rules read it. `owner_turn_stored` / `last_owner_turn_at` come from the
    stored session (None: not read); `outside_items` from the run's context; `now` is the run's clock."""
    run_origin: str
    owner_turn: bool
    generation: int
    after_fold: bool
    now: datetime
    owner_turn_stored: Optional[bool] = None
    last_owner_turn_at: Optional[datetime] = None
    outside_items: int = 0


def events_for_run(facts: RunEventFacts, *, owner_return_gap: timedelta = timedelta(days=DEFAULT_OWNER_RETURN_GAP_DAYS),
                   many_items_min: int = DEFAULT_MANY_ITEMS_MIN) -> tuple[PlaybookEvent, ...]:
    """The run-start events of the run (module docstring), each once, in the enum's order."""
    fired: Set[PlaybookEvent] = set()
    if facts.run_origin == WORKER_RESULT_RUN_ORIGIN:
        fired.add(PlaybookEvent.WORKER_RESULT)
    if facts.after_fold:
        fired.add(PlaybookEvent.FOLD)
    if facts.owner_turn and facts.generation == 0 and facts.owner_turn_stored is False:
        fired.add(PlaybookEvent.PROJECT_OPENED)
    if facts.owner_turn and facts.last_owner_turn_at is not None and (
            _utc(facts.now) - _utc(facts.last_owner_turn_at) >= owner_return_gap):
        fired.add(PlaybookEvent.OWNER_RETURNS)
    if facts.outside_items >= many_items_min:
        fired.add(PlaybookEvent.MANY_ITEMS)
    return tuple(event for event in PlaybookEvent if event in fired)


def _utc(at: datetime) -> datetime:
    """A naive instant read as UTC (a stored mark is UTC), so an aware and a naive one compare."""
    return at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at
