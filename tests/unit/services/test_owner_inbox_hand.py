"""OwnerInboxService's run and hand-over (VOICE_NOTES_RFC §9.3-§9.5): one `hand` call per type with its pending items,
the items a started hand-over names end `done`, one that did not start changes no item and is retried by the tick under
a name of its own, the owner's Retry, Process now and a discard at prepare. Over `HandWorld`: the real service, store and
Cloud Tasks adapter, one scripted type. Assertions are on what the store holds and on the tasks created."""
from datetime import datetime, timedelta

import pytest

from src.domain.owner_inbox import (
    MAX_ATTEMPTS,
    RUN_LOCK_FOR,
    RUN_MAX_ITEMS,
    InboxStep,
    OwnerInboxState,
    RetryOutcome,
    item_id_for,
)
from tests.support.owner_inbox_hand_world import (
    IMMEDIATE,
    NIGHT,
    NOON,
    OTHER,
    OWNER,
    OWNER_ACCOUNT,
    UTC,
    ZONE,
    HandWorld,
)

NEXT_MORNING = datetime(2026, 12, 2, 7, 30, tzinfo=UTC)          # 08:30 Berlin


# ------------------------------------------------------------------------------------------------ run

async def test_a_started_hand_over_ends_every_named_item_done_and_marks_a_good_run():
    world = HandWorld()
    first = await world.pending("n1", minutes_ago=9)
    second = await world.pending("n2", minutes_ago=8)

    result = await world.service.run(OWNER, [world.type_id])

    [handed_items] = world.type.calls
    assert sorted(i.source_id for i in handed_items) == ["n1", "n2"]
    assert (world.type.contexts[0].user_id, world.type.contexts[0].account_id, world.type.contexts[0].zone) == (
        OWNER, OWNER_ACCOUNT, ZONE)
    assert sorted(i.item_id for i in result.handed) == sorted([first.item_id, second.item_id])
    assert result.not_started == () and result.locked == () and result.errors == ()
    done = await world.item("n1")
    assert done.state is OwnerInboxState.DONE and done.effect_ref == "ref:n1" and done.attempts == 0
    assert done.purge_after == NOON + timedelta(days=30) and sorted(world.type.finals) == ["n1", "n2"]
    schedule = await world.schedule()
    assert (schedule.last_run_at, schedule.failed_runs, schedule.run_id) == (NOON, 0, None)


async def test_an_item_the_hand_over_leaves_out_stays_pending_for_the_next_run():
    world = HandWorld()
    await world.pending("n1")
    await world.pending("n2")
    world.type.answer = {"n2"}

    await world.service.run(OWNER, [world.type_id])

    assert (await world.item("n1")).state is OwnerInboxState.PENDING
    assert (await world.item("n2")).state is OwnerInboxState.DONE
    world.type.answer = "all"
    await world.service.run(OWNER, [world.type_id])
    assert [i.source_id for i in world.type.calls[1]] == ["n1"]


async def test_with_nothing_pending_hand_is_not_called_and_the_run_counts_as_done():
    world = HandWorld()
    await world.received("n1")                     # still being prepared: not the run's

    result = await world.service.run(OWNER, [world.type_id])

    assert world.type.calls == [] and result.handed == () and result.not_started == ()
    assert (await world.schedule()).last_run_at == NOON


@pytest.mark.parametrize("answer", ["none", "raise"])
async def test_a_hand_over_that_did_not_start_changes_no_item_and_counts_a_failed_run(answer):
    world = HandWorld()
    await world.pending("n1")
    world.type.answer = answer

    first = await world.service.run(OWNER, [world.type_id])
    world.now = NOON + timedelta(minutes=5)
    await world.service.run(OWNER, [world.type_id])

    assert first.not_started == (world.type_id,) and first.handed == ()
    item = await world.item("n1")
    assert item.state is OwnerInboxState.PENDING and item.attempts == 0 and item.error is None
    schedule = await world.schedule()
    assert (schedule.failed_runs, schedule.last_run_at, schedule.run_id) == (2, None, None)
    assert world.type.finals == []


