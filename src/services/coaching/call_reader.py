"""Where a programme stands when a voice call begins (COACHING_PLATFORM_RFC §5.6.2): a small read of its own, since a
person waits for the call to connect and the summary's read (`ProgrammeReader`) takes far more than a call needs.

What it reads: the root, whose absence says that the project is no programme; the projection documents of the attributes
the type names, with those of the pauses, the frame and the unit; the box's sittings of the look-back; the versions of the
unit in progress, and those of another whose sittings ran under more than one while one of them owes something; and, for a unit in progress with no line left, the programme's plan, for what it says of the unit. A pack
part is one more step (`part`), taken only when the type asks for it: the copies' records and one document.

The day is the client's, by the type's cutoff. A failed read raises: the caller decides what a call without it is.

This module holds the reader and the shapes it answers, waiving the one-public-class rule.

Public interface:
    PlannedLine(at, fields)                              a plan line, stamped, with its fields
    SpentUnit(entry, outline)                            a unit whose lines have all run: its entry in the programme plan
                                                         (empty without one), and the lines of its own plan
    ProgrammeNow(facts, active, coming, sittings, spent, running, versions)
        coming    the line the next sitting takes up: the one the pointer names, or, while the sitting held on it last lacks
                  nothing but what it owes (`LineRule.owes`), the one that comes after it, since the pointer waits for what is
                  owed and the client does not; None when none is left or no unit is in progress
        sittings  those of the box within `LOOKBACK_DAYS`, in a pause too, as the store gives them
        spent     the unit in progress when the pointer names none of its lines; None in a pause, in which nobody asks
        running   whether a unit is in progress
        versions  the saved plans by which a line that a sitting of `sittings` still owes something for is told from the others
    CallReader(store, registry, clock)
        .read(user_id, slug, package, zone, box, attributes) -> Optional[ProgrammeNow]      None: no programme
        .part(user_id, slug, facts, name) -> the records of the part of the pack copy in force
"""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Set, Tuple

from ...domain.coaching.breaks import registered_break_kinds, spans_of
from ...domain.coaching.client_day import client_day
from ...domain.coaching.extension.boxes import Box
from ...domain.coaching.extension.services import ProgrammeRef
from ...domain.coaching.facts import LOOKBACK_DAYS, Facts
from ...domain.coaching.line_rule import owes, owes_alone
from ...domain.coaching.line_versions import id_in, lines_of
from ...domain.coaching.names import (FRAME, PAUSES, PROGRAMME_PLAN, UNIT, UNIT_PLAN_ATTR, UNIT_RESULT, PlanKind)
from ...domain.coaching.records import PlanRecord, SittingLine, SittingRecord, ValueRecord
from ...domain.coaching.references import outline_unit
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.status import ProgrammeStatus, programme_status
from ...ports.coaching_store_port import CoachingStorePort
from .next_line import UnitLines, unit_lines
from .pack_reads import read_copy_parts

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
class ProgrammeNow:
    """See the module docstring."""

    facts: Facts
    active: bool
    coming: Optional[PlannedLine] = None
    sittings: Tuple[SittingRecord, ...] = ()
    spent: Optional[SpentUnit] = None
    running: bool = False
    versions: Tuple[PlanRecord, ...] = ()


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
        floor = max(root.start_on, day - timedelta(days=LOOKBACK_DAYS))
        read, held = await asyncio.gather(self._store.read_projection(user_id, slug, names),
                                          self._store.sittings_since(user_id, slug, floor))
        values: Dict[str, Tuple[Any, ...]] = {name.attribute: tuple(doc.values) for name, doc in read.docs.items()}
        spans = spans_of(values.get(PAUSES, ()), registered_break_kinds(entry.descriptor.vocabulary))
        facts = Facts(day=day, values=values, anchors=read.anchors(), latest_evidence=read.latest_evidence, spans=spans)
        sittings = tuple(s for s in held.records if s.box == box)
        active = programme_status(spans, day) is ProgrammeStatus.ACTIVE
        found = await unit_lines(self._store, user_id, slug, facts, read.pointer, always=active)
        spent = (await self._spent(user_id, slug, facts, found.plan)
                 if active and found.in_progress and found.line is None else None)
        return ProgrammeNow(facts, active, self._coming(facts, found, sittings, entry.descriptor.box(box)), sittings, spent,
                            found.in_progress, await self._versions(user_id, slug, entry.descriptor.box(box), sittings, found.versions))

    async def _versions(self, user_id: str, slug: str, box: Box, sittings: Tuple[SittingRecord, ...],
                        read: Tuple[PlanRecord, ...]) -> Tuple[PlanRecord, ...]:
        ran: Dict[str, Set[str]] = {}
        for s in sittings:
            if isinstance(s.line, SittingLine):
                ran.setdefault(s.line.unit, set()).add(s.line.plan)
        owing = {s.line.unit for s in sittings if isinstance(s.line, SittingLine) and owes(box, s.record)}
        more = await asyncio.gather(*(self._store.plans(user_id, slug, PlanKind.UNIT_PLAN, unit) for unit in sorted(
            owing - {p.for_ for p in read}) if len(ran[unit]) > 1))
        return (*read, *(p for page in more for p in page.records))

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

    def _coming(self, facts: Facts, found: UnitLines, sittings: Tuple[SittingRecord, ...], box: Box) -> Optional[PlannedLine]:
        now = self._stamped(facts, *found.line) if found.line is not None else None
        if now is None:
            return None
        lines, line = dict(lines_of(found.plan)), now.at.line
        held = max((s for s in sittings if isinstance(s.line, SittingLine) and s.line.attempt == now.at.attempt
                    and id_in(s.line, found.plan, found.versions) == line), key=lambda s: (s.performed_on, s.seq), default=None)
        if held is None or not owes_alone(box, held):
            return now
        after = next(iter(tuple(lines)[tuple(lines).index(line) + 1:]), None)
        return self._stamped(facts, after, lines[after]) if after is not None else None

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
