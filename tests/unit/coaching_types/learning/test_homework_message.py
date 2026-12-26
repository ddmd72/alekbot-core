"""The end of a lesson as one call, and its homework as a message code gives (COACHING_PLATFORM_RFC §5.4.9, §5.6.2;
`lesson_desk.py`, `call_desk.py`, `homework_kept.py`): what comes back once, what is kept, what the state of the course says of
it and which lesson an answer belongs to. The real hooks and kernel over the store kit, with the kept texts' writer wired as
composition wires it. Every line is a marker."""
from dataclasses import replace

import pytest

from src.composition.coaching_setup import learning_lessons, learning_run_hooks
from src.domain.coaching.api import KeptState, KeptText
from src.domain.coaching.run import CoachingRun
from src.domain.coaching_hooks import joined_run_hooks
from src.domain.coaching_types.learning import call_desk_texts as call_texts
from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.homework_kept import answered_of, has_homework, kept_homework
from src.domain.coaching_types.learning.lesson_ops import wants_none
from src.services.coaching.fold_writes import FOLD_ACTOR
from src.services.coaching.kept_texts import KeptTexts
from tests.support.coaching_store_kit import SLUG, USER, at
from tests.support.learning_kit import lesson
from tests.unit.coaching.day_world import RecordingDispatch
from tests.unit.coaching.write_world import DAY, ZONE
from tests.unit.coaching_types.learning.test_lesson_plan import part, plan, stands
from tests.unit.coaching_types.learning.lesson_world import LessonWorld, verdict
from tests.unit.coaching_types.learning.test_call_desk import ALL, review, said
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY

MESSAGE = "Toy task one.\nSend the answer here."
ENDED = {"line_ran": "cut_short", "stopped": "outside"}
DONE = {"kind": "homework_done", "fields": {"outcome": "done"}}


class World(LessonWorld):
    def __init__(self, kit_db):
        super().__init__(kit_db)
        self.dispatch = RecordingDispatch()
        self.texts = KeptTexts(self.dispatch, self.store, clock=self.clock)
        self.hooks = joined_run_hooks(self.kernel.hooks, learning_run_hooks(
            self.words, None, learning_lessons(REGISTRY, self.kernel.sittings, self.texts.keep)))

    async def held(self, *answers):
        """A lesson open, with answers to its items."""
        turn = await self.turn()
        await self.wrote(turn.lesson("open", evidence=[verdict(i) for i in answers or ("G01",)]))
        return turn

    def record(self, n=-1):
        return self.lessons()[n]["record"]

    def kept(self, n=-1):
        return self.lessons()[n].get("kept_text")

    async def shut(self, **more):
        """A lesson held and closed, with its message kept."""
        turn = await self.held()
        return await self.wrote(turn.lesson("close", **{**ENDED, "homework_message": MESSAGE, **more}))


@pytest.fixture
async def world(kit_db):
    return await World(kit_db).begin()


# ----------------------------------------------------------------------------- the close comes back once


async def test_a_part_said_to_be_finished_needs_an_answer_when_the_line_was_cut_short_too(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy warm up", "G05"), part("toy talk", "G01"))))
    await stands(turn, "p1 finished alone; p2 finished alone")
    turn = await world.turn()
    asked = await turn.once(op="lesson", action="close", evidence=[verdict("G01")], **ENDED)
    assert asked.failed and "no answer is on record for G05:" in asked.result_str and "homework_message" not in asked.result_str


async def test_each_thing_of_a_finished_part_needs_an_answer_and_one_the_fold_gave_an_id_since_is_one(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy warm up", "G05", "G04")), evidence=[
        {"kind": "learning:error", "quote": "Línea dos", "fields": {"skill": "writing"}}, verdict("G05")]))
    await stands(turn, "p1 finished alone")
    asked = await (await world.turn()).once(op="lesson", action="close", homework=MESSAGE, **ENDED)
    assert "no answer is on record for G04:" in asked.result_str
    fold = CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE, now=world.clock.now, actor=FOLD_ACTOR)
    done = await world.kernel.write(fold, {"step": "sitting", "records": [{
        "op": "amend", "record": world.evidence()[0]["id"], "why": "toy", "into": [{"fields": {"item": "G04"}}]}]})
    assert done.written
    assert not (await (await world.turn()).once(op="lesson", action="close", homework=MESSAGE, **ENDED)).failed


