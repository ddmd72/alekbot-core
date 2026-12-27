"""An ordinary lesson read once more, end to end (`COACHING_TALK_READ=lessons`; COACHING_PLATFORM_RFC §5.7, hook 10): the world of
`test_assessment_read_whole_path.py` with a course in its first unit. Every value is a marker."""
from datetime import timedelta

import pytest

from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching_types.learning.lesson_world import LINES, verdict
from tests.unit.coaching_types.learning.test_acquaintance import WEEK
from tests.unit.coaching_types.learning.test_assessment_read_whole_path import ONE, TWO, Course, entry

BAD = "Línea tres mala."


@pytest.fixture
def lessons(monkeypatch):
    monkeypatch.setenv("COACHING_TALK_READ", "lessons")


async def _in_a_unit(kit_db):
    course = await Course(kit_db).begin(LINES)
    await course.wrote((await course.turn()).coaching("start", *WEEK))
    return course


async def _lesson(course):
    await course.says("Toy start.", action="open")
    numbers = [await course.says(f"{ONE} {TWO}"), await course.says(BAD)]
    await course.says("Toy goodbye.", action="close", ran="yes")
    course.model.bricks = [entry("G01", "right", "whole", (ONE, "right", numbers[0]), (TWO, "right", numbers[0])),
                           entry("G03", "wrong", "part", (BAD, "wrong", numbers[1]), missing="toy")]


async def _awaited(course, folded):
    """Whether a plan bound for today would wait for a sitting to be read; the world's runs are all of generation 1."""
    return await course.read_task._queue.unread(USER, SLUG, "learning", 1 + folded, course.today())


async def test_a_lesson_is_read_after_its_fold_and_what_was_missed_gets_its_day(kit_db, lessons):
    course = await _in_a_unit(kit_db)
    day = course.today()
    await _lesson(course)
    await course.fold()
    assert course.quotes() == [] and await course.labels() == {} and await course.turns_kept() != []
    await course.deliver()
    assert all("# What is of a lesson\n" in text for text in course.model.messages) and course.model.messages
    assert course.quotes() == [("G01", "right", ONE), ("G01", "right", TWO), ("G03", "wrong", BAD)]
    assert await course.labels() == {"G01:writing": {"value": "known_paper"}, "G03:writing": {
        "value": "unknown", "next_check": day + timedelta(days=4)}}
    assert await course.turns_kept() == []


@pytest.mark.parametrize("word", [None, "assessments", "off"])
async def test_with_any_other_word_no_lesson_is_kept_or_read(kit_db, monkeypatch, word):
    monkeypatch.delenv("COACHING_TALK_READ", raising=False)
    if word:
        monkeypatch.setenv("COACHING_TALK_READ", word)
    course = await _in_a_unit(kit_db)
    await _lesson(course)
    await course.fold()
    assert await course.turns_kept() == [] and course.queue.waiting == [] and await course.store.talk_read(USER, SLUG) is None


async def test_no_plan_waits_for_a_lesson(kit_db, lessons):
    course = await _in_a_unit(kit_db)
    await _lesson(course)
    assert not await _awaited(course, False)
    await course.fold()
    assert course.queue.waiting and not await _awaited(course, True)


async def test_a_plan_waits_for_a_meeting_of_the_intake_as_before(kit_db, lessons):
    course = await Course(kit_db).intake()
    await course.meeting(ONE)
    assert await _awaited(course, False)
    await course.fold()
    await course.deliver()
    assert not await _awaited(course, True)


# ----------------------------------------------------------------------------- a lesson nobody read


async def _missed(course, id_="G03"):
    await course.says("Toy start.", action="open")
    await course.says(BAD, action="record", evidence=[verdict(id_, "wrong", BAD)])
    await course.says("Toy goodbye.", action="close", ran="yes")


async def _next_fold(course):
    """What the fold of the talk two days later is asked."""
    asked, run = [], course.fold_task._run_fold

    async def listens(user_id, account_id, slug, seqs, blocks, live_state, check=None):
        asked.append(blocks["type_records"])
        return await run(user_id, account_id, slug, seqs, blocks, live_state, check)
    course.fold_task._run_fold = listens
    course.night(2)
    await course.says("Toy chat.")
    await course.fold()
    return asked[0]


async def _fails(course):
    async def down(message):
        raise RuntimeError("toy model down")
    course.model.process = down
    await course.deliver()


async def _switched_off(course):
    course.on = False
    await course.deliver()


async def _task_lost(course):
    course.queue.waiting.clear()
    course.clock.now += timedelta(hours=47)
    await course.read_task._keeper.sweep(USER, await course.host.projects.get_project(USER, SLUG))


@pytest.mark.parametrize("lost", [_fails, _switched_off, _task_lost])
async def test_what_a_reading_that_came_to_nothing_leaves_without_a_label_the_next_fold_names(kit_db, lessons, lost):
    course = await _in_a_unit(kit_db)
    await _missed(course)
    await course.fold()
    await lost(course)
    assert await course.turns_kept() == [] and await course.labels() == {} and course.quotes() == [("G03", "wrong", BAD)]
    asked = await _next_fold(course)
    assert "missed, and no label says how it is held · G03:writing" in asked and "is yours to fill" in asked


async def test_the_fold_before_the_reading_is_not_asked(kit_db, lessons):
    course = await _in_a_unit(kit_db)
    await _missed(course)
    course.night = lambda days: None
    assert "G03:writing" not in (await _next_fold(course)).partition("GAPS")[2].partition("ANSWERS ON RECORD")[0]
