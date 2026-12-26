"""The review of a call that opened with a lesson's sheet (COACHING_PLATFORM_RFC §5.6.2): what its run is given, what the
marks of the call carry, and what the next talk is told of its lesson (`tutor_call_review_task.py`, `call_unread.py`,
`call_found.py`). The world is `test_call_review_again.py`'s. Every value is invented."""
import pytest

from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning import kept_call, tutor_call_review_texts
from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.kept_call import (SHEET_OPENED, TASK_FIELD, CallTask, opened_from, with_sheet,
                                                          with_task)
from src.domain.coaching_types.learning.lesson_sheet import OpenedSheet, parse_sheet
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.tutor_call_review_texts import names_words_due, with_must_say
from src.domain.untrusted_text import EXTERNAL_REMINDER
from src.services.coaching_types.learning.tutor_call_review_task import MAX_REVIEW_TRIES, TutorCallReviewTask
from tests.support.coaching_store_kit import USER
from tests.unit.coaching_types.learning.lesson_world import EVENING
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import RAW, SHEET, desk_by_the_file, evening, went
from tests.unit.coaching_types.learning.test_call_review_again import DONE, FAILED, PATH, SAID, SAMPLE, VERDICT, _world

LINE = SittingLine("plan-1", 1, "u1", 1, "u1:l1")
PLAIN = render_call_text_file("Toy call", EVENING, 60, "", [CallTextEntry(line, "Partner marker") for line in SAID])
CHECKS = parse_sheet({**RAW, "look_for": [{"id": "CHK001", "moment": "Toy moment."}]}, ("CHK001",))


@pytest.fixture
async def called(kit_db, monkeypatch):
    """`called(play, *results)`: a course whose evening is over and whose call, opened with its sheet, was sent."""
    desk_by_the_file(monkeypatch)

    async def begin(play, *results):
        w = await _world(kit_db, play, results)
        w.opened = await evening(w.course, "G01", "G02", "G03")
        w.task._workspace.seed(USER, PATH, with_sheet(PLAIN, w.opened), origin="tutor_call")
        w.task._clock = w.course.clock
        return w
    return begin


async def _nothing(turn, run):
    return None


def _marks(w):
    return [e for e in w.course.evidence() if e["evidence_kind"] == "learning:call_unread"]


async def test_the_run_gets_the_sheet_with_its_lesson_and_its_close_counts_for_that_lesson(called):
    async def play(turn, run):
        done = await turn.lesson("close", evidence=[VERDICT, SAMPLE], line_ran="yes")
        assert not done.failed, done.result_str

    w = await called(play, DONE)
    assert await w.deliver() == ({"status": "reviewed"}, 200)
    [given] = w.runs.given
    assert opened_from(given["run_file"].about[SHEET_OPENED]) == w.opened and TASK_FIELD not in given["run_file"].about
    header = given["turn_event"].header
    for said in (EXTERNAL_REMINDER, tutor_call_review_texts.SHEET_HEADING, "call_gives", "line_ran", "lang-call-review"):
        assert said in header
    assert "must_say_today" not in header and went(w.course) == [("done", "in")] and _marks(w) == []
    w.course.night()
    found = (await w.course.turn()).note
    assert "it was the call of the lesson of 2027-03-08: what it was for came up, and the lesson's call is in" in found


async def test_a_call_that_never_came_to_what_it_was_for_leaves_the_lesson_owing_and_the_next_talk_reads_it(called):
    async def play(turn, run):
        await turn.lesson("close", evidence=[SAMPLE], line_ran="cut_short")

    w = await called(play, DONE)
    await w.deliver()
    w.course.night()
    note = (await w.course.turn()).note
    assert went(w.course) == [("partial", "owed")] and _marks(w) == []
    assert "the lesson of 2027-03-08: what it was for never came up, and the lesson still owes a call" in note


async def test_a_review_that_never_said_how_the_call_went_leaves_the_mark_that_it_was_read(called):
    async def play(turn, run):
        await turn.lesson("record", evidence=[VERDICT])

    w = await called(play, DONE)
    assert await w.deliver() == ({"status": "reviewed"}, 200)
    [mark] = _marks(w)
    assert (mark["fields"], mark["about"]) == ({"outcome": "read"}, [w.opened.lesson]) and went(w.course) == [("partial", "owed")]
    assert "was not read" not in (await w.course.turn()).note


async def test_a_call_nobody_could_read_is_marked_with_its_lesson_which_does_not_count_meanwhile(called):
    w = await called(_nothing, *[FAILED] * MAX_REVIEW_TRIES)
    for _ in range(MAX_REVIEW_TRIES):
        await w.deliver()
    [mark] = _marks(w)
    assert mark["about"] == [w.opened.lesson] and mark["fields"]["line"].startswith("u1:l1 ")
    note = (await w.course.turn()).note
    assert "The call of 2027-03-08 was not read to its end (the call of the lesson of 2027-03-08)" in note
    assert "does not count before its call is read" in note and "The line it was held for" not in note


_NO_LESSON = "no lesson is written or judged by it"


@pytest.mark.parametrize("text, has, has_not", [
    (with_sheet(PLAIN, OpenedSheet("2027-03-08:lesson:1", LINE, SHEET)), "line_ran", _NO_LESSON),
    (with_sheet(PLAIN, OpenedSheet("2027-03-08:lesson:1", LINE, CHECKS)), "CHK001", _NO_LESSON),
    (with_must_say(with_task(PLAIN, CallTask("Toy task", None, Measure.INTAKE)), ()), "coach-intake", "line_ran"),
    (with_task(PLAIN, CallTask("Toy task", None, Measure.UNIT)), "coach-unit-end", "line_ran"),
    (with_task(PLAIN, CallTask("Toy task", None)), "of no plan line", "line_ran"),
    (with_must_say(with_task(PLAIN, CallTask("Toy task", LINE)), (MustSayWord("W1", "Toy word"),)), "must_say_today", "line_ran"),
    (with_must_say(PLAIN, (MustSayWord("W1", "Toy word"),)), "no sheet and no task", "line_ran"),
    (PLAIN, "no sheet and no task", "must_say_today"),
], ids=["sheet", "sheet-with-checks", "intake", "unit", "talk", "old-line", "old-list", "nothing"])
def test_the_header_tells_of_the_file_what_the_file_holds(text, has, has_not):
    header = TutorCallReviewTask._of_course(PATH, text, None, (), "")["turn_event"].header
    assert has in header and has_not not in header
    assert ("must_say_today" in header) == names_words_due(text)
    assert (_NO_LESSON in header) == (tutor_call_review_texts.SHEET_HEADING not in text)


@pytest.mark.parametrize("text, named", [(PLAIN, False), (with_must_say(PLAIN, ()), False),
                                         (with_must_say(PLAIN, (MustSayWord("W1", "Toy word"),)), True)])
def test_a_list_of_words_is_told_of_only_when_the_file_names_one(text, named):
    assert names_words_due(text) is named


def test_the_heading_the_review_is_told_of_is_the_one_the_file_has():
    assert tutor_call_review_texts.SHEET_HEADING == kept_call.SHEET_HEADING
