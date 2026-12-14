"""OwnerInboxService (VOICE_NOTES_RFC §9.3-§9.5, §7.3) over the real owner inbox store on the evaluating fake
(`tests/support/owner_inbox_store.py`), the real Cloud Tasks queue adapter over a recording client that refuses a used
name (`tests/support/recording_task_queue.py`) and a scripted item type. Assertions are on what the store holds, what
the queue was asked to create, and what the type was handed (its own record of the work it did)."""
from dataclasses import replace
from datetime import datetime, time, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Union

import pytest

from src.domain.billing import BillingAccount
from src.domain.owner_inbox import (
    MAX_ATTEMPTS,
    RUN_LOCK_FOR,
    STUCK_AFTER,
    InboxRunContext,
    InboxStep,
    OwnerInboxItem,
    OwnerInboxState,
    ReceiveOutcome,
    item_id_for,
)
from src.domain.owner_inbox_policy import (
    ChatDetail,
    InboxExecution,
    InboxInvariants,
    InboxOption,
    InboxSchedule,
    InboxSettings,
    InboxTypePolicy,
    OptionEffect,
)
from src.domain.owner_inbox_proposal import DecisionKind, InboxDecision, InboxProposal, InboxSurface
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

    def __init__(self, type_id: str, settings: InboxSettings, execution: InboxExecution,
                 options=(InboxOption("accept", OptionEffect.ACCEPT), InboxOption("defer", OptionEffect.DEFER),
                          InboxOption("discard", OptionEffect.DISCARD))) -> None:
        self._type_id = type_id
        self._policy = InboxTypePolicy(settings=settings, invariants=InboxInvariants(
            chat_detail=ChatDetail.FULL, execution=execution, options=tuple(options)))
        self.offered = tuple(o.name for o in options[:2])
        self.prepare_fails = 0
        self.prepare_empty = False
        self.process_fails = 0
        self.skip: set = set()
        self.decide_itself: set = set()
        self.execute_fails = 0
        self.processed: List[List[OwnerInboxItem]] = []
        self.contexts: List[InboxRunContext] = []
        self.executed: List[List[str]] = []
        self.finals: List[str] = []

    @property
    def type_id(self) -> str:
        return self._type_id

    @property
    def policy(self) -> InboxTypePolicy:
        return self._policy

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], InboxDecision]:
        if self.prepare_fails:
            self.prepare_fails -= 1
            raise RuntimeError("transcription unavailable")
        if self.prepare_empty:
            return InboxDecision(option="discard", surface=InboxSurface.TYPE, at=item.received_at, reason="empty")
        return {"text": NOTE_TEXT}

    async def process(self, items: Sequence[OwnerInboxItem],
                      context: InboxRunContext) -> Mapping[str, Union[InboxProposal, InboxDecision]]:
        self.processed.append(list(items))
        self.contexts.append(context)
        if self.process_fails:
            self.process_fails -= 1
            raise RuntimeError("model unavailable")
        answers: Dict[str, Union[InboxProposal, InboxDecision]] = {}
        for item in items:
            if item.source_id in self.skip:
                continue
            if item.source_id in self.decide_itself:
                answers[item.item_id] = InboxDecision(option="merged", surface=InboxSurface.TYPE, at=context.now,
                                                      reason="merged into another")
            else:
                answers[item.item_id] = InboxProposal(summary="A note to keep", action="keep",
                                                      action_line=f"Keep: {len(item.corrections)} corrections",
                                                      options=self.offered)
        return answers

    async def render(self, item: OwnerInboxItem) -> List[str]:
        return [str(item.payload.get("text", ""))]

    async def execute(self, items: Sequence[OwnerInboxItem], decision: InboxDecision) -> Mapping[str, Optional[str]]:
        if self.execute_fails:
            self.execute_fails -= 1
            raise RuntimeError("workspace unavailable")
        self.executed.append([i.source_id for i in items])
        return {i.item_id: f"keep:{i.source_id}" for i in items}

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
        self.voice = ScriptedType(VOICE, DAILY, InboxExecution.immediate())
        self.memory = ScriptedType(MEMORY, IMMEDIATE, InboxExecution.batched(timedelta(hours=1)),
                                   options=(InboxOption("true", OptionEffect.ACCEPT),
                                            InboxOption("not_true", OptionEffect.DISCARD)))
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

    async def proposed(self, source: str = "n1", type_id: str = VOICE) -> OwnerInboxItem:
        await self.pending(source, type_id)
        await self.svc.run("u1", [type_id], [item_id_for("u1", type_id, source)])
        found = await self.item(source, type_id)
        assert found.state is OwnerInboxState.PROPOSED
        return found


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
        {"task_type": "owner_inbox_process", "user_id": "u1", "type_id": MEMORY, "item_ids": []}]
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


