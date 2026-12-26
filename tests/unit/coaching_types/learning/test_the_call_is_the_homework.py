"""The homework of a lesson with a call is that call (`homework_kept.homework_is_in`, COACHING_PLATFORM_RFC §5.4.9, §5.6.2): once it
is in, no task is given, asked for or written, whoever ends the lesson. Over the real hooks, kernel, fold, kept texts and store
kit. Every value is invented."""
import pytest

from src.domain.coaching_types.learning import lesson_texts as texts
from tests.unit.coaching_types.learning.lesson_world import ANY_SHEET, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import (desk_by_the_file, review, said, sheet_of_last,
                                                                               went)
from tests.unit.coaching_types.learning.test_fold_end import MESSAGE, Course, _end


@pytest.fixture
async def course(kit_db, monkeypatch):
    desk_by_the_file(monkeypatch)
    return await Course(kit_db).evening()


async def _call_in(course):
    await course.wrote((await review(course, sheet_of_last(course))).lesson("close", line_ran="yes", evidence=[said("G01")]))
    assert went(course)[-1][1] == "in"


async def test_a_task_kept_for_the_morning_is_not_posted_once_the_call_is_in(course):
    await course.quiet(_end(course.id, homework_message=MESSAGE, call_sheet=ANY_SHEET))
    assert course.lessons()[-1]["kept_text"]["text"] == MESSAGE
    await _call_in(course)
    await course.due()
    assert not course.posted and "homework" not in course.lessons()[-1]["record"]
    assert MESSAGE.splitlines()[0] not in (await course.turn("Toy hello")).note


async def test_a_task_kept_while_the_call_came_in_is_not_posted_either(course):
    """The fold read the lesson before the review wrote, and kept its text after it."""
    look_at = course.texts.look_at

    async def late(*args):
        await _call_in(course)
        await look_at(*args)
    course.texts.look_at = late                     # `keep` queues the look first
    await course.quiet(_end(course.id, homework_message=MESSAGE, call_sheet=ANY_SHEET))
    course.texts.look_at = look_at
    assert course.lessons()[-1]["kept_text"]["text"] == MESSAGE
    assert await course.due() == {"left": "nothing_owed"} and not course.posted
    assert MESSAGE.splitlines()[0] not in (await course.turn("Toy hello")).note


@pytest.mark.parametrize("ended", [False, True])
async def test_the_fold_asks_for_no_homework_of_a_lesson_whose_call_is_in(course, ended):
    await _call_in(course)
    if ended:
        await course.wrote((await course.says("Toy good night")).lesson("close", line_ran="yes", evidence=[
            verdict("G03", quote="Toy good night")]))
        await course.quiet()
        assert "lesson_end" not in course.requests[-1]
        return
    await course.quiet(_end(course.id, homework_message=MESSAGE))
    assert "was not ended" in course.requests[-1] and "homework_message" not in course.requests[-1]
    [held] = course.lessons()
    assert held["closed_by"] == "fold" and held.get("kept_text") is None and "homework" not in held["record"]


@pytest.mark.parametrize("action, more", [("record", {}), ("close", {"line_ran": "cut_short", "stopped": "outside", "call_sheet": None})])
async def test_the_tutors_homework_is_not_taken_once_the_call_is_in(course, action, more):
    await _call_in(course)
    answer = await (await course.says("Toy good night")).once(op="lesson", action=action, homework="Toy task two", **more)
    assert not answer.failed and texts.HOMEWORK_IS_IN in answer.result_str
    assert "homework" not in course.lessons()[-1]["record"]


async def test_a_sheet_sent_after_it_is_said_to_be_practice(course):
    await _call_in(course)
    answer = await course.wrote((await course.turn()).once(op="lesson", action="record", call_sheet=ANY_SHEET))
    assert texts.SHEET_FOR_PRACTICE in answer.result_str and texts.SHEET_KEPT not in answer.result_str
