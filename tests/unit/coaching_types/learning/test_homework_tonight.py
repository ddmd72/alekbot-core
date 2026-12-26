"""Homework of a lesson (COACHING_PLATFORM_RFC §5.3.4, §5.6.2): the open lesson shows what its line names as a plain field and
reminds of nothing, the homework goes on the lesson's record in the turn it is told, before any close, and what is agreed
of it may be that there is none. Whole evenings through the course's real hooks and its lesson tool, over the store kit.
Every value is a marker."""
import pytest

from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.homework_tonight import agreed_none
from src.domain.coaching_types.learning.lesson_ops import names_none, says_none
from tests.support.coaching_store_kit import value
from tests.support.learning_kit import facts
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict

TASK = "Toy homework: two lines"
NAMED = "one toy sentence about the harbour"
LINES = ({"what": "Toy line one", "items": ["G01", "G02"], "homework": NAMED},
         {"what": "Toy line two", "items": ["G04"], "homework": "none, the next lesson is the next day"},
         {"what": "Toy line three", "items": ["G05"]})


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin(LINES)


async def _opened(world, **args):
    await world.wrote((await world.turn()).lesson("open", **args))
    return await world.turn()


# ----------------------------------------------------------------------------- what the open lesson shows


async def test_the_open_lesson_shows_the_lines_homework_as_a_field_and_reminds_of_nothing_until_it_is_recorded(world):
    turn = await _opened(world)
    assert turn.note.count(f'homework: "{NAMED}"') == 1 and "HOMEWORK" not in turn.note
    told = await world.wrote(turn.lesson("record", homework=TASK))
    assert told.result_str == "Tool note: The homework is on the lesson's record."
    turn = await world.turn()
    assert "HOMEWORK" not in turn.note and world.lessons()[-1]["status"] == "open"
    assert world.lessons()[-1]["record"]["homework"] == TASK


async def test_a_lesson_closed_without_homework_says_so_among_the_last_ones(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("close", line_ran="cut_short", stopped="too_much"))
    assert "; no homework on record" in (await world.turn()).note and "homework" not in world.lessons()[-1]["record"]


