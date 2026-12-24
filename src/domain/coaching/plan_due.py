"""Whether the course's next plan is to be made now (COACHING_PLATFORM_RFC §5.4.8): the one question behind the plan run,
a run of the coach's own that plans with the client away. Pure: stdlib and domain.

Read from the values in force alone, so that every reader of a programme can ask it and nothing new is stored. The first
row that holds:

| Need | When |
|---|---|
| `FINDINGS` | the plan check in force has its findings in, and no plan of the kind it checks came into force since: they wait to be answered, and the checked plan, mended or as it was, to be brought into force |
| `MAP` | the programme is bound for `plan`, and since that binding no programme plan came into force and none went to its check |
| `UNIT` | the programme is bound for `unit_plan`, and since that binding no unit plan came into force and none went to its check; or it is bound for `plan_check` over a frame's first programme plan, no unit is in progress and none was opened since: that first unit runs under the check |
| `REVIEW` | the programme is bound for `review` and a `replan_trigger` is open: a reason the plan rests on is gone or moved, and what rested on it is redrawn. Not while a check's result is awaited: its findings come first |

A review with no trigger open is the regular one, and the chat's: it reads the course as a whole and changes nothing that
cannot wait. A plan that waits for its check is not due: only its findings are. Nothing is due in a pause or after an end
(`status_span`): a plan is made for the way the client comes back. An open sitting does not end the need, it only holds
the run (`services/coaching/plan_run_task.py`).

`PlanDue.lines_move`: what is due redraws the lines still to run of a unit in progress, or may, so none of them is begun
or offered before it is made. The findings of a check leave the running unit its lines.

`PlanDue.cause` is the id of the record the need rests on (the binding, or a trigger opened after it, or the check's
findings): a need whose runs failed is not run again until another record asks for it.

`PlanDue.after_sitting`: the step that waits for the end of an open sitting, so that the client's message is answered and the
sitting is not cut: the answers to a check's findings, and a review that a trigger asks for. A run of the coach's own does it
then. `plan_work`: whether a call of the write tool is the work such a run does, whatever step it names: a chat whose
work a run stands ready for has it refused (`services/coaching/kernel_hooks.py`).

Public interface:
    DUE_ATTRIBUTES                          the attributes `plan_due` reads
    PlanNeed                                FINDINGS | MAP | UNIT | REVIEW
    PlanDue(need, cause), .lines_move, .after_sitting
    plan_work(args) -> bool                 whether a call answers findings, makes or brings into force a plan, or closes a review
    unit_in_progress(facts) -> bool         a unit plan is in force and its unit has no result yet
    plan_due(facts, descriptor) -> PlanDue | None
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping, Optional, Tuple

from .check_run import awaited
from .descriptor import TypeDescriptor
from .facts import Facts
from .names import (BOUND_FOR, FINDING, LAST_REPLAN, PAUSES, PLAN, PLAN_CHECK, PLAN_CHECK_ATTR, PROGRAMME_PLAN,
                    REPLAN_TRIGGER, REVIEW, UNIT, UNIT_PLAN, UNIT_PLAN_ATTR, UNIT_RESULT, EntryStatus)
from .plan_check import FIRST_PLAN, CheckState, milestone_kind
from .records import ValueRecord
from .status import status_span
from .write_call import Op

DUE_ATTRIBUTES: Tuple[str, ...] = (BOUND_FOR, PLAN_CHECK_ATTR, PROGRAMME_PLAN, UNIT_PLAN_ATTR, UNIT, UNIT_RESULT, PAUSES,
                                     REPLAN_TRIGGER)


class PlanNeed(str, Enum):
    FINDINGS = "findings"
    MAP = "map"
    UNIT = "unit"
    REVIEW = "review"


@dataclass(frozen=True)
class PlanDue:
    need: PlanNeed
    cause: str

    @property
    def lines_move(self) -> bool:
        return self.need is not PlanNeed.FINDINGS

    @property
    def after_sitting(self) -> Optional[str]:
        return {PlanNeed.REVIEW: REVIEW, PlanNeed.FINDINGS: PLAN_CHECK}.get(self.need)


def plan_work(args: Mapping[str, Any]) -> bool:
    step, records = str(args.get("step") or "").strip(), args.get("records")
    closes = (FINDING, PROGRAMME_PLAN) + ((LAST_REPLAN,) if step == REVIEW else ())      # a plateau writes one too, in the talk
    return step in (PLAN, PLAN_CHECK, UNIT_PLAN) or any(
        str(r.get("op") or "").strip().lower() == Op.PLAN.value or r.get("attribute") in closes
        for r in (records if isinstance(records, list) else ()) if isinstance(r, dict))


def unit_in_progress(facts: Facts) -> bool:
    plan, unit, result = facts.value(UNIT_PLAN_ATTR), facts.value(UNIT), facts.value(UNIT_RESULT)
    if plan is None or unit is None:
        return False
    return result is None or (result.fields.get("unit"), result.fields.get("attempt")) != (
        unit.fields.get("id"), unit.fields.get("attempt"))


def _since(value: Optional[ValueRecord], start: ValueRecord) -> bool:
    """Whether `value` was written after `start`."""
    return value is not None and (value.envelope.on, value.envelope.at) > (start.envelope.on, start.envelope.at)


def plan_due(facts: Facts, descriptor: TypeDescriptor) -> Optional[PlanDue]:
    """What is to be planned now, or None (module docstring)."""
    if status_span(facts.spans, facts.day) is not None:
        return None
    check = facts.value(PLAN_CHECK_ATTR)
    state = CheckState(value=check)
    checks = milestone_kind(descriptor, state.milestone)
    if check is not None and state.findings_in and checks and not _since(facts.value(checks), check):
        return PlanDue(PlanNeed.FINDINGS, check.envelope.id)
    bound = facts.value(BOUND_FOR)
    if bound is None:
        return None
    step, cause = bound.fields.get("value"), bound.envelope.id
    waits = _since(check, bound)            # a version saved since the binding went to its check
    if step == PLAN:
        done = _since(facts.value(PROGRAMME_PLAN), bound) or (waits and checks == PROGRAMME_PLAN)
        return None if done else PlanDue(PlanNeed.MAP, cause)
    if step == REVIEW:
        opened_triggers = [v.envelope for v in facts.values.get(REPLAN_TRIGGER, ()) if v.status == EntryStatus.OPEN.value]
        if not opened_triggers or awaited(check, facts.day):
            return None
        return PlanDue(PlanNeed.REVIEW, max([bound.envelope, *opened_triggers], key=lambda e: (e.on, e.at)).id)
    opened = _since(facts.value(UNIT), bound)
    if step == UNIT_PLAN and not opened and not (waits and checks == UNIT_PLAN_ATTR):
        return PlanDue(PlanNeed.UNIT, cause)
    if step == PLAN_CHECK and not opened and state.milestone == FIRST_PLAN and not unit_in_progress(facts):
        return PlanDue(PlanNeed.UNIT, cause)
    return None
