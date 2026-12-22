"""The world of the engine's tests (COACHING_PLATFORM_RFC §5.4; P13): the day tick, the day task, the reminders gate and
the status mirror over one `kit_db`: the coaching store kit (`FirestoreCoachingStore`), the real project store and the
real user store on the same database, the toy type registered alone (its ladder `day.ladder` (3, 9)), a settable
clock, a recording task dispatch and a recording notifier. Every value is invented; the toy's subject is balance
drills, and every text is a neutral "toy" string.

`USER`'s zone is Europe/Berlin; `DAY` is a Monday. The programme started `START` (three weeks before `DAY`), so the ladder's
silence can be counted back from `DAY`; the window opens at 07:30 local, so `MORNING` (09:00 local) is past it and
`EARLY` (06:00 local, after the 04:00 cut) is before it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.domain.agent import AgentStatus
from src.domain.coaching.names import AVAILABILITY, PAUSES, EntryStatus, RecordKind, RECORD_COLLECTIONS
from src.domain.coaching.records import ProgrammeRoot
from src.domain.coaching.registry import CoachingRegistry
from src.domain.notify_result import NotifyResult
from src.domain.project import Project, ProjectArchive, ProjectExecutionSetting
from src.domain.user import PerformanceTier, UserBotConfig, UserProfile
from src.services.coaching.contact_service import ContactService
from src.services.coaching.day_task import DayTask
from src.services.coaching.day_tick_task import DayTickTask
from src.services.coaching.engine_reader import EngineReader
from src.services.coaching.status_mirror import StatusMirror
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import PROJECTS, SLUG, USER, CoachingStoreKit, value
from tests.unit.coaching.write_world import REGISTRY

ZONE = "Europe/Berlin"
DAY = date(2027, 3, 8)                                          # a Monday
START = DAY - timedelta(days=21)
MORNING = datetime(2027, 3, 8, 8, 0, tzinfo=timezone.utc)       # 09:00 in Berlin
EARLY = datetime(2027, 3, 8, 5, 0, tzinfo=timezone.utc)         # 06:00 in Berlin: DAY, before the window
WINDOW = time(7, 30)
CHANNEL = "C0TOY01"
ACCOUNT = "acct-toy"
EMPTY = CoachingRegistry.build([])
DEADLINE = 600


class SetClock:
    """A clock that reads `now` until a test moves it."""

    def __init__(self, now: datetime = MORNING) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class RecordingDispatch:
    """The task queue's `enqueue_worker_task` (`Dispatch`): records each call; `fail` makes it raise."""

    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []
        self.fail = False

    async def enqueue_worker_task(self, task_type: str, payload: Dict[str, Any], delay_seconds: int = 0,
                                  deadline_seconds: Optional[int] = None,
                                  dedup_key: Optional[str] = None) -> Optional[str]:
        if self.fail:
            raise RuntimeError("toy queue down")
        self.calls.append({"task_type": task_type, "payload": payload, "deadline_seconds": deadline_seconds,
                           "dedup_key": dedup_key})
        return f"task-{len(self.calls)}"


class RecordingNotify:
    """The notifier's `notify`: records each call's arguments and answers `result`."""

    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []
        self.result = NotifyResult(delivered=True, agent_status=AgentStatus.SUCCESS, sent=True, turn_started=True)

    async def __call__(self, **kwargs: Any) -> NotifyResult:
        self.calls.append(kwargs)
        return self.result

    @property
    def lines(self) -> Tuple[str, ...]:
        """The event lines of the one call made."""
        [call] = self.calls
        return tuple(call["turn_event"].lines)


@dataclass
class Writes:
    """The Passport writer's calls (`passport_status_writer`): (user, slug, status)."""

    calls: List[Tuple[str, str, str]] = field(default_factory=list)

    async def __call__(self, user_id: str, slug: str, status: str) -> None:
        self.calls.append((user_id, slug, status))


