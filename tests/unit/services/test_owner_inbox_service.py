"""OwnerInboxService (VOICE_NOTES_RFC §9.3-§9.5, §7.3) over the real owner inbox store on the evaluating fake
(`tests/support/owner_inbox_store.py`), the real Cloud Tasks queue adapter over a recording client that refuses a used
name (`tests/support/recording_task_queue.py`) and a scripted item type. Assertions are on what the store holds, what
the queue was asked to create, and what the type was handed (its own record of the work it did)."""
from dataclasses import replace
from datetime import datetime, time, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

import pytest

from src.domain.billing import BillingAccount
from src.domain.owner_inbox import (
    MAX_ATTEMPTS,
    RUN_LOCK_FOR,
    STUCK_AFTER,
    HandOutcome,
    InboxRunContext,
    InboxRunSummary,
    InboxStep,
    OwnerInboxItem,
    OwnerInboxState,
    PrepareDiscard,
    ReceiveOutcome,
    RetryOutcome,
    item_id_for,
)
from src.domain.owner_inbox_policy import (
    InboxInvariants,
    InboxSchedule,
    InboxSettings,
    InboxTypePolicy,
    Provenance,
)
from src.domain.user import UserBotConfig, UserProfile
from src.ports.owner_inbox_item_type_port import InboxItemTypePort
from src.services.owner_inbox_service import OwnerInboxService
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from tests.support.clock_instants import BERLIN
from tests.support.owner_inbox_store import owner_inbox_store
from tests.support.recording_task_queue import make_task_queue

UTC = timezone.utc
NOON = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)          # 12:00 in Berlin (winter)
NIGHT = datetime(2026, 12, 1, 22, 30, tzinfo=UTC)        # 23:30 in Berlin, inside the default quiet hours
MORNING_RUN = time(8, 30)
VOICE = "voice_note"
MEMORY = "memory_submission"
NOTE_TEXT = "Ask Clara about the Coimbra weekend"
RAW = {"blob": "owner-inbox/u1/voice_note/n1.vnote"}


class Accounts:
    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        return BillingAccount(account_id=account_id, iam_policy={"u1": "owner"}) if account_id == "a1" else None


class Users:
    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return UserProfile(user_id=user_id, account_id="a1", config=UserBotConfig(timezone=BERLIN))


class ScriptedType(InboxItemTypePort):
    """A type whose steps answer as scripted, and which records what it was handed and what it made."""

    def __init__(self, type_id: str, settings: InboxSettings) -> None:
        self._type_id = type_id
        self._policy = InboxTypePolicy(settings=settings, invariants=InboxInvariants(provenance=Provenance.OWNER_DEVICE, wakes_bot=True))
        self.prepare_fails = 0
        self.prepare_empty = False
        self.process_fails = 0
        self.processed: List[List[OwnerInboxItem]] = []
        self.contexts: List[InboxRunContext] = []
        self.finals: List[str] = []

    @property
    def type_id(self) -> str:
        return self._type_id

    @property
    def policy(self) -> InboxTypePolicy:
        return self._policy

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], PrepareDiscard]:
        if self.prepare_fails:
            self.prepare_fails -= 1
            raise RuntimeError("transcription unavailable")
        if self.prepare_empty:
            return PrepareDiscard(reason="empty")
        return {"text": NOTE_TEXT}

    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        self.processed.append(list(items))
        self.contexts.append(context)
        if self.process_fails:
            self.process_fails -= 1
            raise RuntimeError("model unavailable")
        return HandOutcome.handed({item.item_id: f"keep:{item.source_id}" for item in items})

    async def render(self, item: OwnerInboxItem) -> List[str]:
        return [str(item.payload.get("text", ""))]

    async def on_final(self, item: OwnerInboxItem) -> None:
        self.finals.append(item.source_id)


DAILY = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(MORNING_RUN,))
IMMEDIATE = InboxSettings(schedule=InboxSchedule.IMMEDIATE)


