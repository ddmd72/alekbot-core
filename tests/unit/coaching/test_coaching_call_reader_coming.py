"""What a voice call reads of the sittings held (`src/services/coaching/call_reader.py`, COACHING_PLATFORM_RFC §5.6.2), on the
toy type whose sittings owe a part held later (`LineRule.owes`): the line of the next sitting while such a part is still to
come, and the box's sittings of the look-back. Every value is invented."""
from datetime import timedelta

import pytest

from src.domain.coaching.facts import LOOKBACK_DAYS
from src.domain.coaching.names import TRIAL_LINE
from src.services.coaching.call_reader import CallReader
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.test_coaching_line_rule import CUT, YES
from tests.unit.coaching.test_coaching_owed_part import OWING_TYPE, REGISTRY
from tests.unit.coaching.test_coaching_owed_part import world as owing  # noqa: F401 - the fixture
from tests.unit.coaching.test_coaching_sitting_service import BOX
from tests.unit.coaching.write_world import ZONE, item


@pytest.fixture
async def world(owing):  # noqa: F811
    await owing.root()
    return owing


async def _now(world):
    return await CallReader(world.store, REGISTRY, clock=world.clock).read(USER, SLUG, OWING_TYPE.package, ZONE, BOX, ())


def _line(now):
    return now.coming.at.line if now.coming is not None else None


async def test_while_a_sitting_lacks_only_what_it_owes_the_next_one_is_of_the_line_after(world):
    assert _line(await _now(world)) == "u1:l1"
    held = await world.evening("left", "right")
    assert world.next_line() == "u1:l1" and _line(await _now(world)) == "u1:l2"
    await world.walked(held, days=1)
    assert world.next_line() == "u1:l2" and _line(await _now(world)) == "u1:l2"


@pytest.mark.parametrize("sides, fields", [(("left",), YES), (("left", "right"), CUT)], ids=["unanswered", "cut-short"])
async def test_a_sitting_that_lacks_more_is_taken_up_again(world, sides, fields):
    await world.evening(*sides, fields=fields)
    assert _line(await _now(world)) == "u1:l1"


async def test_the_sitting_held_last_on_the_line_says_how_it_stands(world):
    await world.evening("left", "right")
    await world.open(days=1)
    assert _line(await _now(world)) == "u1:l1"                      # an open one is not over yet


async def test_the_line_the_coach_named_is_the_one_that_comes(world):
    outline = [{"drill": "stand"}, {"drill": "hop"}, {"drill": "run"}]
    await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True,
                                        why="correction: toy reason"), run=world.run(turn="t-plan-2", days=1))
    line = world.line(plan="plan-2", version=2)
    await world.evening("left", "right", days=1, line=line, fields={**YES, "next_line": "u1:l3"})
    assert _line(await _now(world)) == world.next_line() == "u1:l3"


async def test_a_sitting_is_of_its_line_whatever_number_a_newer_plan_gave_it_and_of_none_when_that_plan_dropped_it(world):
    async def replanned(turn, days, *drills):
        saved = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", in_force=True, why="correction: toy reason",
                                                    outline=[{"what": f"Toy {drill}", "drill": drill} for drill in drills]),
                                  run=world.run(turn=turn, days=days))
        assert not saved.failed, saved.text
        now = await _now(world)
        return now.coming.at.line, now.coming.fields["drill"]
    assert await replanned("t-plan-2", 0, "stand", "run") == ("u1:l1", "stand")
    await world.evening("left", "right", line=world.line(plan="plan-2", version=2))
    assert _line(await _now(world)) == "u1:l2"
    assert await replanned("t-plan-3", 1, "sit", "stand", "run") == ("u1:l1", "sit")       # the new first line was never held
    assert await replanned("t-plan-4", 2, "stand", "sit", "run") == ("u1:l2", "sit")
    assert await replanned("t-plan-5", 3, "hop", "run") == ("u1:l1", "hop")


async def test_after_the_last_line_nothing_comes_and_the_unit_is_not_spent_while_a_part_is_owed(world):
    await world.evening("left", "right", fields={**YES, "walk": "in"})
    held = await world.evening("left", "right", days=1, line=world.line("u1:l2"))
    now = await _now(world)
    assert (now.coming, now.spent, now.running) == (None, None, True)
    await world.walked(held, days=2)
    assert (await _now(world)).spent is not None


async def test_the_sittings_are_those_of_the_look_back_in_a_pause_too(world):
    first = await world.evening("left", "right")
    trial = (await world.open(days=1, line=TRIAL_LINE)).record
    await world.close(days=1)
    answer = await world.write("intake", item("add", attribute="pauses", fields={
        "start": str(first.performed_on + timedelta(days=2)), "break_kind": "ordinary", "practice": "none", "contact": "unsaid"}),
        run=world.run(turn="t-pause", days=2))
    assert not answer.failed, answer.text
    world.clock.day(2)
    now = await _now(world)
    assert not now.active and [s.envelope.id for s in now.sittings] == [first.envelope.id, trial.envelope.id]
    world.clock.day(LOOKBACK_DAYS - 1)
    assert [s.envelope.id for s in (await _now(world)).sittings] == [trial.envelope.id]
