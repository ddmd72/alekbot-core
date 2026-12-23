"""The fixed fact reader (COACHING_PLATFORM_RFC §5.4.2): one bounded read of a programme into the frozen `Facts` the
day plan (and, from P19, every due kind) receives, plus what the day plan needs beside them.

What it reads, in order: the projection documents of every attribute (the kernel's and the type's; a `keyed: open`
attribute's key documents are not read: no kernel rule needs them yet), with their anchors, the newest evidence per
kind and the pointer (one `read_projection`); the sittings performed within the look-back (`LOOKBACK_DAYS`; the last
two weeks' of them are `recent_sittings` too); the
spans of `pauses`, parsed with the type's break kinds; the engine's return marks, the inbound contact days within the look-back;
the days whose message offered the sitting (the day claims), from the last sitting before the day on, where a walk over
the missed days ends; then the type facts from the type's provider (`TypeServices.facts`, checked by `type_facts_problems`).
A goal's `outcome: open` is no outcome, as an event's or a situation's missing one: the facts carry the values as
stored, and every rule that reads an outcome reads `open` as none (the summary's "coming up" does).

A failed kernel read raises (the day task answers 500 before any turn starts); a failed or refused provider answer
marks the type facts unread (`unread_sources`), which leaves the kernel's own facts whole. The reader never writes:
`settle` and the inbound contact run before it.

Public interface:
    EngineReader(store, registry, services)
    read(user_id, slug, package, day, start_on) -> EngineRead(facts, next_what, floor, instead)
    facts(user_id, slug, package, day, start_on) -> Facts
"""
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Dict, List, Mapping, Optional, Tuple

from ...domain.coaching.breaks import registered_break_kinds, spans_of
from ...domain.coaching.extension.services import ProgrammeRef, TypeServices
from ...domain.coaching.extension.vocabulary import KeyKind
from ...domain.coaching.facts import LOOKBACK_DAYS, RECENT_DAYS, Facts, type_facts_problems
from ...domain.coaching.names import PAUSES, RecordKind
from ...domain.coaching.records import ContactIn, DayClaim, ReturnMark, ValueRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.sitting_day import can_invite, instead_of_line
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger
from .next_line import next_line

TYPE_FACTS = "type_facts"


@dataclass(frozen=True)
class EngineRead:
    """The facts of one client day, the next line's `what` (None unless a unit is in progress with a next line),
    the earliest day the look-back reaches and, with no next line, what stands instead (`instead_of_line`)."""

    facts: Facts
    next_what: Optional[str] = None
    floor: Optional[date] = None
    instead: str = ""


class EngineReader:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry,
                 services: Optional[Mapping[str, TypeServices]] = None) -> None:
        self._store = store
        self._registry = registry
        self._services = services if services is not None else {}    # the one shared mapping, never a copy

    async def facts(self, user_id: str, slug: str, package: str, day: date, start_on: date) -> Facts:
        return (await self.read(user_id, slug, package, day, start_on)).facts

    async def read(self, user_id: str, slug: str, package: str, day: date, start_on: date) -> EngineRead:
        """The programme as of client day `day` (module docstring); a failed kernel read raises."""
        entry = self._registry.entry(package)
        d = entry.descriptor
        attributes = tuple(a.key for a in d.attributes if a.key_kind is not KeyKind.KEYED_OPEN)
        floor = max(start_on, day - timedelta(days=LOOKBACK_DAYS))
        read = await self._store.read_projection(user_id, slug, attributes)
        values: Dict[str, List[ValueRecord]] = {}
        for name, doc in read.docs.items():
            values.setdefault(name.attribute, []).extend(doc.values)
        sittings = tuple(s for s in (await self._store.sittings_since(user_id, slug, floor)).records
                         if s.performed_on <= day)
        marks = tuple(r for r in (await self._store.records_on(user_id, slug, RecordKind.RETURN_MARK, floor)).records
                      if isinstance(r, ReturnMark) and r.envelope.on <= day)
        contacts = (await self._store.records_on(user_id, slug, RecordKind.CONTACT_IN, floor)).records
        contact_days = tuple(sorted({r.day for r in contacts if isinstance(r, ContactIn) and r.day <= day}))
        last = max((s.performed_on for s in sittings if s.performed_on < day and not s.by_code_alone), default=floor)
        claims = (await self._store.records_on(user_id, slug, RecordKind.DAY_CLAIM, last)).records
        facts = Facts(day=day, values={k: tuple(v) for k, v in values.items()}, anchors=read.anchors(),
                      latest_evidence=read.latest_evidence, sittings=sittings,
                      spans=spans_of(values.get(PAUSES, ()), registered_break_kinds(d.vocabulary)),
                      return_marks=marks, contact_days=contact_days,
                      invited_days=frozenset(r.day for r in claims if isinstance(r, DayClaim) and r.invited),
                      recent_sittings=tuple(s for s in sittings if s.performed_on >= day - timedelta(days=RECENT_DAYS)))
        if not can_invite(facts, entry.switches.day_daily_message):
            facts = replace(facts, invited_days=None)
        facts = await self._with_type_facts(facts, package, user_id, slug)
        line, in_progress = await next_line(self._store, user_id, slug, facts, read.pointer)
        what = str(line[1].get("what") or "").strip() if line is not None else None
        return EngineRead(facts, what, floor, instead_of_line(facts, in_progress) if line is None else "")

    async def _with_type_facts(self, facts: Facts, package: str, user_id: str, slug: str) -> Facts:
        services = self._services.get(package)
        if services is None:
            return facts
        try:
            typed = await services.facts(ProgrammeRef(user_id, slug), facts, facts.day)
        except Exception as e:      # the kernel's own facts stay whole; the type's are "not computed"
            logger.error("[CoachingEngine] %s:%s type facts failed: %s: %s", user_id[:8], slug, type(e).__name__, e)
            return replace(facts, unread_sources=facts.unread_sources + (TYPE_FACTS,))
        problems: Tuple[str, ...] = type_facts_problems(self._registry.entry(package).descriptor.vocabulary, typed)
        if problems:
            logger.error("[CoachingEngine] %s:%s type facts refused: %s", user_id[:8], slug, "; ".join(problems))
            return replace(facts, unread_sources=facts.unread_sources + (TYPE_FACTS,))
        return replace(facts, type_facts=typed)
