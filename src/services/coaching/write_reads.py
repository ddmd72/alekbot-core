"""What a coach write reads before its commit (COACHING_PLATFORM_RFC §5.3.1, §5.3.6): the reads a commit cannot make
(queries, a plan record, a type predicate over the projection) made once per item, before `prepare`, and handed to
the write ops as `write_ops.PreRead`. Every read is made only for an item that needs it:

- **the plan check** (a `plan`, a `set programme_plan`, a `set finding`, a `set plan_check`; `check_log_read.py`): the `plan_check` document (its value's id
  goes with the read: the commit answers `stale` when it, or a plan in force, changed in between, and the service
  reads again), the history of `plan_check`, every saved plan version (the one whose lines an
  outline's entries point at among them) and the history of both kinds' value in force
  (`CheckLog`), and the findings of client days from the oldest candidate's pending on (`records_on(plan_finding)`)
  naming a candidate's plan and version: every open check, and the checks of the version named and the one it derives
  from;
- **the ended entries a saved version cites** (a `plan`): the lists that versions of the same plan name in their cites, since
  a version made from one does not take over the cite of an entry ended by now;
- **the setting's change** (a programme `plan`): the history of `setting`, the latest record whose value differs from
  the one before it;
- **the type milestones** (a `plan` of a kind a type milestone checks): the projection of the non-keyed attributes,
  as `Facts` with no type facts, and each such milestone's `when` (a predicate that raises counts as holding, logged:
  the check is queued, never skipped);
- **the saved plan** (a `set programme_plan`): among the programme plan versions, the one named by id;
- **references by name** (`cites`, `about`; `references.py`): the projection of the attributes named, the client
  day's sittings for `sitting:today`, and for a plan line the programme plan and unit plan in force, the unit and the
  frame, and the saved versions; a name that resolves to nothing is counted (`unresolved`);
- **the day's open sittings** (a write of `pauses` whose span may start today: its `start` is today's or not given):
  the open sittings, and when one is of today what it is judged over (`sitting_read.py`), since the pause closes it;
- **the units** (a unit `plan` with `in_force`): the log of `unit`, which numbers the attempt it opens
  (`unit_end.opened_attempt`);
- **the gate windows** (a `set unit_result`): the unit attempt in force, from the log of `unit` and `unit_result`, and
  its evidence by the type's `page_by`; the log of `unit_result` and the programme plans too, for the misses of the
  unit's lineage (`unit_end.py`);
- **the pack copies** (an `observe` of a kind that names a pack version): the `pack_copy` records, never their parts; one
  at the start and one per frame;
- **an open point let go** (a write of `let_go`, of a type that declares open points): the projection of the non-keyed
  attributes, every saved unit plan version with the log of `unit`, and the open sitting, for the lines ahead and what they
  need (`open_points.py`);
- **what a programme plan is counted over** (a programme `plan`, of a type with `PackSpec.plan_count`): the projection with
  every entry of the keyed attributes the count names, the pack copies and the parts it chooses. This read may fail:
  the plan is saved and its answer says that it was not counted;
- **what speaks against "known"** (a `set` by which the type's coach calls a thing known, `NamedThings.known`): the key's
  log, the values the declaration asks for and the evidence that can go wrong since its last judgement
  (`known_marks.py`). This read too may fail: the value is written and
  its answer says so;
- **what holds the intake** (a `set bound_for` that would end it): the epoch it began with, the evidence of its held items
  since and the log of the beliefs that stand in for them (`held_evidence.py`);
- **the record a correction is of** (an `amend`): that one piece of evidence, by its id;
- **a file's quotes** (an `observe` in a run with a file): the evidence of the item's kind from the run's client day on,
  which is the day of what the file holds, so the same file read again finds what it already gave, corrected or withdrawn since or not.

A failed read raises: the write service answers the item as a store failure.

Public interface:
    WriteReads(store, registry)
    read(run, item, descriptor, day, step) -> Tuple[PreRead, int]     the pre-read and its unresolved names
"""
from dataclasses import replace
from datetime import date
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Tuple

from ...domain.coaching import known_marks
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.extension.pack import PackRecords
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.extension.vocabulary import VALUE_FIELD, KeyKind
from ...domain.coaching.facts import Facts
from ...domain.coaching.held_evidence import HeldRead
from ...domain.coaching.names import (BOUND_FOR, FINDING, FRAME, INTAKE, LET_GO, PAUSES, PLAN_CHECK_ATTR, PROGRAMME_PLAN, SETTING,
                                      UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, EntryStatus, PlanKind, RecordKind)