async def test_a_type_that_decides_at_prepare_ends_the_item_discarded_and_final():
    world = World()
    world.voice.prepare_empty = True
    await world.received()

    after = await world.svc.prepare(item_id_for("u1", VOICE, "n1"))

    assert after.state is OwnerInboxState.DISCARDED and after.decision.surface is InboxSurface.TYPE
    assert after.purge_after == NOON + timedelta(days=30) and world.voice.finals == ["n1"]


# ------------------------------------------------------------------------------------------------ run

async def test_a_run_stores_proposals_decisions_and_attempts_and_returns_the_proposed_items():
    world = World()
    for source in ("n1", "n2", "n3"):
        await world.pending(source)
    world.voice.decide_itself = {"n2"}
    world.voice.skip = {"n3"}

    result = await world.svc.run("u1", [VOICE])

    assert [i.source_id for i in result.proposed] == ["n1"] and [i.source_id for i in result.decided] == ["n2"]
    assert result.locked == () and result.errors == ()
    first, second, third = await world.item("n1"), await world.item("n2"), await world.item("n3")
    assert first.state is OwnerInboxState.PROPOSED and first.revision == 1 and first.proposed_at == NOON
    assert second.state is OwnerInboxState.DISCARDED and second.decision.option == "merged"
    assert third.state is OwnerInboxState.PENDING and third.attempts == 1 and third.error == "process: no proposal"
    assert world.voice.contexts[0].zone == BERLIN and world.voice.contexts[0].account_id == "a1"
    schedule = await world.inbox.repo.schedule("u1", VOICE)
    assert schedule.last_run_at == NOON and schedule.run_id is None


async def test_a_run_whose_process_raises_counts_attempts_and_does_not_advance_the_schedule():
    world = World()
    await world.pending()
    world.voice.process_fails = MAX_ATTEMPTS

    for _ in range(MAX_ATTEMPTS - 1):
        assert (await world.svc.run("u1", [VOICE])).errors == (VOICE,)
    last = await world.svc.run("u1", [VOICE])

    assert [i.state for i in last.failed] == [OwnerInboxState.FAILED]
    item = await world.item()
    assert item.failed_step is InboxStep.PROCESS and item.attempts == MAX_ATTEMPTS
    assert (await world.inbox.repo.schedule("u1", VOICE)).last_run_at is None


async def test_a_run_under_a_held_lock_processes_nothing_and_a_dead_runs_lock_is_retaken():
    world = World()
    await world.pending()
    await world.inbox.repo.take_run_lock("u1", VOICE, "other", NOON, NOON + RUN_LOCK_FOR)

    held = await world.svc.run("u1", [VOICE])

    assert held.locked == (VOICE,) and held.proposed == () and world.voice.processed == []
    assert (await world.item()).state is OwnerInboxState.PENDING
    world.now = NOON + RUN_LOCK_FOR + timedelta(seconds=1)
    assert [i.source_id for i in (await world.svc.run("u1", [VOICE])).proposed] == ["n1"]


async def test_a_run_refuses_a_proposal_offering_an_option_the_type_does_not_have():
    world = World()
    await world.pending()

    async def odd_process(items, context):
        return {i.item_id: InboxProposal(action="keep", options=("accept", "teleport")) for i in items}

    world.voice.process = odd_process

    result = await world.svc.run("u1", [VOICE])

    assert result.proposed == () and (await world.item()).error == "process: an option the type does not offer"


# ------------------------------------------------------------------------------------------------ decide

async def test_accepting_an_immediate_type_executes_at_once_and_ends_done():
    world = World()
    item = await world.proposed()

    outcome = await world.svc.decide(item.item_id, 1, "accept", InboxSurface.CHAT, user_id="u1")

    assert outcome.kind is DecisionKind.APPLIED and outcome.state is OwnerInboxState.DONE
    stored = await world.item()
    assert stored.effect_ref == "keep:n1" and stored.decision.surface is InboxSurface.CHAT
    assert world.voice.executed == [["n1"]] and world.voice.finals == ["n1"]


async def test_a_press_on_an_old_revision_or_a_decided_item_is_stale():
    world = World()
    item = await world.proposed()

    assert (await world.svc.decide(item.item_id, 0, "accept", InboxSurface.CHAT, user_id="u1")).kind is DecisionKind.STALE
    await world.svc.decide(item.item_id, 1, "accept", InboxSurface.CABINET, user_id="u1")
    second = await world.svc.decide(item.item_id, 1, "defer", InboxSurface.CHAT, user_id="u1")

    assert second.kind is DecisionKind.STALE and second.state is OwnerInboxState.DONE
    assert world.voice.executed == [["n1"]]