class Settings:
    """The settings port: each type's built-in unless a test sets a user's resolved value."""

    def __init__(self, types: Dict[str, InboxItemTypePort]) -> None:
        self.types = types
        self.overrides: Dict[str, InboxSettings] = {}

    async def resolve(self, user_id: str, type_id: str) -> InboxSettings:
        return self.overrides.get(type_id, self.types[type_id].policy.settings)


class FlakyQueue:
    """The real queue, refusing its first `fails` enqueues."""

    def __init__(self, queue, fails: int) -> None:
        self.queue, self.fails = queue, fails

    async def enqueue_worker_task(self, *args, **kwargs):
        if self.fails:
            self.fails -= 1
            raise RuntimeError("Cloud Tasks unavailable")
        return await self.queue.enqueue_worker_task(*args, **kwargs)


class World:
    def __init__(self, now: datetime = NOON, queue_fails: int = 0) -> None:
        self.inbox = owner_inbox_store()
        self.queue, self.tasks = make_task_queue()
        self.voice = ScriptedType(VOICE, DAILY)
        self.memory = ScriptedType(MEMORY, IMMEDIATE)
        types: Dict[str, InboxItemTypePort] = {VOICE: self.voice, MEMORY: self.memory}
        self.settings = Settings(types)
        self.now = now
        self.svc = OwnerInboxService(store=self.inbox.repo, types=types,
                                     task_queue=FlakyQueue(self.queue, queue_fails) if queue_fails else self.queue,
                                     settings=self.settings, owner_zones=OwnerTimezoneResolver(Accounts(), Users()),
                                     clock=lambda: self.now)

    def worker_tasks(self, task_type: Optional[str] = None) -> List[Dict[str, Any]]:
        return [body for kind, body in self.tasks.worker_tasks() if task_type is None or kind == task_type]

    async def item(self, source: str = "n1", type_id: str = VOICE) -> OwnerInboxItem:
        found = await self.inbox.repo.get(item_id_for("u1", type_id, source))
        assert found is not None
        return found

    async def received(self, source: str = "n1", type_id: str = VOICE, body_hash: str = "h1") -> ReceiveOutcome:
        return await self.svc.receive(type_id, "u1", "a1", source, RAW, self.now - timedelta(minutes=5), body_hash)

    async def pending(self, source: str = "n1", type_id: str = VOICE) -> OwnerInboxItem:
        await self.received(source, type_id)
        after = await self.svc.prepare(item_id_for("u1", type_id, source))
        assert after is not None and after.state is OwnerInboxState.PENDING
        return after


def scheduled_in(world: World, task_type: str) -> List[float]:
    """The delay of each created task of `task_type` against the adapter's wall clock at creation (seconds)."""
    delays = []
    for request in world.tasks.create_task_requests:
        task = request["task"]
        if task_type in task.get("name", "") and "schedule_time" in task:
            delays.append(task["schedule_time"].ToDatetime(tzinfo=UTC).timestamp())
    return delays


# ------------------------------------------------------------------------------------------------ receive

async def test_receive_stores_the_item_and_its_schedule_and_enqueues_prepare():
    world = World()

    assert await world.received() is ReceiveOutcome.CREATED

    item = await world.item()
    assert item.state is OwnerInboxState.RECEIVED and item.payload == RAW and item.received_at == NOON
    assert (await world.inbox.repo.schedule("u1", VOICE)).created_at == NOON
    assert world.worker_tasks() == [{"task_type": "owner_inbox_prepare", "user_id": "u1", "item_id": item.item_id}]
    [request] = world.tasks.create_task_requests
    assert request["task"]["dispatch_deadline"].seconds == 1800


