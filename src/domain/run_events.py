"""Which code events a project run starts with, decided from plain facts (owner's triggers, 2026-12-07). Pure: stdlib
and domain.

The pilot (`infrastructure/playbook_pilot.py`, `begin`) gathers the facts from what the run already carries (its
origin, whether the owner's message started it, the generation, the stored session, the context) and points each
event's entries (`moment_index.event_paths`: the project type's own variant, else the general entries). No service
learns about the playbook: the code that starts a run never names an event.
What a coaching programme's own run was started for is not decided here: its run-start hook names it (`RunStart.events`).

- worker result: the run `notify` starts for an outside worker's final task (`WORKER_RESULT_RUN_ORIGIN`);
- after a fold: the first run of a generation above 0 (the pilot decides it from storage, else from process memory);
- project opened: the project's first owner run: generation 0 and no owner turn ever stored. A reminder or a worker's
  result that runs first does not fire it; the first owner turn does. Unknown storage fires nothing;
- owner returns: an owner run whose previous stored owner turn (across generations) started `owner_return_gap` or more
  before now. No stored owner turn, or none known, fires nothing. The gap is the run's own when its start hands one in
  (`owner_return_gap_days(..., return_gap_days=)`, COACHING_PLATFORM_RFC §5.7 hook 1), else `default`. A run that
  carries `quiet_days` (the silent days since the client's last activity, counted the way a silence ladder counts
  them) is measured by them alone: the return fires when they are the gap's days or more, so a client who kept in
  touch another way is not returning, however long since they last wrote;
- many items: the run takes in `many_items_min` or more separate outside items at its start
  (`run_inputs.outside_item_count`).

Each event fires at most once per run: the answer is a set, returned in the enum's order so the pointers render stably.

Public interface:
    DEFAULT_OWNER_RETURN_GAP_DAYS, DEFAULT_MANY_ITEMS_MIN
    owner_return_gap_days(project_type, default, return_gap_days=None) -> int
    RunEventFacts
    events_for_run(facts, *, owner_return_gap=, many_items_min=) -> tuple[PlaybookEvent, ...]
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Final, Optional, Set

from .playbook import WORKER_RESULT_RUN_ORIGIN, PlaybookEvent

DEFAULT_OWNER_RETURN_GAP_DAYS: Final[int] = 14
DEFAULT_MANY_ITEMS_MIN: Final[int] = 5


def owner_return_gap_days(project_type: str, default: int, return_gap_days: Optional[int] = None) -> int:
    """The owner-return gap of a run of `project_type`: `return_gap_days` when the run's start gives one (the type's
    own gap, handed in by whoever started the run: COACHING_PLATFORM_RFC §5.7 hook 1, `RunStart.return_gap_days`),
    else `default` (the pilot's OWNER_RETURN_GAP_DAYS knob). No type has a gap of its own in the host: Learning's table
    row left with the Learning PoC (§6.3 P5b1)."""
    if return_gap_days is not None:
        return return_gap_days
    return default


@dataclass(frozen=True)
class RunEventFacts:
    """What the run carries, as the event rules read it. `owner_turn_stored` / `last_owner_turn_at` come from the
    stored session (None: not read); `outside_items` from the run's context; `now` is the run's clock. `quiet_days`
    is the client's silent days at the run's start (None: not known, or a run that counts none): given, the owner's
    return is measured by it alone (module docstring)."""
    run_origin: str
    owner_turn: bool
    generation: int
    after_fold: bool
    now: datetime
    owner_turn_stored: Optional[bool] = None
    last_owner_turn_at: Optional[datetime] = None
    outside_items: int = 0
    quiet_days: Optional[int] = None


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
    if facts.owner_turn and _owner_returns(facts, owner_return_gap):
        fired.add(PlaybookEvent.OWNER_RETURNS)
    if facts.outside_items >= many_items_min:
        fired.add(PlaybookEvent.MANY_ITEMS)
    return tuple(event for event in PlaybookEvent if event in fired)


def _owner_returns(facts: RunEventFacts, gap: timedelta) -> bool:
    """The return rule: a run's silent days, when it carries them, against the gap's whole days; else the time since
    the last stored owner turn against the gap. Nothing known fires nothing."""
    if facts.quiet_days is not None:
        return facts.quiet_days >= gap.days
    return facts.last_owner_turn_at is not None and _utc(facts.now) - _utc(facts.last_owner_turn_at) >= gap


def _utc(at: datetime) -> datetime:
    """A naive instant read as UTC (a stored mark is UTC), so an aware and a naive one compare."""
    return at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at
