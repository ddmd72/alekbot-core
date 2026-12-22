"""Plans and I7: the plan check at a milestone, its findings and their answers, a version coming into force, and the
first unit plan `under_check` (COACHING_PLATFORM_RFC §5.3.6, §5.3.7 item 2; kernel concept §3.4, §3.5, §4.5). Pure:
stdlib and domain. The write ops (`write_ops.py`) run these rules inside a plan's or a value's transaction; the
programme reader runs `answered_exit` for the step at work and the progress section.

**The check's cycle.** Code writes `plan_check` pending (`status`, the checked `plan` and `version`, the `milestone`)
in the transaction that saves the first version after a milestone's trigger, and `plan_check` anchors its latest
pending record (`kernel_vocabulary`). The milestone names the plan kind it gates: a kernel milestone the programme
plan, a type milestone what it `checks`. The cycle is **open** while no version of that kind came into force after
the pending record; a version that comes into force closes it.

**The milestones at a save** (`milestone_at_save`), the first that holds, in this order (the kernel's on, the type's in
declared order); each is served by the first version saved after its trigger, so a revision of that version is not
queued again (a pending record later than the trigger serves it):
- `first_plan`, the first plan for a frame value: the programme plan's version 1 for its `for` (versions count per kind
  and `for`, §5.2.3, so the first version is exactly the first plan);
- `after_reintake`: intake's exit (`bound_for` written by `intake`) later than the programme plan in force;
- `setting_change`: the `setting` value in force written later than the programme plan in force;
- `plateau_option`: the plateau's `last_replan` later than the programme plan in force;
- a type's milestone of this kind whose `when(facts)` holds (the write service evaluates it on the projection before
  the commit), unless a cycle of this kind is open: a predicate states a condition, not the instant it began, so the
  open check serves every version saved while it is open (for the critic). While the programme plan's first check is
  open (`first_plan`), the first unit plan comes into force under it and is checked by no unit-plan milestone of its
  own (PP-34).

**I7 at coming into force** (`in_force_problem`): while the cycle of the version's kind is open, a version comes into
force only if a finding set exists for it or for the version it derives from (the check names one of them and its
findings are in: status `findings_in`), every finding of that check is answered (`finding` keyed by its id, status
`accepted` or `rejected`) and every accepted one is cited by the version. Otherwise it is kept, not in force, and the
answer says why. A version outside an open cycle comes into force on the coach's write.

**`under_check`** (item 5): while the programme plan's `first_plan` check is open, a unit plan may come into force
marked `under_check: <the checked version>` without its own check, and no second unit comes into force until the
check binds (`second_unit_problem`). When a programme plan comes into force the mark ends (`write_ops` writes the
unit plan in force again without it).

**plan_check's exit** (§5.3.7 item 2; R4): every finding answered, computed over the findings (`answered_exit`): the
latest answer, or the findings' arrival when there are none, once every finding of the check is answered; and the
version that came into force, once the cycle closed.

This module holds the rules of one concept, the plan check, waiving the one-public-class rule (RFC §4.1).

Public interface:
    PENDING_ANCHOR                                      the anchor value `plan_check` keeps (`status`, `pending`)
    CheckState(value, pending, findings, answers)       the check in force, its findings and their answers
    check_state(plan_check, findings, answers) -> CheckState
    milestone_kind(descriptor, milestone) -> Optional[str]
    is_open(check, descriptor, kind, in_force) -> bool
    milestone_at_save(descriptor, kind, version, doc_of, check, holding) -> Optional[str]
    in_force_problem(plan_id, derived_from, cites, check) -> Optional[str]
    second_unit_problem(unit_plan, unit, for_) -> Optional[str]
    answered_exit(check, descriptor, in_force) -> Optional[Anchor]
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable, Iterable, Mapping, Optional, Tuple

from . import coaching_tool_texts as texts
from .anchors import Anchor
from .descriptor import TypeDescriptor
from .envelope import Envelope
from .names import (BOUND_FOR, INTAKE, KERNEL_MILESTONES, LAST_REPLAN, PLATEAU, PROGRAMME_PLAN, SETTING, UNDER_CHECK,
                    FindingAnswer, PlanCheckStatus)
from .projection import ProjectionDoc
from .records import PlanFinding, ValueRecord
from .references import cited_ids

PENDING_ANCHOR: Tuple[str, str] = ("status", PlanCheckStatus.PENDING.value)
FIRST_PLAN, AFTER_REINTAKE, SETTING_CHANGE, PLATEAU_OPTION = KERNEL_MILESTONES
_SET_IN = frozenset({PlanCheckStatus.FINDINGS_IN.value, PlanCheckStatus.ANSWERED.value})
_ANSWERS = frozenset(a.value for a in FindingAnswer)
Instant = Tuple[date, datetime]


def _when(env: Envelope) -> Instant:
    return env.on, env.at


@dataclass(frozen=True)
class CheckState:
    """The plan check in force (`value`), the start of its cycle (`pending`), the findings read since that start
    (any plan's: `checked` keeps this check's) and the coach's answer in force per finding id."""

    value: Optional[ValueRecord] = None
    pending: Optional[Anchor] = None
    findings: Tuple[PlanFinding, ...] = ()
    answers: Mapping[str, ValueRecord] = field(default_factory=dict)

    def _field(self, name: str) -> object:
        return self.value.fields.get(name) if self.value is not None else None

    @property
    def plan(self) -> str:
        return str(self._field("plan") or "")

    @property
    def version(self) -> Optional[int]:
        version = self._field("version")
        return version if isinstance(version, int) else None

    @property
    def milestone(self) -> str:
        return str(self._field("milestone") or "")

    @property
    def since(self) -> Optional[Instant]:
        """The cycle's start: the latest pending record, else the check in force itself."""
        if self.pending is not None:
            return self.pending.on, self.pending.at
        return _when(self.value.envelope) if self.value is not None else None

    @property
    def findings_in(self) -> bool:
        return self._field("status") in _SET_IN

    def checked(self) -> Tuple[PlanFinding, ...]:
        """This check's findings: those naming its plan and version."""
        return tuple(f for f in self.findings if f.plan == self.plan and f.version == self.version)

    def answer(self, finding: str) -> Optional[str]:
        value = self.answers.get(finding)
        status = value.fields.get("status") if value is not None else None
        return status if status in _ANSWERS else None

    def unanswered(self) -> Tuple[str, ...]:
        return tuple(f.envelope.id for f in self.checked() if self.answer(f.envelope.id) is None)

    def accepted(self) -> Tuple[str, ...]:
        return tuple(f.envelope.id for f in self.checked()
                     if self.answer(f.envelope.id) == FindingAnswer.ACCEPTED.value)

    @property
    def every_answered(self) -> bool:
        return self.value is not None and self.findings_in and not self.unanswered()