async def test_a_duplicate_upload_writes_nothing_and_makes_no_second_task_and_a_conflict_is_refused():
    world = World()
    await world.received()

    assert await world.received() is ReceiveOutcome.DUPLICATE
    assert await world.received(body_hash="h2") is ReceiveOutcome.CONFLICT

    assert len(world.inbox.items) == 1 and len(world.worker_tasks("owner_inbox_prepare")) == 1


async def test_a_failed_prepare_enqueue_raises_and_the_retried_upload_enqueues_it():
    world = World(queue_fails=1)

    with pytest.raises(RuntimeError):
        await world.received()
    assert (await world.item()).state is OwnerInboxState.RECEIVED and world.worker_tasks() == []

    assert await world.received() is ReceiveOutcome.DUPLICATE
    assert [t["task_type"] for t in world.worker_tasks()] == ["owner_inbox_prepare"]


async def test_receive_refuses_an_unregistered_type():
    with pytest.raises(ValueError):
        await World().svc.receive("bank_transaction", "u1", "a1", "t1", {}, NOON, "h1")


# ------------------------------------------------------------------------------------------------ prepare

async def test_prepare_makes_the_item_pending_and_a_daily_type_waits_for_its_schedule():
    world = World()

    pending = await world.pending()

    assert pending.payload == {"text": NOTE_TEXT} and pending.state_at == NOON
    assert world.worker_tasks("owner_inbox_process") == []
    assert await world.svc.prepare(pending.item_id) == pending          # not `received` any more: nothing done


async def test_an_immediate_type_is_processed_at_once_by_day_and_after_the_quiet_hours_by_night():
    day, night = World(now=NOON), World(now=NIGHT)

    await day.pending("s1", MEMORY)
    before = datetime.now(UTC)
    await night.pending("s1", MEMORY)

    assert day.worker_tasks("owner_inbox_process") == [
        {"task_type": "owner_inbox_process", "user_id": "u1", "type_id": MEMORY}]
    assert scheduled_in(day, "owner_inbox_process") == []                # no delay
    [at] = scheduled_in(night, "owner_inbox_process")
    wait = timedelta(hours=8, minutes=30).total_seconds()                # 23:30 -> 08:00 Berlin
    assert before.timestamp() + wait - 2 <= at <= datetime.now(UTC).timestamp() + wait + 2


async def test_failed_prepares_count_attempts_and_the_cap_sets_failed():
    world = World()
    world.voice.prepare_fails = MAX_ATTEMPTS
    await world.received()
    item_id = item_id_for("u1", VOICE, "n1")

    for _ in range(MAX_ATTEMPTS):
        await world.svc.prepare(item_id)

    item = await world.item()
    assert item.state is OwnerInboxState.FAILED and item.failed_step is InboxStep.PREPARE
    assert item.attempts == MAX_ATTEMPTS and item.error == "prepare: RuntimeError"


async def test_a_type_that_discards_at_prepare_ends_the_item_discarded_and_final():
    world = World()
    world.voice.prepare_empty = True
    await world.received()

    after = await world.svc.prepare(item_id_for("u1", VOICE, "n1"))

    assert after.state is OwnerInboxState.DISCARDED and world.voice.processed == []
    assert after.purge_after == NOON + timedelta(days=30) and world.voice.finals == ["n1"]


# ------------------------------------------------------------------------------------------------ run

async def test_a_run_under_a_held_lock_processes_nothing_and_a_dead_runs_lock_is_retaken():
    world = World()
    await world.pending()
    await world.inbox.repo.take_run_lock("u1", VOICE, "other", NOON, NOON + RUN_LOCK_FOR)

    held = await world.svc.run("u1", [VOICE])

    assert held.locked == (VOICE,) and held.handed == () and world.voice.processed == []
    assert (await world.item()).state is OwnerInboxState.PENDING
    world.now = NOON + RUN_LOCK_FOR + timedelta(seconds=1)
    assert [i.source_id for i in (await world.svc.run("u1", [VOICE])).handed] == ["n1"]


