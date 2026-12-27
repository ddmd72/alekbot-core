"""The tasks of an intake's calls (`call_course.INTAKE_TASKS`): which one a call gets, what of the learner's own goes into
it, and from where its calls are counted, over a stored course. Every value is a marker."""
from functools import partial

import pytest

from src.composition import coaching_setup
from src.composition.coaching_setup import learning_call_course
from src.domain.coaching_types.learning.call_course import INTAKE_CALL, INTAKE_TASKS, call_course
from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.kept_call import TASK_FIELD, TASK_MAX, CallTask
from src.domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN
from src.domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY, RunFile
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.services.coaching.call_reader import CallReader
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.support.learning_kit import facts
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

INTAKE = value("b1", "bound_for", {"value": "intake"})
SITUATION = value("s1", "situations", {"text": "Toy situation ahead"}, key="s1")
LIKED = value("i1", "interests", {"text": "Toy interest"}, key="i1")
OPENINGS = ("1. They say who they are.", "1. They explain what is wrong", "1. They stand up for an opinion",
            "1. They find out what they need to know.")


def _task(before, *held):
    return call_course(facts(INTAKE, *held), True, None, (), (), intake_calls=before).task


@pytest.mark.parametrize("before, opening", [(0, 0), (1, 1), (2, 2), (3, 3), (4, 3), (9, 3)])
def test_each_call_of_an_intake_has_a_task_of_its_own_and_the_last_one_stays(before, opening):
    task = _task(before)
    assert task.text.startswith(INTAKE_CALL + OPENINGS[opening])
    assert (task.measure, task.line) == (Measure.INTAKE, None)


@pytest.mark.parametrize("held", [(), (SITUATION, LIKED)])
def test_each_task_is_whole_and_holds_three_things_to_do(held):
    for before in range(len(INTAKE_TASKS)):
        text = _task(before, *held).text
        assert "{" not in text and all(f"{n}. They " in text for n in (1, 2, 3)) and len(text) < TASK_MAX


def test_the_second_call_has_a_situation_of_theirs_or_a_clerk_when_none_is_known():
    assert "you object once, with a reason: Toy situation ahead 3. They tell" in _task(1, SITUATION).text
    assert "You are a clerk" not in _task(1, SITUATION).text and "You are a clerk" in _task(1).text


def test_the_third_call_is_about_what_they_like_or_what_they_name():
    assert "It is about one of these: Toy interest." in _task(2, LIKED).text
    assert "Let them name the thing." in _task(2).text and "Let them name the thing." not in _task(2, LIKED).text


async def _read(world, name):
    """A call that was sent, and its review, which finds their speech in it."""
    file = RunFile(f"projects/toy/calls/{name}.md", "Line marker one\nLine marker number two",
                   {TASK_FIELD: CallTask("Toy task", None, Measure.INTAKE).to_record()}, world.today())
    review = await world.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
        TURN_ID_CONTEXT_KEY: f"call:{name}", RECORD_DAY_KEY: world.today().isoformat(), RUN_FILE_KEY: file.to_context()})
    sample = {"kind": "sample", "fields": {"skill": "speaking", "help": "alone"}, "quote": "marker number two"}
    await world.wrote(review.lesson("record", evidence=[sample]))


async def test_the_calls_are_those_read_since_this_intake_began(kit_db, monkeypatch):
    world = await LessonWorld(kit_db).begin((), bound_for="intake")
    monkeypatch.setattr(coaching_setup, "CallReader", partial(CallReader, clock=world.clock))
    of = learning_call_course(REGISTRY, world.store)

    async def opening():
        text = (await of(USER, SLUG, ZONE)).task.text
        return next(n for n, words in enumerate(OPENINGS) if words in text)

    assert await opening() == 0
    await _read(world, "call-a")
    assert await opening() == 1
    await _read(world, "call-b")
    assert await opening() == 2

    world.night()                                               # the levels close what is short of its count on a later day
    await world.acquainted()
    turn = await world.turn()
    await world.wrote(turn.coaching("goals", item("set", attribute="bound_for", value="goals")))
    world.night(2)
    turn = await world.turn()
    await world.wrote(turn.coaching("intake", item("set", attribute="bound_for", value="intake")))
    assert await opening() == 0                                 # a second intake counts none of the first one's
    await _read(world, "call-c")
    assert await opening() == 1


def test_a_long_situation_is_cut_at_a_word_and_the_second_task_keeps_its_own_words():
    long = " ".join(f"toyword{n}" for n in range(400))
    text = _task(1, value("s1", "situations", {"text": long}, key="s1")).text
    before, after = _task(1, SITUATION).text.split("Toy situation ahead")
    assert text.startswith(before) and text.endswith(after) and TASK_MAX - 15 < len(text) <= TASK_MAX
    assert (long + " ").startswith(text[len(before):-len(after)] + " ")


def test_of_many_interests_the_third_task_names_whole_ones_the_newest_first_and_keeps_its_own_words():
    before, after = _task(2, LIKED).text.split("Toy interest")
    said = [f"Toy interest {n:02d} ".ljust(99, "x") + "y" for n in range(14)]
    held = [value(f"i{n}", "interests", {"text": words}, key=f"i{n}") for n, words in enumerate(said)]
    text = _task(2, *held).text
    assert text.startswith(before) and text.endswith(after) and TASK_MAX - 102 < len(text) <= TASK_MAX
    named = text[len(before):-len(after)].split("; ")
    assert 1 < len(named) < 14 and named == said[:len(named)]
    alone = _task(2, value("i1", "interests", {"text": " ".join(["toyword"] * 400)}, key="i1")).text
    assert alone.startswith(before) and alone.endswith(after) and TASK_MAX - 15 < len(alone) <= TASK_MAX
    assert set(alone[len(before):-len(after)].split(" ")) == {"toyword"}
