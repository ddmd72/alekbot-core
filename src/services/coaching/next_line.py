"""The next line of the unit plan in force (COACHING_PLATFORM_RFC §5.3.4, §5.4.6): one store read, shared by the
summary's reader (`ProgrammeReader`) and the engine's (`EngineReader`).

A unit is in progress while a unit plan is in force and the unit has no result for its attempt; its next line is the
line the pointer names in that plan's version (the plan's versions of the unit, one `plans` read). No pointer, no such
version or a pointer outside it: in progress, with no next line.

Public interface:
    next_line(store, user_id, slug, facts, pointer) -> (line id and fields, or None; in progress)
"""
from typing import Any, Mapping, Optional, Tuple

from ...domain.coaching.facts import Facts
from ...domain.coaching.names import UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, PlanKind
from ...domain.coaching.write_rules import line_ids
from ...ports.coaching_store_port import CoachingStorePort

Line = Optional[Tuple[str, Mapping[str, Any]]]


async def next_line(store: CoachingStorePort, user_id: str, slug: str, facts: Facts,
                    pointer: Optional[str]) -> Tuple[Line, bool]:
    plan, unit = facts.value(UNIT_PLAN_ATTR), facts.value(UNIT)
    if plan is None or unit is None:
        return None, False
    result = facts.value(UNIT_RESULT)
    unit_id, attempt = str(unit.fields.get("id")), unit.fields.get("attempt")
    if result is not None and result.fields.get("unit") == unit_id and result.fields.get("attempt") == attempt:
        return None, False
    if not pointer:
        return None, True
    versions = (await store.plans(user_id, slug, PlanKind.UNIT_PLAN, unit_id)).records
    record = next((p for p in versions if p.envelope.id == plan.fields.get("plan")), None)
    if record is None:
        return None, True
    ids = line_ids(record.for_, record.outline)
    if pointer not in ids:
        return None, True
    return (pointer, dict(record.outline[ids.index(pointer)])), True