async def test_a_close_that_names_the_next_line_is_not_asked_for_what_it_leaves_open(world):
    turn = await world.held("G01")
    assert not (await turn.once(op="lesson", action="close", line_ran="yes", homework=MESSAGE, next_line="u1:l2")).failed


async def test_a_spoken_turn_is_not_asked_for_answers_it_cannot_store(world):
    await world.held("G01")
    spoken = await world.turn(spoken=True)
    assert not (await spoken.once(op="lesson", action="close", line_ran="yes", homework=MESSAGE)).failed


@pytest.mark.parametrize("message, none", [
    ("none: toy", True), ("None", True), (":memo: Toy task", False), ("- toy item", False), ("Toy task, none of it long", False)])
def test_a_message_says_none_only_by_beginning_with_it(message, none):
    assert wants_none(message) is none


# ----------------------------------------------------------------------------- whose homework an answer is


async def test_in_a_lesson_that_set_homework_already_an_answer_is_still_of_the_one_before(world):
    turn = await world.held()
    await world.wrote(turn.lesson("close", homework="Toy task one", **ENDED))
    world.night()
    turn = await world.held("G02")
    await world.wrote(turn.lesson("record", homework="Toy task two"))
    await world.wrote(turn.lesson("record", evidence=[DONE]))
    await world.wrote(turn.lesson("record", evidence=[DONE]))
    about = [e["about"] for e in world.evidence() if e["evidence_kind"] == "learning:homework_done"]
    assert about == [[world.lessons()[0]["id"]], [world.lessons()[1]["id"]]]       # the run knows what it has just written


def test_with_no_lesson_an_answer_is_about_none():
    assert answered_of((), DAY, ()) is None


# ----------------------------------------------------------------------------- a lesson held as a call


async def test_a_calls_lesson_ends_with_the_same_duties(world):
    run = await review(world)
    asked = await run.lesson("close", line_ran="cut_short", evidence=ALL)
    assert asked.failed and "stopped or stopped_words" in asked.result_str and not world.lessons()
    done = await world.wrote(run.lesson("close", homework_message=MESSAGE, **ENDED))
    assert texts.MESSAGE_KEPT in done.result_str and world.kept()["text"] == MESSAGE


async def test_a_call_that_fed_a_closed_lesson_gives_it_homework_only_when_it_has_none(world):
    turn = await world.held()
    await world.wrote(turn.lesson("close", **ENDED))
    run = await review(world)
    world.dispatch.fail = True
    lost = await world.wrote(run.lesson("close", line_ran="cut_short", homework_message=MESSAGE, evidence=[said("G02")]))
    assert call_texts.CALL_MESSAGE_NOT_KEPT in lost.result_str and "judged again" in lost.result_str
    await world.wrote(run.lesson("close", line_ran="cut_short", homework="Toy task one"))
    assert world.record()["homework"] == "Toy task one"
    again = await world.wrote(run.lesson("close", line_ran="cut_short", homework="Toy task two", homework_message=MESSAGE))
    assert texts.MESSAGE_NOT_TAKEN.strip() in again.result_str and world.record()["homework"] == "Toy task one"


async def test_a_call_whose_line_is_open_in_the_chat_owes_nothing(world):
    await world.held()
    fed = await world.wrote((await review(world)).lesson("close", line_ran="yes", evidence=[said("G02")]))
    assert "homework" not in fed.result_str


async def test_a_call_reviewed_after_a_later_lesson_is_not_asked_for_homework(world):
    day = world.today()
    world.night()
    await world.held("G02")
    late = await world.wrote((await review(world, day=day)).lesson("close", line_ran="cut_short", evidence=[said("G01")]))
    assert "homework_message" not in late.result_str


def test_a_homework_on_the_record_beside_its_text_waits_for_nothing():
    lesson_ = replace(lesson(DAY, words=("W1",), homework="toy task"), kept_text=KeptText("homework", MESSAGE, KeptState.WAITING, at(DAY)))
    assert kept_homework(lesson_) is None and has_homework(lesson_)
    assert kept_homework(replace(lesson_, record={})) is not None
