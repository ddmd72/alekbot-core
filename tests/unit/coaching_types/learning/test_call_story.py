"""What a call's review keeps of the call's story, and the paces it is given (COACHING_PLATFORM_RFC §5.6.2; `call_found.py`,
`call_pace.py`). The course and the runs are the real ones (`day_course.py`, `test_call_found.py`). Every person, place and
number is invented."""
from datetime import timedelta

import pytest

from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching_types.learning.call_pace import (PACES_HEADING, PACES_IN_REVIEW, CallPaces, pace_kept, paces_in,
                                                          paces_of, with_pace, with_paces)
from src.domain.coaching_types.learning.kept_call import learner_lines, task_of, with_task
from src.domain.coaching_types.learning.tutor_call_review_texts import with_must_say
from src.domain.coaching_types.learning.tutor_lesson_opening import LessonOpening
from src.domain.voice_pace import VoicePace
from tests.unit.coaching.write_world import DAY
from tests.unit.coaching_types.learning.day_course import DayCourse
from tests.unit.coaching_types.learning.lesson_world import EVENING
from tests.unit.coaching_types.learning.test_call_found import error, review, sample
from tests.unit.coaching_types.learning.test_call_pace import (BEGAN, PATH, SAID, SLOW, TASK, TOLD, VERY_SLOW, Outcome, _world,
                                                               change, report)
from tests.unit.coaching_types.learning.test_call_review_again import DONE
from tests.unit.coaching_types.learning.test_tutor_call_service import CALL_TEXT, KEPT, NAME, sending_world
from tests.support.coaching_store_kit import USER

STORY = "Lelik was a toy neighbour; they agreed on the toy ladder; the learner said a toy fact"
TITLE = "WHAT HAPPENED IN THE LAST CALL, Mon 2027-03-08"


@pytest.fixture
async def course(kit_db):
    return await DayCourse(kit_db).begin()


async def _reviewed(course, *evidence, name=None):
    turn = await review(course, name=name)
    await course.wrote(turn.lesson("record", evidence=list(evidence)))


async def _note(course):
    return (await course.turn()).note


async def test_the_story_stands_before_the_next_lesson_in_it_and_after_it(course):
    await _reviewed(course, {**sample(), "note": STORY})
    course.night()
    assert f"{TITLE}, as its review noted it" in await _note(course) and STORY in await _note(course)
    turn = await course.turn()
    await course.wrote(turn.lesson("open"))
    assert STORY in await _note(course)
    await course.wrote(turn.lesson("close", line_ran="cut_short"))
    course.night()
    assert STORY in await _note(course)
    course.night(30)
    assert STORY not in await _note(course)


async def test_an_ordinary_days_message_has_it_and_a_call_reviewed_later_takes_its_place(course):
    await _reviewed(course, {**sample(), "note": STORY})
    await course.agree("tuesday")
    day = await course.day(DAY + timedelta(days=1))
    assert day.lines[0] == "row: practice" and STORY in day.note
    await _reviewed(course, {**sample(), "note": "Lelik was the ticket clerk"}, name=f"call-{course.today()}-1930-b")
    note = await _note(course)
    assert "the ticket clerk" in note and STORY not in note


async def test_the_note_of_a_mistake_tells_no_story_and_a_call_with_no_note_has_no_line(course):
    await _reviewed(course, {**error(), "note": "the right form is toy form"}, sample())
    assert "WHAT HAPPENED" not in await _note(course)


async def test_with_no_sample_the_note_of_what_went_well_is_told_beside_what_went_wrong(course):
    await _reviewed(course, {"kind": "verdict", "quote": "number two", "note": STORY,
                             "fields": {"skill": "speaking", "item": "G01", "verdict": "right"}}, error())
    note = await _note(course)
    assert "went wrong" in note and note.index("went wrong") < note.index(STORY)


# ----------------------------------------------------------------------------- the paces, as values


def test_the_review_is_given_the_pace_the_call_began_at_and_each_one_asked_for():
    paces = paces_of(report(change(VERY_SLOW, 3, outcome=Outcome.AT_LIMIT), change(SLOW, 7, by_caller=False),
                            started=VERY_SLOW), BEGAN)
    text = with_paces("Toy text", paces)
    assert paces_in(text) and "- began at: very_slow\n" in text
    first, second = [line for line in text.split("\n") if line.startswith("- asked for: ")]
    assert "very_slow" in first and "in minute 3, by the learner" in first and "end of his range" in first
    assert "slow" in second and "in minute 7" in second and "by the learner" not in second


def test_the_file_reads_as_before_for_a_reader_that_knows_nothing_of_the_paces():
    said = render_call_text_file("Toy call", EVENING, 600, "", [CallTextEntry(line, "Partner marker") for line in SAID])
    text = with_must_say(with_task(with_pace(with_paces(said, CallPaces(SLOW)), TOLD), TASK), ())
    assert (pace_kept(text), task_of(text)) == (TOLD, TASK) and learner_lines(text) == learner_lines(said)


def test_with_nothing_reported_it_is_the_pace_the_call_was_given_and_a_call_of_no_course_has_none():
    assert paces_of(None, BEGAN) is None
    assert LessonOpening("toy", (), pace=SLOW).call_paces == CallPaces(SLOW)
    assert LessonOpening("toy", ()).call_paces is None
    assert LessonOpening("toy", (), pace=SLOW, paces=CallPaces(VERY_SLOW)).call_paces == CallPaces(VERY_SLOW)


async def test_the_kept_file_has_the_paces_and_the_learners_copy_does_not():
    w = sending_world()
    await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Toy call", opening=LessonOpening("vokabeln", (), TASK, VERY_SLOW))
    assert "- began at: very_slow" in w.store.live_text("u1", KEPT)
    assert PACES_HEADING.encode() not in w.notes.files[0]["data"]


async def test_the_reviews_header_says_which_way_slower_is_and_only_where_the_file_has_them(kit_db):
    w = await _world(kit_db, results=[DONE, DONE])
    await w.deliver()
    plain = with_must_say(with_task(with_paces(render_call_text_file(
        "Toy call", EVENING, 600, "", [CallTextEntry(line, "Partner marker") for line in SAID]), CallPaces(VERY_SLOW)), TASK), ())
    w.task._workspace.seed(USER, PATH, plain, origin="tutor_call")
    await w.deliver()
    before, after = (given["turn_event"].header for given in w.runs.given)
    assert PACES_IN_REVIEW not in before and PACES_IN_REVIEW in after
    assert ", ".join(pace.value for pace in VoicePace) in after and "from the slowest up" in after
