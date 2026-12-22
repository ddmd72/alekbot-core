"""What a run's summary and the `client/` pages read of one programme (COACHING_PLATFORM_RFC §5.2.5, §5.3.4,
§5.3.7): one bounded read through the store port, into the summary's `SummaryInput`.

What it reads: the projection documents of every attribute (a `keyed: open` attribute's key documents only for the
keys a checklist names), the record-kind exits, the newest evidence per kind, the pointer and the skipped count (one
`read_projection`); the open sittings and the client day's sittings; the pause spans from `pauses`; the type facts
from the type's provider (`TypeServices.facts`, checked by `type_facts_problems`; a failure or a refused answer marks
`type_facts` unread, which renders "not computed"); while a unit is in progress, the unit plan in force (its versions
of that unit) for the next line; while intake is at work, the epochs, for the current one; and, for the progress
section, the evidence of the checklists' kinds since the earliest window of a step at work. Every other read is the
pages' own. P13's fixed reader (`EngineReader.facts`) takes over the facts part with the engine's look-back.

Public interface:
    ProgrammeReader(store, registry, services)
    read(user_id, slug, package, day, floor) -> SummaryInput
    descriptor(package) -> TypeDescriptor, switches(package) -> Switches
"""
from dataclasses import replace
from datetime import date
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ...domain.coaching.breaks import PauseSpan, parse_span, registered_break_kinds
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.extension.services import TypeServices
from ...domain.coaching.extension.steps import ChecklistKind
from ...domain.coaching.extension.vocabulary import KeyKind
from ...domain.coaching.facts import Facts, type_facts_problems
from ...domain.coaching.kernel_vocabulary import KERNEL_VOCABULARY
from ...domain.coaching.names import (BOUND_FOR, INTAKE, PAUSES, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, PlanKind,
                                      RecordKind)
from ...domain.coaching.records import EpochRecord, EvidenceRecord, ValueRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.step_at_work import step_exit, steps_at_work
from ...domain.coaching.summary import SummaryInput
from ...domain.coaching.switches import Switches
from ...domain.coaching.write_rules import line_ids
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger

TYPE_FACTS = "type_facts"


