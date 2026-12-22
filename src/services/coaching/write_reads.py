"""What a coach write reads before its commit (COACHING_PLATFORM_RFC §5.3.1, §5.3.6): the reads a commit cannot make
(queries, a plan record, a type predicate over the projection) made once per item, before `prepare`, and handed to
the write ops as `write_ops.PreRead`. Every read is made only for an item that needs it:

- **the plan check** (a `plan`, a `set programme_plan`, a `set finding`): the `plan_check` document, and the findings
  of client days from its cycle's start on (`records_on(plan_finding)`) naming its plan and version; the check's value
  id goes with them, and the commit refuses a coming into force whose check changed in between;
- **the type milestones** (a `plan` of a kind a type milestone checks): the projection of the non-keyed attributes,
  as `Facts` with no type facts, and each such milestone's `when` (a predicate that raises counts as not holding, logged);
- **the saved plan** (a `set programme_plan`): the programme plan versions, the one named by id;
- **references by name** (`cites`, `about`; `references.py`): the projection of the attributes named, and the client
  day's sittings for `sitting:today`; a name that resolves to nothing is counted (`unresolved`);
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
from ...domain.coaching.names import (FINDING, PLAN_CHECK_ATTR, PROGRAMME_PLAN, UNIT, UNIT_RESULT, PlanKind,
                                      RecordKind)
from ...domain.coaching.pages import gate_window_ids, unit_attempts
from ...domain.coaching.plan_check import check_state
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import PlanFinding, ValueRecord
from ...domain.coaching.references import latest_sitting, parse_reference, resolved
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.write_call import Op, WriteItem
from ...domain.coaching.write_ops import PreRead
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger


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
        if item.op is Op.PLAN or (setting and attribute in (PROGRAMME_PLAN, FINDING)):
            found["findings"], found["check_id"] = await self._check(run)
        if item.op is Op.PLAN:
            found["holding"] = await self._holding(run, descriptor, str(args.get("kind") or "").strip(), day)
        if setting and attribute == PROGRAMME_PLAN:
            found["plan"] = await self._plan(run, args)
        if setting and attribute == UNIT_RESULT:
            found["windows"] = await self._windows(run, descriptor)
        refs, unresolved = await self._refs(run, item, descriptor, day)
        return PreRead(refs=refs, **found), unresolved

    # ------------------------------------------------------------------------- the plan check

    async def _check(self, run: CoachingRun) -> Tuple[Tuple[PlanFinding, ...], Optional[str]]:
        read = await self._store.read_projection(run.user_id, run.slug, (PLAN_CHECK_ATTR,))
        doc = read.docs.get(DocName(PLAN_CHECK_ATTR))
        check = check_state(doc) if doc is not None else None
        if check is None or check.value is None or check.since is None:
            return (), None
        page = await self._store.records_on(run.user_id, run.slug, RecordKind.PLAN_FINDING, check.since[0])
        findings = tuple(r for r in page.records if isinstance(r, PlanFinding)
                         and r.plan == check.plan and r.version == check.version)
        return findings, check.value.envelope.id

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
            except Exception as e:      # a type's predicate failing never blocks the plan: no milestone then
                logger.error("[CoachingWrite] %s:%s milestone %s not evaluated: %s: %s", run.user_id[:8], run.slug,
                             milestone.id, type(e).__name__, e)
        return tuple(holding)

    async def _plan(self, run: CoachingRun, args: Mapping[str, Any]) -> Any:
        fields = args.get("fields") if isinstance(args.get("fields"), dict) else None
        named = str((fields or {}).get("plan") or args.get("value") or "").strip()
        if not named:
            return None
        page = await self._store.plan_versions(run.user_id, run.slug, PlanKind.PROGRAMME_PLAN)
        return next((p for p in page.records if p.envelope.id == named), None)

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
        return refs, sum(1 for r in parsed if r.text not in refs)
