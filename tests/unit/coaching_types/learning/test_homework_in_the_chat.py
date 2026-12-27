"""What a chat of a Learning course tells the coach of the homework set last (`strands.homework`, COACHING_PLATFORM_RFC §5.3.4):
that it still waits, or what came of it. Whole evenings through the course's real hooks and its lesson tool, over the store
kit. Every value is a marker."""
import pytest

from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict

SET = "HOMEWORK · set on Mon 2027-03-08"
TASK = "Toy homework: two lines"


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


async def _evening(world, **close):
    """An evening from before calls were owed: the homework of a lesson that has a call is that call."""
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[verdict("G01")]))
    await world.wrote((await world.turn()).lesson("close", line_ran="cut_short", **close))
    world.of_before()


def _homework(note):
    return [line for line in note.split("\n") if line.startswith("HOMEWORK")]


def _done(outcome="partly"):
    return {"kind": "homework_done", "fields": {"outcome": outcome}}


async def test_a_chat_says_that_homework_waits_until_something_is_recorded_and_then_what_came(world):
    await _evening(world, homework=TASK)
    world.night()
    turn = await world.turn()
    assert _homework(turn.note) == [f"{SET}: nothing recorded of it yet"]           # its words stand with the lesson
    assert TASK in turn.note
    await world.wrote(turn.lesson("open", evidence=[verdict("G02")]))
    turn = await world.turn()
    assert _homework(turn.note) == [f'{SET}, "{TASK}": nothing recorded of it yet']
    await world.wrote(turn.lesson("record", evidence=[_done()]))
    turn = await world.turn()
    assert _homework(turn.note) == []                                               # taken up: the lesson hears no more of it
    await world.wrote(turn.lesson("close", line_ran="cut_short"))
    assert _homework((await world.turn()).note) == [f"{SET}: partly, recorded on Tue 2027-03-09"]


async def test_new_homework_takes_the_place_of_the_last_and_none_says_nothing(world):
    await _evening(world)
    assert _homework((await world.turn()).note) == []
    world.night()
    await _evening(world, homework=TASK)
    world.night()
    turn = await world.turn()
    await world.wrote(turn.lesson("open", evidence=[_done("done")]))
    await world.wrote(turn.lesson("close", line_ran="cut_short", homework="Toy second homework"))
    assert _homework((await world.turn()).note) == ["HOMEWORK · set on Tue 2027-03-09: done, recorded on Wed 2027-03-10"]
    world.of_before()                                                               # with a call of its own it is told as that call
    assert _homework((await world.turn()).note) == ["HOMEWORK · set on Wed 2027-03-10: nothing recorded of it yet"]


async def test_homework_brought_after_a_lesson_that_set_none_is_recorded_of_the_one_that_set_it(world):
    await _evening(world, homework=TASK)
    world.night()
    await _evening(world)
    world.night()
    turn = await world.turn()
    assert _homework(turn.note) == [f"{SET}: nothing recorded of it yet"]
    await turn.lesson("record", evidence=[_done("not")])                            # said with no lesson held tonight
    assert world.evidence()[-1]["about"] == ["2027-03-08:learning:lesson:1"]
    assert _homework((await world.turn()).note) == [f"{SET}: not done, recorded on Wed 2027-03-10"]


async def test_a_long_homework_is_cut_at_a_word_and_its_state_still_said(world):
    await _evening(world, homework="Опиши вигадану вулицю двома реченнями. " * 9)
    world.night()
    await world.wrote((await world.turn()).lesson("open", evidence=[verdict("G02")]))
    (line,) = _homework((await world.turn()).note)
    assert line.startswith(f'{SET}, "Опиши вигадану') and line.endswith('": nothing recorded of it yet')
    assert line.split('"')[1].split()[-1] in ("Опиши", "вигадану", "вулицю", "двома", "реченнями.")
