"""The kernel's sittings over the store (COACHING_PLATFORM_RFC §5.3.2): `settle`, which closes the ended days.

`settle` closes the sittings left open from a client day that ended (`day_end`) by their box's rule over what each
holds (the evidence of the box's kinds written on its day since it opened), each in one `sitting_conditional`
transaction on its key, so a close never overwrites a close; the pointer moves by the box's `advance`, only to a line
of the unit plan in force (its outline's lines, `<unit>:l<n>`). Then it replays the type's after-write mirrors
(§5.5.8). A failed close is logged and the next is tried; it never raises past a failed read. Hook 1 runs it at every
run start (`kernel_hooks.py`).

The rest of the sitting interface (`open`, `close`, `report`, with sequence numbers per box and client day, and its
protocol in `api.py`) lands with its first callers, the type's openers (P16); the domain rules it will run are
`domain/coaching/sittings.py`'s.

Public interface:
    SittingService(store, registry, replay, clock)
    settle(run) -> the sittings closed
"""
from datetime import datetime, timezone
from typing import Awaitable, Callable, Mapping, Optional, Tuple

from ...domain.coaching.extension.boxes import Box, Written
from ...domain.coaching.names import UNIT, UNIT_PLAN_ATTR, PlanKind, SittingStatus
from ...domain.coaching.projection import DocName
from ...domain.coaching.records import SittingRecord
from ...domain.coaching.registry import CoachingRegistry
from ...domain.coaching.run import CoachingRun
from ...domain.coaching.sittings import advance, settle
from ...domain.coaching.store_calls import PointerMark, SittingChange
from ...domain.coaching.write_rules import line_ids
from ...ports.coaching_store_port import CoachingStorePort
from ...utils.logger import logger

Replay = Callable[[str, str, str], Awaitable[None]]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SittingService:
    def __init__(self, store: CoachingStorePort, registry: CoachingRegistry, replay: Replay,
                 clock: Callable[[], datetime] = _utc_now) -> None:
        self._store = store
        self._registry = registry
        self._replay = replay
        self._clock = clock

    # ------------------------------------------------------------------------- settle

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

    async def _written(self, records: Tuple[SittingRecord, ...], run: CoachingRun) -> Mapping[str, Written]:
        """What each sitting holds: the evidence of its box's kinds written on its day since it opened."""
        descriptor = self._registry.entry(run.package).descriptor
        kinds = tuple(sorted({k for r in records for k in descriptor.box(r.box).evidence_kinds}))
        evidence = ((await self._store.evidence_since(run.user_id, run.slug, min(r.performed_on for r in records),
                                                      kinds)).records if kinds else ())
        out = {}
        for record in records:
            box_kinds = descriptor.box(record.box).evidence_kinds
            out[record.envelope.id] = tuple({"kind": e.evidence_kind, **e.fields} for e in evidence
                                            if e.evidence_kind in box_kinds and e.envelope.on == record.performed_on
                                            and e.envelope.at >= record.opened_at)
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

    async def _conditional(self, run: CoachingRun, key: str, expected: Optional[SittingStatus],
                           change: Callable[[Optional[SittingRecord], Optional[str]], Optional[SittingChange]]
                           ) -> Optional[SittingRecord]:
        try:
            return await self._store.sitting_conditional(run.user_id, run.slug, key, expected, change)
        except Exception as e:
            logger.error("[CoachingSitting] %s:%s sitting %s not changed: %s: %s", run.user_id[:8], run.slug, key,
                         type(e).__name__, e, exc_info=True)
            raise

