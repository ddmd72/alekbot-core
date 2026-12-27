"""The end of a lesson that owes its call (`lesson_desk.py`, COACHING_PLATFORM_RFC §5.6.2): the task as the goodbye gives it
and the call's sheet written anew, asked for once with whatever else the end lacks, and what a close says of a lesson whose
call is still to come. Through `learner_record` over the real kernel and the store kit. Every value is invented."""
import pytest

from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.boxes import LESSON
from src.domain.coaching_types.learning.homework_kept import answered_of
from src.domain.coaching_types.learning.lesson_sheet import sheet_of
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import DAY
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_lesson_owes_its_call import _run

ALL = ("G01", "G02", "G03")
TASK = "Toy task: ring the toy shop."
NEW = {**ANY_SHEET, "situation": "Toy scene as it was met.", "look_for": [{"id": "G02", "moment": "Toy moment two."}]}
ENDED = {"line_ran": "cut_short", "stopped": "outside"}
DONE = {"kind": "homework_done", "fields": {"outcome": "done"}}


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


async def _open(world, *ids):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict(i) for i in ids or ("G01",)]))
    return turn


def _close(turn, **args):
    """The close as it is sent, with nothing filled in and nothing sent again."""
    return turn.once(op="lesson", action="close", **{"call_sheet": None, **args})


def _sheet(world, n=-1):
    return sheet_of(world.lessons()[n]["record"].get("call_sheet"))


@pytest.mark.parametrize("sent, asked, not_asked", [
    ({"homework": TASK}, ("the sheet of the call was not written anew",), ("the task of the call", "stopped_words")),
    ({"call_sheet": NEW}, ("the task of the call is not on record",), ("written anew",)),
    ({"call_sheet": NEW, "homework": "none, toy"}, ("the task of the call is not on record",), ("written anew",)),
    ({}, ("the task of the call", "written anew"), ("stopped_words",)),
    ({"line_ran": "yes", "stopped": None}, ("for G02, G03:", "the task of the call", "written anew"), ("send line_ran",)),
    ({"line_ran": None, "stopped": None}, ("send line_ran", "the task of the call", "written anew"), ("no answer is on record",))])
async def test_a_close_comes_back_once_with_all_it_lacks_and_is_then_taken_as_it_comes(world, sent, asked, not_asked):
    turn = await _open(world)
    first = await _close(turn, **{**ENDED, **sent})
    assert first.failed and world.lessons()[0]["status"] == "open"
    assert all(a in first.result_str for a in asked) and not any(n in first.result_str for n in not_asked)
    second = await world.wrote(_close(turn, **{**ENDED, **sent}))
    assert "is closed: partial" in second.result_str and world.lessons()[0]["status"] == "closed"


async def test_a_close_with_all_of_it_is_taken_at_once_and_its_sheet_takes_the_place_of_the_openings(world):
    turn = await _open(world)
    done = await world.wrote(_close(turn, homework=TASK, call_sheet=NEW, **ENDED))
    assert texts.SHEET_KEPT.strip() in done.result_str and world.lessons()[0]["record"]["homework"] == TASK
    assert _sheet(world).situation == "Toy scene as it was met."


async def test_the_second_close_brings_back_nothing_the_first_had_so_its_sheet_is_not_lost(world):
    turn = await _open(world)
    assert (await _close(turn, call_sheet=NEW, **ENDED)).failed
    await world.wrote(_close(turn, homework=TASK, **ENDED))
    assert _sheet(world).ids == ("G02",) and world.lessons()[0]["record"]["homework"] == TASK


async def test_a_sheet_that_does_not_hold_leaves_the_lesson_closed_and_the_old_one_in_its_place(world):
    turn = await _open(world)
    done = await _close(turn, homework=TASK, call_sheet={**NEW, "settled": ""}, **ENDED)
    assert "The call_sheet was not kept: it has no settled." in done.result_str and not done.failed
    assert world.lessons()[0]["status"] == "closed" and _sheet(world).ids == ("G01",)
    alone = await world.wrote(_close(turn, call_sheet=NEW))
    assert "judged again" not in alone.result_str and _sheet(world).ids == ("G02",)


async def test_a_turn_run_again_and_a_later_turn_are_asked_anew(world):
    assert (await _close(await _open(world), **ENDED)).failed
    for again in (True, False):
        assert (await _close(await world.turn(again=again), **ENDED)).failed