def check_state(plan_check: ProjectionDoc, findings: Iterable[PlanFinding] = (),
                answers: Iterable[ProjectionDoc] = ()) -> CheckState:
    """The check from `plan_check`'s document, the findings read since its cycle's start and the `finding` documents
    of their ids."""
    found = {}
    for doc in answers:
        value = doc.value(doc.name.key)
        if value is not None and doc.name.key:
            found[doc.name.key] = value
    return CheckState(value=plan_check.value(), pending=plan_check.anchors.by_value.get(PENDING_ANCHOR),
                      findings=tuple(findings), answers=found)


def milestone_kind(descriptor: TypeDescriptor, milestone: str) -> Optional[str]:
    """The plan kind a milestone gates: the programme plan for a kernel milestone, what a type's `checks`."""
    if milestone in KERNEL_MILESTONES:
        return PROGRAMME_PLAN
    declared = next((m for m in descriptor.steps.milestones if m.id == milestone), None)
    return declared.checks if declared is not None else None


def is_open(check: CheckState, descriptor: TypeDescriptor, kind: str, in_force: Optional[ValueRecord]) -> bool:
    """Whether the check's cycle gates `kind`: the check's milestone gates that kind, and no version of it came into
    force after the cycle's start (`in_force` is the kind's value in force)."""
    since = check.since
    if since is None or milestone_kind(descriptor, check.milestone) != kind:
        return False
    return in_force is None or _when(in_force.envelope) < since


