"""Plans and I7: the plan check of a version, its findings and their answers, a version coming into force, and the
first unit plan `under_check` (COACHING_PLATFORM_RFC §5.3.6, §5.3.7 item 2; kernel concept §3.4, §3.5, §4.5). Pure:
stdlib and domain. Every rule of the check's cycle is `CheckLog`'s, built from what the write service read before a
commit (the history of `plan_check`, the saved plan versions, the history of each kind's value in force): the write
ops (`write_ops.py`) run it inside a plan's or a value's transaction, and the mark's end runs it. The programme reader,
on every run's path, reads no log (§5.2.5) and has a simpler rule of its own (the last row of the table).

**The check cycle.** C is the check of version W (kind K, `for` F), opened at milestone M.

| Question | Rule |
|---|---|
| when C opens | W is saved and a milestone holds (`milestones_at_save`): code writes `plan_check` pending in W's transaction (`plan`, `version`, `milestone` M, `held`: the other milestones that held) |
| which version it belongs to | W alone; a later record of W's plan (P15's `findings_in`, `answered`, `failed`) is C's status |
| its scope | K and F when M is `first_plan`; K alone otherwise |
| what it holds back | a version V of its scope that has no check of its own, while C is the newest check holding V (`holding`: open, in V's scope, not released): V comes into force only as W or derived from W, past I7 on C's findings. Accepted limit, one pass per milestone: a V saved while C was open is no milestone version, so once C itself passed, V comes into force on the coach's write though no check saw it; a newer check's pass is not C's pass (next row) |
| an abandoned version | C is released for V once a newer check whose scope covers V was passed, when V was saved after that newer check's pending record (a `first_plan` check only by a check on a plan of its own frame; `released`, given V's own instant): it then holds V back no more, and blocks no type milestone of V's save; a version saved before that check stays held, since no check saw it; C's findings stay answerable, and a version that descends from W stays gated by C (the parent's check). Known limit, only after a derivation across frames: a version of frame G derived from another frame's checked plan can come into force through that plan's check while G's own `first_plan` check stays open; G's next plain revision is then held by it, until its findings are answered and its version, or one derived from it, comes in, or a later check on a plan of G passes |
| what closes it | W, or a version derived from W, comes into force after C's pending record (`CheckLog.passed_by`, over the history of K's value in force), and not `unchecked` (the row below); nothing else: another plan in force passes no check |
| its run | the checker's task (`check_run.py`): the pending record is queued; the result is C's findings and `findings_in`, by the engine, in one transaction, or `failed` once the queue's deliveries are spent (`failures` counts them over every round); the coach's `status=retry` queues a failed check again, and one whose run was lost (no result since an earlier client day) |
| a check nobody waits for | C is not run, and a late result of it is dropped, once a newer check whose scope covers W is opened (`check_run.superseded`): that one is the current check, and W was given up for its version |
| a failed check | holds back what C holds, the answer naming the failure and the retry; for K `unit_plan`, a version derived from W comes into force on the coach's write marked `unchecked` (concept §3.5, §4.5). That value closes nothing: C stays open and is retried. Code ends the mark, writing the value again without it, which closes C: with the result when it has no finding, else with the last answer when none was accepted; an accepted finding asks for a revision that cites it |
| a second frame | a `first_plan` check of frame G is another scope: it holds back G's versions only, F's plan in force closes it not |
| a unit-plan milestone | a check of kind `unit_plan`, scope the kind; none fires while the frame in force has no programme plan in force and an open programme check of its scope: the first unit then runs `under_check` of that check (PP-34) |
| a derived version V | its own check first (when V was queued), then the newest check holding V, then the parent's: `derived_from` followed through versions of V's kind to the nearest one that has a check of its own, that check when not passed (`ancestor_check`; a loop ends the walk); with none, V comes into force on the coach's write (concept §4.5) |
| a re-set of an old plan | its own check gates it (already passed, so it comes into force again); it closes no other check and saves no version, so a milestone whose trigger came after stays due for the next version |
| the programme reader | the check in force (the latest record) is passed when its checked plan is in force since it; otherwise its findings and their answers give the exit (a version derived from W in force shows the check by its answers). It reads no history and no plan versions |

Invariants (checked over the short sequences of writes of `test_coaching_plan_sequences.py`, whose third invariant,
a revision of a settled plan in force comes into force, names no gate):
1. No milestone version comes into force without its own finding set answered (C's findings in, each answered, the
   accepted ones cited).
2. No version is held back by a check that is neither its own nor its scope's (the parent's: the nearest version it
   descends from through its kind that has a check, only when not passed), nor by a check of an abandoned version
   (released), and every check that holds one back closes when its own version, or one derived from it, comes in.

**"Derived from W"** holds through versions in between that have no check of their own (`CheckLog.by_check`): a line of a
version kept out of force, or of one in force `unchecked`, is changed in a version made from that one, and it holds what the
check asked for as its source does. A version with a check of its own answers for itself, and those made from it for that check.

**The milestones at a save** (`milestones_at_save`): every one that holds, in this order, the first naming the check:
- `first_plan`: the programme plan's version 1 for its `for` (versions count per kind and `for`, §5.2.3);
- `after_reintake`: intake's latest write of `bound_for` (its exit), `setting_change`: the last time the setting's
  value changed (a rewrite with the same value is no change), `plateau_option`: the plateau's `last_replan`; each
  counted when a programme plan was saved before it and when it is later than the latest pending that held it (one
  check per trigger, also before the first plan binds);
- a type's milestone of the kind whose `when(facts)` holds (a predicate that raises counts as holding: I7 fails
  closed), unless a check holding the version back (`holding`) held it (once that check was passed or released, it
  fires again).

**I7 at coming into force** (`gate_of`, `in_force_problem`): the gate passes only if its check's findings are in
(status `findings_in` or `answered`) for the version or the one it derives from, every finding is answered (`finding`
keyed by its id, `accepted` or `rejected`) and every accepted one is cited (by its id or as `finding:<id>`). Otherwise
the version is kept, not in force, and the answer says why. A unit plan whose check failed comes in `unchecked` instead
(`failed_gate`; the table's row).

**`under_check`** (item 5; `frame_check`): the frame in force is the `frame` value, else the frame of the programme
plan in force (`frame_in_force`). While it has no programme plan in force (with no frame known: while none is), a
unit plan outside any check comes into force marked `under_check: <version>` of the newest programme check holding
the frame's versions (released or not as for a version saved at the unit plan's instant), citing that plan, and no
second unit comes into force until it binds (`second_unit_problem`).
A programme plan of the checked plan's frame coming into force ends the mark: the checked version or one derived from
it lets the unit continue; any other also gets a `replan_trigger` (`mark_end`). Another frame's plan leaves the mark.

**plan_check's exit** (§5.3.7 item 2; R4) in the programme reader: the checked plan's value, once it is in force since
the check; else the latest answer, or the findings' arrival when there are none, once every finding of the check is
answered (`answered_exit`).

This module holds the rules of one concept, the plan check, waiving the one-public-class rule (RFC §4.1).

Public interface:
    PENDING_ANCHOR                                      the anchor value `plan_check` keeps (`status`, `pending`)
    CheckState(value, pending, findings, answers)       one check, its findings and their answers
    check_state(plan_check, findings, answers) -> CheckState
    CheckLog(descriptor, records, plans, forced)        the cycle's rules over what was read
    frame_in_force(frame, programme_in_force, plans) -> Optional[str]
    programme_of(frame, programme_in_force, plans) -> Optional[PlanRecord]     the programme plan a unit stands in
    milestone_kind(descriptor, milestone) -> Optional[str]
    Triggers(setting_changed)                           what the write service read of a kernel milestone's trigger
    held_milestones(pending) -> tuple of milestone ids  every milestone that held at a pending record's save
    milestones_at_save(log, plan, doc_of, holding, triggers, frame) -> tuple of milestone ids
    gate_of(log, plan) -> Optional[str]                 the plan whose check gates `plan`
    in_force_problem(plan_id, derived_from, cites, check) -> Optional[str]
    failed_gate(plan, check) -> bool                    a unit plan that comes into force `unchecked`
    passes_check(value, plans, plan_id) -> bool         whether a value in force is of a check's version, or derived
    second_unit_problem(unit_plan, unit, for_) -> Optional[str]
    MarkEnd, mark_end(log, marked, plan) -> MarkEnd
    answered_exit(check, descriptor, passed) -> Optional[Anchor]
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from functools import cached_property
from typing import Callable, Iterable, List, Mapping, Optional, Tuple

from . import coaching_tool_texts as texts
from .anchors import Anchor
from .descriptor import TypeDescriptor
from .envelope import Envelope
from .names import (BOUND_FOR, INTAKE, KERNEL_MILESTONES, LAST_REPLAN, PLATEAU, PROGRAMME_PLAN, UNCHECKED,
                    UNDER_CHECK, UNIT_PLAN_ATTR, FindingAnswer, PlanCheckStatus)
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

    @property
    def failed(self) -> bool:
        return self._field("status") == PlanCheckStatus.FAILED.value

    @property
    def failures(self) -> int:
        """How many times the checker failed on this check, over every round."""
        failures = self._field("failures")
        return failures if isinstance(failures, int) else 0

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


def _passing_value(plan: str, since: Instant, values: Iterable[ValueRecord],
                  plans: Mapping[str, PlanRecord]) -> Optional[ValueRecord]:
    """The first value in force, after `since` (a check's pending record), of the checked `plan` or of a version
    derived from it: the value that passed the check, or None while it is open (an `unchecked` value passes none).
    `values` is the history of the kind's value in force, any order."""
    passed = [v for v in values if _when(v.envelope) > since and not v.fields.get(UNCHECKED)
              and passes_check(v, plans, plan)]
    return min(passed, key=lambda v: _when(v.envelope), default=None)


def passes_check(value: ValueRecord, plans: Mapping[str, PlanRecord], plan: str) -> bool:
    """Whether the plan `value` brought into force is the checked `plan` or a version derived from it."""
    named = str(value.fields.get("plan") or "")
    saved = plans.get(named)
    return named == plan or (saved is not None and saved.derived_from == plan)


def frame_in_force(frame: Optional[str], programme_in_force: Optional[ValueRecord],
                   plans: Mapping[str, PlanRecord]) -> Optional[str]:
    """The frame in force: the `frame` value, else the frame of the programme plan in force, else None."""
    if frame:
        return frame
    named = plans.get(str(programme_in_force.fields.get("plan") or "")) if programme_in_force is not None else None
    return named.for_ if named is not None else None


def programme_of(frame: Optional[str], programme_in_force: Optional[ValueRecord],
                 plans: Mapping[str, PlanRecord]) -> Optional[PlanRecord]:
    """The programme plan the frame's units stand in: the one in force when it is the frame's, else the frame's newest
    saved one (PP-34), else None."""
    named = plans.get(str(programme_in_force.fields.get("plan") or "")) if programme_in_force is not None else None
    if named is not None and named.for_ == frame:
        return named
    return max((p for p in plans.values() if p.plan_kind == PROGRAMME_PLAN and p.for_ == frame),
               key=lambda p: p.version, default=None)


@dataclass(frozen=True)
class CheckLog:
    """What a write or a read knows of the checks (module docstring): the history of `plan_check` (oldest first; the
    pending records open the checks, a later record of the same plan is that check's status), the saved plan versions
    by id and the history of each kind's value in force (oldest first)."""

    descriptor: TypeDescriptor
    records: Tuple[ValueRecord, ...] = ()
    plans: Mapping[str, PlanRecord] = field(default_factory=dict)
    forced: Mapping[str, Tuple[ValueRecord, ...]] = field(default_factory=dict)

    def with_pending(self, record: Optional[ValueRecord], plan: PlanRecord) -> "CheckLog":
        """The log with `plan` saved and, when given, its pending record written beside it."""
        return replace(self, records=self.records + ((record,) if record is not None else ()),
                       plans={**self.plans, plan.envelope.id: plan})

    @cached_property
    def by_check(self) -> Mapping[str, PlanRecord]:
        """The saved versions, each one without a check of its own standing as derived from the nearest checked version it
        descends from (module docstring), so that "derived from the checked version" is asked of `derived_from` alone."""
        found = {}
        for id_, plan in self.plans.items():
            source = self._checked_ancestor(plan) if self.pending_of(id_) is None else None
            found[id_] = replace(plan, derived_from=source.envelope.id) if source is not None else plan
        return found

    def in_force(self, kind: str) -> Optional[ValueRecord]:
        values = self.forced.get(kind, ())
        return values[-1] if values else None

    def pendings(self) -> Tuple[ValueRecord, ...]:
        return tuple(r for r in self.records if r.fields.get("status") == PlanCheckStatus.PENDING.value)

    def pending_of(self, plan_id: Optional[str]) -> Optional[ValueRecord]:
        """The pending record of `plan_id`'s check, or None when it was never queued."""
        return next((r for r in reversed(self.pendings()) if plan_id and r.fields.get("plan") == plan_id), None)

    def kind_of(self, pending: ValueRecord) -> Optional[str]:
        return milestone_kind(self.descriptor, str(pending.fields.get("milestone") or ""))

    def in_scope(self, pending: ValueRecord, kind: str, for_: Optional[str]) -> bool:
        """Whether a version of `kind` and `for_` is in the check's scope."""
        if self.kind_of(pending) != kind:
            return False
        return pending.fields.get("milestone") != FIRST_PLAN or self._frame(pending) == for_

    def passed_by(self, pending: ValueRecord) -> Optional[ValueRecord]:
        kind = self.kind_of(pending) or ""
        return _passing_value(str(pending.fields.get("plan") or ""), _when(pending.envelope),
                             self.forced.get(kind, ()), self.by_check)

    def is_open(self, pending: ValueRecord) -> bool:
        return self.passed_by(pending) is None

    def open_checks(self) -> Tuple[ValueRecord, ...]:
        return tuple(r for r in self.pendings() if self.is_open(r))

    def released(self, pending: ValueRecord, kind: str, for_: Optional[str], saved: Instant) -> bool:
        """Whether an open check no longer holds a version of `kind` and `for_` saved at `saved`: a newer check whose
        scope covers that version, opened before it was saved, was passed, so the check's version was given up (a
        `first_plan` check is released only by a check on a plan of its own frame). A version saved before that
        check is not released: no check saw it."""
        first = pending.fields.get("milestone") == FIRST_PLAN
        frame = self._frame(pending)
        return any(_when(pending.envelope) < _when(later.envelope) < saved and self.in_scope(later, kind, for_)
                   and not self.is_open(later) and (not first or self._frame(later) == frame)
                   for later in self.pendings())

    def holding(self, kind: str, for_: Optional[str], saved: Instant) -> Tuple[ValueRecord, ...]:
        """The open checks that hold back a version of `kind` and `for_` saved at `saved`: in its scope and not
        released, oldest first."""
        return tuple(r for r in self.open_checks()
                     if self.in_scope(r, kind, for_) and not self.released(r, kind, for_, saved))

    def newest_open(self, kind: str, for_: Optional[str], saved: Instant) -> Optional[ValueRecord]:
        """The newest check that holds back a version of `kind` and `for_` saved at `saved`."""
        held = self.holding(kind, for_, saved)
        return held[-1] if held else None

    def _checked_ancestor(self, plan: PlanRecord) -> Optional[PlanRecord]:
        """The nearest version `plan` descends from (by `derived_from`, among versions of its kind) that has a check of its
        own; a loop in `derived_from` ends the walk."""
        seen = {plan.envelope.id}
        source = self.plans.get(plan.derived_from or "")
        while source is not None and source.plan_kind == plan.plan_kind and source.envelope.id not in seen:
            if self.pending_of(source.envelope.id) is not None:
                return source
            seen.add(source.envelope.id)
            source = self.plans.get(source.derived_from or "")
        return None

    def ancestor_check(self, plan: PlanRecord) -> Optional[str]:
        """The check of the nearest checked version `plan` descends from, when that check has not passed: the plan it
        checked. None when no such version exists or its check passed."""
        source = self._checked_ancestor(plan)
        pending = self.pending_of(source.envelope.id) if source is not None else None
        return source.envelope.id if source is not None and pending is not None and self.is_open(pending) else None

    def _frame(self, pending: ValueRecord) -> Optional[str]:
        checked = self.plans.get(str(pending.fields.get("plan") or ""))
        return checked.for_ if checked is not None else None

    def frame_check(self, frame: Optional[str], saved: Instant) -> Optional[ValueRecord]:
        """The programme check the first unit runs under (PP-34): while the frame in force has no programme plan in
        force, the newest programme check holding back its versions saved at `saved` (with no frame known and none in
        force, the newest open programme check); else None."""
        in_force = self.in_force(PROGRAMME_PLAN)
        named = self.plans.get(str(in_force.fields.get("plan") or "")) if in_force is not None else None
        if named is not None and named.for_ == frame:
            return None
        if frame is None:
            return next((r for r in reversed(self.open_checks()) if self.kind_of(r) == PROGRAMME_PLAN), None)
        return self.newest_open(PROGRAMME_PLAN, frame, saved)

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


def held_milestones(record: ValueRecord) -> Tuple[str, ...]:
    """Every milestone that held at a pending record's save: the one it names, then the others (`held`)."""
    held = record.fields.get("held")
    others = tuple(str(h) for h in held) if isinstance(held, (list, tuple)) else ()
    return (str(record.fields.get("milestone") or ""),) + others


def _anchored(doc: ProjectionDoc, step: str) -> Optional[Instant]:
    anchor = doc.anchors.by_step.get(step)
    return (anchor.on, anchor.at) if anchor is not None else None


@dataclass(frozen=True)
class Triggers:
    """What the write service read for the kernel milestones' triggers: the instant the setting's value last changed
    (a rewrite with the same value is no change)."""

    setting_changed: Optional[Instant] = None


def milestones_at_save(log: CheckLog, plan: PlanRecord, doc_of: Callable[[str], ProjectionDoc],
                       holding: Tuple[str, ...], triggers: Triggers, frame: Optional[str]) -> Tuple[str, ...]:
    """Every milestone `plan` is saved at, in order (module docstring); empty for none. `doc_of` gives the projection
    documents the commit read (`bound_for`, `last_replan`), `holding` the type milestones whose `when` held on the
    projection (or raised), `frame` the frame in force."""
    d = log.descriptor
    kind, version, saved = plan.plan_kind, plan.version, _when(plan.envelope)
    off = d.steps.milestones_off
    held: List[str] = []
    if kind == PROGRAMME_PLAN:
        if FIRST_PLAN not in off and version == 1:
            held.append(FIRST_PLAN)
        before = [_when(p.envelope) for p in log.plans.values() if p.plan_kind == PROGRAMME_PLAN]
        found = {AFTER_REINTAKE: _anchored(doc_of(BOUND_FOR), INTAKE), SETTING_CHANGE: triggers.setting_changed,
                 PLATEAU_OPTION: _anchored(doc_of(LAST_REPLAN), PLATEAU)}
        for milestone in (AFTER_REINTAKE, SETTING_CHANGE, PLATEAU_OPTION):
            trigger = found[milestone]
            if milestone in off or trigger is None or not any(t < trigger for t in before):
                continue                # no programme plan before it: the first intake, the first plan's setting
            last = max((_when(r.envelope) for r in log.pendings() if milestone in held_milestones(r)), default=None)
            if last is None or trigger > last:
                held.append(milestone)
    elif log.frame_check(frame, saved) is not None:
        return ()                       # the first unit plan runs under the frame's programme check (PP-34)
    blocked = {m for r in log.holding(kind, plan.for_, saved) for m in held_milestones(r)}
    types = [m.id for m in d.steps.milestones if m.checks == kind and m.id in holding]
    held += [m for m in types if m not in blocked]
    # A pending record names every type milestone that holds, so its checker reads them all and none fires again
    # while it is open.
    return tuple(held + [m for m in types if m not in held]) if held else ()


def gate_of(log: CheckLog, plan: PlanRecord) -> Optional[str]:
    """The plan whose check gates `plan` coming into force (module docstring), or None: outside any check."""
    if log.pending_of(plan.envelope.id) is not None:
        return plan.envelope.id
    scope = log.newest_open(plan.plan_kind, plan.for_, _when(plan.envelope))
    if scope is not None:
        return str(scope.fields.get("plan") or "")
    return log.ancestor_check(plan)


def in_force_problem(plan_id: str, derived_from: Optional[str], cites: Tuple[str, ...],
                     check: CheckState) -> Optional[str]:
    """Why a version may not come into force past `check` (I7), or None."""
    if check.failed:
        return texts.i7_failed(check.plan, check.version, check.failures, plan_id)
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


def failed_gate(plan: PlanRecord, check: CheckState) -> bool:
    """Whether `plan` comes into force `unchecked` past `check`: a unit plan derived from the version whose check
    failed (concept §3.5, §4.5). The checked version itself has no way in later: a unit plan comes into force only
    as it is saved (§5.3.6 item 4), when its check is still pending."""
    return plan.plan_kind == UNIT_PLAN_ATTR and check.failed and check.plan == plan.derived_from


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
    source = log.plans.get(checked)
    if source is not None and source.for_ != plan.for_:
        return MarkEnd()                # another frame's plan leaves the mark
    continues = plan.envelope.id == checked or log.by_check.get(plan.envelope.id, plan).derived_from == checked
    return MarkEnd(ends=True, replan=not continues, checked=checked)


def answered_exit(check: CheckState, descriptor: TypeDescriptor,
                  passed: Optional[ValueRecord]) -> Optional[Anchor]:
    """plan_check's exit (module docstring), or None while a finding is open or none are in. `passed` is the value in
    force that passed the check (in the reader, the checked plan's value in force since it), or None."""
    since = check.since
    kind = milestone_kind(descriptor, check.milestone)
    if kind is not None and passed is not None and since is not None and _when(passed.envelope) > since:
        env = passed.envelope           # the cycle closed
        return Anchor(env.id, env.on, env.at)
    if check.value is None or not check.every_answered:
        return None
    ids = {f.envelope.id for f in check.checked()}
    envelopes = [check.value.envelope] + [v.envelope for k, v in check.answers.items() if k in ids]
    latest = max(envelopes, key=_when)
    return Anchor(latest.id, latest.on, latest.at)