@pytest.mark.parametrize("item_id, option, user, reason", [
    ("missing", "accept", "u1", "no such item"),
    (None, "accept", "u2", "another user's item"),
    (None, "teleport", "u1", "an option the type does not offer"),
])
async def test_a_decision_that_can_never_apply_is_refused(item_id, option, user, reason):
    world = World()
    item = await world.proposed()

    outcome = await world.svc.decide(item_id or item.item_id, 1, option, InboxSurface.CHAT, user_id=user)

    assert outcome.kind is DecisionKind.REFUSED and outcome.reason == reason
    assert (await world.item()).state is OwnerInboxState.PROPOSED


async def test_defer_moves_to_the_cabinet_where_the_item_stays_decidable():
    world = World()
    item = await world.proposed()

    first = await world.svc.decide(item.item_id, 1, "defer", InboxSurface.CHAT, user_id="u1")
    again = await world.svc.decide(item.item_id, 1, "defer", InboxSurface.CHAT, user_id="u1")
    accepted = await world.svc.decide(item.item_id, 1, "accept", InboxSurface.CABINET, user_id="u1")

    assert first.state is OwnerInboxState.DEFERRED and again.kind is DecisionKind.APPLIED
    assert accepted.state is OwnerInboxState.DONE


async def test_discard_ends_the_item_and_cleans_up():
    world = World()
    item = await world.proposed()

    outcome = await world.svc.decide(item.item_id, 1, "discard", InboxSurface.CABINET, user_id="u1")

    assert outcome.state is OwnerInboxState.DISCARDED and world.voice.finals == ["n1"] and world.voice.executed == []


async def test_accepting_a_batched_type_waits_for_the_debounce_and_the_tick_fires_one_batch():
    world = World()
    first = await world.proposed("s1", MEMORY)
    second = await world.proposed("s2", MEMORY)

    await world.svc.decide(first.item_id, 1, "true", InboxSurface.CABINET, user_id="u1")
    world.now = NOON + timedelta(minutes=20)
    await world.svc.decide(second.item_id, 1, "true", InboxSurface.CABINET, user_id="u1")

    assert world.memory.executed == [] and (await world.item("s1", MEMORY)).state is OwnerInboxState.ACCEPTED
    due = (await world.inbox.repo.schedule("u1", MEMORY)).execute_due_at
    assert due == NOON + timedelta(minutes=80)                           # an hour after the last acceptance
    world.now = due
    report = await world.svc.tick(due)
    assert report.executions == 1
    assert world.worker_tasks("owner_inbox_execute") == [
        {"task_type": "owner_inbox_execute", "user_id": "u1", "type_id": MEMORY, "item_ids": []}]

    done = await world.svc.execute("u1", MEMORY)

    assert sorted(i.source_id for i in done) == ["s1", "s2"] and [sorted(batch) for batch in world.memory.executed] == [["s1", "s2"]]
    assert (await world.inbox.repo.schedule("u1", MEMORY)).execute_due_at is None


async def test_failed_executions_reach_failed_and_retry_runs_the_step_again():
    world = World()
    item = await world.proposed()
    world.voice.execute_fails = MAX_ATTEMPTS

    await world.svc.decide(item.item_id, 1, "accept", InboxSurface.CHAT, user_id="u1")
    for _ in range(MAX_ATTEMPTS - 1):
        await world.svc.execute("u1", VOICE, [item.item_id])

    failed = await world.item()
    assert failed.state is OwnerInboxState.FAILED and failed.failed_step is InboxStep.EXECUTE
    assert (await world.svc.decide(item.item_id, 1, "accept", InboxSurface.CABINET,
                                   user_id="u1")).kind is DecisionKind.REFUSED

    retry = await world.svc.decide(item.item_id, 1, "retry", InboxSurface.CABINET, user_id="u1")

    assert retry.kind is DecisionKind.APPLIED and retry.state is OwnerInboxState.ACCEPTED
    assert world.worker_tasks("owner_inbox_execute") == [
        {"task_type": "owner_inbox_execute", "user_id": "u1", "type_id": VOICE, "item_ids": [item.item_id]}]
    assert [i.state for i in await world.svc.execute("u1", VOICE, [item.item_id])] == [OwnerInboxState.DONE]


async def test_retry_of_a_failed_prepare_enqueues_the_prepare_again():
    world = World()
    world.voice.prepare_fails = MAX_ATTEMPTS
    await world.received()
    item_id = item_id_for("u1", VOICE, "n1")
    for _ in range(MAX_ATTEMPTS):
        await world.svc.prepare(item_id)
    world.now = NOON + timedelta(minutes=10)

    outcome = await world.svc.decide(item_id, 0, "retry", InboxSurface.CABINET, user_id="u1")

    assert outcome.state is OwnerInboxState.RECEIVED
    assert len(world.worker_tasks("owner_inbox_prepare")) == 2
    assert (await world.svc.prepare(item_id)).state is OwnerInboxState.PENDING


