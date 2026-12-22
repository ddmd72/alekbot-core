"""The world of the write tool's and the sitting interface's tests (COACHING_PLATFORM_RFC §5.3.1, §5.3.2): the real
write service, sitting service and after-write dispatch over the store kit (`FirestoreCoachingStore` on `kit_db`), the
toy type registered alone, a clock that moves on by a minute a reading, and runs built as the kernel's hook 1 builds
them. Every value is invented; the toy's subject is balance drills."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional

from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.names import Modality, RecordKind
from src.domain.coaching.projection import DocName
from src.domain.coaching.records import PlanFinding, ProgrammeRoot, ValueRecord
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.run import CoachingRun
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching.write_call import WriteAnswer
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.sitting_service import SittingService
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, CoachingStoreKit, env
from tests.support.coaching_store_kit import value as kit_value

ZONE = "Europe/Berlin"
DAY = date(2027, 3, 8)
MORNING = datetime(2027, 3, 8, 8, 0, tzinfo=timezone.utc)     # 09:00 in Berlin, on DAY
REGISTRY = CoachingRegistry.build([TypeRegistration(toy.descriptor(), assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
ROOT = ProgrammeRoot(package=toy.PACKAGE, form_version=1, created_at=MORNING, start_on=DAY)
TURN_TEXT = "Toy answer one, toy detail at the end; Toy answer two came quickly."


class Clock:
    """Each reading a minute after the last, from `start`."""

    def __init__(self, start: datetime = MORNING) -> None:
        self.now = start

    def __call__(self) -> datetime:
        self.now += timedelta(minutes=1)
        return self.now

    def day(self, days: int) -> None:
        """Moves the clock on by whole days."""
        self.now += timedelta(days=days)


class FailingServices(toy.ToyServices):
    async def after_write(self, programme, kinds, written) -> None:
        raise RuntimeError("the mirror is down")


class World:
    def __init__(self, kit_db: Any, services: Optional[toy.ToyServices] = None) -> None:
        self.kit = CoachingStoreKit(kit_db)
        self.store = self.kit.store
        self.services = services or toy.ToyServices()
        self.clock = Clock()
        self.dispatch = AfterWriteDispatch({toy.PACKAGE: self.services})
        self.writes = CoachingWriteService(self.store, REGISTRY, self.dispatch.dispatch, clock=self.clock)

        async def replay(user_id: str, slug: str, package: str) -> None:
            await self.dispatch.replay(self.store, user_id, slug, package)

        self.sittings = SittingService(self.store, REGISTRY, replay, clock=self.clock)

    async def root(self) -> None:
        await self.store.create_root(USER, SLUG, ROOT)

    def run(self, turn: Optional[str] = "t-1", attempt: int = 1, text: str = TURN_TEXT, days: int = 0,
            modality: Modality = Modality.TYPED, asked: str = "How many on each side?") -> CoachingRun:
        """A run of the toy's project, `days` after DAY (the clock's day is the run's)."""
        return CoachingRun(user_id=USER, slug=SLUG, package=toy.PACKAGE, zone=ZONE,
                           now=MORNING + timedelta(days=days), origin="chat", modality=modality,
                           turn=TurnRef(turn, 1, 0, attempt) if turn else None, turn_text=text, asked_text=asked)

    async def write(self, step: Optional[str], *records: Mapping[str, Any], run: Optional[CoachingRun] = None,
                    **extra: Any) -> WriteAnswer:
        args: Dict[str, Any] = {"records": list(records), **extra}
        if step is not None:
            args["step"] = step
        return await self.writes.write(run or self.run(), args)

    def values(self) -> Dict[str, dict]:
        return dict(self.kit.raw("coaching_values"))

    def raw(self, sub: str) -> Dict[str, dict]:
        return dict(self.kit.raw(sub))

    async def current(self, attribute: str, key: Optional[str] = None) -> Optional[ValueRecord]:
        keyed = attribute == "toy:skill_label"
        read = await self.store.read_projection(USER, SLUG, (attribute,), keys={attribute: (key,)} if keyed else None)
        doc = read.docs.get(DocName(attribute, key) if keyed else DocName(attribute))
        return doc.value(key) if doc is not None else None


def item(op: str, why: str = "they said so in this turn", **fields: Any) -> Dict[str, Any]:
    """One write of a call; `for_` stands for `for`."""
    out: Dict[str, Any] = {"op": op, "why": why}
    for name, value in fields.items():
        out["for" if name == "for_" else "as" if name == "as_" else name] = value
    return out


def programme_item(for_: str = "toy:first_stand", **fields: Any) -> Dict[str, Any]:
    """A programme plan version for a frame value of the toy, one invented block."""
    return item("plan", kind="programme_plan", for_=for_, outline=[{"drill": "toy block one"}], **fields)


async def findings_in(world: World, *ids: str, plan: str = "plan-1", version: int = 1,
                      milestone: str = "first_plan") -> None:
    """What P15's checker leaves (§5.3.6): its findings, then the check's status `findings_in`, code's records written
    after the pending one; the clock moves past them, so later writes answer them."""
    for n, fid in enumerate(ids):
        landed = world.clock()      # a finding is written after its check opened, on that day or later
        stamped = replace(env(fid, RecordKind.PLAN_FINDING, by="plan_check", actor="code"), on=landed.date(), at=landed)
        finding = PlanFinding(envelope=stamped, plan=plan, version=version, milestone=milestone, part=f"toy part {n}",
                              criterion="toy criterion", text=f"toy finding {n}")
        await world.store.append_code_record(USER, SLUG, finding, key=fid)
    stamp = kit_value(f"val-c{version}{plan}", "plan_check", {"status": "findings_in", "plan": plan, "version": version,
                                                          "milestone": milestone}, by="plan_check")
    now = world.clock()             # after every record so far, so a second check's findings land after its pending
    await world.kit.append(replace(stamp, envelope=replace(stamp.envelope, on=now.date(), at=now)))


def lines(answer: WriteAnswer) -> List[str]:
    """The answer's item lines (its head line dropped)."""
    return answer.text.split("\n")[1:]


__all__ = ["DAY", "MORNING", "REGISTRY", "ROOT", "TURN_TEXT", "ZONE", "Clock", "FailingServices", "World", "findings_in",
           "item", "lines", "programme_item"]