def _later(anchor: Optional[Instant], than: Optional[Instant]) -> bool:
    return anchor is not None and (than is None or anchor > than)


def _anchored(doc: ProjectionDoc, step: str) -> Optional[Instant]:
    anchor = doc.anchors.by_step.get(step)
    return (anchor.on, anchor.at) if anchor is not None else None


def milestone_at_save(descriptor: TypeDescriptor, kind: str, version: int, doc_of: Callable[[str], ProjectionDoc],
                      check: CheckState, holding: Tuple[str, ...]) -> Optional[str]:
    """The milestone a version of `kind` is saved at, or None (module docstring). `doc_of` gives the projection
    documents the commit read (the kind's, `bound_for`, `setting`, `last_replan`); `holding` the type milestones
    whose `when` held on the projection."""
    in_force = doc_of(kind).value()
    base = _when(in_force.envelope) if in_force is not None else None
    last = check.since
    if kind == PROGRAMME_PLAN:
        setting = doc_of(SETTING).value()
        triggers = {
            FIRST_PLAN: None,
            AFTER_REINTAKE: _anchored(doc_of(BOUND_FOR), INTAKE),
            SETTING_CHANGE: _when(setting.envelope) if setting is not None else None,
            PLATEAU_OPTION: _anchored(doc_of(LAST_REPLAN), PLATEAU),
        }
        for milestone in KERNEL_MILESTONES:
            if milestone in descriptor.steps.milestones_off:
                continue
            if milestone == FIRST_PLAN:
                if version == 1:
                    return milestone
                continue
            trigger = triggers[milestone]
            if base is not None and _later(trigger, base) and _later(trigger, last):
                return milestone
    elif check.milestone == FIRST_PLAN and is_open(check, descriptor, PROGRAMME_PLAN, doc_of(PROGRAMME_PLAN).value()):
        return None                     # the first unit plan runs under the programme plan's check (PP-34)
    if is_open(check, descriptor, kind, in_force):
        return None                     # a type's predicate has no trigger instant: the open check serves it
    return next((m.id for m in descriptor.steps.milestones if m.checks == kind and m.id in holding), None)


def in_force_problem(plan_id: str, derived_from: Optional[str], cites: Tuple[str, ...],
                     check: CheckState) -> Optional[str]:
    """Why a version may not come into force while its kind's cycle is open (I7), or None."""
    if check.plan not in (plan_id, derived_from) or not check.findings_in:
        return texts.i7_no_findings(check.plan, check.version, plan_id)
    unanswered = check.unanswered()
    if unanswered:
        return texts.i7_unanswered(unanswered)
    cited = set(cited_ids(cites))
    uncited = tuple(f for f in check.accepted() if f not in cited)
    if uncited:
        return texts.i7_uncited(uncited)
    return None


def second_unit_problem(unit_plan: Optional[ValueRecord], unit: Optional[ValueRecord], for_: str) -> Optional[str]:
    """Why a unit plan for `for_` may not come into force under the programme plan's check: a unit plan in force under
    check already runs another unit (no second unit before the check binds, PP-34)."""
    if unit_plan is None or not unit_plan.fields.get(UNDER_CHECK) or unit is None:
        return None
    running = str(unit.fields.get("id") or "")
    return texts.second_unit(running) if running and running != for_ else None


def answered_exit(check: CheckState, descriptor: TypeDescriptor,
                  in_force: Optional[ValueRecord]) -> Optional[Anchor]:
    """plan_check's exit (module docstring), or None while a finding is open or none are in. `in_force` is the value
    in force of the kind the check gates."""
    if check.value is None:
        return None
    kind = milestone_kind(descriptor, check.milestone)
    if kind is not None and not is_open(check, descriptor, kind, in_force) and in_force is not None:
        env = in_force.envelope
        return Anchor(env.id, env.on, env.at)
    if not check.every_answered:
        return None
    ids = {f.envelope.id for f in check.checked()}
    envelopes = [check.value.envelope] + [v.envelope for k, v in check.answers.items() if k in ids]
    latest = max(envelopes, key=_when)
    return Anchor(latest.id, latest.on, latest.at)
