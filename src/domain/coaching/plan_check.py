"""Plans and I7: the plan check at a milestone, its findings and their answers, a version coming into force, and the
first unit plan `under_check` (COACHING_PLATFORM_RFC §5.3.6, §5.3.7 item 2; kernel concept §3.4, §3.5, §4.5). Pure:
stdlib and domain. The write ops (`write_ops.py`) run these rules inside a plan's or a value's transaction over the
history of `plan_check` the write service read before it (`CheckLog`); the programme reader runs `answered_exit` for
the step at work and the progress section.

**A check belongs to a version.** Code writes `plan_check` pending (`status`, the checked `plan` and `version`, the
`milestone`, and the other milestones that `held` at the save, when any) in the transaction that saves the first version after a milestone's
trigger; a later status record of the same plan (P15's `findings_in`, `answered`, `failed`) is that check's status. A
check gates the plan kind its milestone names (a kernel milestone the programme plan, a type's what it `checks`), and
its **scope** is the kind (a `first_plan` check: the kind and its `for`). Its **cycle** is open until a version of its
scope comes into force after its pending record.

**The milestones at a save** (`milestones_at_save`): every one that holds, in this order, the first naming the check:
- `first_plan`: the programme plan's version 1 for its `for` (versions count per kind and `for`, §5.2.3);
- `after_reintake`: intake's latest write of `bound_for` (its exit) after a programme plan was saved;
- `setting_change`: the last time the setting's value changed (a rewrite with the same value is no change) after a
  programme plan was saved;
- `plateau_option`: the plateau's `last_replan` after a programme plan was saved;
each only when its trigger is later than the plan in force and than the latest pending that held it, so the first
version after the trigger is queued and a revision is not, also before the first plan binds; then a type's milestone of
the kind whose `when(facts)` holds and that did not hold at the kind's latest pending (it fires once it begins to hold;
the pending names every one that holds).
While a frame's first check is open, the first unit plan comes into force under it and is checked by no unit-plan
milestone of its own (PP-34).

**I7 at coming into force** (`gate_of`, `in_force_problem`): a queued version is gated by its own check; another, by
the open check of the version it derives from, else by the open check of its scope. It comes into force only if that
check's findings are in (status `findings_in` or `answered`) for it or for the version it derives from, every finding
is answered (`finding` keyed by its id, `accepted` or `rejected`) and every accepted one is cited (by its id or as
`finding:<id>`). Otherwise it is kept, not in force, and the answer says why. Outside any check it comes into force on
the coach's write (concept §4.5: a routine revision).

**`under_check`** (item 5): while a frame's first check is the open programme check and no programme plan is in force (`first_open`), a unit plan comes
into force marked `under_check: <the checked version>`, citing the checked plan, and no second unit comes into force
until the check binds (`second_unit_problem`). A programme plan of that frame coming into force ends the mark: when it
is the checked version or derives from it, the unit continues; otherwise code also writes a `replan_trigger`
(`mark_end`). Another frame's plan leaves the mark.

**plan_check's exit** (§5.3.7 item 2; R4): every finding answered, computed over the findings (`answered_exit`): the
latest answer, or the findings' arrival when there are none, once every finding of the check is answered; and the
version that came into force, once the cycle closed.

This module holds the rules of one concept, the plan check, waiving the one-public-class rule (RFC §4.1).

Public interface:
    PENDING_ANCHOR                                      the anchor value `plan_check` keeps (`status`, `pending`)
    CheckState(value, pending, findings, answers)       one check, its findings and their answers
    check_state(plan_check, findings, answers) -> CheckState
    CheckLog(records, frames)                           the history of `plan_check`, oldest first
    milestone_kind(descriptor, milestone) -> Optional[str]
    Triggers(setting_changed)                           what the write service read of a kernel milestone's trigger
    milestones_at_save(descriptor, kind, version, doc_of, log, holding, triggers) -> tuple of milestone ids
    gate_of(log, descriptor, plan, in_force_of) -> Optional[str]      the plan whose check gates `plan`
    first_open(log, descriptor, programme_in_force) -> Optional[ValueRecord]
    in_force_problem(plan_id, derived_from, cites, check) -> Optional[str]
    second_unit_problem(unit_plan, unit, for_) -> Optional[str]
    MarkEnd, mark_end(log, marked, plan) -> MarkEnd
    answered_exit(check, descriptor, in_force) -> Optional[Anchor]
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable, Iterable, List, Mapping, Optional, Tuple

from . import coaching_tool_texts as texts
from .anchors import Anchor
from .descriptor import TypeDescriptor
from .envelope import Envelope
from .names import (BOUND_FOR, INTAKE, KERNEL_MILESTONES, LAST_REPLAN, PLATEAU, PROGRAMME_PLAN, UNDER_CHECK,
                    FindingAnswer, PlanCheckStatus)
from .projection import ProjectionDoc
from .records import PlanFinding, PlanRecord, ValueRecord
from .references import cited_findings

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


@dataclass(frozen=True)
class CheckLog:
    """The history of `plan_check`, oldest first: the pending records open the checks, a later record of the same
    plan is that check's status; `frames` names each programme plan's `for`."""

    records: Tuple[ValueRecord, ...] = ()
    frames: Mapping[str, str] = field(default_factory=dict)

    def record(self, record_id: Optional[str]) -> Optional[ValueRecord]:
        return next((r for r in self.records if record_id and r.envelope.id == record_id), None)

    def with_record(self, record: ValueRecord, plan: PlanRecord) -> "CheckLog":
        """The log with a pending record written beside `plan` (whose `for` it learns)."""
        frames = {**self.frames, plan.envelope.id: plan.for_} if plan.plan_kind == PROGRAMME_PLAN else self.frames
        return CheckLog(self.records + (record,), frames)

    def frame(self, pending: ValueRecord) -> Optional[str]:
        """The `for` of the programme plan a check is of (None for a unit plan's)."""
        return self.frames.get(str(pending.fields.get("plan") or ""))

    def closed(self, pending: ValueRecord, in_force: Optional[ValueRecord]) -> bool:
        """Whether a version of the check's scope came into force after its pending record (the cycle closed): of its
        kind, and for a `first_plan` check of its `for` too (`frames`: each programme plan's `for`)."""
        if in_force is None or _when(in_force.envelope) <= _when(pending.envelope):
            return False
        return (pending.fields.get("milestone") != FIRST_PLAN
                or self.frames.get(str(in_force.fields.get("plan") or "")) == self.frame(pending))

    def pendings(self) -> Tuple[ValueRecord, ...]:
        return tuple(r for r in self.records if r.fields.get("status") == PlanCheckStatus.PENDING.value)

    def pending_of(self, plan_id: Optional[str]) -> Optional[ValueRecord]:
        """The latest pending record of `plan_id`'s check, or None when it was never queued."""
        return next((r for r in reversed(self.pendings()) if plan_id and r.fields.get("plan") == plan_id), None)

    def state(self, plan_id: str, findings: Iterable[PlanFinding], answers: Mapping[str, ValueRecord]) -> CheckState:
        """`plan_id`'s check: its latest status record, its pending record, its findings and their answers."""
        pending = self.pending_of(plan_id)
        latest = next((r for r in reversed(self.records) if r.fields.get("plan") == plan_id), None)
        anchor = Anchor(pending.envelope.id, pending.envelope.on, pending.envelope.at) if pending is not None else None
        return CheckState(value=latest, pending=anchor, findings=tuple(findings), answers=dict(answers))


def milestone_kind(descriptor: TypeDescriptor, milestone: str) -> Optional[str]:
    """The plan kind a milestone gates: the programme plan for a kernel milestone, what a type's `checks`."""
    if milestone in KERNEL_MILESTONES:
        return PROGRAMME_PLAN
    declared = next((m for m in descriptor.steps.milestones if m.id == milestone), None)
    return declared.checks if declared is not None else None


def _kind_of(descriptor: TypeDescriptor, record: ValueRecord) -> Optional[str]:
    return milestone_kind(descriptor, str(record.fields.get("milestone") or ""))


def _held(record: ValueRecord) -> Tuple[str, ...]:
    """Every milestone that held at a pending record's save: the one it names, then the others (`held`)."""
    held = record.fields.get("held")
    others = tuple(str(h) for h in held) if isinstance(held, (list, tuple)) else ()
    return (str(record.fields.get("milestone") or ""),) + others


def _later(anchor: Optional[Instant], than: Optional[Instant]) -> bool:
    return anchor is not None and (than is None or anchor > than)


def _anchored(doc: ProjectionDoc, step: str) -> Optional[Instant]:
    anchor = doc.anchors.by_step.get(step)
    return (anchor.on, anchor.at) if anchor is not None else None


@dataclass(frozen=True)
class Triggers:
    """What the write service read for the kernel milestones' triggers: the instant the setting's value last changed
    (a rewrite with the same value is no change)."""

    setting_changed: Optional[Instant] = None


def milestones_at_save(descriptor: TypeDescriptor, kind: str, version: int, doc_of: Callable[[str], ProjectionDoc],
                       log: CheckLog, holding: Tuple[str, ...], triggers: Triggers) -> Tuple[str, ...]:
    """Every milestone a version of `kind` is saved at, in order (module docstring); empty for none. `doc_of` gives
    the projection documents the commit read (the kind's, `bound_for`, `last_replan`, the programme plan's), `holding`
    the type milestones whose `when` held on the projection."""
    in_force = doc_of(kind).value()
    base = _when(in_force.envelope) if in_force is not None else None
    off = descriptor.steps.milestones_off
    held: List[str] = []
    if kind == PROGRAMME_PLAN:
        if FIRST_PLAN not in off and version == 1:
            held.append(FIRST_PLAN)
        planned = [_when(r.envelope) for r in log.pendings() if _kind_of(descriptor, r) == PROGRAMME_PLAN]
        planned += [base] if base is not None else []
        found = {AFTER_REINTAKE: _anchored(doc_of(BOUND_FOR), INTAKE), SETTING_CHANGE: triggers.setting_changed,
                 PLATEAU_OPTION: _anchored(doc_of(LAST_REPLAN), PLATEAU)}
        for milestone in (AFTER_REINTAKE, SETTING_CHANGE, PLATEAU_OPTION):
            trigger = found[milestone]
            if milestone in off or trigger is None or not any(t < trigger for t in planned):
                continue                # no programme plan before it: the first intake, the first plan's setting
            last = max((_when(r.envelope) for r in log.pendings() if milestone in _held(r)), default=None)
            if _later(trigger, base) and _later(trigger, last):
                held.append(milestone)
    else:
        first = first_open(log, descriptor, doc_of(PROGRAMME_PLAN).value())
        if first is not None:
            return ()                   # the first unit plan runs under the frame's first check (PP-34)
    latest = next((r for r in reversed(log.pendings()) if _kind_of(descriptor, r) == kind), None)
    already = _held(latest) if latest is not None else ()
    types = [m.id for m in descriptor.steps.milestones if m.checks == kind and m.id in holding]
    held += [m for m in types if m not in already]
    # A pending record names every type milestone that holds, so one fires only once it begins to hold.
    return tuple(held + [m for m in types if m not in held]) if held else ()


def gate_of(log: CheckLog, descriptor: TypeDescriptor, plan: PlanRecord,
            in_force_of: Callable[[str], Optional[ValueRecord]]) -> Optional[str]:
    """The plan whose check gates `plan` coming into force (module docstring), or None: outside any check."""
    if log.pending_of(plan.envelope.id) is not None:
        return plan.envelope.id
    parent = log.pending_of(plan.derived_from)
    if parent is not None and not log.closed(parent, in_force_of(_kind_of(descriptor, parent) or plan.plan_kind)):
        return plan.derived_from
    scope = next((r for r in reversed(log.pendings()) if _kind_of(descriptor, r) == plan.plan_kind
                  and (r.fields.get("milestone") != FIRST_PLAN or log.frame(r) == plan.for_)), None)
    if scope is not None and not log.closed(scope, in_force_of(plan.plan_kind)):
        return str(scope.fields.get("plan") or "")
    return None


def first_open(log: CheckLog, descriptor: TypeDescriptor,
               programme_in_force: Optional[ValueRecord]) -> Optional[ValueRecord]:
    """The pending record of a frame's first check while it is the open programme check and no programme plan is in
    force (the first unit plan runs under it), else None."""
    latest = next((r for r in reversed(log.pendings()) if _kind_of(descriptor, r) == PROGRAMME_PLAN), None)
    if latest is None or latest.fields.get("milestone") != FIRST_PLAN or programme_in_force is not None:
        return None
    return latest


def in_force_problem(plan_id: str, derived_from: Optional[str], cites: Tuple[str, ...],
                     check: CheckState) -> Optional[str]:
    """Why a version may not come into force past `check` (I7), or None."""
    if check.plan not in (plan_id, derived_from) or not check.findings_in:
        return texts.i7_no_findings(check.plan, check.version, plan_id)
    unanswered = check.unanswered()
    if unanswered:
        return texts.i7_unanswered(unanswered)
    cited = set(cited_findings(cites))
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


@dataclass(frozen=True)
class MarkEnd:
    """What a programme plan coming into force does to the unit plan in force under check: `ends` the mark, and
    `replan` (the unit was planned under another version than this one or its source)."""

    ends: bool = False
    replan: bool = False
    checked: str = ""


def mark_end(log: CheckLog, marked: Optional[ValueRecord], plan: PlanRecord) -> MarkEnd:
    """The end of the `under_check` mark when `plan` (a programme plan) comes into force (module docstring)."""
    if marked is None or not marked.fields.get(UNDER_CHECK):
        return MarkEnd()
    checked = marked.cites[1] if len(marked.cites) > 1 else ""
    pending = log.pending_of(checked)
    if pending is not None and log.frame(pending) != plan.for_:
        return MarkEnd()                # another frame's plan leaves the mark
    continues = plan.envelope.id == checked or plan.derived_from == checked
    return MarkEnd(ends=True, replan=not continues, checked=checked)


def answered_exit(check: CheckState, descriptor: TypeDescriptor,
                  in_force: Optional[ValueRecord]) -> Optional[Anchor]:
    """plan_check's exit (module docstring), or None while a finding is open or none are in. `in_force` is the value
    in force of the kind the check gates."""
    since = check.since
    kind = milestone_kind(descriptor, check.milestone)
    if kind is not None and in_force is not None and since is not None and _when(in_force.envelope) > since:
        env = in_force.envelope         # the cycle closed
        return Anchor(env.id, env.on, env.at)
    if check.value is None or not check.every_answered:
        return None
    ids = {f.envelope.id for f in check.checked()}
    envelopes = [check.value.envelope] + [v.envelope for k, v in check.answers.items() if k in ids]
    latest = max(envelopes, key=_when)
    return Anchor(latest.id, latest.on, latest.at)
