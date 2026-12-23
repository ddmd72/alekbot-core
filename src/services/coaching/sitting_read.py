"""What a sitting is judged over, read before the transaction that closes or amends it (COACHING_PLATFORM_RFC §5.3.2):
one read shared by the sitting interface (`sitting_service.py`) and a pause's write (`write_reads.py`), so a close is
judged over the same things whoever makes it. Never on a run's path, except where the run's start closes a sitting of
a day that ended.

For the sittings given it reads, each query once, in this order:
- for those of a unit plan's line, the versions of the unit (one query per unit) and the sittings from the day of the
  first version that held the line on (one query; `line_versions.since`: a revision that kept the line's words does not
  lose its evenings), never further back than `LOOKBACK_DAYS` before the sitting; under a rule a type wrote itself, from
  the day of the line's own version; for a trial the sittings of its day alone, whose closes say from when the day's
  evidence is its own;
- the evidence of their boxes' kinds from the earliest of their client days on (one query), and under the kernel's rule
  from the first earlier sitting that counts toward the line (`sittings.earlier_of`): what it answered counts too. That
  is why it is read last. No earlier than the sittings, so within the same bound.
A box with no rule needs none of these.
The break after which earlier sittings no longer count is the type's switch (`return.line_only_below`), handed over
with what was read.

Public interface:
    read_sittings(store, user_id, slug, entry, records) -> SittingRead by the sitting's key
    read_versions(store, user_id, slug, line) -> every plan version of the unit a line is of, none for the trial
    plan_of(line, versions) -> the version a line names, None for the trial or when not found
    read_plan(store, user_id, slug, line) -> the two at once
"""
from dataclasses import replace
from datetime import date, timedelta
from typing import Dict, Iterable, Mapping, Optional, Tuple, Union

from ...domain.coaching.extension.boxes import Box
from ...domain.coaching.facts import LOOKBACK_DAYS
from ...domain.coaching.line_versions import since as line_since
from ...domain.coaching.names import PlanKind
from ...domain.coaching.records import PlanRecord, SittingLine, SittingRecord
from ...domain.coaching.registry import RegisteredType
from ...domain.coaching.sittings import SittingRead, earlier_of, plan_versions
from ...ports.coaching_store_port import CoachingStorePort


async def read_sittings(store: CoachingStorePort, user_id: str, slug: str, entry: RegisteredType,
                        records: Iterable[SittingRecord]) -> Mapping[str, SittingRead]:
    boxes = {b.id: b for b in entry.descriptor.boxes if b.rule is not None}
    judged = [r for r in records if r.box in boxes]
    if not judged:
        return {}
    versions = await _versions(store, user_id, slug, judged)
    plans = {r.envelope.id: versions.get(r.line.plan) for r in judged if isinstance(r.line, SittingLine)}
    since: Dict[str, date] = {}
    for record in judged:
        plan, day = plans.get(record.envelope.id), record.performed_on
        since[record.envelope.id] = day
        if plan is not None and isinstance(record.line, SittingLine):
            first_held = line_since(record.line, plan_versions(boxes[record.box].rule, versions.values()) or (plan,))
            since[record.envelope.id] = min(day, max(first_held or plan.envelope.on, day - timedelta(days=LOOKBACK_DAYS)))
    window = (await store.sittings_since(user_id, slug, min(since.values()))).records
    reads = {r.envelope.id: SittingRead(
        (), plans.get(r.envelope.id), tuple(s for s in window if s.performed_on >= since[r.envelope.id]),
        entry.switches.return_line_only_below, tuple(versions.values())) for r in judged}
    kinds = tuple(sorted({k for r in judged for k in boxes[r.box].evidence_kinds}))
    if not kinds:
        return reads
    first = min(day for r in judged for day in _evidence_days(r, boxes[r.box], reads[r.envelope.id]))
    evidence = (await store.evidence_since(user_id, slug, first, kinds)).records
    return {key: replace(read, evidence=evidence) for key, read in reads.items()}


def _evidence_days(record: SittingRecord, box: Box, read: SittingRead) -> Tuple[date, ...]:
    """The days whose evidence says something of the sitting: its own, and those of the sittings before it that count."""
    earlier = earlier_of(record, box, read) if box.rule is not None and box.rule.by_line is not None else ()
    return record.performed_on, *(s.performed_on for s in earlier)


async def read_plan(store: CoachingStorePort, user_id: str, slug: str,
                    line: Union[SittingLine, str]) -> Optional[PlanRecord]:
    """The plan version `line` names (one query, none for the trial)."""
    return plan_of(line, await read_versions(store, user_id, slug, line))


async def read_versions(store: CoachingStorePort, user_id: str, slug: str,
                        line: Union[SittingLine, str]) -> Tuple[PlanRecord, ...]:
    """Every version of the unit's plan (one query, none for the trial). A saved version never changes, so what is read
    holds for a transaction that comes after."""
    if not isinstance(line, SittingLine):
        return ()
    return tuple((await store.plans(user_id, slug, PlanKind.UNIT_PLAN, line.unit)).records)


def plan_of(line: Union[SittingLine, str], versions: Iterable[PlanRecord]) -> Optional[PlanRecord]:
    return next((p for p in versions if isinstance(line, SittingLine) and p.envelope.id == line.plan), None)


async def _versions(store: CoachingStorePort, user_id: str, slug: str,
                    records: Iterable[SittingRecord]) -> Mapping[str, PlanRecord]:
    """Every plan version of the units the sittings' lines are of, by its id."""
    by_id: Dict[str, PlanRecord] = {}
    for unit in sorted({r.line.unit for r in records if isinstance(r.line, SittingLine)}):
        found = (await store.plans(user_id, slug, PlanKind.UNIT_PLAN, unit)).records
        by_id.update({p.envelope.id: p for p in found})
    return by_id
