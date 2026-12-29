"""The seams of the wait of `test_coaching_map_waits.py`: what stands when a process goes, or somebody else asks, between two
steps of it. Once a sitting has been read, a task that makes the map stands in the queue, whichever step was the last one
done, or the day after puts one there; and no map is made over a sitting that is still to be read. Every value is invented."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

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


async def test_a_fold_that_ends_while_the_plan_run_looks_still_gets_its_map(world, monkeypatch):
    """The run has seen the sitting unread and has not left its mark yet: the fold ends just then."""
    held = world.plan_runs.held

    async def then_folded(*args):
        waits = await held(*args)
        await world.fold()
        return waits
    monkeypatch.setattr(world.plan_runs, "held", then_folded)
    answer = await world.deliver()
    monkeypatch.setattr(world.plan_runs, "held", held)
    assert answer == WAITS and len(world.tasks()) == 2 and await world.is_planned()


async def test_a_process_gone_between_the_plan_runs_mark_and_its_task_is_made_good_by_the_day_task(world, monkeypatch):
    await world.deliver()
    enqueue = world.dispatch.enqueue_worker_task

    async def dies(*args, **kwargs):
        raise asyncio.CancelledError()
    monkeypatch.setattr(world.dispatch, "enqueue_worker_task", dies)
    with pytest.raises(asyncio.CancelledError):
        await world.fold()
    monkeypatch.setattr(world.dispatch, "enqueue_worker_task", enqueue)
    assert (await world.held()).state == "waiting" and len(world.tasks()) == 1
    await world.run_day(DAY + timedelta(days=1))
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
    await world.fold()
    assert await world.is_planned()