async def test_a_good_run_after_failed_ones_resets_the_count():
    world = HandWorld()
    await world.pending("n1")
    world.type.answer = "none"
    await world.service.run(OWNER, [world.type_id])
    world.type.answer = "all"
    world.now = NOON + timedelta(minutes=5)

    await world.service.run(OWNER, [world.type_id])

    schedule = await world.schedule()
    assert (schedule.failed_runs, schedule.last_run_at) == (0, NOON + timedelta(minutes=5))


async def test_a_run_hands_at_most_its_cap_oldest_received_first():
    world = HandWorld()
    for n in range(RUN_MAX_ITEMS + 1):
        world.now = NOON + timedelta(seconds=n)
        await world.pending(f"n{n:02d}")

    await world.service.run(OWNER, [world.type_id])

    [handed_items] = world.type.calls
    assert len(handed_items) == RUN_MAX_ITEMS and handed_items[0].source_id == "n00"
    assert (await world.item(f"n{RUN_MAX_ITEMS:02d}")).state is OwnerInboxState.PENDING


async def test_a_run_under_a_held_lock_hands_nothing_and_a_dead_runs_lock_is_retaken():
    world = HandWorld()
    await world.pending("n1")
    await world.inbox.repo.take_run_lock(OWNER, world.type_id, "other", NOON, NOON + RUN_LOCK_FOR)

    held = await world.service.run(OWNER, [world.type_id])

    assert held.locked == (world.type_id,) and world.type.calls == []
    world.now = NOON + RUN_LOCK_FOR + timedelta(seconds=1)
    assert [i.source_id for i in (await world.service.run(OWNER, [world.type_id])).handed] == ["n1"]


async def test_another_users_items_are_never_in_the_owners_run():
    world = HandWorld()
    await world.pending("n1")
    await world.pending("c1", user=OTHER)

    await world.service.run(OWNER, [world.type_id])

    assert [i.source_id for i in world.type.calls[0]] == ["n1"]
    assert (await world.item("c1", user=OTHER)).state is OwnerInboxState.PENDING


async def test_a_type_nobody_registered_is_an_error_of_the_run():
    world = HandWorld()
    assert (await world.service.run(OWNER, ["bank_transaction"])).errors == ("bank_transaction",)


# ------------------------------------------------------------------------------------------------ the tick retries

async def test_the_tick_retries_a_run_that_did_not_start_under_a_new_name_per_failed_run():
    world = HandWorld()
    await world.pending("n1")
    world.type.answer = "none"
    await world.service.run(OWNER, [world.type_id])

    first = await world.service.tick(NOON + timedelta(minutes=1))
    again = await world.service.tick(NOON + timedelta(minutes=6))       # the same failed run: the same name
    await world.service.run(OWNER, [world.type_id])
    second = await world.service.tick(NOON + timedelta(minutes=11))

    assert (first.runs, again.runs, second.runs) == (1, 1, 1)
    assert world.process_names() == [world.process_name("retry:1"), world.process_name("retry:2")]
    assert world.process_tasks() == [{"task_type": "owner_inbox_process", "user_id": OWNER,
                                      "type_id": world.type_id}] * 2


async def test_a_due_run_is_named_by_its_due_time_and_the_failed_count():
    world = HandWorld()
    await world.pending("n1")
    await world.service.tick(NOON)
    assert (await world.schedule()).due_at == NEXT_MORNING

    report = await world.service.tick(NEXT_MORNING)

    assert report.runs == 1
    assert world.process_names() == [world.process_name(f"{int(NEXT_MORNING.timestamp())}:0")]


async def test_a_good_run_stops_the_retries():
    world = HandWorld()
    await world.pending("n1")
    world.type.answer = "none"
    await world.service.run(OWNER, [world.type_id])
    world.type.answer = "all"
    await world.service.run(OWNER, [world.type_id])

    report = await world.service.tick(NOON + timedelta(minutes=1))

    assert report.runs == 0 and world.process_tasks() == []


