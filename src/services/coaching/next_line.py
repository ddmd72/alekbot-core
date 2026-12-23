"""The next line of the unit plan in force (COACHING_PLATFORM_RFC §5.3.4, §5.4.6): one store read, shared by the
summary's reader (`ProgrammeReader`) and the engine's (`EngineReader`).

A unit is in progress while a unit plan is in force and the unit has no result for its attempt; its next line is the
line the pointer names in that plan's version (the plan's versions of the unit, one `plans` read). No pointer, no such
version or a pointer outside it: in progress, with no next line.

`unit_lines` gives the versions too, which that read brought anyway: a chat that shows the lines done needs them, and
asks for them also when the pointer names no line, and of the unit concluded last, whose sittings it names (`always`). For
a type with open points (`open_points.py`) the one read is of every saved plan, the programme plans too, which say what each
unit was given and how long the whole is, and the log of `unit`, which tells the unit plans that came into force, comes with it
(`every`).

Public interface:
    UnitLines(line, in_progress, plan, versions, plans, units, programmes, programme)
    unit_lines(store, user_id, slug, facts, pointer, always=False, every=False) -> UnitLines
    next_line(store, user_id, slug, facts, pointer) -> (line id and fields, or None; in progress)
"""
import asyncio
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple

from ...domain.coaching.facts import Facts
from ...domain.coaching.names import FRAME, PROGRAMME_PLAN, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, PlanKind
from ...domain.coaching.plan_check import frame_in_force, programme_of
from ...domain.coaching.records import PlanRecord, ValueRecord
from ...domain.coaching.write_rules import line_ids
from ...ports.coaching_store_port import CoachingStorePort
from .check_log_read import oldest_first

Line = Optional[Tuple[str, Mapping[str, Any]]]


@dataclass(frozen=True)
class UnitLines:
    """The next line (id and fields; None: none), whether a unit is in progress, the plan in force and every version
    read of its unit, oldest first; and when they were asked for `plans`: those of every unit, `units`: the log of `unit`,
    oldest first, `programmes`: every version of the programme plans, and `programme`: the one the unit stands in, in force
    for the frame or, before one is, the frame's newest."""

    line: Line = None
    in_progress: bool = False
    plan: Optional[PlanRecord] = None
    versions: Tuple[PlanRecord, ...] = ()
    plans: Tuple[PlanRecord, ...] = ()
    units: Tuple[ValueRecord, ...] = ()
    programmes: Tuple[PlanRecord, ...] = ()
    programme: Optional[PlanRecord] = None


def _programme(facts: Facts, programmes: Tuple[PlanRecord, ...]) -> Optional[PlanRecord]:
    frame, forced = facts.value(FRAME), facts.value(PROGRAMME_PLAN)
    known = {p.envelope.id: p for p in programmes}
    return programme_of(frame_in_force(str(frame.fields.get("value") or "") if frame is not None else "", forced, known),
                        forced, known)


async def unit_lines(store: CoachingStorePort, user_id: str, slug: str, facts: Facts, pointer: Optional[str],
                     always: bool = False, every: bool = False) -> UnitLines:
    plan, unit = facts.value(UNIT_PLAN_ATTR), facts.value(UNIT)
    if plan is None or unit is None:
        return UnitLines()
    result = facts.value(UNIT_RESULT)
    unit_id, attempt = str(unit.fields.get("id")), unit.fields.get("attempt")
    running = not (result is not None and result.fields.get("unit") == unit_id
                   and result.fields.get("attempt") == attempt)
    if not always and not (running and pointer):
        return UnitLines(in_progress=running)
    plans: Tuple[PlanRecord, ...] = ()
    units: Tuple[ValueRecord, ...] = ()
    programmes: Tuple[PlanRecord, ...] = ()
    if every:
        saved, log = await asyncio.gather(store.plan_versions(user_id, slug),
                                          store.history(user_id, slug, UNIT))
        plans, units = tuple(p for p in saved.records if p.plan_kind == UNIT_PLAN_ATTR), oldest_first(log.records)
        programmes = tuple(p for p in saved.records if p.plan_kind == PROGRAMME_PLAN)
        versions = tuple(p for p in plans if p.for_ == unit_id)
    else:
        versions = (await store.plans(user_id, slug, PlanKind.UNIT_PLAN, unit_id)).records
    record = next((p for p in versions if p.envelope.id == plan.fields.get("plan")), None)
    ids = line_ids(record.for_, record.outline) if record is not None else ()
    line = (pointer, dict(record.outline[ids.index(pointer)])
            ) if running and record is not None and pointer in ids else None
    return UnitLines(line, running, record, versions, plans, units, programmes, _programme(facts, programmes))


async def next_line(store: CoachingStorePort, user_id: str, slug: str, facts: Facts,
                    pointer: Optional[str]) -> Tuple[Line, bool]:
    found = await unit_lines(store, user_id, slug, facts, pointer)
    return found.line, found.in_progress
