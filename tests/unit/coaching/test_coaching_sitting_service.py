"""The kernel's `settle` (COACHING_PLATFORM_RFC §5.3.2): `SittingService` over the store kit with the toy type's held
session box. `settle` closes the ended days' sittings by the box's rule, moves the pointer only to a line of the unit
plan in force, and replays the after-write mirrors. (`open`, `close` and `report` land in P16 with their tests.)"""
from datetime import timedelta

import pytest

from src.domain.coaching.names import Outcome
from tests.support.coaching_store_kit import sitting
from tests.unit.coaching.write_world import DAY, World, item

YESTERDAY = DAY - timedelta(days=1)


@pytest.fixture
def world(kit_db):
    return World(kit_db)


async def _unit_in_force(world: World) -> None:
    outline = [{"drill": "stand"}, {"drill": "heel walk"}, {"drill": "hop"}]
    answer = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True),
                               run=world.run(turn="t-plan"))
    assert not answer.failed, answer.text


async def _drills(world: World, *reps: int, turn: str = "t-1", days: int = 0) -> None:
    for n, count in enumerate(reps):
        answer = await world.write("sitting", item("observe", kind="toy:drill", fields={"reps": count}),
                                   run=world.run(turn=f"{turn}-{n}", days=days))
        assert not answer.failed, answer.text


async def test_settle_closes_the_sittings_of_ended_days_by_the_box_rule_and_replays_the_mirrors(world):
    yesterday = world.run(days=-1)
    await world.write("toy:retest_check", item("set", attribute="toy:level", fields={"grade": 3}, standing="tested"),
                      run=yesterday)
    opened = await world.kit.open(sitting(1, on=YESTERDAY))
    await _drills(world, 12, days=-1)
    world.services.mirrored.clear()
    done = await world.sittings.settle(world.run())
    [closed] = done
    assert (closed.envelope.id, closed.closed_by, closed.outcome) == (opened.envelope.id, "day_end", Outcome.PARTIAL)
    assert world.services.mirrored == [("val-1",)]          # the subscribed attribute's value in force, replayed
    assert await world.sittings.settle(world.run()) == ()   # nothing left open from an ended day


async def test_settle_leaves_todays_open_sitting_open(world):
    opened = await world.kit.open(sitting(1, on=DAY))
    assert await world.sittings.settle(world.run()) == ()
    assert world.raw("coaching_sittings")[opened.envelope.id]["status"] == "open"


async def test_settle_moves_the_pointer_by_the_boxs_advance_only_to_a_line_of_the_unit_plan_in_force(world):
    await _unit_in_force(world)                                   # the pointer starts on u1:l1
    first = await world.kit.open(sitting(1, on=YESTERDAY))
    await _drills(world, 12, days=-1)
    [closed] = await world.sittings.settle(world.run())
    assert closed.envelope.id == first.envelope.id
    assert world.raw("coaching_current")["_pointer"] == {"line": "u1:l2"}


async def test_settle_leaves_the_pointer_when_no_unit_plan_is_in_force(world):
    await world.kit.open(sitting(1, on=YESTERDAY))
    await world.sittings.settle(world.run())
    assert "_pointer" not in world.raw("coaching_current")
