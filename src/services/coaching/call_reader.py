"""Where a programme stands when a voice call begins (COACHING_PLATFORM_RFC §5.6.2): a small read of its own, since a
person waits for the call to connect and the summary's read (`ProgrammeReader`) takes far more than a call needs.

What it reads: the root, whose absence says that the project is no programme; the projection documents of the attributes
the type names, with those of the pauses, the frame and the unit; the day's sittings; the versions of the unit in
progress or concluded last; the sittings held since the first of them, and, when none was, those of the look-back with the
versions of the unit the last of them was of; and, for a unit in progress with no line
left, the programme's plan, for what it says of the unit. A pack part is one more step
(`part`), taken only when the type asks for it: the copies' records and one document.

The day is the client's, by the type's cutoff. A failed read raises: the caller decides what a call without it is.

This module holds the reader and the shapes it answers, waiving the one-public-class rule.

Public interface:
    PlannedLine(at, fields)                              a plan line, stamped, with its fields
    SpentUnit(entry, outline)                            a unit whose lines have all run: its entry in the programme plan
                                                         (empty without one), and the lines of its own plan
    UnitSoFar(on, lines, ran, cites, last)               the unit's plan in force: its day, its lines, stamped, and what it
                                                         cites; `ran`: the box's sittings of the unit, oldest first, each with
                                                         the id its line has in this plan (`line_versions.id_in`; "": none);
                                                         `last`: the sitting of a plan's line held last, today's too, and that line,
                                                         of an earlier unit when this one had none; None past the look-back
    ProgrammeNow(facts, active, today, coming, had_today, spent, running, unit)
        today     the line of the box's sitting of today, the open one or else the last; None when it runs no plan's line.
                  Stamped as the sitting has it; its fields are those the plan in force gives a line of the same words, so
                  what the coach changed since the sitting opened reaches a call later that day
        coming    the line the pointer names, None when none is left or no unit is in progress
        had_today whether the box has a sitting today, open or closed
        spent     the unit in progress when none of its lines is left; None in a pause, in which nobody asks
        running   whether a unit is in progress
        unit      the plan and the sittings of the unit in progress or, between two, of the one concluded last; empty in a pause
    CallReader(store, registry, clock)
        .read(user_id, slug, package, zone, box, attributes) -> Optional[ProgrammeNow]      None: no programme
        .part(user_id, slug, facts, name) -> the records of the part of the pack copy in force
"""
import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Tuple

from ...domain.coaching.breaks import registered_break_kinds, spans_of
from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.facts import LOOKBACK_DAYS, Facts
from ...domain.coaching.line_versions import fields_of, id_in, lines_of
from ...domain.coaching.names import FRAME, PAUSES, PROGRAMME_PLAN, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, PlanKind
from ...domain.coaching.records import PlanRecord, SittingLine, SittingRecord, SittingStatus, ValueRecord
from ...domain.coaching.references import outline_unit
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.status import ProgrammeStatus, programme_status
from ...ports.coaching_store_port import CoachingStorePort
from .next_line import UnitLines, unit_lines
from .pack_reads import read_copy_parts
from .sitting_read import read_versions

