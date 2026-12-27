"""A type may have more sittings read than its programme plan rests on (`PlanAwaitsReading`, hook 10; COACHING_PLATFORM_RFC §5.4.8,
§5.7): the plan waits for those it names, and their reading alone asks for the plan run. Every value is invented."""
import pytest

from src.domain.coaching.extension.fold import plan_awaits
from tests.support.coaching_store_kit import sitting
from tests.unit.coaching.plan_run_world import toy_with_planning
from tests.unit.coaching.talk_world import Half
from tests.unit.coaching.test_coaching_map_waits import WAITS, MapWorld


@pytest.fixture
async def world(kit_db, monkeypatch):
    toy_with_planning(monkeypatch)
    w = MapWorld(kit_db)
    await w.programme()
    return w


def _awaits(world, answer):
    world.talk.half.plan_awaits = lambda sitting: answer


async def test_a_plan_does_not_wait_for_a_sitting_its_type_reads_for_another_end(world):
    _awaits(world, False)
    await world.meeting()
    assert await world.is_planned()
    assert await world.fold() is True                       # read it is all the same
    await world.reads()
    assert world.talk.model.calls and world.talk.turns() == []


@pytest.mark.parametrize("answer", [True, False])
async def test_only_the_reading_a_plan_waits_for_asks_for_its_run(world, answer):
    _awaits(world, True)
    await world.meeting()
    assert await world.deliver() == WAITS
    _awaits(world, answer)
    await world.fold()
    asked = len(world.tasks())
    await world.reads()
    assert len(world.tasks()) == asked + answer


def test_a_type_that_says_nothing_of_it_has_its_plan_wait_for_all_it_reads():
    half = Half()
    assert half.reads_sitting(sitting(1)) and plan_awaits(half, sitting(1))
    half.plan_awaits = lambda s: True
    half.reads_sitting = lambda s: False
    assert not plan_awaits(half, sitting(1))                # one nobody reads would be waited for in vain