class CountingType(ScriptedType):
    """Hands item by item: reports its progress through the context after each one and leaves out the sources in
    `leave_out`; keeps the stored schedule state it saw after each report."""

    def __init__(self, world: "World") -> None:
        super().__init__(VOICE, DAILY)
        self.world = world
        self.leave_out: List[str] = []
        self.seen: List[Tuple[Optional[int], Optional[int]]] = []

    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        await context.progress(0, len(items))
        for done in range(1, len(items) + 1):
            await context.progress(done, len(items))
            state = await self.world.inbox.repo.schedule("u1", VOICE)
            self.seen.append((state.run_done, state.run_total))
        return HandOutcome.handed({i.item_id: f"keep:{i.source_id}" for i in items if i.source_id not in self.leave_out})


def rebuilt(world: World, *, voice: Optional[ScriptedType] = None, queue: Any = None) -> World:
    """The world's service built again over the same stores, with another voice type or task queue."""
    if voice is not None:
        world.voice = voice
    types: Dict[str, InboxItemTypePort] = {VOICE: world.voice, MEMORY: world.memory}
    world.settings = Settings(types)
    world.svc = OwnerInboxService(store=world.inbox.repo, types=types, task_queue=queue or world.queue,
                                  settings=world.settings, owner_zones=OwnerTimezoneResolver(Accounts(), Users()),
                                  clock=lambda: world.now)
    return world


def counting_world() -> Tuple[World, CountingType]:
    world = World()
    counting = CountingType(world)
    return rebuilt(world, voice=counting), counting


async def test_process_now_records_the_request_and_the_run_that_takes_the_lock_clears_it():
    world = World()
    await world.pending()

    assert await world.svc.process_now("u1", VOICE) is True
    asked = await world.inbox.repo.schedule("u1", VOICE)
    world.now = NOON + timedelta(seconds=40)
    await world.svc.run("u1", [VOICE])
    after = await world.inbox.repo.schedule("u1", VOICE)

    assert asked.requested_at == NOON and len(world.worker_tasks("owner_inbox_process")) == 1
    assert after.requested_at is None and after.lock_until is None


async def test_a_process_now_whose_task_was_not_enqueued_records_no_request():
    world = World()
    await world.pending()
    rebuilt(world, queue=FlakyQueue(world.queue, 1))     # the prepare went through; the run's enqueue fails

    assert await world.svc.process_now("u1", VOICE) is False
    assert (await world.inbox.repo.schedule("u1", VOICE)).requested_at is None


async def test_a_run_with_items_records_what_it_handed_and_left_and_a_run_with_nothing_keeps_that_result():
    world, counting = counting_world()
    for source in ("n1", "n2", "n3"):
        await world.pending(source)
    counting.leave_out = ["n2"]
    world.now = NOON + timedelta(minutes=1)

    await world.svc.run("u1", [VOICE])
    first = await world.inbox.repo.schedule("u1", VOICE)
    world.now = NOON + timedelta(minutes=30)
    counting.leave_out = ["n2"]
    await world.svc.run("u1", [VOICE])                         # n2 is still pending, left out again
    second = await world.inbox.repo.schedule("u1", VOICE)
    world.inbox.items.clear()                                  # nothing pending any more
    world.now = NOON + timedelta(hours=2)
    await world.svc.run("u1", [VOICE])
    third = await world.inbox.repo.schedule("u1", VOICE)

    assert first.last_result == InboxRunSummary(finished_at=NOON + timedelta(minutes=1), handed=2, not_read=0, left=1)
    assert second.last_result == InboxRunSummary(finished_at=NOON + timedelta(minutes=30), handed=0, not_read=0,
                                                 left=1)
    assert third.last_result == second.last_result and third.last_run_at == NOON + timedelta(hours=2)


