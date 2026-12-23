"""The day set for a check, once it has come, is answered by the next label of the item that says known, and left due by any
other (`merge.day_answered`, COACHING_PLATFORM_RFC §5.3.1). Through the course's real hooks and its two tools, over the store kit: what the tutor is
answered, what is stored, and that the summary then calls none due. Every value is a marker."""
from datetime import date

import pytest

from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld

DUE = date(2027, 3, 9)          # the day after the world's first
ANSWERS = "this answers the day set for it, 2027-03-09, and no new one is set"


@pytest.fixture
async def world(kit_db):
    held = await LessonWorld(kit_db).begin()
    await label(held, value="shaky", next_check=str(DUE), check="toy way")
    return held


async def label(world, key="G01:writing", why="Toy reason", **fields):
    turn = await world.turn()
    return (await world.wrote(turn.coaching("sitting", item(
        "set", attribute="learning:item_label", key=key, fields=fields, why=why)))).result_str


async def stored(world, key="G01:writing"):
    history = await world.store.history(USER, SLUG, "learning:item_label", key)
    return max(history.records, key=lambda r: r.envelope.at).fields


async def shown(world):
    """Whether the summary of the next message calls the check due."""
    return "checks due, 1: G01 (writing)" in "\n".join((await world.turn()).start.summary)


@pytest.mark.parametrize("nights", [1, 3])
async def test_a_label_on_the_day_or_later_that_names_no_new_day_leaves_none(world, nights):
    for _ in range(nights):
        world.night()
    assert await shown(world)
    answer = await label(world, value="known_paper")
    assert "written as val-" in answer and ANSWERS in answer and "set next_check" in answer
    assert await stored(world) == {"value": "known_paper", "check": "toy way"}
    assert not await shown(world)


@pytest.mark.parametrize("found", ["shaky", "unknown"])
async def test_an_item_found_weak_on_its_day_stays_due_until_a_new_day_is_set(world, found):
    """Without the day nothing would bring a weak item back once its unit is over."""
    world.night()
    answer = await label(world, value=found)
    assert "it was due on 2027-03-09 and stays due" in answer and "answers the day" not in answer
    assert (await stored(world))["next_check"] == DUE and await shown(world)
    world.night(), world.night()
    assert await shown(world)
    assert "stays due" not in await label(world, value=found, next_check="2027-03-15")
    assert not await shown(world)


@pytest.mark.parametrize("found", ["shaky", "known_use"])
async def test_the_new_day_the_answer_asks_for_can_be_set_as_it_says(world, found):
    world.night()
    assert "set next_check, with a why that starts with the word correction" in await label(world, value=found)
    assert "written as val-" in await label(world, next_check="2027-03-12", why="correction: Toy day")
    assert await stored(world) == {"value": found, "next_check": date(2027, 3, 12), "check": "toy way"}
    assert not await shown(world)


async def test_a_new_day_and_a_cleared_one_are_taken_as_sent(world):
    world.night()
    assert "answers the day" not in await label(world, value="shaky", next_check="2027-03-12")
    assert (await stored(world))["next_check"] == date(2027, 3, 12)
    world.night(), world.night(), world.night()
    assert "answers the day" not in await label(world, value="shaky", next_check=None)
    assert "next_check" not in await stored(world)


async def test_before_its_day_a_check_stands_whatever_the_label_says(world):
    assert "answers the day" not in await label(world, value="known_paper", why="correction: Toy")
    assert (await stored(world))["next_check"] == DUE


async def test_what_is_no_judgement_answers_no_check(world):
    world.night()
    assert "answers the day" not in await label(world, check="another toy way")
    assert await stored(world) == {"value": "shaky", "next_check": DUE, "check": "another toy way"}
    assert await shown(world)
