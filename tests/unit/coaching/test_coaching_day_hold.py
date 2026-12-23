"""The day's message does not go into a talk (COACHING_PLATFORM_RFC §5.4.1; `day_hold.py`): the tick and the day task over
the store kit and a set clock. A held day is left unspent for the next tick of the same client day, and the queue's memory
of a used name never swallows that second look. Every text is a neutral "toy" string."""
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from src.domain.coaching.day_hold import HeldBy, holds
from src.domain.coaching.names import ClaimState, SittingStatus
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.validation import TypeAssets
from src.services.coaching.day_tick_task import DayTickTask, day_dedup_key
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, closed, sitting
from tests.support.recording_task_queue import make_task_queue
from tests.unit.coaching.day_world import DAY, DEADLINE, MORNING, DayWorld

HOUR, MINUTE = timedelta(hours=1), timedelta(minutes=1)
YESTERDAY = DAY - timedelta(days=1)


@pytest.fixture
async def world(kit_db):
    world = DayWorld(kit_db)
    await world.programme()
    return world


async def _wrote(world, at: datetime) -> None:
    assert await world.projects.mark_owner_turn_started(USER, SLUG, at)


@pytest.mark.parametrize("ago, sittings, held", [
    (None, (), None), (0 * MINUTE, (), HeldBy.TALK), (30 * MINUTE - timedelta(seconds=1), (), HeldBy.TALK),
    (30 * MINUTE, (), None), (5 * HOUR, (sitting(1, DAY),), HeldBy.OPEN_SITTING),
    (None, (closed(sitting(1, DAY)),), None), (None, (sitting(1, YESTERDAY),), None),
    (None, (closed(sitting(1, DAY)), sitting(2, DAY)), HeldBy.OPEN_SITTING),
])
def test_an_open_sitting_of_the_day_and_a_message_of_the_last_half_hour_hold_it(ago, sittings, held):
    assert holds(DAY, MORNING, None if ago is None else MORNING - ago, sittings, 30) is held


async def test_the_tick_waits_while_the_client_writes_and_the_next_one_sends(world):
    await _wrote(world, MORNING - 3 * MINUTE)
    answer, status = await world.tick({}, {})
    assert (status, answer["held"], answer["enqueued"]) == (200, 1, 0)
    assert world.claim() is None and world.dispatch.calls == []             # the day is unspent
    world.clock.now = MORNING + HOUR
    assert (await world.tick({}, {}))[0]["enqueued"] == 1
    assert world.dispatch.calls[0]["dedup_key"] == day_dedup_key(USER, SLUG, DAY.isoformat())


async def test_an_open_sitting_holds_the_tick_and_once_it_was_held_the_day_ends_with_no_message(world):
    await world.kit.open(sitting(1, DAY))
    assert (await world.tick({}, {}))[0]["held"] == 1 and world.claim() is None
    await world.kit.close(sitting(1, DAY))
    world.clock.now = MORNING + HOUR
    assert (await world.tick({}, {}))[0]["enqueued"] == 1
    assert await world.day_task(world.payload(), {}) == ({"skipped": "row nothing"}, 200)
    assert world.notify.calls == [] and world.claim()["state"] == ClaimState.SENT.value


async def test_a_sitting_left_open_in_silence_holds_its_own_day_alone(world):
    await world.kit.open(sitting(1, YESTERDAY))
    assert (await world.tick({}, {}))[0]["enqueued"] == 1


async def test_a_day_held_to_its_end_passes_with_no_message_and_is_no_missed_one(world):
    for hours in range(0, 13):                                          # 09:00 to 21:00, the last before the latest hour
        world.clock.now = MORNING + hours * HOUR
        await _wrote(world, world.clock.now - MINUTE)
        assert (await world.tick({}, {}))[0]["held"] == 1
    world.clock.now = MORNING + 24 * HOUR
    assert (await world.tick({}, {}))[0]["enqueued"] == 1
    assert [c["payload"]["day"] for c in world.dispatch.calls] == [(DAY + timedelta(days=1)).isoformat()]
    read = await world.reader.read(USER, SLUG, "toy", DAY + timedelta(days=1), YESTERDAY)
    assert world.claim() is None and read.facts.invited_days == frozenset()


async def test_a_talk_begun_after_the_tick_gives_the_day_back_and_the_queue_lets_the_second_look_through(world):
    queue, client = make_task_queue()                       # it refuses a name it has seen, as Cloud Tasks does
    tick = DayTickTask(world.users, world.projects, world.store, world.registry, queue, DEADLINE, clock=world.clock)
    assert (await tick({}, {}))[0]["enqueued"] == 1
    await _wrote(world, MORNING)
    assert await world.day_task(world.payload(), {}) == ({"skipped": "held"}, 200)
    assert world.claim()["state"] == ClaimState.RELEASED.value and world.notify.calls == [] and world.counted() == []
    assert await world.day_task(world.payload(), {}) == ({"skipped": "claim_not_waiting"}, 200)      # a redelivery
    world.clock.now = MORNING + HOUR
    again, _ = await tick({}, {})
    assert (again["enqueued"], again["name_taken"]) == (1, 0) and len(client.worker_tasks()) == 2
    assert (await world.day_task(world.payload(), {}))[0] == {"row": "practice", "delivered": True}
    assert (await world.day_task(world.payload(), {}))[0] == {"skipped": "claim_not_waiting"}
    assert len(world.notify.calls) == 1


async def test_a_sitting_opened_after_the_tick_gives_the_day_back_too(world):
    await world.claimed()
    await world.kit.open(sitting(1, DAY))
    assert await world.day_task(world.payload(), {}) == ({"skipped": "held"}, 200)
    assert world.claim()["state"] == ClaimState.RELEASED.value
    assert (await world.store.open_sittings(USER, SLUG)).records[0].status is SittingStatus.OPEN


async def test_an_enqueue_the_queue_answers_with_no_task_leaves_the_day_to_a_later_tick(world, monkeypatch):
    async def taken(*args, **kwargs):
        return None

    monkeypatch.setattr(world.dispatch, "enqueue_worker_task", taken)
    assert (await world.tick({}, {}))[0]["name_taken"] == 1
    assert world.claim()["state"] == ClaimState.RELEASED.value


@pytest.mark.parametrize("minutes, held", [(2, False), (45, True)])
async def test_the_tick_and_the_task_wait_as_long_as_the_types_own_switch_says(kit_db, minutes, held):
    d = toy.descriptor()
    d = replace(d, policies={**toy.POLICY_OVERRIDES, "day_quiet_minutes": minutes})
    world = DayWorld(kit_db, registry=CoachingRegistry.build([TypeRegistration(
        d, assets=TypeAssets(toy.SKILLS, toy.TEXTS))]))
    await world.programme()
    await _wrote(world, MORNING - (31 if held else 3) * MINUTE)                 # the kernel's own 30 would say otherwise
    assert (await world.tick({}, {}))[0]["held"] == (1 if held else 0)
    if held:
        await world.claimed()
    answer, _ = await world.day_task(world.payload(), {})
    assert (answer == {"skipped": "held"}) is held


async def test_ticks_and_tasks_that_run_at_once_send_one_message(world):
    ticks = await asyncio.gather(*(world.tick({}, {}) for _ in range(4)))
    assert sum(counts["enqueued"] for counts, _ in ticks) == 1 == len(world.dispatch.calls)
    answers = await asyncio.gather(*(world.day_task(world.payload(), {}) for _ in range(4)))
    assert [a for a, _ in answers].count({"skipped": "claim_not_waiting"}) == 3 and len(world.notify.calls) == 1