async def test_a_types_progress_is_stored_while_it_runs():
    world, counting = counting_world()
    for source in ("n1", "n2"):
        await world.pending(source)

    await world.svc.run("u1", [VOICE])

    assert counting.seen == [(1, 2), (2, 2)]


async def test_a_failed_progress_write_is_logged_and_never_fails_the_run(monkeypatch, caplog):
    world, counting = counting_world()
    await world.pending()

    async def down(*args, **kwargs):
        raise RuntimeError("Firestore unavailable")

    monkeypatch.setattr(world.inbox.repo, "run_progress", down)
    result = await world.svc.run("u1", [VOICE])

    assert [i.source_id for i in result.handed] == ["n1"]
    assert "run progress 0/1 not stored: RuntimeError" in caplog.text


async def test_a_hand_over_that_raised_records_nothing_handed_and_every_item_left():
    world = World()
    for source in ("n1", "n2"):
        await world.pending(source)
    world.voice.process_fails = 1

    result = await world.svc.run("u1", [VOICE])

    state = await world.inbox.repo.schedule("u1", VOICE)
    assert result.not_started == (VOICE,) and state.failed_runs == 1
    assert state.last_result == InboxRunSummary(finished_at=NOON, handed=0, not_read=0, left=2)


async def test_a_run_that_raises_after_handing_some_still_records_what_it_handed(monkeypatch):
    world = World()
    for source in ("n1", "n2", "n3"):
        await world.pending(source)
    apply = world.inbox.repo.apply
    calls = []

    async def second_write_fails(transition):
        calls.append(transition.item_id)
        if len(calls) == 2:
            raise RuntimeError("Firestore unavailable")
        return await apply(transition)

    monkeypatch.setattr(world.inbox.repo, "apply", second_write_fails)
    with pytest.raises(RuntimeError):
        await world.svc.run("u1", [VOICE])

    state = await world.inbox.repo.schedule("u1", VOICE)
    assert state.last_result == InboxRunSummary(finished_at=NOON, handed=1, not_read=0, left=2)
    assert state.lock_until is None and state.failed_runs == 1


async def test_retry_of_a_failed_prepare_enqueues_the_prepare_again():
    world = World()
    world.voice.prepare_fails = MAX_ATTEMPTS
    await world.received()
    item_id = item_id_for("u1", VOICE, "n1")
    for _ in range(MAX_ATTEMPTS):
        await world.svc.prepare(item_id)
    world.now = NOON + timedelta(minutes=10)

    outcome = await world.svc.retry(item_id, user_id="u1")

    assert outcome is RetryOutcome.RETRIED and (await world.item()).state is OwnerInboxState.RECEIVED
    assert len(world.worker_tasks("owner_inbox_prepare")) == 2
    assert (await world.svc.prepare(item_id)).state is OwnerInboxState.PENDING


# ------------------------------------------------------------------------------------------------ tick

async def test_the_tick_stores_the_next_due_and_enqueues_a_due_run_once():
    world = World()
    await world.pending()
    next_morning = datetime(2026, 12, 2, 7, 30, tzinfo=UTC)              # 08:30 Berlin

    early = await world.svc.tick(NOON)
    assert early.runs == 0 and (await world.inbox.repo.schedule("u1", VOICE)).due_at == next_morning

    due = await world.svc.tick(next_morning)
    again = await world.svc.tick(next_morning + timedelta(minutes=5))

    assert due.runs == 1 and again.runs == 1                                # asked twice, one task (named by due_at)
    assert world.worker_tasks("owner_inbox_process") == [
        {"task_type": "owner_inbox_process", "user_id": "u1", "type_id": VOICE}]
    world.now = next_morning + timedelta(minutes=5)
    await world.svc.run("u1", [VOICE])
    await world.svc.tick(world.now)
    assert (await world.inbox.repo.schedule("u1", VOICE)).due_at == next_morning + timedelta(days=1)