_OWN: Tuple[str, ...] = (PAUSES, FRAME, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class PlannedLine:
    at: SittingLine
    fields: Mapping[str, Any]


@dataclass(frozen=True)
class SpentUnit:
    entry: Mapping[str, Any]
    outline: Tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class UnitSoFar:
    """See the module docstring."""

    on: Optional[date] = None
    lines: Tuple[PlannedLine, ...] = ()
    ran: Tuple[Tuple[str, SittingRecord], ...] = ()
    cites: Tuple[str, ...] = ()
    last: Optional[Tuple[PlannedLine, SittingRecord]] = None


@dataclass(frozen=True)
class ProgrammeNow:
    """See the module docstring."""

    facts: Facts
    active: bool
    today: Optional[PlannedLine] = None
    coming: Optional[PlannedLine] = None
    had_today: bool = False
    spent: Optional[SpentUnit] = None
    running: bool = False
    unit: UnitSoFar = UnitSoFar()


class CallReader:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._store = store
        self._registry = registry
        self._clock = clock

    async def read(self, user_id: str, slug: str, package: str, zone: str, box: str,
                   attributes: Tuple[str, ...]) -> Optional[ProgrammeNow]:
        """The programme as of now, or None for a project that is none."""
        root = await self._store.read_root(user_id, slug) if self._registry.is_coaching(package) else None
        if root is None:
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
        active = programme_status(spans, day) is ProgrammeStatus.ACTIVE
        found = await unit_lines(self._store, user_id, slug, facts, read.pointer, always=active)
        coming, running = self._coming(facts, found), found.in_progress
        spent = await self._spent(user_id, slug, facts, found.plan) if active and running and coming is None else None
        today = await self._line_of(user_id, slug, facts, held, coming, found.versions)
        so_far = await self._so_far(user_id, slug, facts, found, root.start_on, sittings.records, box) if active else UnitSoFar()
        return ProgrammeNow(facts, active, today, coming, held is not None, spent, running, so_far)

    async def part(self, user_id: str, slug: str, facts: Facts, name: str) -> Tuple[Mapping[str, Any], ...]:
        frame = facts.value(FRAME)
        parts = await read_copy_parts(self._store, ProgrammeRef(user_id, slug),
                                      str(frame.fields.get("value")) if frame is not None else None,
                                      lambda held: (name,) if name in held else ())
        return parts.get(name, ())

    @staticmethod
    def _stamped(facts: Facts, line: str, fields: Mapping[str, Any]) -> Optional[PlannedLine]:
        """A line of the unit's plan in force."""
        plan, unit = facts.value(UNIT_PLAN_ATTR), facts.value(UNIT)
        if plan is None or unit is None:
            return None
        return PlannedLine(SittingLine(plan=plan.fields["plan"], version=plan.fields["version"], unit=unit.fields["id"],
                                       attempt=unit.fields["attempt"], line=line), fields)

    def _coming(self, facts: Facts, found: UnitLines) -> Optional[PlannedLine]:
        return self._stamped(facts, *found.line) if found.line is not None else None

    async def _so_far(self, user_id: str, slug: str, facts: Facts, found: UnitLines, start_on: date,
                      today: Tuple[SittingRecord, ...], box: str) -> UnitSoFar:
        """`today`: the day's sittings, read already: all there is when the unit, or the programme, began today."""
        async def held_since(since: date) -> Tuple[SittingRecord, ...]:
            read = today if since >= facts.day else (await self._store.sittings_since(user_id, slug, since)).records
            return tuple(s for s in read if s.box == box and isinstance(s.line, SittingLine))

        if found.plan is None:
            return UnitSoFar()
        lines = tuple(p for i, fields in lines_of(found.plan) if (p := self._stamped(facts, i, fields)) is not None)
        floor = max(start_on, facts.day - timedelta(days=LOOKBACK_DAYS))
        since = max(min(p.envelope.on for p in found.versions), floor)
        held = await held_since(since)
        now = lines[0].at if lines else None
        ran = tuple((id_in(s.line, found.plan, found.versions) or "", s) for s in held
                    if isinstance(s.line, SittingLine) and now is not None
                    and (s.line.unit, s.line.attempt) == (now.unit, now.attempt))
        latest = held[-1:] or (await held_since(floor) if floor < since else ())[-1:]
        line = await self._line_of(user_id, slug, facts, latest[0], None, found.versions) if latest else None
        return UnitSoFar(found.plan.envelope.on, lines, ran, found.plan.cites, (line, latest[0]) if line is not None else None)

    async def _spent(self, user_id: str, slug: str, facts: Facts, own: Optional[PlanRecord]) -> Optional[SpentUnit]:
        unit = facts.value(UNIT)
        if unit is None:
            return None
        unit_id = str(unit.fields.get("id"))
        programme = await self._programme_plan(user_id, slug, facts)
        return SpentUnit(outline_unit(programme, unit_id), own.outline if own is not None else ())

    async def _programme_plan(self, user_id: str, slug: str, facts: Facts) -> Optional[PlanRecord]:
        """The programme plan in force; which one it is, is asked here alone, since no other call needs it."""
        frame = facts.value(FRAME)
        if frame is None:
            return None
        read = await self._store.read_projection(user_id, slug, (PROGRAMME_PLAN,))
        held = next((v for doc in read.docs.values() for v in doc.values), None)
        return await self._saved(user_id, slug, held, PlanKind.PROGRAMME_PLAN, str(frame.fields.get("value")))

    async def _saved(self, user_id: str, slug: str, in_force: Optional[ValueRecord], kind: PlanKind,
                     for_: str) -> Optional[PlanRecord]:
        """The plan version an attribute has in force."""
        if in_force is None:
            return None
        saved: Iterable[PlanRecord] = (await self._store.plans(user_id, slug, kind, for_)).records
        return next((p for p in saved if p.envelope.id == in_force.fields.get("plan")), None)

    async def _line_of(self, user_id: str, slug: str, facts: Facts, held: Optional[SittingRecord],
                       coming: Optional[PlannedLine], known: Tuple[PlanRecord, ...]) -> Optional[PlannedLine]:
        """`known`: the versions of the unit in progress, read already."""
        if held is None or not isinstance(held.line, SittingLine):
            return None
        if coming is not None and coming.at == held.line:
            return coming
        versions = known if any(p.for_ == held.line.unit for p in known) else await read_versions(
            self._store, user_id, slug, held.line)
        fields, value = fields_of(held.line, versions), facts.value(UNIT_PLAN_ATTR)
        if fields is None:
            return None
        plan = next((p for p in versions if value is not None and p.envelope.id == value.fields.get("plan")), None)
        now = dict(lines_of(plan)).get(id_in(held.line, plan, versions) or "")
        return PlannedLine(held.line, dict(fields if now is None else now))
