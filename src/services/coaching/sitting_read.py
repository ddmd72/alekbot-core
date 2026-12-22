"""What a sitting is judged over, read before the transaction that closes or amends it (COACHING_PLATFORM_RFC §5.3.2):
one read shared by the sitting interface (`sitting_service.py`) and a pause's write (`write_reads.py`), so a close is
judged over the same things whoever makes it. Never on a run's path, except where the run's start closes a sitting of
a day that ended.

For the sittings given it reads, each query once:
- the evidence of their boxes' kinds from the earliest of their client days on (one query);
- for those of a unit plan's line, the versions of the unit (one query per unit) and the sittings from the plan
  version's day on (one query), never further back than `LOOKBACK_DAYS` before the sitting. A trial, and a box with
  no rule, need none of these.
The break after which earlier sittings no longer count is the type's switch (`return.line_only_below`), handed over
with what was read.

Public interface:
    read_sittings(store, user_id, slug, entry, records) -> SittingRead by the sitting's key
    read_plan(store, user_id, slug, line) -> the plan version a line names, None for the trial or when not found
"""
from datetime import date, timedelta
from typing import Dict, Iterable, Mapping, Optional, Tuple, Union

from ...domain.coaching.facts import LOOKBACK_DAYS
from ...domain.coaching.names import PlanKind
from ...domain.coaching.records import PlanRecord, SittingLine, SittingRecord
from ...domain.coaching.registry import RegisteredType
from ...domain.coaching.sittings import SittingRead
from ...ports.coaching_store_port import CoachingStorePort


async def read_sittings(store: CoachingStorePort, user_id: str, slug: str, entry: RegisteredType,
                        records: Iterable[SittingRecord]) -> Mapping[str, SittingRead]:
    boxes = {b.id: b for b in entry.descriptor.boxes if b.rule is not None}
    judged = [r for r in records if r.box in boxes]
    if not judged:
        return {}
    kinds = tuple(sorted({k for r in judged for k in boxes[r.box].evidence_kinds}))
    first = min(r.performed_on for r in judged)
    evidence = (await store.evidence_since(user_id, slug, first, kinds)).records if kinds else ()
    plans = await _plans(store, user_id, slug, judged)
    since: Dict[str, date] = {}
    for record in judged:
        plan = plans.get(record.envelope.id)
        if plan is not None:
            floor = max(plan.envelope.on, record.performed_on - timedelta(days=LOOKBACK_DAYS))
            since[record.envelope.id] = min(floor, record.performed_on)
    window: Tuple[SittingRecord, ...] = ()
    if since:
        window = (await store.sittings_since(user_id, slug, min(since.values()))).records
    return {r.envelope.id: SittingRead(
        evidence, plans.get(r.envelope.id),
        tuple(s for s in window if r.envelope.id in since and s.performed_on >= since[r.envelope.id]),
        entry.switches.return_line_only_below) for r in judged}


async def read_plan(store: CoachingStorePort, user_id: str, slug: str,
                    line: Union[SittingLine, str]) -> Optional[PlanRecord]:
    """The plan version `line` names (one query, none for the trial). A saved version never changes, so it holds for
    a transaction that comes after."""
    if not isinstance(line, SittingLine):
        return None
    versions = (await store.plans(user_id, slug, PlanKind.UNIT_PLAN, line.unit)).records
    return next((p for p in versions if p.envelope.id == line.plan), None)


async def _plans(store: CoachingStorePort, user_id: str, slug: str,
                 records: Iterable[SittingRecord]) -> Mapping[str, Optional[PlanRecord]]:
    """The plan version each sitting's line is of, by the sitting's key."""
    lines = {r.envelope.id: r.line for r in records if isinstance(r.line, SittingLine)}
    by_id: Dict[str, PlanRecord] = {}
    for unit in sorted({line.unit for line in lines.values()}):
        versions = (await store.plans(user_id, slug, PlanKind.UNIT_PLAN, unit)).records
        by_id.update({p.envelope.id: p for p in versions})
    return {key: by_id.get(line.plan) for key, line in lines.items()}
