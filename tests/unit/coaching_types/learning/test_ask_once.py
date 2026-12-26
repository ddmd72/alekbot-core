"""The one-time question of a plan's line (`ask_once`, COACHING_PLATFORM_RFC §5.3.4, §5.6.2): it stands in the open lesson as
a plain field of its line, and a lesson that ends without it hands it to the planning of the next. Whole evenings through
the course's real hooks and its lesson tool, over the store kit. Every value is a marker."""
import pytest

from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.ask_once import ASKED, LEFT, ask_once, marked, question_of, waiting
from tests.support.learning_kit import facts
from tests.unit.coaching.write_world import DAY
from tests.unit.coaching_types.learning.lesson_world import LessonWorld

ASK, OTHER = "Toy question one: morning or evening?", "Toy question two: alone or in a group?"
LINES = ({"what": "Toy line one", "items": ["G01"], "ask_once": ASK}, {"what": "Toy line two", "items": ["G04"]},
         {"what": "Toy line three", "items": ["G05"], "ask_once": OTHER})
LEFT_ONE = LEFT.format(day=DAY.isoformat(), name="u1:l1", text=f'"{ASK}"')


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin(LINES)


def _said(note):
    return [line for line in note.split("\n") if line.startswith("ASK ONCE")]


async def _state(world, **run):
    return _said((await world.turn(**run)).note)


async def _opened(world, **args):
    await world.wrote((await world.turn()).lesson("open", **args))
    return await world.turn()


async def _ended(world, **args):
    turn = await _opened(world, **args)
    await world.wrote(turn.lesson("close", line_ran="cut_short", next_line="u1:l2"))


# ----------------------------------------------------------------------------- the state


async def test_the_question_stands_in_the_open_lesson_as_a_field_of_its_line_alone_and_can_be_marked(world):
    assert await _state(world) == []                                    # it stands in the next line itself
    turn = await _opened(world)
    assert _said(turn.note) == [] and turn.note.count(f'ask_once: "{ASK}"') == 1
    told = await world.wrote(turn.lesson("record", asked_once="u1:l1"))
    assert told.result_str == f"Tool note: {texts.QUESTION_MARKED}".rstrip()
    assert world.lessons()[-1]["record"]["asked_once"] == ASK
    turn = await world.turn()
    assert _said(turn.note) == []
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    assert await _state(world) == [ASKED.format(name="u1:l1", day=DAY.isoformat())]


async def test_a_lesson_that_ends_without_it_hands_it_to_the_next(world):
    await _ended(world)
    assert await _state(world) == [LEFT_ONE]
    world.night()
    turn = await _opened(world)
    # a plain line in place of the reminder, and the mark finds it
    assert _said(turn.note) == [] and turn.note.count(LEFT_BY_AN_EARLIER) == 1
    await world.wrote(turn.lesson("close", line_ran="cut_short", asked_once="u1:l1"))
    assert world.lessons()[-1]["record"]["asked_once"] == ASK
    assert await _state(world) == []


async def test_a_lesson_code_closed_hands_it_on_too(world):
    await _opened(world)
    world.night()
    turn = await world.turn()
    assert world.lessons()[0]["closed_by"] == "day_end"
    assert _said(turn.note) == []                       # the line is the next one again, and holds its question


async def test_one_that_a_line_still_to_come_holds_is_not_said_twice(world):
    await _ended(world)
    await world.plan(({"what": "Toy line two", "items": ["G04"], "ask_once": ASK}, LINES[2]))
    assert await _state(world) == []


async def test_a_question_whose_line_the_new_plan_dropped_is_named_by_the_plan_it_was_in(world):
    await _ended(world)
    await world.plan((LINES[1], LINES[2]))
    [said] = await _state(world)
    assert "u1:l1 of plan-1" in said and ASK in said
    await world.wrote((await world.turn()).lesson("record", asked_once="u1:l1 of plan-1"))
    assert await _state(world) == []


async def test_the_next_line_says_that_its_question_was_asked(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("close", line_ran="cut_short", asked_once="u1:l1"))
    assert await _state(world) == [ASKED.format(name="u1:l1", day=DAY.isoformat())]


async def test_a_run_that_decides_nothing_about_a_lesson_is_not_told(world):
    await _ended(world)
    assert await _state(world, learner=False, origin="background:coaching_day") == []


async def test_the_trial_has_no_question(kit_db):
    world = await LessonWorld(kit_db).begin((), bound_for="intake")
    assert _said((await _opened(world)).note) == []


# ----------------------------------------------------------------------------- the question in an open lesson


LEFT_BY_AN_EARLIER = f'question of u1:l1, left from the lesson of {DAY.isoformat()}, not asked yet: "{ASK}"'


async def _next_lesson(world, line, **left):
    """The note of a later evening's lesson on `line`, the first line's having ended as `left` says."""
    await world.wrote((await _opened(world)).lesson("close", line_ran="cut_short", next_line="u1:l2", **left))
    world.night()
    return (await _opened(world, line=line)).note


