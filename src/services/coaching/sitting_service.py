"""The sitting interface (COACHING_PLATFORM_RFC §5.3.2): the kernel's `SittingInterface`, over the store.

The kernel's tool opens no sitting; a type's opener raises one here (composition injects this service into the type's
services, P16). Every change of a sitting is one `sitting_conditional` transaction on its key, so two openers cannot
open two records of one box, and a close never overwrites a close: a change that finds the stored state moved answers
why, and nothing is written.
- `open` reads the open sittings and the day's records (the look-back read), and the programme's spans (`pauses`) for
  its status on that day; `sittings.open_decision` decides: the box's open record fed, or a new one with the next
  sequence number of that box on that client day.
- `close` closes the box's open record with the box's rule over what the sitting holds: the evidence of the box's
  kinds written since it opened (each as `{"kind": ..., **fields}`) and the closer's fields; the pointer moves by the
  box's `advance`, only to a line of the unit plan in force (its outline's lines, `<unit>:l<n>`).
- `report` lands a past day's report (`sittings.late_report`): an amendment of that day's latest record of the box, or
  a new record opened and closed.
- `settle` closes the sittings left open from a client day that ended (`day_end`), then replays the type's after-write
  mirrors (§5.5.8). A failed close is logged and the next is tried; it never raises past a failed read.

Public interface:
    SittingService(store, registry, replay, clock)    implements `SittingInterface`
"""
from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable, Mapping, Optional, Tuple, Union

from ...domain.coaching.breaks import PauseSpan, parse_span, registered_break_kinds
from ...domain.coaching.descriptor import TypeDescriptor
from ...domain.coaching.envelope import FORM_VERSION, Envelope
from ...domain.coaching.extension.boxes import Box, Written
from ...domain.coaching.extension.vocabulary import field_problems
from ...domain.coaching.names import (PAUSES, SITTING, UNIT, UNIT_PLAN_ATTR, Actor, PlanKind,
                                      RecordKind, SittingStatus)
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import Amendment, SittingLine, SittingRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.sitting_interface import SittingAnswer
from ...domain.coaching.sittings import (Amend, Feed, NewSitting, advance, amended, closed, late_report,
                                         open_decision, settle)
from ...domain.coaching.status import ProgrammeStatus, programme_status
from ...domain.coaching.store_calls import PointerMark, SittingChange
from ...domain.coaching.write_rules import line_ids
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger

Replay = Callable[[str, str, str], Awaitable[None]]
NO_SITTINGS = "the box {box} makes no sittings"
NO_BOX = "no box {box}"
ORIGIN_REFUSED = "the box {box} is not opened from {origin}"
NONE_OPEN = "no sitting of {box} is open"
MOVED = "the sitting {key} changed meanwhile; nothing was written"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SittingService:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry, replay: Replay,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._store = store
        self._registry = registry
        self._replay = replay
        self._clock = clock

    # ------------------------------------------------------------------------- the interface

    async def open(self, run: CoachingRun, box: str, origin: str, line: Union[SittingLine, str],
                   performed_on: date) -> SittingAnswer:
        spec = self._box(run, box)
        if isinstance(spec, str):
            return spec
        if origin not in spec.origins:
            return ORIGIN_REFUSED.format(box=box, origin=origin)
        active = await self._status(run, performed_on) is ProgrammeStatus.ACTIVE
        sittings = await self._known(run, performed_on)
        decision = open_decision(sittings, box, performed_on, active)
        if isinstance(decision, str):
            return decision
        if isinstance(decision, Feed):
            return next(s for s in sittings if s.envelope.id == decision.key)
        return await self._create(run, spec, decision, line, origin, performed_on)

    async def close(self, run: CoachingRun, box: str, closer: str,
                    record_fields: Mapping[str, Any]) -> SittingAnswer:
        spec = self._box(run, box)
        if isinstance(spec, str):
            return spec
        problems = field_problems(spec.record_fields, record_fields)
        if problems:
            return "; ".join(problems)
        open_now = (await self._store.open_sittings(run.user_id, run.slug)).records
        record = next((s for s in open_now if s.box == box), None)
        if record is None:
            return NONE_OPEN.format(box=box)
        written = await self._written((record,), run, (dict(record_fields),) if record_fields else ())
        return await self._close(run, spec, record, closer, written.get(record.envelope.id, ()))

    async def report(self, run: CoachingRun, box: str, closer: str, performed_on: date,
                     record_fields: Mapping[str, Any], why: str, origin: str,
                     line: Union[SittingLine, str]) -> SittingAnswer:
        spec = self._box(run, box)
        if isinstance(spec, str):
            return spec
        sittings = await self._known(run, performed_on)
        landing = late_report(sittings, box, performed_on)
        if isinstance(landing, NewSitting):
            opened = await self._create(run, spec, landing, line, origin, performed_on)
            if isinstance(opened, str):
                return opened
            written = await self._written((opened,), run, (dict(record_fields),) if record_fields else (),
                                          whole_day=True)
            return await self._close(run, spec, opened, closer, written.get(opened.envelope.id, ()))
        stored = next(s for s in sittings if s.envelope.id == landing.key)
        written = await self._written((stored,), run, (dict(record_fields),), whole_day=True)
        return await self._amend(run, spec, landing, record_fields, why, written.get(stored.envelope.id, ()))

    async def settle(self, run: CoachingRun) -> Tuple[SittingRecord, ...]:
        entry = self._registry.entry(run.package)
        today = run.day(entry.switches.day_cutoff_hour)
        open_now = (await self._store.open_sittings(run.user_id, run.slug)).records
        rules = {b.id: b.rule for b in entry.descriptor.boxes if b.rule is not None}
        ended = tuple(s for s in open_now if s.performed_on < today and s.box in rules)
        done = []
        if ended:
            written = await self._written(ended, run)
            lines = await self._lines(run)
            for record in settle(ended, today, rules, self._clock(), written):
                try:
                    stored = await self._conditional(run, record.envelope.id, SittingStatus.OPEN,
                                                     self._closing(entry.descriptor.box(record.box), record, lines))
                except Exception:
                    continue        # logged; the next settle closes it
                if stored is not None:
                    done.append(stored)
        await self._replay(run.user_id, run.slug, run.package)
        return tuple(done)

    # ------------------------------------------------------------------------- the parts

    def _box(self, run: CoachingRun, box: str) -> Union[Box, str]:
        descriptor: TypeDescriptor = self._registry.entry(run.package).descriptor
        spec = next((b for b in descriptor.boxes if b.id == box), None)
        if spec is None:
            return NO_BOX.format(box=box)
        if not spec.makes_sittings or spec.rule is None:
            return NO_SITTINGS.format(box=box)
        return spec

    async def _status(self, run: CoachingRun, day: date) -> ProgrammeStatus:
        read = await self._store.read_projection(run.user_id, run.slug, (PAUSES,))
        doc = read.docs.get(DocName(PAUSES))
        kinds = registered_break_kinds(self._registry.entry(run.package).descriptor.vocabulary)
        spans = [s for s in (parse_span(v.key or "", v.fields, kinds) for v in (doc.values if doc else ()))
                 if isinstance(s, PauseSpan)]
        return programme_status(spans, day)

    async def _known(self, run: CoachingRun, day: date) -> Tuple[SittingRecord, ...]:
        """The open sittings and the records of `day` on: what `open_decision` and `late_report` choose from."""
        open_now = (await self._store.open_sittings(run.user_id, run.slug)).records
        since = (await self._store.sittings_since(run.user_id, run.slug, day)).records
        seen = {s.envelope.id for s in open_now}
        return open_now + tuple(s for s in since if s.envelope.id not in seen)

    async def _written(self, records: Tuple[SittingRecord, ...], run: CoachingRun, extra: Written = (),
                       whole_day: bool = False) -> Mapping[str, Written]:
        """What each sitting holds: the evidence of its box's kinds written on its day since it opened (`whole_day`:
        on its day at all, a late report's), then `extra` (the closer's fields)."""
        descriptor = self._registry.entry(run.package).descriptor
        kinds = tuple(sorted({k for r in records for k in descriptor.box(r.box).evidence_kinds}))
        evidence = ((await self._store.evidence_since(run.user_id, run.slug, min(r.performed_on for r in records),
                                                      kinds)).records if kinds else ())
        out = {}
        for record in records:
            box_kinds = descriptor.box(record.box).evidence_kinds
            items = tuple({"kind": e.evidence_kind, **e.fields} for e in evidence
                          if e.evidence_kind in box_kinds and e.envelope.on == record.performed_on
                          and (whole_day or e.envelope.at >= record.opened_at))
            out[record.envelope.id] = items + tuple(extra)
        return out

    async def _lines(self, run: CoachingRun) -> Tuple[str, ...]:
        """The lines of the unit plan in force (its outline's), or none."""
        read = await self._store.read_projection(run.user_id, run.slug, (UNIT_PLAN_ATTR, UNIT))
        in_force = read.docs.get(DocName(UNIT_PLAN_ATTR))
        unit = read.docs.get(DocName(UNIT))
        value, current = (in_force.value() if in_force else None), (unit.value() if unit else None)
        if value is None or current is None:
            return ()
        unit_id = str(current.fields.get("id") or "")
        versions = (await self._store.plans(run.user_id, run.slug, PlanKind.UNIT_PLAN, unit_id)).records
        plan = next((p for p in versions if p.envelope.id == value.fields.get("plan")), None)
        return line_ids(unit_id, plan.outline) if plan is not None else ()

    def _closing(self, spec: Box, record: SittingRecord,
                 lines: Tuple[str, ...]) -> Callable[[Optional[SittingRecord], Optional[str]], Optional[SittingChange]]:
        """The change that writes `record` (already closed by its rule) and moves the pointer by the box's advance."""
        rule = spec.rule

        def change(stored: Optional[SittingRecord], pointer: Optional[str]) -> Optional[SittingChange]:
            if stored is None or rule is None or record.outcome is None:
                return None
            moved = advance(rule, pointer, record.outcome, record.record, lines)
            return SittingChange(record, PointerMark(moved) if moved != pointer else None)

        return change

    async def _close(self, run: CoachingRun, spec: Box, record: SittingRecord, closer: str,
                     written: Written) -> SittingAnswer:
        if spec.rule is None:
            return NO_SITTINGS.format(box=spec.id)
        shut = closed(record, spec.rule, closer, written, self._clock())
        stored = await self._conditional(run, record.envelope.id, SittingStatus.OPEN,
                                         self._closing(spec, shut, await self._lines(run)))
        return stored if stored is not None else MOVED.format(key=record.envelope.id)

    async def _amend(self, run: CoachingRun, spec: Box, landing: Amend, record_fields: Mapping[str, Any],
                     why: str, written: Written) -> SittingAnswer:
        try:
            actor = Actor(run.actor)
        except ValueError:
            actor = Actor.ROLE_AGENT
        amendment = Amendment(on=run.day(self._registry.entry(run.package).switches.day_cutoff_hour),
                              at=self._clock(), actor=actor, record=dict(record_fields), why=why)
        problems: Tuple[str, ...] = ()

        def change(stored: Optional[SittingRecord], pointer: Optional[str]) -> Optional[SittingChange]:
            nonlocal problems
            if stored is None:
                return None
            result = amended(stored, spec, amendment, written)
            if isinstance(result, tuple):
                problems = result
                return None
            return SittingChange(result)

        stored = await self._conditional(run, landing.key, SittingStatus.CLOSED, change)
        if stored is None:
            return "; ".join(problems) if problems else MOVED.format(key=landing.key)
        return stored

    async def _create(self, run: CoachingRun, spec: Box, decision: NewSitting, line: Union[SittingLine, str],
                      origin: str, performed_on: date) -> SittingAnswer:
        at = self._clock()
        entry = self._registry.entry(run.package)
        envelope = Envelope(id=decision.key, kind=RecordKind.SITTING.value, form_version=FORM_VERSION,
                            on=performed_on, at=at, by=SITTING, actor=Actor.CODE.value, turn=run.turn)
        record = SittingRecord(envelope=envelope, box=spec.id, seq=decision.seq, line=line, origin=origin,
                               performed_on=performed_on, recorded_on=run.day(entry.switches.day_cutoff_hour),
                               opened_at=at)
        stored = await self._conditional(run, decision.key, None, lambda old, pointer: SittingChange(record))
        return stored if stored is not None else MOVED.format(key=decision.key)

    async def _conditional(self, run: CoachingRun, key: str, expected: Optional[SittingStatus],
                           change: Callable[[Optional[SittingRecord], Optional[str]], Optional[SittingChange]]
                           ) -> Optional[SittingRecord]:
        try:
            return await self._store.sitting_conditional(run.user_id, run.slug, key, expected, change)
        except Exception as e:
            logger.error("[CoachingSitting] %s:%s sitting %s not changed: %s: %s", run.user_id[:8], run.slug, key,
                         type(e).__name__, e, exc_info=True)
            raise

