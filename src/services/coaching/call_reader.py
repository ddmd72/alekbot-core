"""Where a programme stands when a voice call begins (COACHING_PLATFORM_RFC §5.6.2): a small read of its own, since a
person waits for the call to connect and the summary's read (`ProgrammeReader`) takes far more than a call needs.

What it reads: the root, whose absence says that the project is no programme; the projection documents of the attributes
the type names, with those of the pauses, the frame and the unit; the day's sittings; the versions of the unit, while one
is in progress; and the plan of today's sitting when it is not the plan in force. A pack part is one more step
(`part`), taken only when the type asks for it: the copies' records and one document.

The day is the client's, by the type's cutoff. A failed read raises: the caller decides what a call without it is.

This module holds the reader and the shapes it answers, waiving the one-public-class rule.

Public interface:
    PlannedLine(at, fields)                              a plan line, stamped, with its fields
    ProgrammeNow(facts, active, today, coming, had_today)
        today     the line of the box's sitting of today, the open one or else the last; None when it runs no plan's line
        coming    the line the pointer names, None when none is left or no unit is in progress
        had_today whether the box has a sitting today, open or closed
    CallReader(store, registry, clock)
        .read(user_id, slug, package, zone, box, attributes) -> Optional[ProgrammeNow]      None: no programme
        .part(user_id, slug, facts, name) -> the records of the part of the pack copy in force
"""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from ...domain.coaching.breaks import registered_break_kinds, spans_of
from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.facts import Facts
from ...domain.coaching.names import FRAME, PAUSES, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT
from ...domain.coaching.records import SittingLine, SittingRecord, SittingStatus
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.status import ProgrammeStatus, programme_status
from ...domain.coaching.write_rules import line_ids
from ...ports.coaching_store_port import CoachingStorePort
from .next_line import next_line
from .pack_reads import read_copy_parts
from .sitting_read import read_plan

_OWN: Tuple[str, ...] = (PAUSES, FRAME, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class PlannedLine:
    at: SittingLine
    fields: Mapping[str, Any]


@dataclass(frozen=True)
class ProgrammeNow:
    """See the module docstring."""

    facts: Facts
    active: bool
    today: Optional[PlannedLine] = None
    coming: Optional[PlannedLine] = None
    had_today: bool = False


class CallReader:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._store = store
        self._registry = registry
        self._clock = clock

    async def read(self, user_id: str, slug: str, package: str, zone: str, box: str,
                   attributes: Tuple[str, ...]) -> Optional[ProgrammeNow]:
        """The programme as of now, or None for a project that is none."""
        if not self._registry.is_coaching(package) or await self._store.read_root(user_id, slug) is None:
            return None
        entry = self._registry.entry(package)
        day = client_day(self._clock(), zone, entry.switches.day_cutoff_hour)
        names = tuple(dict.fromkeys(_OWN + attributes))
        read, sittings = await asyncio.gather(self._store.read_projection(user_id, slug, names),
                                              self._store.sittings_since(user_id, slug, day))
        values: Dict[str, Tuple[Any, ...]] = {name.attribute: tuple(doc.values) for name, doc in read.docs.items()}
        spans = spans_of(values.get(PAUSES, ()), registered_break_kinds(entry.descriptor.vocabulary))
        facts = Facts(day=day, values=values, anchors=read.anchors(), latest_evidence=read.latest_evidence, spans=spans)
        ran = [s for s in sittings.records if s.box == box and s.performed_on == day]
        held = next((s for s in ran if s.status is SittingStatus.OPEN), ran[-1] if ran else None)
        coming = await self._coming(user_id, slug, facts, read.pointer)
        return ProgrammeNow(facts, programme_status(spans, day) is ProgrammeStatus.ACTIVE,
                            await self._line_of(user_id, slug, held, coming), coming, held is not None)

    async def part(self, user_id: str, slug: str, facts: Facts, name: str) -> Tuple[Mapping[str, Any], ...]:
        frame = facts.value(FRAME)
        parts = await read_copy_parts(self._store, ProgrammeRef(user_id, slug),
                                      str(frame.fields.get("value")) if frame is not None else None,
                                      lambda held: (name,) if name in held else ())
        return parts.get(name, ())

    async def _coming(self, user_id: str, slug: str, facts: Facts, pointer: Optional[str]) -> Optional[PlannedLine]:
        found, _ = await next_line(self._store, user_id, slug, facts, pointer)
        plan, unit = facts.value(UNIT_PLAN_ATTR), facts.value(UNIT)
        if found is None or plan is None or unit is None:
            return None
        line, fields = found
        return PlannedLine(SittingLine(plan=plan.fields["plan"], version=plan.fields["version"], unit=unit.fields["id"],
                                       attempt=unit.fields["attempt"], line=line), fields)

    async def _line_of(self, user_id: str, slug: str, held: Optional[SittingRecord],
                       coming: Optional[PlannedLine]) -> Optional[PlannedLine]:
        if held is None or not isinstance(held.line, SittingLine):
            return None
        if coming is not None and coming.at == held.line:
            return coming
        plan = await read_plan(self._store, user_id, slug, held.line)
        ids = line_ids(plan.for_, plan.outline) if plan is not None else ()
        if plan is None or held.line.line not in ids:
            return None
        return PlannedLine(held.line, dict(plan.outline[ids.index(held.line.line)]))