from ...domain.coaching.open_points import LetGoRead, lines_ahead, open_line, planned_things
from ...domain.coaching.pack_copies import names_version
from ...domain.coaching.pages import gate_window_ids, unit_attempts
from ...domain.coaching.plan_check import CheckLog, Triggers, frame_in_force, programme_of
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import PackCopy, PlanFinding, PlanRecord, ValueRecord
from ...domain.coaching.references import RESOLVED, Reference, latest_sitting, parse_reference, resolved, unit_line
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.write_call import Op, WriteItem
from ...domain.coaching.sittings import SittingRead
from ...domain.coaching.standing import PointsRead
from ...domain.coaching.unit_end import lineage_attempts
from ...domain.coaching.write_ops import PreRead
from ...domain.coaching.write_rules import ending_steps, held_at_end
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .check_log_read import oldest_first, read_check_log
from .held_reads import latest_epoch, read_held
from .next_line import unit_lines
from .pack_reads import read_copy_parts
from .sitting_read import read_sittings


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


def _names(raw: Any) -> Tuple[str, ...]:
    items = raw if isinstance(raw, list) else ([raw] if raw else [])
    return tuple(str(r).strip() for r in items if str(r or "").strip())


class WriteReads:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry) -> None:
        self._store = store
        self._registry = registry

    async def read(self, run: CoachingRun, item: WriteItem, descriptor: TypeDescriptor,
                   day: date, step: str) -> Tuple[PreRead, int]:
        """The item's pre-read (module docstring), for a write by `step`, and how many of its references by name resolved to nothing."""
        args = item.args
        attribute = str(args.get("attribute") or "").strip()
        setting = item.op is Op.SET
        found: Dict[str, Any] = {}
        planning = item.op is Op.PLAN or (setting and attribute == PROGRAMME_PLAN)
        kind = str(args.get("kind") or "").strip() if item.op is Op.PLAN else PROGRAMME_PLAN
        if planning or (setting and attribute in (FINDING, PLAN_CHECK_ATTR)):
            plans = (await self._store.plan_versions(run.user_id, run.slug)).records
            if setting and attribute == PROGRAMME_PLAN:
                found["plan"] = _named(tuple(p for p in plans if p.plan_kind == PROGRAMME_PLAN), args)
            named = found.get("plan")
            derived = (named.derived_from if named is not None
                       else str(args.get("derived_from") or "").strip() if item.op is Op.PLAN else None)
            found.update(await self._check(run, descriptor, plans, (named.envelope.id if named else None, derived)))
        if kind == UNIT_PLAN_ATTR and args.get("in_force") is True:
            found["units"] = await self._units(run)
        if item.op is Op.PLAN:
            found["ended"] = await self._ended(run, descriptor, [
                p for p in plans if (p.plan_kind, p.for_) == (kind, str(args.get("for") or "").strip())])
            found["holding"] = await self._holding(run, descriptor, kind, day)
            if kind == PROGRAMME_PLAN:
                found["triggers"] = Triggers(await self._setting_changed(run))
                found["counted"] = await self._counted(run, descriptor, str(args.get("for") or "").strip(), day)
        if setting and attribute == UNIT_RESULT:
            results = (await self._store.history(run.user_id, run.slug, UNIT_RESULT)).records
            units = await self._units(run)
            found["results"] = oldest_first(results)
            found["attempts"] = lineage_attempts(units, await self._programmes(run)) if units else ()
            found["windows"] = await self._windows(run, descriptor, units, results)
        if item.op is Op.AMEND:
            found["amended"] = await self._store.evidence_record(run.user_id, run.slug,
                                                                 str(args.get("record") or "").strip())
        if item.op is Op.OBSERVE:
            observes = str(args.get("kind") or "").strip()
            if (run.file_text or run.as_of is not None) and observes:
                found["filed"] = (await self._store.evidence_since(run.user_id, run.slug, day, (observes,),
                                                                    every=True)).records
            observed = descriptor.vocabulary.evidence_kind(observes)
            if observed is not None and names_version(observed):
                page = await self._store.records_on(run.user_id, run.slug, RecordKind.PACK_COPY, date.min)
                found["copies"] = tuple(r for r in page.records if isinstance(r, PackCopy))
        if attribute == PAUSES and item.op in (Op.SET, Op.ADD):
            found["sittings"] = await self._sittings(run, args, day)
        if attribute == LET_GO and item.op in (Op.SET, Op.ADD) and descriptor.open_points is not None:
            found["letting"] = await self._letting_go(run, descriptor, day)
        if setting and attribute == BOUND_FOR:
            found["held"] = await self._held(run, item, descriptor, step)
        if setting:
            found["against"] = await self._against(run, item, descriptor, attribute, day)
        refs, unresolved = await self._refs(run, item, descriptor, day)
        return PreRead(refs=refs, **found), unresolved

    async def _held(self, run: CoachingRun, item: WriteItem, d: TypeDescriptor, step: str) -> HeldRead:
        """What holds the intake, when this binding would end it (`ending_steps`)."""
        items = [i for i in held_at_end(d, INTAKE) if i.held is not None]
        if not items:
            return HeldRead()
        bound = [v for doc in (await self._store.read_projection(run.user_id, run.slug, (BOUND_FOR,))).docs.values()
                 for v in doc.values]
        fields = item.args.get("fields") if isinstance(item.args.get("fields"), dict) else {}
        to = fields.get(VALUE_FIELD) or item.args.get("value")
        if INTAKE not in ending_steps(step, to, bound[0].fields.get(VALUE_FIELD) if bound else None, False):
            return HeldRead()
        return await read_held(self._store, run.user_id, run.slug, items, d,
                               await latest_epoch(self._store, run.user_id, run.slug, date.min))

    # ------------------------------------------------------------------------- the plan check

    async def _check(self, run: CoachingRun, d: TypeDescriptor, plans: Tuple[PlanRecord, ...],
                     named: Tuple[Optional[str], Optional[str]]) -> Dict[str, Any]:
        log, check_id = await read_check_log(self._store, run.user_id, run.slug, d, plans)
        candidates = _candidates(log, named)
        if not candidates:
            return {"checks": log, "check_id": check_id}
        since = min(r.envelope.on for r in log.pendings() if r.fields.get("plan") in candidates)
        page = await self._store.records_on(run.user_id, run.slug, RecordKind.PLAN_FINDING, since)
        versions = set(candidates.items())
        findings = tuple(r for r in page.records if isinstance(r, PlanFinding) and (r.plan, r.version) in versions)
        return {"checks": log, "check_id": check_id, "findings": findings}

    async def _ended(self, run: CoachingRun, d: TypeDescriptor, versions: List[PlanRecord]) -> FrozenSet[str]:
        """The list entries the saved `versions` cite by name that are ended; one the projection holds no longer is."""
        lists = tuple(a.key for a in d.attributes if a.key_kind is KeyKind.LIST)
        cited = {ref.partition(RESOLVED)[0] for p in versions for ref in p.cites if RESOLVED in ref}
        entries = [r for r in (parse_reference(name, lists) for name in cited) if r is not None and r.attribute and r.key]
        if not entries:
            return frozenset()
        docs = (await self._store.read_projection(run.user_id, run.slug, tuple(sorted({r.attribute for r in entries})))).docs
        standing = {(name.attribute, v.key) for name, doc in docs.items() for v in doc.values
                    if v.status != EntryStatus.ENDED.value}
        return frozenset(r.text for r in entries if (r.attribute, r.key) not in standing)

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
        facts, _ = await self._facts(run, d, day)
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

    async def _facts(self, run: CoachingRun, d: TypeDescriptor, day: date) -> Tuple[Facts, Optional[str]]:
        """The non-keyed attributes as facts, with no type facts, and the line the pointer names."""
        attributes = tuple(a.key for a in d.attributes if a.key_kind is not KeyKind.KEYED_OPEN)
        read = await self._store.read_projection(run.user_id, run.slug, attributes)
        values: Dict[str, List[ValueRecord]] = {}
        for name, doc in read.docs.items():
            values.setdefault(name.attribute, []).extend(doc.values)
        return Facts(day=day, values={k: tuple(v) for k, v in values.items()}, anchors=read.anchors(),
                     latest_evidence=read.latest_evidence), read.pointer

    async def _counted(self, run: CoachingRun, d: TypeDescriptor, frame: str,
                       day: date) -> Optional[Tuple[Facts, PackRecords]]:
        """What the type counts a programme plan over (`PackSpec.plan_count`); a failed read costs the count, not the plan."""
        count = d.pack.plan_count
        if count is None:
            return None
        try:
            facts, _ = await self._facts(run, d, day)
            read = await self._store.read_projection(run.user_id, run.slug, count.values, dict.fromkeys(count.values))
            keyed: Dict[str, List[ValueRecord]] = {}
            for name, doc in read.docs.items():
                keyed.setdefault(name.attribute, []).extend(doc.values)
            facts = replace(facts, values={**facts.values, **{k: tuple(v) for k, v in keyed.items()}})
            return facts, await read_copy_parts(self._store, ProgrammeRef(run.user_id, run.slug), frame or None,
                                                lambda held: count.reads(frame, facts, held))
        except Exception as e:
            logger.error("[CoachingWrite] %s:%s plan not counted: %s: %s", run.user_id[:8], run.slug,
                         type(e).__name__, e)
            return None

    async def _against(self, run: CoachingRun, item: WriteItem, d: TypeDescriptor, attribute: str,
                       day: date) -> Optional[known_marks.Against]:
        """What may speak against a thing the item calls known; a failed read costs the telling, not the value."""
        fields = {VALUE_FIELD: item.args.get("value"), **(item.args["fields"] if isinstance(item.args.get("fields"), dict) else {})}
        key = str(item.args.get("key") or "").strip()
        mark = known_marks.known_mark(d, attribute, fields)
        if not key or mark is None:
            return None
        try:
            log = (await self._store.history(run.user_id, run.slug, attribute, key)).records
            asked = (await self._store.read_projection(run.user_id, run.slug, mark.reads)).docs if mark.reads else {}
            facts = Facts(day=day, values={name.attribute: tuple(doc.values) for name, doc in asked.items()})
            found = await self._store.evidence_since(run.user_id, run.slug, known_marks.read_from(log, day),
                                                     known_marks.kinds(d))
            return known_marks.Against(found.records, log, facts)
        except Exception as e:
            logger.error("[CoachingWrite] %s:%s not read what speaks against %s: %s: %s", run.user_id[:8], run.slug,
                         attribute, type(e).__name__, e)
            return None

    async def _letting_go(self, run: CoachingRun, d: TypeDescriptor, day: date) -> LetGoRead:
        facts, pointer = await self._facts(run, d, day)
        unit = await unit_lines(self._store, run.user_id, run.slug, facts, pointer, always=True, every=True)
        held = (await self._store.open_sittings(run.user_id, run.slug)).records
        plan = facts.value(UNIT_PLAN_ATTR)
        return LetGoRead(lines_ahead(d, facts, unit.plan, unit.line[0] if unit.line is not None else None,
                                     open_line(held[-1] if held else None, unit.plans)),
                         planned_things(d, PointsRead(
                             day, unit.plans, unit.units, programmes=unit.programmes, programme=unit.programme)),
                         str(plan.fields.get("plan") or "") if plan is not None else "",
                         pointer)

    async def _sittings(self, run: CoachingRun, args: Mapping[str, Any],
                        day: date) -> Mapping[str, SittingRead]:
        fields = args.get("fields")
        start = fields.get("start") if isinstance(fields, dict) else None
        if start is not None and str(start).strip() != day.isoformat():
            return {}
        open_now = (await self._store.open_sittings(run.user_id, run.slug)).records
        return await read_sittings(self._store, run.user_id, run.slug, self._registry.entry(run.package),
                                   (s for s in open_now if s.performed_on == day))

    async def _units(self, run: CoachingRun) -> Tuple[ValueRecord, ...]:
        """The log of `unit`, oldest first: every attempt of every unit."""
        return oldest_first((await self._store.history(run.user_id, run.slug, UNIT)).records)

    async def _programmes(self, run: CoachingRun) -> Dict[str, PlanRecord]:
        plans = (await self._store.plan_versions(run.user_id, run.slug)).records
        return {p.envelope.id: p for p in plans if p.plan_kind == PROGRAMME_PLAN}

    async def _windows(self, run: CoachingRun, d: TypeDescriptor, units: Tuple[ValueRecord, ...],
                       results: Tuple[Any, ...]) -> Tuple[Tuple[str, Tuple[str, ...]], ...]:
        if not units:
            return ()
        attempt = unit_attempts(units, results)[-1]
        evidence = (await self._store.evidence_since(run.user_id, run.slug, attempt.since[0])).records
        return tuple(gate_window_ids(attempt, evidence, d.views.page_by, d).items())

    # ------------------------------------------------------------------------- references by name

    async def _refs(self, run: CoachingRun, item: WriteItem, d: TypeDescriptor,
                    day: date) -> Tuple[Dict[str, str], int]:
        names = _names(item.args.get("cites")) + _names(item.args.get("about"))
        known = tuple(a.key for a in d.attributes)
        parsed = [r for r in (parse_reference(n, known) for n in names) if r is not None]
        if not parsed:
            return {}, 0
        refs: Dict[str, str] = {}
        attributes = tuple(sorted({r.attribute for r in parsed if r.attribute}))
        keyed = {a.key for a in d.attributes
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
        programme = programme_of(frame, read.docs[DocName(PROGRAMME_PLAN)].value(), by_id)
        unit_plan = in_force(UNIT_PLAN_ATTR)
        found: Dict[str, str] = {}
        for ref in lines:
            own = unit_plan if unit_plan is not None and unit_plan.for_ == ref.unit else newest(
                PlanKind.UNIT_PLAN.value, ref.unit)
            stored = unit_line(ref, programme, own, read.docs[DocName(UNIT)].value())
            if stored is not None:
                found[ref.text] = stored
        return found