async def test_a_lesson_of_today_reported_whole_is_asked_the_same_and_one_of_a_past_day_is_not(world):
    turn = await world.turn()
    whole = dict(op="lesson", action="report", call_sheet=None, **ENDED)
    asked = await turn.once(evidence=[verdict("G01")], **whole)
    assert asked.failed and "the task of the call" in asked.result_str and "written anew" in asked.result_str
    await world.wrote(turn.once(**{**whole, "homework": TASK, "call_sheet": NEW}))
    assert _sheet(world).ids == ("G02",) and world.lessons()[0]["record"]["homework"] == TASK
    world.night(3)
    past = await world.wrote((await world.turn()).once(**whole, day="2027-03-09", line="u1:l1"))
    assert "is closed" in past.result_str


async def test_a_lesson_whose_call_is_in_already_is_asked_for_neither(world):
    turn = await _open(world, *ALL)
    fed = await world.kernel.sittings.feed(_run(world), LESSON, lambda record: {"call": "in"})
    assert not isinstance(fed, str)
    done = await world.wrote(_close(turn, line_ran="yes"))
    assert "is closed: done. The next line is u1:l2." in done.result_str


# ----------------------------------------------------------------------------- what a close says


async def test_held_with_the_call_alone_missing_is_said_to_be_no_failure(world):
    said = (await world.wrote(_close(await _open(world, *ALL), line_ran="yes", homework=TASK, call_sheet=NEW))).result_str
    assert "is closed: partial. That is no failure" in said and "no answer is on record" not in said


async def test_answers_missing_are_named_beside_the_call_that_is_still_to_come(world):
    turn = await _open(world, "G01")
    sent = dict(line_ran="yes", homework=TASK, call_sheet=NEW)
    assert (await _close(turn, **sent)).failed
    said = (await world.wrote(_close(turn, **sent))).result_str
    assert "no answer is on record for G02, G03" in said and "Its own call with Lelik is still to come as well" in said


async def test_an_old_lesson_is_told_nothing_of_a_call(world):
    await _open(world, "G01")
    [key] = world.kit.raw("coaching_sittings")
    del world.kit.raw("coaching_sittings")[key]["record"]["call"]
    said = (await world.wrote(_close(await world.turn(), **ENDED))).result_str
    assert "is closed: partial" in said and "Lelik" not in said


# ----------------------------------------------------------------------------- the phrase sheet


async def test_the_phrase_sheet_that_ends_a_lesson_says_what_is_still_owed(world):
    turn = await _open(world)
    await world.phrase(turn, "Toy phrase one")
    said = (await world.wrote(turn.tool(op="send_sheet", scope="lesson"))).result_str
    assert texts.sheet_owes(True).strip() in said and world.lessons()[0]["closed_by"] == "sheet"
    await world.wrote(_close(turn, homework=TASK, call_sheet=NEW))
    assert _sheet(world).ids == ("G02",) and world.lessons()[0]["record"]["homework"] == TASK


async def test_the_phrase_sheet_asks_for_the_sheet_alone_when_the_task_was_given(world):
    turn = await _open(world)
    await world.phrase(turn, "Toy phrase one")
    await world.wrote(turn.lesson("record", homework=TASK))
    said = (await world.wrote(turn.tool(op="send_sheet", scope="lesson"))).result_str
    assert texts.sheet_owes(False).strip() in said


async def test_the_phrase_sheet_after_a_close_that_came_back_ends_nothing_and_loses_nothing_of_that_close(world):
    turn = await _open(world)
    await world.phrase(turn, "Toy phrase one")
    assert (await _close(turn, call_sheet=NEW, **ENDED)).failed
    said = (await world.wrote(turn.tool(op="send_sheet", scope="lesson"))).result_str
    assert texts.CLOSE_STILL_OWED in said and world.lessons()[0]["status"] == "open" and _sheet(world).ids == ("G01",)
    await world.wrote(_close(turn, homework=TASK, **ENDED))                     # and what it had is not asked for again
    [held] = world.lessons()
    assert _sheet(world).ids == ("G02",) and held["record"]["homework"] == TASK
    assert (held["closed_by"], held["record"]["ran"], held["record"]["stopped"]) == ("tutor", "cut_short", "outside")


# ----------------------------------------------------------------------------- one truth for homework


async def test_the_word_that_they_did_it_is_of_no_lesson_with_a_call(world):
    await world.wrote(_close(await _open(world), homework=TASK, call_sheet=NEW, **ENDED))
    world.night()
    await world.wrote((await world.turn()).lesson("record", evidence=[DONE]))
    assert not world.evidence()[-1]["about"]
    held = (await world.store.sittings_since(USER, SLUG, DAY)).records
    assert held and answered_of(held, world.today(), ()) is None
    assert "nothing recorded of it yet" not in (await world.turn()).note