# ------------------------------------------------------------------------------------------------ correct

async def test_a_correction_is_processed_at_once_into_the_next_revision():
    world = World(now=NIGHT)                       # the owner is present: the quiet hours do not hold it back
    item = await world.proposed()

    outcome = await world.svc.correct(item.item_id, 1, "make it a reminder for Friday", user_id="u1")

    assert outcome.kind is DecisionKind.APPLIED and outcome.state is OwnerInboxState.PROPOSED
    assert outcome.item.revision == 2 and outcome.item.corrections == ("make it a reminder for Friday",)
    assert outcome.item.proposal.action_line == "Keep: 1 corrections"
    assert world.voice.processed[-1][0].corrections == ("make it a reminder for Friday",)
    assert (await world.inbox.repo.schedule("u1", VOICE)).last_run_at is None      # not the scheduled run


async def test_a_correction_on_an_old_revision_is_stale_and_an_empty_one_refused():
    world = World()
    item = await world.proposed()

    assert (await world.svc.correct(item.item_id, 0, "words", user_id="u1")).kind is DecisionKind.STALE
    assert (await world.svc.correct(item.item_id, 1, "  ", user_id="u1")).kind is DecisionKind.REFUSED
    assert (await world.svc.correct(item.item_id, 1, "words", user_id="u2")).kind is DecisionKind.REFUSED
    assert (await world.item()).revision == 1


async def test_a_correction_under_a_held_lock_stays_pending_with_a_task_for_it():
    world = World()
    item = await world.proposed()
    await world.inbox.repo.take_run_lock("u1", VOICE, "other", NOON, NOON + RUN_LOCK_FOR)

    outcome = await world.svc.correct(item.item_id, 1, "drop it", user_id="u1")

    assert outcome.state is OwnerInboxState.PENDING
    assert world.worker_tasks("owner_inbox_process") == [
        {"task_type": "owner_inbox_process", "user_id": "u1", "type_id": VOICE, "item_ids": [item.item_id]}]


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
        {"task_type": "owner_inbox_process", "user_id": "u1", "type_id": VOICE, "item_ids": []}]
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
        {"task_type": "owner_inbox_process", "user_id": "u1", "type_id": VOICE, "item_ids": []}]


async def test_the_tick_moves_undecided_proposals_to_the_cabinet_and_expires_deferred_ones():
    world = World()
    item = await world.proposed()

    assert (await world.svc.tick(NOON + timedelta(days=7) - timedelta(minutes=1))).to_cabinet == 0
    assert (await world.svc.tick(NOON + timedelta(days=7))).to_cabinet == 1
    assert (await world.item()).state is OwnerInboxState.DEFERRED
    expiry = await world.svc.tick(NOON + timedelta(days=90))

    assert expiry.expired == 1 and world.voice.finals == ["n1"]
    gone = await world.inbox.repo.get(item.item_id)
    assert gone.state is OwnerInboxState.EXPIRED and gone.purge_after == NOON + timedelta(days=120)
    assert (await world.svc.tick(NOON + timedelta(days=120))).purged == 1
    # Purged 120 days after receipt: its id was kept past ID_KEEP by the item itself, so no tombstone is left.
    assert await world.inbox.repo.get(item.item_id) is None and world.inbox.tombstones == {}


async def test_the_tick_reenqueues_stuck_received_and_accepted_items():
    world = World()
    await world.received("n1")
    proposed_item = await world.proposed("n2")
    world.voice.execute_fails = 1
    await world.svc.decide(proposed_item.item_id, 1, "accept", InboxSurface.CHAT, user_id="u1")
    tasks_before = len(world.worker_tasks())

    report = await world.svc.tick(NOON + STUCK_AFTER + timedelta(seconds=1))

    assert report.requeued == 2
    new = world.worker_tasks()[tasks_before:]
    assert {t["task_type"] for t in new} == {"owner_inbox_execute"}       # the prepare of n1 is still queued (one name)
    assert new == [{"task_type": "owner_inbox_execute", "user_id": "u1", "type_id": VOICE,
                    "item_ids": [proposed_item.item_id]}]


async def test_the_tick_reenqueues_a_stuck_pending_item_of_an_immediate_type_outside_the_quiet_hours():
    world = World()
    await world.pending("s1", MEMORY)
    tasks_before = len(world.worker_tasks("owner_inbox_process"))

    quiet = await world.svc.tick(NIGHT)                                       # 23:30 Berlin: waits
    day = await world.svc.tick(NIGHT + timedelta(hours=10))                   # 09:30 Berlin

    assert quiet.requeued == 0 and day.requeued == 1
    assert len(world.worker_tasks("owner_inbox_process")) == tasks_before + 1