class ProgrammeReader:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry,
                 services: Optional[Mapping[str, TypeServices]] = None) -> None:
        self._store = store
        self._registry = registry
        self._services = dict(services or {})

    def descriptor(self, package: str) -> TypeDescriptor:
        return self._registry.entry(package).descriptor

    def switches(self, package: str) -> Switches:
        return self._registry.entry(package).switches

    async def read(self, user_id: str, slug: str, package: str, day: date, floor: date) -> SummaryInput:
        """The programme as of client day `day`; `floor` is the programme's first day (the root's `start_on`), the
        earliest any window reaches. A failed read raises."""
        entry = self._registry.entry(package)
        d = entry.descriptor
        attributes = KERNEL_VOCABULARY.attributes + d.vocabulary.attributes
        keyed = {a.key for a in attributes if a.key_kind is KeyKind.KEYED_OPEN}
        keys: Dict[str, Optional[Tuple[str, ...]]] = {}
        for use in d.steps.uses:
            for item in use.checklist:
                if item.kind is ChecklistKind.ATTRIBUTE and item.name in keyed and item.key:
                    keys[item.name] = tuple(sorted({*(keys.get(item.name) or ()), item.key}))
        read = await self._store.read_projection(user_id, slug, tuple(a.key for a in attributes), keys or None)
        values: Dict[str, List[ValueRecord]] = {}
        for name, doc in read.docs.items():
            values.setdefault(name.attribute, []).extend(doc.values)
        spans = self._spans(values.get(PAUSES, ()), d)
        open_sittings = (await self._store.open_sittings(user_id, slug)).records
        today = tuple(s for s in (await self._store.sittings_since(user_id, slug, day)).records
                      if s.performed_on == day)
        facts = Facts(day=day, values={k: tuple(v) for k, v in values.items()}, anchors=read.anchors(),
                      latest_evidence=read.latest_evidence, sittings=today, spans=spans)
        facts = await self._with_type_facts(facts, package, day, user_id, slug)
        bound = facts.value(BOUND_FOR)
        at_work = steps_at_work(facts.anchors, facts.latest_evidence.values(),
                                str(bound.fields.get("value")) if bound else None, d)
        next_line, in_progress = await self._next_line(user_id, slug, facts, read.pointer)
        epoch = await self._epoch(user_id, slug, floor) if INTAKE in at_work else None
        evidence = await self._window_evidence(user_id, slug, d, facts, at_work, floor)
        return SummaryInput(descriptor=d, switches=entry.switches, facts=facts, open_sittings=open_sittings,
                            next_line=next_line, unit_in_progress=in_progress, epoch=epoch, evidence=evidence,
                            skipped=read.skipped)

    # ------------------------------------------------------------------------- the parts

    @staticmethod
    def _spans(pauses: Any, d: TypeDescriptor) -> Tuple[PauseSpan, ...]:
        kinds = registered_break_kinds(d.vocabulary)
        spans = []
        for value in pauses:
            span = parse_span(value.key or "", value.fields, kinds)
            if isinstance(span, PauseSpan):
                spans.append(span)
        return tuple(spans)

    async def _with_type_facts(self, facts: Facts, package: str, day: date, user_id: str, slug: str) -> Facts:
        services = self._services.get(package)
        if services is None:
            return facts
        try:
            typed = await services.facts(facts, day)
        except Exception as e:      # "not computed" in the summary; the kernel's own sections still show
            logger.error("[CoachingRead] %s:%s type facts failed: %s: %s", user_id[:8], slug, type(e).__name__, e)
            return replace(facts, unread_sources=facts.unread_sources + (TYPE_FACTS,))
        problems = type_facts_problems(self.descriptor(package).vocabulary, typed)
        if problems:
            logger.error("[CoachingRead] %s:%s type facts refused: %s", user_id[:8], slug, "; ".join(problems))
            return replace(facts, unread_sources=facts.unread_sources + (TYPE_FACTS,))
        return replace(facts, type_facts=typed)

    async def _next_line(self, user_id: str, slug: str, facts: Facts,
                         pointer: Optional[str]) -> Tuple[Optional[Tuple[str, Mapping[str, Any]]], bool]:
        """The next line (id and fields) while a unit is in progress: a unit plan in force and a unit with no result
        for its attempt."""
        plan, unit = facts.value(UNIT_PLAN_ATTR), facts.value(UNIT)
        if plan is None or unit is None:
            return None, False
        result = facts.value(UNIT_RESULT)
        unit_id, attempt = str(unit.fields.get("id")), unit.fields.get("attempt")
        if result is not None and result.fields.get("unit") == unit_id and result.fields.get("attempt") == attempt:
            return None, False
        if not pointer:
            return None, True
        versions = (await self._store.plans(user_id, slug, PlanKind.UNIT_PLAN, unit_id)).records
        record = next((p for p in versions if p.envelope.id == plan.fields.get("plan")), None)
        if record is None:
            return None, True
        ids = line_ids(record.for_, record.outline)
        if pointer not in ids:
            return None, True
        return (pointer, dict(record.outline[ids.index(pointer)])), True

    async def _epoch(self, user_id: str, slug: str, floor: date) -> Optional[str]:
        epochs = [r for r in (await self._store.records_on(user_id, slug, RecordKind.EPOCH, floor)).records
                  if isinstance(r, EpochRecord)]
        latest = max(epochs, key=lambda r: (r.envelope.on, r.envelope.at), default=None)
        return latest.envelope.id if latest is not None else None

    async def _window_evidence(self, user_id: str, slug: str, d: TypeDescriptor, facts: Facts,
                               at_work: Tuple[str, ...], floor: date) -> Tuple[EvidenceRecord, ...]:
        kinds: List[str] = []
        since = None
        for step in at_work:
            use = d.steps.use(step)
            wanted = [i.name for i in (use.checklist if use else ()) if i.kind is ChecklistKind.EVIDENCE]
            if not wanted:
                continue
            kinds.extend(k for k in wanted if k not in kinds)
            exit_ = step_exit(facts.anchors, step, d)
            day = exit_.on if exit_ is not None else floor
            since = day if since is None or day < since else since
        if not kinds or since is None:
            return ()
        return (await self._store.evidence_since(user_id, slug, since, tuple(kinds))).records
