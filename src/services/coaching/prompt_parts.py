"""Hook 7, what a coaching programme puts into the project block (COACHING_PLATFORM_RFC §5.7): the plan of the unit
under way, whole, then the type's own sections (`Views.prompt`). The host asks when it builds a generation's block, so
these reads cost nothing on a turn.

What it reads: the root (none: no programme, nothing given), the projection documents the block is made of, the versions
of the unit and the programme plan's while a unit is in progress, and the parts of the pack copy in force that the
type's sections choose. **A failed read raises**: this reader never gives half of what the block should hold as if it
were the whole. The host catches it (`ProjectPromptService`): the turn runs on a block without the parts, which is neither
held nor stored, and the next turn asks again.

A programme's project has its pages (`client/`), so the answer names that root (`PromptParts.read_root`): the block's
folder line then says that it stands beside the project's folder. No root record: no pages, and none is named.

The facts it hands to the type carry the programme's first day, not today: nothing in a block that stands for a whole
generation may depend on the day it was built.

Public interface:
    PromptPartsReader(store, registry)
        .parts(user_id, project) -> PromptParts          the hook (`PromptPartsHook`); none for a project of no
                                                         registered coaching type, which costs no read
"""
from typing import List, Mapping, Optional, Tuple

from ...domain.coaching.extension.pack import PackRecords
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.extension.views import PromptView
from ...domain.coaching.facts import Facts
from ...domain.coaching.names import FRAME, PROGRAMME_PLAN, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, PlanKind
from ...domain.coaching.prompt_block import UNIT_PLAN_ABOUT, UNIT_PLAN_PART, plan_state, section_state, unit_plan_text
from ...domain.coaching.records import PlanRecord
from ...domain.coaching.references import outline_unit
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching_hooks import CLIENT_ROOT, PromptPart, PromptParts
from ...domain.project import Project
from ...ports.coaching_store_port import CoachingStorePort
from .next_line import next_line
from .pack_reads import read_copy, read_parts

_OWN: Tuple[str, ...] = (UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, PROGRAMME_PLAN, FRAME)


class PromptPartsReader:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry) -> None:
        self._store = store
        self._registry = registry

    async def parts(self, user_id: str, project: Project) -> PromptParts:
        if not self._registry.is_coaching(project.template):
            return PromptParts()
        root = await self._store.read_root(user_id, project.slug)
        if root is None:
            return PromptParts()
        descriptor = self._registry.entry(project.template).descriptor
        view = descriptor.views.prompt
        read = await self._store.read_projection(user_id, project.slug, tuple(dict.fromkeys(_OWN + view.attributes)))
        facts = Facts(day=root.start_on, values={n.attribute: tuple(doc.values) for n, doc in read.docs.items()})
        found: List[PromptPart] = []
        holds: List[str] = []
        plan = await self._unit_plan(user_id, project.slug, facts)
        if plan is not None:
            title = await self._unit_title(user_id, project.slug, facts, plan.for_)
            found.append(PromptPart(UNIT_PLAN_PART, UNIT_PLAN_ABOUT, unit_plan_text(plan, title, descriptor.named.where(facts))))
            holds.append(plan_state(plan.envelope.id))
        shown = [(section, state) for section in view.sections if (state := section_state(section, facts))]
        records = await self._records(ProgrammeRef(user_id, project.slug), facts, view) if shown else {}
        for section, state in shown:
            text = section.render(facts, records)
            if text.strip():
                found.append(PromptPart(section.id, section.about, text))
            # Held also when there is nothing to show (a copy that holds no such part): the block is not behind.
            holds.append(state)
        return PromptParts(tuple(found), tuple(holds), CLIENT_ROOT)

    async def _unit_plan(self, user_id: str, slug: str, facts: Facts) -> Optional[PlanRecord]:
        """The version in force of the unit in progress, by the rule of the summary's next line (`next_line`, which
        reads nothing without a pointer)."""
        _, in_progress = await next_line(self._store, user_id, slug, facts, None)
        plan, unit = facts.value(UNIT_PLAN_ATTR), facts.value(UNIT)
        if not in_progress or plan is None or unit is None:
            return None
        versions = (await self._store.plans(user_id, slug, PlanKind.UNIT_PLAN, str(unit.fields.get("id")))).records
        return next((p for p in versions if p.envelope.id == plan.fields.get("plan")), None)

    async def _unit_title(self, user_id: str, slug: str, facts: Facts, unit: str) -> str:
        """What the programme plan in force calls the unit; empty when it does not say."""
        in_force = facts.value(PROGRAMME_PLAN)
        if in_force is None:
            return ""
        versions = (await self._store.plan_versions(user_id, slug, PlanKind.PROGRAMME_PLAN)).records
        plan = next((p for p in versions if p.envelope.id == in_force.fields.get("plan")), None)
        return str(outline_unit(plan, unit).get("what") or "")

    async def _records(self, programme: ProgrammeRef, facts: Facts, view: PromptView) -> PackRecords:
        """The parts the sections choose from the copy in force, each read once."""
        frame: Optional[str] = None
        value = facts.value(FRAME)
        if value is not None:
            frame = str(value.fields.get("value"))
        copy = await read_copy(self._store, programme, frame)
        if copy is None:
            return {}
        chosen: Mapping[str, None] = dict.fromkeys(
            name for section in view.sections for name in section.parts(facts, copy.parts) if name in copy.parts)
        return await read_parts(self._store, programme, copy, chosen)
