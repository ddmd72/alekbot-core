"""The seams of the wait of `test_coaching_map_waits.py`: what stands when a process goes, or somebody else asks, between two
steps of it. Once a sitting has been read, a task that makes the map stands in the queue, whichever step was the last one
done; and no map is made over a sitting that is still to be read. Every value is invented."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from src.domain.coaching.talk_read import KEPT_FOR
from tests.unit.coaching.day_world import DAY
from tests.unit.coaching.plan_run_world import BOUND_PLAN, toy_with_planning
from tests.unit.coaching.test_coaching_map_waits import WAITS, MapWorld


@pytest.fixture
async def world(kit_db, monkeypatch):
    toy_with_planning(monkeypatch)
    w = MapWorld(kit_db)
    await w.programme()
    await w.meeting()
    return w


async def _folded(world):
    await world.deliver()
    await world.fold()


async def test_a_reading_that_ends_while_the_plan_run_looks_still_gets_its_map(world, monkeypatch):
    """The run has seen the sitting unread and has not left its mark yet: the reading ends just then."""
    await _folded(world)
    await world.run_day(DAY + timedelta(days=1))
    held = world.plan_runs.held

    async def then_read(*args):
        waits = await held(*args)
        await world.reads()
        return waits
    monkeypatch.setattr(world.plan_runs, "held", then_read)
    answer = await world.deliver()
    monkeypatch.setattr(world.plan_runs, "held", held)
    assert (await world.talk.mark()).state == "done" and answer == WAITS
    assert len(world.tasks()) == 3 and await world.is_planned()


async def test_a_process_gone_between_the_plan_runs_mark_and_its_task_is_made_good_by_the_next_delivery(world, monkeypatch):
    await _folded(world)
    payload = world.talk.queue.waiting[0]["payload"]
    enqueue = world.dispatch.enqueue_worker_task

    async def dies(*args, **kwargs):
        raise asyncio.CancelledError()
    monkeypatch.setattr(world.dispatch, "enqueue_worker_task", dies)
    world._at()
    with pytest.raises(asyncio.CancelledError):
        await world.talk.deliver()
    monkeypatch.setattr(world.dispatch, "enqueue_worker_task", enqueue)
    assert (await world.talk.mark()).state == "done" and (await world.held()).state == "waiting"
    await world.talk.deliver(payload)
    assert len(world.tasks()) == 2 and await world.is_planned()


@pytest.mark.parametrize("by", ["switch", "tick"])
async def test_a_process_gone_between_giving_a_reading_up_and_asking_is_made_good_by_who_comes_next(world, monkeypatch, by):
    await _folded(world)
    payload = world.talk.queue.waiting.pop(0)["payload"]
    if by == "switch":
        world.talk.on = False
    else:
        world.clock.now += KEPT_FOR
    world._at()
    keeper, over = world.talk.keeper, world.talk.keeper.over

    async def dies(*args):
        raise asyncio.CancelledError()

    async def comes():
        await (world.talk.deliver(payload) if by == "switch" else world.ticks())
    monkeypatch.setattr(keeper, "over", dies)
    with pytest.raises(asyncio.CancelledError):
        await comes()
    monkeypatch.setattr(keeper, "over", over)
    assert (await world.talk.mark()).state == "failed" and len(world.tasks()) == 1
    await comes()
    assert len(world.tasks()) == 2 and await world.is_planned()


async def test_a_meeting_begun_while_the_talk_before_it_was_folded_is_waited_for(kit_db, monkeypatch):
    """The opening message is answered from the old session and stored in the new one: the sitting names the generation the
    fold has just cut, and its turns are all of the next."""
    toy_with_planning(monkeypatch)
    world = MapWorld(kit_db)
    await world.programme()
    await world.talk.say("Toy talk before.")
    await world.fold()
    numbers = await world.talk.say("Toy one.", "Toy two.", "Toy three.")
    await world.talk.practice(numbers[0], numbers[1])
    [record] = world.kit.raw("coaching_sittings").values()
    assert record["turn"]["generation"] == 0 and (await world.talk.session()).generation == 1
    await world.chat(BOUND_PLAN)
    assert await world.deliver() == WAITS and world.coach.calls == []
    assert await world.fold() is True
    assert await world.deliver() == WAITS
    await world.reads()
    assert await world.is_planned()