async def test_the_tick_reads_settings_fresh_and_a_broken_group_falls_back_to_the_built_in():
    world = World()
    await world.pending()
    world.settings.overrides[VOICE] = replace(DAILY, run_times=(time(20, 0),))
    await world.svc.tick(NOON)
    evening = (await world.inbox.repo.schedule("u1", VOICE)).due_at

    world.settings.overrides[VOICE] = InboxSettings(schedule=InboxSchedule.INTERVAL, run_times=(time(20, 0),))
    await world.svc.tick(NOON)
    fallback = (await world.inbox.repo.schedule("u1", VOICE)).due_at

    assert evening == datetime(2026, 12, 1, 19, 0, tzinfo=UTC)
    assert fallback == datetime(2026, 12, 2, 7, 30, tzinfo=UTC)              # the built-in daily 08:30


async def test_the_tick_keeps_a_daily_time_the_owner_chose_inside_the_quiet_hours_and_runs_it_then():
    world = World()
    await world.pending()
    world.settings.overrides[VOICE] = replace(DAILY, run_times=(time(23, 30),))       # inside the default 23:00-08:00
    late = datetime(2026, 12, 1, 22, 30, tzinfo=UTC)                                    # 23:30 Berlin

    await world.svc.tick(NOON)
    stored = (await world.inbox.repo.schedule("u1", VOICE)).due_at
    due = await world.svc.tick(late)

    assert stored == late
    assert due.runs == 1 and world.worker_tasks("owner_inbox_process") == [
        {"task_type": "owner_inbox_process", "user_id": "u1", "type_id": VOICE}]


async def test_the_tick_reenqueues_stuck_received_items_and_leaves_a_daily_types_pending_one_to_its_run():
    world = World()
    await world.received("n1")
    await world.pending("n2")
    tasks_before = len(world.worker_tasks())

    report = await world.svc.tick(NOON + STUCK_AFTER + timedelta(seconds=1))

    assert report.requeued == 1 and report.runs == 0
    assert world.worker_tasks()[tasks_before:] == []                     # the prepare of n1 is still queued (one name)
    assert (await world.item("n2")).state is OwnerInboxState.PENDING


async def test_the_tick_reenqueues_a_stuck_pending_item_of_an_immediate_type_outside_the_quiet_hours():
    world = World()
    await world.pending("s1", MEMORY)
    tasks_before = len(world.worker_tasks("owner_inbox_process"))

    quiet = await world.svc.tick(NIGHT)                                       # 23:30 Berlin: waits
    day = await world.svc.tick(NIGHT + timedelta(hours=10))                   # 09:30 Berlin

    assert quiet.requeued == 0 and day.requeued == 1
    assert len(world.worker_tasks("owner_inbox_process")) == tasks_before + 1


class NotingType(ScriptedType):
    """Hands every item and gives a read note to the sources in `notes`."""

    def __init__(self, notes: Dict[str, str]) -> None:
        super().__init__(VOICE, DAILY)
        self.notes = notes

    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        return HandOutcome.handed({i.item_id: f"keep:{i.source_id}" for i in items},
                                  {i.item_id: self.notes[i.source_id] for i in items if i.source_id in self.notes})


async def test_a_handed_item_keeps_its_read_note_and_the_runs_result_counts_the_noted_ones_as_not_read():
    world = rebuilt(World(), voice=NotingType({"n1": "letter_refused", "n3": "encrypted"}))
    for source in ("n1", "n2", "n3"):
        await world.pending(source)

    await world.svc.run("u1", [VOICE])

    notes = {s: (await world.inbox.repo.get(item_id_for("u1", VOICE, s))).read_note for s in ("n1", "n2", "n3")}
    assert notes == {"n1": "letter_refused", "n2": None, "n3": "encrypted"}
    state = await world.inbox.repo.schedule("u1", VOICE)
    assert state.last_result == InboxRunSummary(finished_at=NOON, handed=3, not_read=2, left=0)