@pytest.mark.parametrize("line, left, own, before", [
    ("u1:l2", {"asked_once": "u1:l1"}, None, False),                    # no question of tonight's, none left
    ("u1:l2", {}, None, True),                                          # none of tonight's, an older one open
    ("u1:l3", {"asked_once": "u1:l1"}, "not asked yet", False),
    ("u1:l3", {}, "not asked yet", True),                               # both
    ("u1:l1", {"asked_once": "u1:l1"}, "asked", False),                 # tonight's was asked in the lesson before
    ("u1:l1", {}, "not asked yet", False),                              # tonight's is the one that was left: said once
])
async def test_an_open_lesson_shows_whether_its_question_was_asked_and_one_left_from_before(world, line, left, own, before):
    note = await _next_lesson(world, line, **left)
    [opened] = [said for said in note.split("\n") if "opened " in said and f"line {line}" in said]
    assert [how for how in ("asked", "not asked yet") if opened.endswith(f" · its ask_once question: {how}")] == ([own] if own else [])
    assert (own is not None) == ('ask_once: "' in opened)
    assert note.split("\n").count(LEFT_BY_AN_EARLIER) == int(before)
    assert _said(note) == []


async def test_a_question_marked_in_the_open_lesson_is_asked_from_the_next_turn_on(world):
    turn = await _opened(world)
    assert " · its ask_once question: not asked yet" in turn.note
    await world.wrote(turn.lesson("record", asked_once="u1:l1"))
    note = (await world.turn()).note
    assert " · its ask_once question: asked" in note and "not asked yet" not in note


# ----------------------------------------------------------------------------- the mark


async def test_the_opening_the_report_and_a_lesson_closed_take_the_mark_too(world):
    turn = await world.turn()
    told = await world.wrote(turn.lesson("open", asked_once="U1:L1"))
    assert "is open." in told.result_str and told.result_str.endswith(texts.QUESTION_MARKED.rstrip())
    await world.wrote((await world.turn()).lesson("close", line_ran="yes", next_line="u1:l3"))
    turn = await world.turn()
    await world.wrote(turn.lesson("report", line="u1:l1", homework="Toy homework", asked_once=OTHER))   # by its words
    [lesson] = world.lessons()
    assert lesson["record"]["asked_once"] == f"{ASK} | {OTHER}" and lesson["record"]["homework"] == "Toy homework"


async def test_the_only_one_that_waits_is_meant_whatever_it_is_called(world):
    turn = await _opened(world)
    await world.wrote(turn.lesson("record", asked_once="yes"))
    assert world.lessons()[-1]["record"]["asked_once"] == ASK


async def test_a_name_that_tells_none_marks_none_and_holds_up_no_close(world):
    await _ended(world)
    turn = await _opened(world, line="u1:l3")
    told = await turn.lesson("record", asked_once="toy")
    assert told.failed and 'goes by "toy"' in told.result_str and "u1:l3, u1:l1" in told.result_str
    told = await world.wrote(turn.lesson("close", line_ran="cut_short", asked_once="toy"))
    assert 'goes by "toy"' in told.result_str and world.lessons()[-1]["status"] == "closed"
    assert not any(lesson["record"].get("asked_once") for lesson in world.lessons())


async def test_a_mark_with_no_lesson_to_hold_it_says_so(world):
    told = await (await world.turn()).lesson("record", asked_once="u1:l1")
    assert told.failed and texts.REASON_NOTHING_MARKED in told.result_str


async def test_a_mark_with_nothing_waiting_says_so(kit_db):
    world = await LessonWorld(kit_db).begin()
    told = await (await _opened(world)).lesson("record", asked_once="u1:l1")
    assert told.failed and "none waits" in told.result_str


async def test_a_mark_that_cannot_be_written_leaves_the_rest_done(world, monkeypatch):
    turn = await _opened(world)

    async def down(*args, **kwargs):
        raise RuntimeError("toy failure")
    monkeypatch.setattr(world.kernel.sittings, "feed", down)
    told = await turn.lesson("close", line_ran="yes", asked_once="u1:l1")
    assert not told.failed and texts.REASON_MARK_UNWRITTEN in told.result_str
    assert world.lessons()[-1]["status"] == "closed"


async def test_the_kernels_refusal_of_a_mark_is_said(world, monkeypatch):
    turn = await _opened(world)

    async def refuses(*args, **kwargs):
        return "toy reason"
    monkeypatch.setattr(world.kernel.sittings, "feed", refuses)
    told = await turn.lesson("record", asked_once="u1:l1")
    assert told.failed and texts.question_unmarked("toy reason").strip() in told.result_str


async def test_an_optional_parameter_filled_in_with_none_marks_nothing(world):
    turn = await _opened(world)
    told = await world.wrote(turn.lesson("close", line_ran="cut_short", asked_once="none"))
    assert "one-time question" not in told.result_str


# ----------------------------------------------------------------------------- the rule's own parts


@pytest.mark.parametrize("fields, text", [
    (None, ""), ({}, ""), ({"ask_once": None}, ""), ({"ask_once": "none"}, ""), ({"ask_once": "  Toy \n one? "}, "Toy one?")])
def test_what_a_lines_question_is(fields, text):
    assert question_of(fields) == text


def test_a_question_is_marked_once():
    first = marked({}, ASK)
    assert marked(first, ASK.upper()) == first == {"asked_once": ASK}


def test_a_course_whose_longer_read_failed_says_nothing():
    assert ask_once(facts()) == "" and waiting(facts()) == ()
