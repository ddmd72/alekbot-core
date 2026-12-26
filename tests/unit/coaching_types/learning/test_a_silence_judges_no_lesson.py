"""A closer that only saw a silence says why the talk stopped and never holds a lesson back (`line_rule.py`,
`LineRule.unsaid_by`; COACHING_PLATFORM_RFC §5.3.2): the line's answers and the lesson's own call decide. Over the real hooks,
kernel, fold and store kit. Every value is invented."""
import pytest

from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import (desk_by_the_file, review, said, sheet_of_last,
                                                                               went)
from tests.unit.coaching_types.learning.test_fold_end import MESSAGE, Course, _end


@pytest.fixture
async def course(kit_db, monkeypatch):
    """An evening with one item of the line's three answered, and the learner gone."""
    desk_by_the_file(monkeypatch)
    return await Course(kit_db).evening()


async def _answers(course, *ids):
    turn = await course.says("Línea uno, línea tres.")
    await course.wrote(turn.lesson("record", evidence=[verdict(i, quote="Línea tres") for i in ids]))


async def _silence(course, closer):
    if closer == "fold":
        await course.quiet(_end(course.id, homework_message=MESSAGE, call_sheet=ANY_SHEET))
    else:
        course.night()
        await course.turn("Toy hello")
    assert course.lessons()[-1]["closed_by"] == closer


async def _call(course, ran="yes", *evidence, name="call-a"):
    return await course.wrote((await review(course, sheet_of_last(course), name=name)).lesson(
        "close", line_ran=ran, evidence=[said(i) for i in evidence or ("G01",)]))


@pytest.mark.parametrize("closer", ["fold", "day_end"])
async def test_a_lesson_ended_by_a_silence_with_everything_answered_counts_with_its_call(course, closer):
    await _answers(course, "G01", "G03")
    await _silence(course, closer)
    assert went(course) == [("partial", "owed")] and course.next_line() == "u1:l1"
    await _call(course)
    assert went(course) == [("done", "in")] and course.next_line() == "u1:l2"


@pytest.mark.parametrize("closer", ["fold", "day_end"])
async def test_what_it_left_unanswered_may_be_answered_in_the_call_itself(course, closer):
    await _answers(course, "G01")
    await _silence(course, closer)
    answer = await _call(course, "yes", "G03")
    assert went(course) == [("done", "in")] and "the course goes on to u1:l2" in answer.result_str


@pytest.mark.parametrize("closer", ["fold", "day_end"])
async def test_with_an_answer_missing_it_stays_and_is_blamed_for_nothing(course, closer):
    await _silence(course, closer)
    await _call(course)
    [held] = course.lessons()
    assert went(course) == [("partial", "in")] and course.next_line() == "u1:l1" and not held["flags"]


async def test_why_the_talk_stopped_stays_on_record(course):
    await _answers(course, "G01", "G03")
    await _silence(course, "fold")
    await _call(course)
    assert course.lessons()[-1]["record"]["stopped_words"] == "left without a word"


@pytest.mark.parametrize("closer", ["fold", "day_end"])
async def test_the_tutors_own_word_on_such_a_lesson_is_a_judgement(course, closer):
    """Told of the day after, it was not gone through: the call alone does not make it whole."""
    await _answers(course, "G01", "G03")
    await _silence(course, closer)
    day = course.lessons()[-1]["performed_on"]
    course.night(1 if closer == "fold" else 0)
    await course.wrote((await course.turn()).lesson("report", day=day, line="u1:l1", line_ran="cut_short", stopped="outside",
                                                    call_sheet=None))
    await _call(course)
    assert went(course) == [("partial", "in")] and course.next_line() == "u1:l1"


async def test_a_day_that_ended_with_everything_answered_did_not_break_off(course):
    """The next evening's cards speak of a lesson that broke off only when something of it was left."""
    await _answers(course, "G01", "G03")
    await _silence(course, "day_end")
    assert course.lessons()[-1]["record"]["ran"] == "yes"
