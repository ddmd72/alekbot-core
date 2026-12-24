"""Homework that a lesson's line names (COACHING_PLATFORM_RFC §5.3.4, §5.6.2): while none is set the state of the open lesson
says so, and it goes on the lesson's record in the turn it is told, before any close. Whole evenings through the course's
real hooks and its lesson tool, over the store kit. Every value is a marker."""
import pytest

from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.homework_tonight import NOT_SET
from src.domain.coaching_types.learning.lesson_ops import names_none, says_none
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict

TASK = "Toy homework: two lines"
NAMED = "one toy sentence about the harbour"
LINES = ({"what": "Toy line one", "items": ["G01", "G02"], "homework": NAMED},
         {"what": "Toy line two", "items": ["G04"], "homework": "none, the next lesson is the next day"},
         {"what": "Toy line three", "items": ["G05"]})


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin(LINES)


def _tonight(note):
    return [line for line in note.split("\n") if line.startswith("HOMEWORK TONIGHT")]


async def _opened(world, **args):
    await world.wrote((await world.turn()).lesson("open", **args))
    return await world.turn()


async def _agreed(world, part, text):
    turn = await world.turn()
    await world.wrote(turn.coaching("learning:homework_load", item("set", attribute="learning:homework", key=part,
                                                                   fields={"text": text}, why="Toy reason")))


# ----------------------------------------------------------------------------- the line of the state


async def test_the_state_says_that_the_lines_homework_is_not_set_until_it_is_recorded(world):
    assert _tonight((await world.turn()).note) == []                                # no lesson is open
    turn = await _opened(world)
    assert _tonight(turn.note) == [NOT_SET]
    told = await world.wrote(turn.lesson("record", homework=TASK))
    assert told.result_str == "Tool note: The homework is on the lesson's record."
    turn = await world.turn()
    assert _tonight(turn.note) == [] and world.lessons()[-1]["status"] == "open"
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    assert _tonight((await world.turn()).note) == []


async def test_a_lesson_closed_without_homework_is_asked_for_none(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("close", line_ran="cut_short", stopped="too_much"))
    assert _tonight((await world.turn()).note) == []


@pytest.mark.parametrize("line", ["u1:l2", "u1:l3"])
async def test_a_line_that_names_none_says_nothing(world, line):
    assert _tonight((await _opened(world, line=line)).note) == []


async def test_the_trial_names_no_homework(kit_db):
    world = await LessonWorld(kit_db).begin((), bound_for="intake")
    assert _tonight((await _opened(world)).note) == []


async def test_a_line_taken_up_again_asks_only_for_homework_it_never_set(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    world.night()
    turn = await _opened(world)
    assert _tonight(turn.note) == [NOT_SET]                                         # the first evening set none
    await world.wrote(turn.lesson("close", line_ran="cut_short", homework=TASK))
    world.night()
    turn = await _opened(world)
    assert _tonight(turn.note) == [] and TASK in turn.note                          # it waits, and is said once


async def test_homework_set_on_a_line_that_a_new_version_of_the_plan_words_alike_is_that_lines(world):
    await world.wrote((await _opened(world)).lesson("close", line_ran="cut_short", homework=TASK))
    await world.plan(({"what": "Toy line put first", "homework": NAMED}, *LINES))
    world.night()
    turn = await _opened(world, line="u1:l2")
    assert _tonight(turn.note) == []
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    assert _tonight((await _opened(world, line="u1:l1")).note) == [NOT_SET]


async def test_what_is_agreed_for_homework_stands_beside_it(world):
    await _agreed(world, "load", "one toy message")
    await _agreed(world, "rules", "none before a lesson on the next day")
    assert _tonight((await _opened(world)).note) == [
        f'{NOT_SET}; agreed for homework: "one toy message", "none before a lesson on the next day"']


@pytest.mark.parametrize("part, text", [("rules", "No homework; toy reason"), ("load", "none"),
                                        ("rules", "The learner wants no homework at all")])
async def test_a_learner_who_wants_no_homework_is_offered_none(world, part, text):
    await _agreed(world, part, text)
    assert _tonight((await _opened(world)).note) == []


@pytest.mark.parametrize("text, none", [
    ("none", True), ("None; if a toy event comes, a toy word on it", True), ("no homework", True), ("", True),
    ("-", True), ("none, the next lesson is tomorrow", True), ("none between one toy day and the next", False),
    ("Almost none: at most one line", False), ("no more than one line", False), ("nothing written, one line aloud", False),
    ("one line about no homework", False), ("two lines - none of them long", False)])
def test_only_a_text_that_says_none_and_nothing_more_is_none(text, none):
    assert says_none(text) is none


async def test_a_rule_with_an_exception_is_shown_and_not_taken_for_none(world):
    await _agreed(world, "rules", "none, except on Fridays")
    assert _tonight((await _opened(world)).note) == [f'{NOT_SET}; agreed for homework: "none, except on Fridays"']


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


async def test_none_tonight_ends_the_line_and_leaves_no_homework_waiting(world):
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
    turn = await world.turn()
    assert _tonight(turn.note) == []
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    world.night()
    assert _tonight((await _opened(world)).note) == [NOT_SET]


async def test_a_close_that_says_none_leaves_the_homework_already_set(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("record", homework=TASK))
    await world.wrote((await world.turn()).lesson("close", line_ran="cut_short", homework="none"))
    assert world.lessons()[-1]["record"]["homework"] == TASK


async def test_a_bare_none_among_the_rules_is_no_rule(world):
    await _agreed(world, "rules", "none")
    assert _tonight((await _opened(world)).note) == [f'{NOT_SET}; agreed for homework: "none"']


@pytest.mark.parametrize("text, none", [("none beside the toy call", True), ("None, or the real toy post", True),
                                        ("no more than one line", False), ("one line, none of it copied", False)])
def test_a_line_that_begins_with_none_names_no_homework(text, none):
    assert names_none(text) is none
