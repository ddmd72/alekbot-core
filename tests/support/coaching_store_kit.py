"""Builders for the coaching store's kit (`tests/unit/adapters/test_coaching_store_kit.py`): invented records of the
toy type and the kernel, the store over `kit_db`, a read meter, and the three-year fixture of COACHING_PLATFORM_RFC
§5.2.5 (HR M13: about 12,000 values, 9,000 evidence, 2,000 sittings), written through the store's own calls."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, List, Mapping, Optional, Tuple

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.domain.coaching.envelope import Envelope, TurnRef
from src.domain.coaching.names import (AVAILABILITY, CHECK_PROGRESS, PAUSES, Actor, EntryStatus, Outcome,
                                       PlanKind, RecordKind, SittingStatus)
from src.domain.coaching.records import (EvidenceRecord, EvidenceSource, NoteRecord, PlanRecord, SittingLine,
                                         SittingRecord, ValueRecord)
from src.domain.coaching.store_calls import CommitNames, CommitWrites, SittingChange
from src.domain.coaching.store_schema import StoreSchema
from tests.fixtures.coaching_types import toy
from tests.support.cloud_indexes import SUBCOLLECTION_GROUPS

INDEXES_FILE = Path(__file__).resolve().parents[2] / "config" / "firestore.indexes.json"
PROJECTS, CLIENT_DAYS = "eval_projects", "eval_coaching_client_days"
USER, SLUG = "u1", "balance-drills"
REC = f"{USER}:{SLUG}"
DAY = date(2027, 3, 8)
SCHEMA = StoreSchema.of([toy.descriptor()])


def at(on: date, minute: int = 0) -> datetime:
    return datetime(on.year, on.month, on.day, 9, 0, tzinfo=timezone.utc) + timedelta(minutes=minute)


def env(id: str, kind: RecordKind, on: date = DAY, minute: int = 0, by: str = "intake",
        actor: str = Actor.COACH_TURN.value, why: str = "said so", turn: Optional[TurnRef] = None) -> Envelope:
    return Envelope(id=id, kind=kind.value, form_version=1, on=on, at=at(on, minute), by=by, actor=actor, why=why,
                    turn=turn)


def value(id: str, attribute: str, fields: Mapping[str, Any], on: date = DAY, minute: int = 0, by: str = "intake",
          key: Optional[str] = None, supersedes: Optional[str] = None, status: Optional[str] = None,
          standing: Optional[str] = None) -> ValueRecord:
    return ValueRecord(envelope=env(id, RecordKind.VALUE, on, minute, by), attribute=attribute, fields=dict(fields),
                       key=key, supersedes=supersedes, status=status, standing=standing)


def drill(id: str, on: date = DAY, minute: int = 0, reps: float = 12, side: str = "left") -> EvidenceRecord:
    return EvidenceRecord(envelope=env(id, RecordKind.EVIDENCE, on, minute), evidence_kind="toy:drill",
                          fields={"reps": reps, "side": side},
                          source=EvidenceSource(kind="turn", modality="typed", turn_ids=("t-1",), span=(0, 9)),
                          asked_text="toy question one", answer_text="toy answer one")


def note(id: str, on: date = DAY) -> NoteRecord:
    return NoteRecord(envelope=env(id, RecordKind.NOTE, on), topic="footing", text="toy note text one")


def plan(id: str, version: int = 1, on: date = DAY, minute: int = 0) -> PlanRecord:
    return PlanRecord(envelope=env(id, RecordKind.PLAN, on, minute, by="plan"), plan_kind=PlanKind.PROGRAMME_PLAN.value,
                      for_="programme", version=version, outline=({"drill": "one-leg stand"}, {"drill": "heel walk"}),
                      text="two blocks of four sittings")


def sitting(seq: int = 1, on: date = DAY, box: str = toy.SESSION) -> SittingRecord:
    key = f"{on.isoformat()}:{box}:{seq}"
    return SittingRecord(envelope=env(key, RecordKind.SITTING, on, by="sitting", actor=Actor.CODE.value, why=""),
                         box=box, seq=seq, line=SittingLine(plan="plan-1", version=1, unit="u1", attempt=1,
                                                            line="u1:l1"),
                         origin="chat", performed_on=on, recorded_on=on, opened_at=at(on, seq * 10))


def closed(record: SittingRecord, minute: int = 50, drills: int = 3) -> SittingRecord:
    return replace(record, status=SittingStatus.CLOSED, closed_at=at(record.performed_on, minute),
                   closed_by="toy:close", outcome=Outcome.DONE, record={"drills": drills, "felt": "steady"})


def kernel_values(on: date = DAY) -> Tuple[ValueRecord, ...]:
    """One value of each field kind a kernel attribute declares: a time, an integer, ids and a date."""
    return (value("val-1", AVAILABILITY, {"value": time(7, 30)}, on, key="window"),
            value("val-2", AVAILABILITY, {"value": 2}, on, 1, key="limit"),
            value("val-3", AVAILABILITY, {"value": ("monday", "thursday")}, on, 2, key="sittings"),
            value("val-4", PAUSES, {"start": date(2027, 3, 1), "practice": "none", "break_kind": "toy:travel",
                                    "span_kind": "pause"}, on, 3, key="brk-1", status=EntryStatus.OPEN.value))


class Meter:
    """The documents the store's reads are billed for (the store's `meter`)."""

    def __init__(self) -> None:
        self.reads = 0

    def __call__(self, documents: int) -> None:
        self.reads += documents

    def take(self) -> int:
        reads, self.reads = self.reads, 0
        return reads


class CoachingStoreKit:
    def __init__(self, kit_db: Any) -> None:
        self.db = kit_db(indexes=INDEXES_FILE, groups={PROJECTS: "development_projects",
                                                         CLIENT_DAYS: "development_coaching_client_days"})
        # The cloud gate makes a subcollection group's composites READY on the subcollection's first mapped use, and
        # the store reaches its subcollections through real references, which are not mapped: the kit names each one
        # once here, so `history`'s composite (§5.2.5) is READY whatever test runs first or alone.
        for sub in sorted(SUBCOLLECTION_GROUPS):
            self.db.collection(f"{PROJECTS}/{REC}/{sub}")
        self.meter = Meter()
        self.store = FirestoreCoachingStore(self.db, PROJECTS, CLIENT_DAYS, SCHEMA, meter=self.meter)

    def raw(self, sub: str, rec: str = REC) -> dict:
        """The raw documents of one subcollection of the project record (`coaching_current/<attr>/keys` too)."""
        return self.db.collection(f"{PROJECTS}/{rec}/{sub}").docs

    async def append(self, *records: Any, names: CommitNames = CommitNames(), user: str = USER,
                     slug: str = SLUG) -> Any:
        return await self.store.commit(user, slug, names, lambda reads: CommitWrites(records=tuple(records)))

    async def open(self, record: SittingRecord) -> Optional[SittingRecord]:
        return await self.store.sitting_conditional(USER, SLUG, record.envelope.id, None,
                                                    lambda stored, line: SittingChange(record))

    async def close(self, record: SittingRecord, minute: int = 50) -> Optional[SittingRecord]:
        return await self.store.sitting_conditional(
            USER, SLUG, record.envelope.id, SittingStatus.OPEN,
            lambda stored, line: SittingChange(closed(stored, minute)) if stored is not None else None)


@dataclass
class ThreeYears:
    """What the three-year fixture wrote: the client days it spans and the record counts."""

    first: date
    last: date
    values: int = 0
    evidence: int = 0
    sittings: int = 0
    skill_keys: List[str] = field(default_factory=list)


async def three_years(kit: CoachingStoreKit, batch: int = 60) -> ThreeYears:
    """About 12,000 values, 9,000 evidence and 2,000 sittings over three years of client days (§5.2.5), written by
    the store's commits and sitting calls in day order: every day eleven values (check results, the level, a skill
    label of 40 keys, check progress) and eight drills, and on six days of seven two sittings opened and closed; a pause opened and ended every two months (a list attribute past its 50 closed entries)."""
    first = date(2024, 3, 4)
    out = ThreeYears(first=first, last=first + timedelta(days=3 * 365 - 1))
    out.skill_keys = [f"drill-{i:02d}" for i in range(40)]
    pending: List[Any] = []
    vn = en = 0
    pause = 0
    for d in range(3 * 365):
        on = first + timedelta(days=d)
        for m in range(11):
            vn += 1
            if m < 4:
                pending.append(value(f"val-{vn}", "toy:check_result", {"result": "flat" if vn % 5 == 0 else "better"},
                                     on, m, by="toy:retest_check"))
            elif m < 7:
                pending.append(value(f"val-{vn}", "toy:skill_label", {"label": "steady"}, on, m,
                                     key=out.skill_keys[vn % 40], by="toy:retest_check"))
            elif m < 9:
                pending.append(value(f"val-{vn}", "toy:level", {"grade": vn % 7}, on, m, by="toy:retest_check",
                                     standing="tested"))
            else:
                pending.append(value(f"val-{vn}", CHECK_PROGRESS, {"value": "gained"}, on, m, by="check"))
        if d % 60 == 0:
            pause += 1
            vn += 1
            pending.append(value(f"val-{vn}", PAUSES, {"start": on, "practice": "none", "break_kind": "toy:travel",
                                                       "span_kind": "pause"}, on, 20, key=f"brk-{pause}",
                                 status=EntryStatus.OPEN.value, by="pause"))
        elif d % 60 == 10:
            vn += 1
            pending.append(value(f"val-{vn}", PAUSES, {"start": on - timedelta(days=10), "ended_on": on,
                                                       "practice": "none", "break_kind": "toy:travel",
                                                       "span_kind": "pause"}, on, 20, key=f"brk-{pause}",
                                 status=EntryStatus.ENDED.value, by="pause"))
        for m in range(8):
            en += 1
            pending.append(drill(f"ev-{en}", on, 30 + m, reps=m + 1))
        if len(pending) >= batch:
            await kit.append(*pending)
            pending = []
        if d % 7 != 6:
            for seq in (1, 2):
                opened = sitting(seq, on)
                await kit.open(opened)
                await kit.close(opened, 40 + seq)
                out.sittings += 1
    if pending:
        await kit.append(*pending)
    out.values, out.evidence = vn, en
    return out