async def test_an_immediate_types_retry_waits_for_the_end_of_the_quiet_hours():
    world = HandWorld(now=NIGHT, settings=IMMEDIATE)
    await world.pending("n1")
    world.type.answer = "none"
    await world.service.run(OWNER, [world.type_id])
    tasks_before = len(world.process_tasks())

    quiet = await world.service.tick(NIGHT + timedelta(minutes=1))           # 23:31 Berlin: waits
    day = await world.service.tick(NIGHT + timedelta(hours=10))              # 09:30 Berlin

    assert quiet.runs == 0 and day.runs == 1
    assert len(world.process_tasks()) == tasks_before + 1


# ------------------------------------------------------------------------------------------------ prepare, retry, process now

async def test_a_discard_at_prepare_ends_the_item_discarded_and_final():
    world = HandWorld()
    world.type.discard = True
    item_id = await world.received("n1")

    after = await world.service.prepare(item_id)

    assert after.state is OwnerInboxState.DISCARDED and after.purge_after == NOON + timedelta(days=30)
    assert world.type.finals == ["n1"] and world.type.calls == []


async def _failed(world: HandWorld, source: str = "n1") -> str:
    item_id = await world.received(source)
    for _ in range(MAX_ATTEMPTS):
        world.type.discard = False

        async def broken(item):
            raise RuntimeError("transcription unavailable")

        world.type.prepare = broken                     # type: ignore[method-assign]
        await world.service.prepare(item_id)
    item = await world.inbox.repo.get(item_id)
    assert item.state is OwnerInboxState.FAILED and item.failed_step is InboxStep.PREPARE
    del world.type.prepare
    return item_id


async def test_retry_puts_a_failed_item_back_and_enqueues_its_step():
    world = HandWorld()
    item_id = await _failed(world)
    prepares = len([k for k, _ in world.client.worker_tasks() if k == "owner_inbox_prepare"])
    world.now = NOON + timedelta(minutes=10)

    outcome = await world.service.retry(item_id, user_id=OWNER)

    assert outcome is RetryOutcome.RETRIED
    item = await world.inbox.repo.get(item_id)
    assert item.state is OwnerInboxState.RECEIVED and item.attempts == 0 and item.failed_step is None
    assert len([k for k, _ in world.client.worker_tasks() if k == "owner_inbox_prepare"]) == prepares + 1
    assert (await world.service.prepare(item_id)).state is OwnerInboxState.PENDING


async def test_retry_refuses_an_item_that_did_not_fail_another_users_item_and_an_unknown_one():
    world = HandWorld()
    pending = await world.pending("n1")
    failed_id = await _failed(world, "n2")

    answers = [await world.service.retry(pending.item_id, user_id=OWNER),
               await world.service.retry(failed_id, user_id=OTHER),
               await world.service.retry("i-unknown", user_id=OWNER)]

    assert answers == [RetryOutcome.STALE, RetryOutcome.OTHER_USER, RetryOutcome.NOT_FOUND]
    assert (await world.inbox.repo.get(failed_id)).state is OwnerInboxState.FAILED


async def test_process_now_queues_the_run_at_once_even_in_the_quiet_hours_and_runs_nothing_itself():
    world = HandWorld(now=NIGHT)
    await world.pending("n1")

    assert await world.service.process_now(OWNER, world.type_id) is True

    assert world.process_tasks() == [{"task_type": "owner_inbox_process", "user_id": OWNER,
                                      "type_id": world.type_id}]
    [request] = [r for r in world.client.create_task_requests if "owner_inbox_process-" in r["task"].get("name", "")]
    assert "schedule_time" not in request["task"]
    assert world.type.calls == [] and (await world.item("n1")).state is OwnerInboxState.PENDING
    assert await world.service.process_now(OWNER, "bank_transaction") is False


async def test_an_immediate_type_queues_its_run_when_an_item_becomes_pending():
    world = HandWorld(settings=IMMEDIATE)

    await world.pending("n1")

    assert world.process_tasks() == [{"task_type": "owner_inbox_process", "user_id": OWNER,
                                      "type_id": world.type_id}]
    assert item_id_for(OWNER, world.type_id, "n1") in {i.item_id for i in
                                                       await world.inbox.repo.list_items(OWNER, {OwnerInboxState.PENDING})}
