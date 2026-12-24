"""What was decided about the programme while the client was away and no sitting has told them yet
(COACHING_PLATFORM_RFC §5.4.8). Pure: stdlib and domain.

The plan run posts nothing, and its note ends with the next stored reply, so a day's message or a short talk would use up
what the client is to hear at the next sitting. The records hold it longer: a plan's day in force and the review's own
words stand until a sitting opened after them, which is the moment they are told at. So nothing is stored for it.

| What | Stands from | Until |
|---|---|---|
| `way` | a programme plan came into force, and no newer one waits for its check or for the answers to it | a sitting is opened |
| `unit` | a unit's plan came into force and no sitting of that unit was opened yet, nor does a plan wait for its check or for the answers to it, which may move where the unit leads | a sitting is opened |
| `change` | a review said what it `changed`, and a plan came into force after it: one that changed nothing has nothing to tell | a sitting is opened |

A sitting is one somebody opened, planned or closed (`by_code_alone` is none), dated by its own day: an evening reported
later is no sitting after it. The sittings read reach two weeks back; before that the day of the last closed one tells.

Public interface:
    StillToTell(way, change, unit)      the values in force, each None when it is told or was never there
    still_to_tell(facts, descriptor) -> StillToTell
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from .descriptor import TypeDescriptor
from .facts import RECENT_DAYS, Facts
from .names import LAST_REPLAN, PLAN_CHECK_ATTR, PROGRAMME_PLAN, UNIT, UNIT_PLAN_ATTR
from .plan_check import CheckState, milestone_kind
from .plan_due import unit_in_progress
from .records import SittingLine, ValueRecord


@dataclass(frozen=True)
class StillToTell:
    way: Optional[ValueRecord] = None
    change: Optional[ValueRecord] = None
    unit: Optional[ValueRecord] = None


def _after(value: Optional[ValueRecord], other: ValueRecord) -> bool:
    return value is not None and (value.envelope.on, value.envelope.at) > (other.envelope.on, other.envelope.at)


def _sat_since(facts: Facts, value: ValueRecord) -> bool:
    said = (value.envelope.on, value.envelope.at)
    if any((s.performed_on, s.opened_at) > said for s in facts.recent_sittings if not s.by_code_alone):
        return True
    last = facts.last_sitting_on
    return last is not None and value.envelope.on < last < facts.day - timedelta(days=RECENT_DAYS)


def _sat_on(facts: Facts, unit: ValueRecord) -> bool:
    """Whether a sitting of this attempt of the unit was opened, under an earlier version of its plan too."""
    attempt = (unit.fields.get("id"), unit.fields.get("attempt"))
    return any(isinstance(s.line, SittingLine) and (s.line.unit, s.line.attempt) == attempt for s in facts.recent_sittings if not s.by_code_alone)


def still_to_tell(facts: Facts, descriptor: TypeDescriptor) -> StillToTell:
    """What the client has still to hear (module docstring)."""
    way, change, check = facts.value(PROGRAMME_PLAN), facts.value(LAST_REPLAN), facts.value(PLAN_CHECK_ATTR)
    checked = milestone_kind(descriptor, CheckState(value=check).milestone)
    unit = facts.value(UNIT) if unit_in_progress(facts) else None
    held = facts.value(checked) if checked else None
    waits = bool(checked) and (held is None or _after(check, held))        # a plan is at its check, or its answers are due
    if unit is not None and (waits or _sat_since(facts, unit) or _sat_on(facts, unit)):
        unit = None
    if way is not None and (_sat_since(facts, way) or (checked == PROGRAMME_PLAN and _after(check, way))):
        way = None
    if change is not None and (not change.fields.get("changed") or _sat_since(facts, change) or not any(
            _after(facts.value(kind), change) for kind in (PROGRAMME_PLAN, UNIT_PLAN_ATTR))):
        change = None
    return StillToTell(way, change, unit)
