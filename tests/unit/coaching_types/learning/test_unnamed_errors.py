"""An answer or a mistake sent with no name of what it is of is kept and counts toward nothing, and the answer to its write
says so (`NamedThings.unnamed`, COACHING_PLATFORM_RFC §5.5.5). Through the course's real hooks and its two tools, over
the store kit. Every value is a marker."""
import pytest

from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict

OF_NOTHING = "it names no item and no mistake, so nothing the course teaches is judged by it"


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


def _error(quote, **fields):
    return {"kind": "learning:error", "fields": {"skill": "writing", **fields}, "quote": quote}


async def test_an_error_that_names_neither_item_nor_mistake_is_kept_and_the_answer_says_that_it_counts_for_nothing(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    said = (await world.wrote(turn.lesson("record", evidence=[_error("Línea uno")]))).result_str
    assert OF_NOTHING in said and "written as ev-2" in said
    assert "right today: G01" in (await world.turn()).note                                # nothing was taken from it
    again = (await world.wrote(turn.lesson("record", evidence=[_error("Línea uno", item="G01")]))).result_str
    assert OF_NOTHING not in again and "written as ev-3" in again
    assert "missed today: G01" in (await world.turn()).note


async def test_a_typical_mistake_is_followed_by_its_own_id_and_both_tools_say_the_same(world):
    """XL001 belongs to G01, which stays right: the tutor left the item out."""
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    records = [item("observe", **_error("Línea uno", mistake="XL001")), item("observe", **_error("Línea dos"))]
    first, second = (await world.wrote(turn.coaching("sitting", *records))).result_str.split("\n")[1:3]
    assert "it names no" not in first and OF_NOTHING in second
    assert "right today: G01" in (await world.turn()).note


async def test_what_answers_nothing_is_not_asked_for_a_name(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote(turn.lesson("close", line_ran="cut_short", homework="Toy homework"))
    world.night()
    turn = await world.turn()
    said = (await world.wrote(turn.lesson("open", evidence=[
        {"kind": "homework_done", "fields": {"outcome": "done"}}, {"kind": "learning:sample", "fields": {"skill": "writing"}}]))).result_str
    assert "it names no" not in said
