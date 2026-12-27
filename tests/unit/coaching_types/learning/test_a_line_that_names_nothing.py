"""A line that names no ids, ended by a silence (`line_rule.py`, COACHING_PLATFORM_RFC §5.3.2): one answer or one saved word does not
say that it was run, so somebody's word decides, the coach's or that of the call's review. Over the real hooks, kernel, fold and
store kit. Every value is invented."""
import pytest

from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import review, sheet_of_last, went
from tests.unit.coaching_types.learning.test_fold_end import MESSAGE, Course, _end

NAMELESS = ({"what": "Toy line one"}, {"what": "Toy line two"})


@pytest.fixture
async def course(kit_db):
    held = await Course(kit_db).begin(NAMELESS)
    await held.host.projects.set_bound_channel(USER, SLUG, "C_TOY")
    await held.wrote((await held.turn()).coaching(
        "start", item("set", attribute="learning:language", value="es"), item("set", attribute="availability", key="window",
                                                                              value="18:30")))
    return held


async def _silent(course, closer="day_end"):
    """An evening with one answer, and the learner gone."""
    turn = await course.says("Línea uno de prueba.")
    await course.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    if closer == "fold":
        await course.quiet(_end(sorted(course.kit.raw("coaching_sittings"))[-1], homework_message=MESSAGE, call_sheet=ANY_SHEET))
    else:
        course.night()
        await course.turn("Toy hello")
    assert course.lessons()[-1]["closed_by"] == closer


@pytest.mark.parametrize("closer", ["fold", "day_end"])
async def test_one_answer_before_a_silence_is_not_the_whole_line(course, closer):
    await _silent(course, closer)
    note = (await course.turn("Toy hello")).note
    assert went(course) == [("partial", "owed")] and course.lessons()[0]["record"].get("ran") != "yes"
    assert "all of it is answered" not in note


@pytest.mark.parametrize("ran, stands, line", [("yes", ("done", "in"), "u1:l2"), ("cut_short", ("partial", "owed"), "u1:l1")])
async def test_the_word_of_the_calls_review_decides(course, ran, stands, line):
    await _silent(course)
    await course.wrote((await review(course, sheet_of_last(course))).lesson("close", line_ran=ran))
    assert went(course) == [stands] and course.next_line() == line


async def test_the_tutors_own_word_decides_before_the_call(course):
    await _silent(course)
    day = course.lessons()[0]["performed_on"]
    await course.wrote((await course.turn()).lesson("report", day=day, line="u1:l1", line_ran="cut_short", stopped="outside",
                                                    call_sheet=None))
    await course.wrote((await review(course, sheet_of_last(course))).lesson("close", line_ran="yes"))
    assert went(course) == [("partial", "in")] and course.next_line() == "u1:l1"


async def test_a_lesson_that_a_saved_word_opened_and_nobody_held_is_never_all_answered(course):
    turn = await course.says("Línea uno de prueba.")
    await course.wrote(turn.tool(kind="word", op="add", word="línea uno", meaning="toy", block="B01"))
    course.night()
    await course.turn("Toy hello")
    assert went(course) == [("partial", "owed")] and "ran" not in course.lessons()[0]["record"]
    assert "all of it is answered" not in (await course.turn("Toy hello")).note


async def test_an_old_open_lesson_is_not_done_by_the_days_end_without_a_call(course):
    """One of before lessons had calls: its record has no field for it."""
    turn = await course.says("Línea uno de prueba.")
    await course.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    stored = course.kit.raw("coaching_sittings")
    key = sorted(stored)[-1]
    stored[key]["record"] = {k: v for k, v in stored[key]["record"].items() if k not in ("call", "call_sheet")}
    course.night()
    await course.turn("Toy hello")
    assert went(course) == [("partial", None)] and course.next_line() == "u1:l1"