class DayWorld:
    def __init__(self, kit_db: Any, registry: CoachingRegistry = REGISTRY,
                 services: Optional[toy.ToyServices] = None) -> None:
        self.kit = CoachingStoreKit(kit_db)
        self.db = self.kit.db
        self.store = self.kit.store
        self.registry = registry
        self.projects = FirestoreProjectStore(self.db, PROJECTS)
        env = SimpleNamespace(domain_users_collection="users", is_production=False)
        self.users = FirestoreUserRepository(self.db, env, FirestoreAccountRepository(self.db, "accounts"))
        self.clock = SetClock()
        self.dispatch = RecordingDispatch()
        self.notify = RecordingNotify()
        self.passport = Writes()
        self.services = services or toy.ToyServices()
        self.settled: List[Any] = []
        self.ensured: List[str] = []
        self.reader = EngineReader(self.store, registry, {toy.PACKAGE: self.services})
        self.mirror = StatusMirror(self.passport, self.store, registry)
        self.contacts = ContactService(self.store, clock=self.clock)
        self.tick = DayTickTask(self.users, self.projects, self.store, registry, self.dispatch, DEADLINE,
                                clock=self.clock)
        self.day_task = DayTask(self.users, self.projects, self.store, registry, self.reader, self._settle,
                                self.mirror, self.notify, self._ensure, clock=self.clock)

    async def _settle(self, run: Any) -> None:
        self.settled.append(run)

    async def _ensure(self, user_id: str) -> None:
        self.ensured.append(user_id)

    # -- the world's records

    async def user(self, user_id: str = USER, active: bool = True, account: Optional[str] = ACCOUNT) -> None:
        await self.users.create_user(UserProfile(user_id=user_id, email=f"{user_id}@example.com",
                                                 display_name="Toy", account_id=account,
                                                 config=UserBotConfig(timezone=ZONE)))
        if not active:
            await self.db.collection("users").document(user_id).update({"is_active": False})

    async def project(self, slug: str = SLUG, template: str = toy.PACKAGE, bound: Optional[str] = CHANNEL,
                      archived: bool = False, user_id: str = USER) -> None:
        await self.projects.create_project(Project(
            user_id=user_id, slug=slug, template=template, created_at=MORNING - timedelta(days=30),
            bound_channel=bound, provenance_key="toy-key-one",
            execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED),
            archived=ProjectArchive(outcome="closed", archived_at=MORNING) if archived else None))

    async def root(self, slug: str = SLUG, start_on: date = START, user_id: str = USER) -> None:
        await self.store.create_root(user_id, slug, ProgrammeRoot(package=toy.PACKAGE, form_version=1,
                                                                 created_at=MORNING, start_on=start_on))

    async def availability(self, slug: str = SLUG, on: date = START, user_id: str = USER, **parts: Any) -> None:
        """`availability` parts in force (`window=time(7, 30)`, `limit=1`, `daily_message="lighter"`, ...)."""
        records = [value(f"val-a{i}", AVAILABILITY, {"value": v}, on, i, key=k) for i, (k, v) in enumerate(parts.items())]
        await self.kit.append(*records, user=user_id, slug=slug)

    async def pause(self, start: date, key: str = "brk-1", slug: str = SLUG, practice: str = "none",
                    break_kind: str = "toy:travel", span_kind: str = "pause", **ends: date) -> None:
        """One `pauses` entry in force (`resumes_on=`, `ended_on=` dated ends)."""
        fields: Dict[str, Any] = {"start": start, "practice": practice, "contact": "unsaid", "break_kind": break_kind,
                                  "span_kind": span_kind, **ends}
        status = EntryStatus.ENDED.value if "ended_on" in ends else EntryStatus.OPEN.value
        await self.kit.append(value(f"val-{key}", PAUSES, fields, start, 30, key=key, by="pause", status=status),
                              slug=slug)

    async def contact(self, on: date, origin: str = "chat", slug: str = SLUG) -> None:
        await self.contacts.record(USER, slug, on, origin)

    async def programme(self, slug: str = SLUG, **parts: Any) -> None:
        """A running toy programme of `USER`: the user, the bound project, its root and a window (plus `parts`)."""
        if await self.users.get_user(USER) is None:
            await self.user()
        await self.project(slug)
        await self.root(slug)
        await self.availability(slug, window=WINDOW, **parts)

    # -- reading back

    def claim(self, on: date = DAY, slug: str = SLUG) -> Optional[Dict[str, Any]]:
        return self.kit.raw(RECORD_COLLECTIONS[RecordKind.DAY_CLAIM], f"{USER}:{slug}").get(on.isoformat())

    def counted(self, on: date = DAY) -> List[str]:
        doc = self.db.collection("eval_coaching_client_days").docs.get(f"{USER}:{on.isoformat()}")
        return list((doc or {}).get("sent", []))

    def contacts_in(self, slug: str = SLUG) -> Dict[str, dict]:
        return dict(self.kit.raw(RECORD_COLLECTIONS[RecordKind.CONTACT_IN], f"{USER}:{slug}"))

    def payload(self, on: date = DAY, slug: str = SLUG) -> Dict[str, Any]:
        return {"task_type": "coaching_day", "user_id": USER, "account_id": ACCOUNT, "slug": slug,
                "day": on.isoformat()}

    async def claimed(self, on: date = DAY, slug: str = SLUG) -> None:
        """The tick's claim of `on`, made as the tick makes it."""
        assert await self.store.claim_day(USER, slug, on, self.clock(), task=f"coaching_day:{USER}:{slug}:{on}")

    async def run_day(self, on: date = DAY, slug: str = SLUG) -> Tuple[Dict[str, Any], int]:
        """Claims `on` (as the tick does) and runs the day task for it, the clock on that day's morning."""
        self.clock.now = MORNING + timedelta(days=(on - DAY).days)
        await self.claimed(on, slug)
        return await self.day_task(self.payload(on, slug), {})


__all__ = ["ACCOUNT", "CHANNEL", "DAY", "DEADLINE", "DayWorld", "EARLY", "EMPTY", "MORNING", "START", "WINDOW",
           "ZONE"]
