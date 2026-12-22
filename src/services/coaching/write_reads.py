"""What a coach write reads before its commit (COACHING_PLATFORM_RFC §5.3.1, §5.3.6): the reads a commit cannot make
(queries, a plan record, a type predicate over the projection) made once per item, before `prepare`, and handed to
the write ops as `write_ops.PreRead`. Every read is made only for an item that needs it:

- **the plan check** (a `plan`, a `set programme_plan`, a `set finding`): the `plan_check` document (its value's id
  goes with the read: the commit answers `stale` when it, or a plan in force, changed in between, and the service
  reads again), the history of `plan_check`, every saved plan version and the history of both kinds' value in force
  (`CheckLog`), and the findings of client days from the first pending on (`records_on(plan_finding)`; a finding
  carries the checker's day, not its check's) naming a candidate's plan and version: every open check, and the checks of the version named and the one it derives
  from;
- **the setting's change** (a programme `plan`): the history of `setting`, the latest record whose value differs from
  the one before it;
- **the type milestones** (a `plan` of a kind a type milestone checks): the projection of the non-keyed attributes,
  as `Facts` with no type facts, and each such milestone's `when` (a predicate that raises counts as holding, logged:
  the check is queued, never skipped);
- **the saved plan** (a `set programme_plan`): among the programme plan versions, the one named by id;
- **references by name** (`cites`, `about`; `references.py`): the projection of the attributes named, the client
  day's sittings for `sitting:today`, and for a plan line the programme plan and unit plan in force, the unit and the
  frame, and the saved versions; a name that resolves to nothing is counted (`unresolved`);
- **the gate windows** (a `set unit_result`): the unit attempt in force, from the log of `unit` and `unit_result`, and
  its evidence by the type's `page_by`.

A failed read raises: the write service answers the item as a store failure.

Public interface:
    WriteReads(store)
    read(run, item, descriptor, day) -> Tuple[PreRead, int]     the pre-read and its unresolved names
"""
from datetime import date
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.extension.vocabulary import KeyKind
from ...domain.coaching.facts import Facts
from ...domain.coaching.kernel_vocabulary import KERNEL_VOCABULARY
from ...domain.coaching.names import (FINDING, FRAME, PLAN_CHECK_ATTR, PROGRAMME_PLAN, SETTING, UNIT, UNIT_PLAN_ATTR,
                                      UNIT_RESULT, PlanKind, RecordKind)
from ...domain.coaching.pages import gate_window_ids, unit_attempts
from ...domain.coaching.plan_check import CheckLog, Triggers, frame_in_force
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import PlanFinding, PlanRecord, ValueRecord
from ...domain.coaching.references import Reference, latest_sitting, parse_reference, resolved, unit_line
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.write_call import Op, WriteItem
from ...domain.coaching.write_ops import PreRead
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger


def _named(plans: Tuple[PlanRecord, ...], args: Mapping[str, Any]) -> Optional[PlanRecord]:
    """The saved programme plan a `set programme_plan` names by id."""
    fields = args.get("fields") if isinstance(args.get("fields"), dict) else None
    named = str((fields or {}).get("plan") or args.get("value") or "").strip()
    return next((p for p in plans if named and p.envelope.id == named), None)


def _candidates(log: CheckLog, named: Tuple[Optional[str], Optional[str]]) -> Dict[str, Any]:
    """The checks whose findings an item may meet, each plan with its checked version: every open check, and the
    checks of the plans `named` (the version set and the one it derives from)."""
    wanted = {str(r.fields.get("plan")) for r in log.open_checks()} | {p for p in named if p}
    return {str(r.fields.get("plan")): r.fields.get("version") for r in log.pendings()
            if r.fields.get("plan") in wanted}


def _oldest_first(records: Any) -> Tuple[ValueRecord, ...]:
    return tuple(r for r in reversed(records) if isinstance(r, ValueRecord))


def _names(raw: Any) -> Tuple[str, ...]:
    items = raw if isinstance(raw, list) else ([raw] if raw else [])
    return tuple(str(r).strip() for r in items if str(r or "").strip())