async def test_homework_set_when_a_line_is_taken_up_again_waits_and_is_said_once(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    world.night()
    turn = await _opened(world)
    assert TASK not in turn.note
    await world.wrote(turn.lesson("close", line_ran="cut_short", homework=TASK))
    world.night()
    assert (await _opened(world)).note.count(TASK) == 1


# ----------------------------------------------------------------------------- what is agreed of it


@pytest.mark.parametrize("agreed, none", [
    ({}, False), ({"load": "one toy message"}, False), ({"rules": "none before a lesson on the next day"}, False),
    ({"rules": "No homework; toy reason"}, True), ({"load": "none"}, True),
    ({"rules": "The learner wants no homework at all"}, True), ({"load": "one toy message", "rules": "No homework"}, True),
    ({"rules": "No homework, except on Fridays"}, False), ({"load": "none, except on Fridays"}, False),
    ({"rules": "none, except on Fridays"}, False), ({"rules": "none"}, False)])       # a bare none among the rules is no rule
def test_the_learners_homework_is_agreed_to_be_none_only_by_a_text_that_says_so_with_no_exception(agreed, none):
    held = [value(f"val-{part}", "learning:homework", {"text": text}, key=part) for part, text in agreed.items()]
    assert agreed_none(facts(*held)) is none


@pytest.mark.parametrize("text, none", [
    ("none", True), ("None; if a toy event comes, a toy word on it", True), ("no homework", True), ("", True),
    ("-", True), ("none, the next lesson is tomorrow", True), ("none between one toy day and the next", False),
    ("Almost none: at most one line", False), ("no more than one line", False), ("nothing written, one line aloud", False),
    ("one line about no homework", False), ("two lines - none of them long", False)])
def test_only_a_text_that_says_none_and_nothing_more_is_none(text, none):
    assert says_none(text) is none


# ----------------------------------------------------------------------------- the record


async def test_homework_recorded_in_the_lesson_waits_from_that_day_whoever_closes_it(world):
    turn = await _opened(world)
    told = await world.wrote(turn.lesson("record", homework=TASK, evidence=[verdict("G01")]))
    assert "It counts for the lesson on u1:l1" in told.result_str and told.result_str.endswith(texts.HOMEWORK_KEPT)
    world.night()                                                                   # the learner left; code closed it
    turn = await world.turn()
    assert world.lessons()[-1]["closed_by"] == "day_end" and world.lessons()[-1]["record"]["homework"] == TASK
    assert "HOMEWORK · set on Mon 2027-03-08: nothing recorded of it yet" in turn.note


async def test_a_close_leaves_recorded_homework_as_it_is_or_words_it_anew(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("record", homework=TASK))
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    assert world.lessons()[-1]["record"]["homework"] == TASK
    world.night()
    turn = await _opened(world)
    await world.wrote(turn.lesson("record", homework=TASK))
    await world.wrote(turn.lesson("close", line_ran="cut_short", homework="Toy homework: three lines"))
    assert world.lessons()[-1]["record"]["homework"] == "Toy homework: three lines"


async def test_homework_recorded_after_the_close_goes_on_the_days_last_lesson(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    told = await world.wrote((await world.turn()).lesson("record", homework=TASK))
    assert told.result_str == "Tool note: The homework is on the lesson's record."
    assert world.lessons()[-1]["record"]["homework"] == TASK and world.lessons()[-1]["outcome"] == "partial"


async def test_homework_with_no_lesson_today_is_refused_and_the_answers_beside_it_are_kept(world):
    turn = await world.turn()
    none = await turn.lesson("record", homework=TASK, evidence=[verdict("G01")])
    assert none.failed and "no lesson was opened today" in none.result_str and "What was written above stays" in none.result_str
    assert len(world.evidence()) == 1 and world.lessons() == []
    await world.wrote((await _opened(world)).lesson("close", line_ran="cut_short"))
    world.night()
    late = await (await world.turn()).lesson("record", homework=TASK)
    assert late.failed and "the lesson on u1:l1 of 2027-03-08, send report with its day" in late.result_str
    await world.wrote((await world.turn()).lesson("report", day="2027-03-08", homework=TASK))
    assert world.lessons()[-1]["record"]["homework"] == TASK


async def test_a_run_the_learner_is_not_in_sets_no_homework(world):
    await world.wrote((await world.turn()).lesson("open"))
    refused = await (await world.turn(learner=False)).lesson("record", homework=TASK)
    assert refused.failed and texts.REASON_LEARNER_AWAY in refused.result_str
    assert "homework" not in world.lessons()[-1]["record"]


async def test_the_sheet_asks_for_homework_only_when_none_is_on_record(world):
    turn = await _opened(world)
    await world.phrase(turn, "Frase uno")
    await world.wrote(turn.lesson("record", homework=TASK))
    sheet = await world.wrote(turn.tool(kind="block", op="send_sheet", id="B1", scope="lesson"))
    assert "is closed" in sheet.result_str and texts.SHEET_HOMEWORK not in sheet.result_str


# ----------------------------------------------------------------------------- none, said of tonight


async def test_none_tonight_is_on_the_record_and_leaves_no_homework_waiting(world):
    await world.wrote((await _opened(world)).lesson("close", line_ran="cut_short", homework=TASK))
    world.night()
    turn = await _opened(world, line="u1:l3")
    told = await world.wrote(turn.lesson("record", homework="none, the learner asked for none tonight"))
    assert told.result_str == "Tool note: That none is set is on the lesson's record."
    await world.wrote((await world.turn()).lesson("close", line_ran="cut_short"))
    world.night()
    note = (await _opened(world, line="u1:l3")).note
    assert "none tonight" not in note and TASK in note                              # the one really set still waits


async def test_none_tonight_holds_for_that_evening_alone(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("record", homework="none"))
    await world.wrote((await world.turn()).lesson("close", line_ran="cut_short"))
    assert world.lessons()[-1]["record"]["homework"] == "none"
    world.night()
    turn = await _opened(world)
    assert "homework" not in world.lessons()[-1]["record"] and f'homework: "{NAMED}"' in turn.note


async def test_a_close_that_says_none_leaves_the_homework_already_set(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("record", homework=TASK))
    await world.wrote((await world.turn()).lesson("close", line_ran="cut_short", homework="none"))
    assert world.lessons()[-1]["record"]["homework"] == TASK


@pytest.mark.parametrize("text, none", [("none beside the toy call", True), ("None, or the real toy post", True),
                                        ("no more than one line", False), ("one line, none of it copied", False)])
def test_a_line_that_begins_with_none_names_no_homework(text, none):
    assert names_none(text) is none