class WriteReads:
    def __init__(self, store: CoachingStorePort) -> None:
        self._store = store

    async def read(self, run: CoachingRun, item: WriteItem, descriptor: TypeDescriptor,
                   day: date) -> Tuple[PreRead, int]:
        """The item's pre-read (module docstring) and how many of its references by name resolved to nothing."""
        args = item.args
        attribute = str(args.get("attribute") or "").strip()
        setting = item.op is Op.SET
        found: Dict[str, Any] = {}
        planning = item.op is Op.PLAN or (setting and attribute == PROGRAMME_PLAN)
        kind = str(args.get("kind") or "").strip() if item.op is Op.PLAN else PROGRAMME_PLAN
        if planning or (setting and attribute == FINDING):
            plans = (await self._store.plan_versions(run.user_id, run.slug)).records
            if setting and attribute == PROGRAMME_PLAN:
                found["plan"] = _named(tuple(p for p in plans if p.plan_kind == PROGRAMME_PLAN), args)
            named = found.get("plan")
            derived = (named.derived_from if named is not None
                       else str(args.get("derived_from") or "").strip() if item.op is Op.PLAN else None)
            found.update(await self._check(run, descriptor, plans, (named.envelope.id if named else None, derived)))
        if item.op is Op.PLAN:
            found["holding"] = await self._holding(run, descriptor, kind, day)
            if kind == PROGRAMME_PLAN:
                found["triggers"] = Triggers(await self._setting_changed(run))
        if setting and attribute == UNIT_RESULT:
            found["windows"] = await self._windows(run, descriptor)
        refs, unresolved = await self._refs(run, item, descriptor, day)
        return PreRead(refs=refs, **found), unresolved

    # ------------------------------------------------------------------------- the plan check

    async def _check(self, run: CoachingRun, d: TypeDescriptor, plans: Tuple[PlanRecord, ...],
                     named: Tuple[Optional[str], Optional[str]]) -> Dict[str, Any]:
        read = await self._store.read_projection(run.user_id, run.slug, (PLAN_CHECK_ATTR,))
        value = read.docs[DocName(PLAN_CHECK_ATTR)].value()
        forced = {}
        for kind in (PROGRAMME_PLAN, UNIT_PLAN_ATTR):
            forced[kind] = _oldest_first((await self._store.history(run.user_id, run.slug, kind)).records)
        history = (await self._store.history(run.user_id, run.slug, PLAN_CHECK_ATTR)).records
        log = CheckLog(d, _oldest_first(history), {p.envelope.id: p for p in plans}, forced)
        check_id = value.envelope.id if value is not None else None
        candidates = _candidates(log, named)
        if not candidates:
            return {"checks": log, "check_id": check_id}
        since = log.pendings()[0].envelope.on       # findings are few; any check's day bounds none of them
        page = await self._store.records_on(run.user_id, run.slug, RecordKind.PLAN_FINDING, since)
        versions = set(candidates.items())
        findings = tuple(r for r in page.records if isinstance(r, PlanFinding) and (r.plan, r.version) in versions)
        return {"checks": log, "check_id": check_id, "findings": findings}

    async def _setting_changed(self, run: CoachingRun) -> Optional[Tuple[date, Any]]:
        history = (await self._store.history(run.user_id, run.slug, SETTING)).records
        changed, before = None, None
        for record in reversed(history):
            fields = dict(record.fields) if isinstance(record, ValueRecord) else None
            if fields != before:
                changed = (record.envelope.on, record.envelope.at)
            before = fields
        return changed

    async def _holding(self, run: CoachingRun, d: TypeDescriptor, kind: str, day: date) -> Tuple[str, ...]:
        declared = tuple(m for m in d.steps.milestones if m.checks == kind)
        if not declared:
            return ()
        attributes = tuple(a.key for a in KERNEL_VOCABULARY.attributes + d.vocabulary.attributes
                           if a.key_kind is not KeyKind.KEYED_OPEN)
        read = await self._store.read_projection(run.user_id, run.slug, attributes)
        values: Dict[str, List[ValueRecord]] = {}
        for name, doc in read.docs.items():
            values.setdefault(name.attribute, []).extend(doc.values)
        facts = Facts(day=day, values={k: tuple(v) for k, v in values.items()}, anchors=read.anchors(),
                      latest_evidence=read.latest_evidence)
        holding = []
        for milestone in declared:
            try:
                if d.predicates[milestone.when](facts):
                    holding.append(milestone.id)
            except Exception as e:      # fails closed (§5.3.6 items 2, 4): the check is queued, never skipped
                logger.error("[CoachingWrite] %s:%s milestone %s not evaluated, counted as holding: %s: %s",
                             run.user_id[:8], run.slug, milestone.id, type(e).__name__, e)
                holding.append(milestone.id)
        return tuple(holding)

    async def _windows(self, run: CoachingRun, d: TypeDescriptor) -> Tuple[Tuple[str, Tuple[str, ...]], ...]:
        units = (await self._store.history(run.user_id, run.slug, UNIT)).records
        if not units:
            return ()
        results = (await self._store.history(run.user_id, run.slug, UNIT_RESULT)).records
        attempt = unit_attempts(units, results)[-1]
        evidence = (await self._store.evidence_since(run.user_id, run.slug, attempt.since[0])).records
        return tuple(gate_window_ids(attempt, evidence, d.views.page_by, d).items())

    # ------------------------------------------------------------------------- references by name

    async def _refs(self, run: CoachingRun, item: WriteItem, d: TypeDescriptor,
                    day: date) -> Tuple[Dict[str, str], int]:
        names = _names(item.args.get("cites")) + _names(item.args.get("about"))
        known = tuple(a.key for a in KERNEL_VOCABULARY.attributes + d.vocabulary.attributes)
        parsed = [r for r in (parse_reference(n, known) for n in names) if r is not None]
        if not parsed:
            return {}, 0
        refs: Dict[str, str] = {}
        attributes = tuple(sorted({r.attribute for r in parsed if r.attribute}))
        keyed = {a.key for a in KERNEL_VOCABULARY.attributes + d.vocabulary.attributes
                 if a.key_kind is KeyKind.KEYED_OPEN}
        if attributes:
            keys = {a: tuple(sorted({r.key for r in parsed if r.attribute == a and r.key})) for a in attributes
                    if a in keyed}
            read = await self._store.read_projection(run.user_id, run.slug, attributes, keys or None)
            for ref in (r for r in parsed if r.attribute and (r.key or r.attribute not in keyed)):
                doc = read.docs.get(DocName(ref.attribute, ref.key) if ref.attribute in keyed
                                    else DocName(ref.attribute))
                value = doc.value(ref.key) if doc is not None else None
                if value is not None:
                    refs[ref.text] = resolved(ref.text, value.envelope.id)
        if any(r.sitting for r in parsed):
            sittings = (await self._store.sittings_since(run.user_id, run.slug, day)).records
            observed = str(item.args.get("kind") or "").strip() if item.op is Op.OBSERVE else ""
            for ref in (r for r in parsed if r.sitting):
                boxes = (ref.box,) if ref.box else tuple(b.id for b in d.boxes if observed in b.evidence_kinds)
                sitting = latest_sitting(sittings, day, boxes) or (None if ref.box else latest_sitting(
                    sittings, day, ()))
                if sitting is not None:
                    refs[ref.text] = resolved(ref.text, sitting.envelope.id)
        lines = [r for r in parsed if r.unit]
        if lines:
            refs.update(await self._lines(run, lines))
        return refs, sum(1 for r in parsed if r.text not in refs)

    async def _lines(self, run: CoachingRun, lines: List[Reference]) -> Dict[str, str]:
        """The plan lines named (`references.unit_line`): against the programme plan in force for the frame in force
        (`plan_check.frame_in_force`), else that frame's newest saved one (PP-34); a line against its unit's plan in force, else the unit's newest saved."""
        read = await self._store.read_projection(run.user_id, run.slug, (PROGRAMME_PLAN, UNIT_PLAN_ATTR, UNIT, FRAME))
        plans = (await self._store.plan_versions(run.user_id, run.slug)).records
        by_id = {p.envelope.id: p for p in plans}

        def in_force(name: str) -> Optional[PlanRecord]:
            value = read.docs[DocName(name)].value()
            return by_id.get(str(value.fields.get("plan") or "")) if value is not None else None

        def newest(kind: str, for_: Any) -> Optional[PlanRecord]:
            return max((p for p in plans if p.plan_kind == kind and p.for_ == for_), key=lambda p: p.version,
                       default=None)

        value = read.docs[DocName(FRAME)].value()
        frame = frame_in_force(str(value.fields.get("value") or "") if value is not None else "",
                               read.docs[DocName(PROGRAMME_PLAN)].value(), by_id)
        programme = in_force(PROGRAMME_PLAN)
        if programme is None or programme.for_ != frame:    # none in force for the frame in force (PP-34)
            programme = newest(PROGRAMME_PLAN, frame)
        unit_plan = in_force(UNIT_PLAN_ATTR)
        found: Dict[str, str] = {}
        for ref in lines:
            own = unit_plan if unit_plan is not None and unit_plan.for_ == ref.unit else newest(
                PlanKind.UNIT_PLAN.value, ref.unit)
            stored = unit_line(ref, programme, own, read.docs[DocName(UNIT)].value())
            if stored is not None:
                found[ref.text] = stored
        return found
