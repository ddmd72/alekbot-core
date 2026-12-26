"""The end of a lesson as one call, and its homework as a message code gives (COACHING_PLATFORM_RFC §5.4.9, §5.6.2;
`lesson_desk.py`, `call_desk.py`, `homework_kept.py`): what comes back once, what is kept, what the state of the course says of
it and which lesson an answer belongs to. The real hooks and kernel over the store kit, with the kept texts' writer wired as
composition wires it. Every line is a marker."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.composition.coaching_setup import learning_lessons, learning_run_hooks
from src.domain.coaching.api import FoldTalk, KeptState, KeptText
from src.domain.coaching.run import CoachingRun
from src.domain.coaching_hooks import joined_run_hooks
from src.domain.coaching_types.learning import call_desk_texts as call_texts
from src.domain.coaching_types.learning import lesson_texts as texts
from src.domain.coaching_types.learning.fold_end import left, left_text
from src.domain.coaching_types.learning.fold_places import fold_places
from src.domain.coaching_types.learning.homework_kept import answered_of, goes_by_itself, has_homework, kept_homework
from src.domain.coaching_types.learning.lesson_ops import wants_none
from src.services.coaching.fold_writes import FOLD_ACTOR
from src.services.coaching.kept_texts import KeptTexts
from tests.support.coaching_store_kit import SLUG, USER, at
from tests.support.learning_kit import lesson
from tests.unit.coaching.day_world import RecordingDispatch
from tests.unit.coaching.write_world import DAY, ZONE, item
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

    async def moved(self, state):
        """The kept text as the task leaves it."""
        [stored] = [s for s in (await self.store.sittings_since(USER, SLUG, DAY)).records if s.kept_text is not None]
        taken = replace(stored.kept_text, state=KeptState.POSTING)
        assert await self.texts.move(USER, SLUG, stored.envelope.id, stored.kept_text, taken)
        if state is KeptState.LEFT:
            assert await self.texts.move(USER, SLUG, stored.envelope.id, taken, replace(taken, state=state))


@pytest.fixture
async def world(kit_db):
    return await World(kit_db).begin()


# ----------------------------------------------------------------------------- the close comes back once


async def test_a_close_that_leaves_the_end_out_comes_back_once_and_is_then_taken_as_it_comes(world):
    turn = await world.held()
    first = await turn.lesson("close", line_ran="cut_short", evidence=[verdict("G02", quote="Línea dos")])
    assert first.failed and "stopped or stopped_words" in first.result_str and "homework" not in first.result_str
    assert world.lessons()[0]["status"] == "open" and len(world.evidence()) == 2          # its evidence is kept
    second = await world.wrote(turn.lesson("close", line_ran="cut_short"))
    assert "is closed: partial" in second.result_str and world.kept() is None and not world.dispatch.calls


async def test_a_turn_run_again_and_a_later_turn_are_asked_anew(world):
    turn = await world.held()
    assert (await turn.lesson("close", line_ran="cut_short")).failed
    for again in (True, False):
        assert (await (await world.turn(again=again)).lesson("close", line_ran="cut_short")).failed
    assert world.lessons()[0]["status"] == "open"


async def test_a_close_that_says_nothing_of_homework_is_taken_at_once_and_the_quiet_fold_is_asked_for_it(world):
    turn = await world.held()
    done = await world.wrote(turn.lesson("close", **ENDED))
    assert "is closed: partial" in done.result_str and world.lessons()[0]["status"] == "closed"
    assert "homework" not in world.record() and world.kept() is None and not world.dispatch.calls
    note = (await world.turn()).start
    known = FoldTalk(programme=None, zone=ZONE, turns=(), days={}, on_record={}, facts=note.programme.facts,
                     evidence=(await world.store.evidence_since(USER, SLUG, DAY)).records, quiet=True)
    found = left(known)
    assert (found.lesson.envelope.id, found.open, found.owed) == (world.lessons()[0]["id"], False, True)
    assert "has no homework, on record or written" in left_text(known, found)
    assert "; no homework on record" in "\n".join(note.summary)               # and the tutor sees it meanwhile


async def test_a_close_with_everything_is_taken_at_once_and_its_message_kept_and_not_set(world):
    done = await world.shut()
    assert "is closed: partial" in done.result_str and texts.MESSAGE_KEPT in done.result_str
    assert world.kept()["text"] == MESSAGE and world.kept()["state"] == "waiting" and "homework" not in world.record()
    [call] = world.dispatch.calls
    assert call["payload"] == {"user_id": USER, "slug": SLUG, "sitting": world.lessons()[0]["id"]}


async def test_answers_the_line_or_a_finished_part_lacks_are_asked_for_once(world):
    turn = await world.held("G01", "G02")
    asked = await turn.lesson("close", line_ran="yes", homework_message=MESSAGE)
    assert asked.failed and "no answer is on record for G03" in asked.result_str and "homework is" not in asked.result_str
    assert "G03" in (await world.wrote(turn.lesson("close", line_ran="yes", homework_message=MESSAGE))).result_str
    assert world.kept()["text"] == MESSAGE


async def test_a_part_said_to_be_finished_needs_an_answer_when_the_line_was_cut_short_too(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy warm up", "G05"), part("toy talk", "G01"))))
    await stands(turn, "p1 finished alone; p2 finished alone")
    turn = await world.turn()
    asked = await turn.lesson("close", evidence=[verdict("G01")], **ENDED)
    assert asked.failed and "no answer is on record for G05:" in asked.result_str and "homework_message" not in asked.result_str


async def test_each_thing_of_a_finished_part_needs_an_answer_and_one_the_fold_gave_an_id_since_is_one(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy warm up", "G05", "G04")), evidence=[
        {"kind": "learning:error", "quote": "Línea dos", "fields": {"skill": "writing"}}, verdict("G05")]))
    await stands(turn, "p1 finished alone")
    asked = await (await world.turn()).lesson("close", homework_message=MESSAGE, **ENDED)
    assert "no answer is on record for G04:" in asked.result_str
    fold = CoachingRun(user_id=USER, slug=SLUG, package="learning", zone=ZONE, now=world.clock.now, actor=FOLD_ACTOR)
    done = await world.kernel.write(fold, {"step": "sitting", "records": [{
        "op": "amend", "record": world.evidence()[0]["id"], "why": "toy", "into": [{"fields": {"item": "G04"}}]}]})
    assert done.written
    assert not (await (await world.turn()).lesson("close", homework_message=MESSAGE, **ENDED)).failed


async def test_a_close_that_names_the_next_line_is_not_asked_for_what_it_leaves_open(world):
    turn = await world.held("G01")
    assert not (await turn.lesson("close", line_ran="yes", homework_message=MESSAGE, next_line="u1:l2")).failed


async def test_a_spoken_turn_is_not_asked_for_answers_it_cannot_store(world):
    await world.held("G01")
    spoken = await world.turn(spoken=True)
    assert not (await spoken.lesson("close", line_ran="yes", homework_message=MESSAGE)).failed


async def test_homework_given_in_the_lesson_or_agreed_to_be_none_leaves_nothing_owed(world):
    turn = await world.held()
    await world.wrote(turn.lesson("record", homework="Toy task two"))
    done = await world.wrote(turn.lesson("close", homework_message=MESSAGE, **ENDED))
    assert texts.MESSAGE_NOT_TAKEN in done.result_str and world.record()["homework"] == "Toy task two"
    world.night()
    await world.wrote((await world.turn()).coaching("client_message", item(
        "set", attribute="learning:homework", key="load", fields={"text": "none"}, why="correction: toy")))
    turn = await world.held("G02")
    await world.phrase(turn, "toy phrase", meaning="toy")
    sheet = await world.wrote(turn.tool(op="send_sheet", scope="lesson"))
    assert "is closed" in sheet.result_str and texts.SHEET_OWES_HOMEWORK.strip() not in sheet.result_str
    assert not world.dispatch.calls


@pytest.mark.parametrize("words", ["none: toy reason", "none", "wants none, toy"])
async def test_their_word_that_they_want_none_is_on_the_record_and_is_never_posted(world, words):
    turn = await world.held()
    done = await world.wrote(turn.lesson("close", homework_message=words, **ENDED))
    assert world.record()["homework"] == words and world.kept() is None and not world.dispatch.calls
    assert "homework message" not in done.result_str


@pytest.mark.parametrize("message, none", [
    ("none: toy", True), ("None", True), (":memo: Toy task", False), ("- toy item", False), ("Toy task, none of it long", False)])
def test_a_message_says_none_only_by_beginning_with_it(message, none):
    assert wants_none(message) is none


async def test_a_message_beside_homework_wins_since_only_what_was_given_is_set(world):
    done = await world.shut(homework="Toy task one")
    assert texts.MESSAGE_KEPT in done.result_str and "homework" not in world.record()


# ----------------------------------------------------------------------------- where the message goes


async def test_a_message_that_could_not_be_kept_is_the_tutors_to_give(world):
    world.dispatch.fail = True
    done = await world.shut()
    assert texts.MESSAGE_NOT_KEPT in done.result_str and world.kept() is None and world.lessons()[0]["status"] == "closed"


async def test_a_message_goes_with_the_close_alone(world):
    turn = await world.turn()
    opened = await world.wrote(turn.lesson("open", homework_message=MESSAGE, evidence=[verdict("G01")]))
    assert texts.MESSAGE_AT_THE_END in opened.result_str
    beside = await turn.lesson("record", homework_message=MESSAGE, evidence=[verdict("G02")])
    assert texts.MESSAGE_AT_THE_END in beside.result_str
    alone = await turn.lesson("record", homework_message=MESSAGE)
    assert alone.failed and texts.REASON_MESSAGE_AT_THE_END in alone.result_str and world.kept() is None


async def test_a_lesson_closed_before_takes_its_message_and_is_not_judged_again_for_it(world):
    turn = await world.held()
    await world.wrote(turn.lesson("close", **ENDED))
    later = await world.wrote(turn.lesson("close", homework_message=MESSAGE))
    assert "judged again" not in later.result_str and world.kept()["text"] == MESSAGE
    nothing = await world.wrote(turn.lesson("close"))
    assert texts.NOTHING_TO_ADD in nothing.result_str


async def test_only_the_last_lesson_takes_a_message(world):
    turn = await world.held()
    await world.wrote(turn.lesson("close", **ENDED))
    await world.wrote(turn.lesson("open", line="u1:l2"))
    late = await world.wrote(turn.lesson("report", line="u1:l1", homework_message=MESSAGE))
    assert texts.MESSAGE_LESSON_OVER in late.result_str and world.kept(0) is None


async def test_a_lesson_of_today_reported_whole_is_asked_as_a_close_is_and_one_of_a_past_day_is_not(world):
    turn = await world.turn()
    asked = await turn.lesson("report", line_ran="cut_short", evidence=[verdict("G01")])
    assert asked.failed and "stopped or stopped_words" in asked.result_str and not world.lessons()
    done = await world.wrote(turn.lesson("report", line_ran="cut_short", homework_message=MESSAGE))
    assert texts.MESSAGE_KEPT in done.result_str
    world.night(3)
    past = await world.wrote((await world.turn()).lesson("report", line="u1:l1", line_ran="cut_short",
                                                         day=(DAY + timedelta(days=1)).isoformat()))
    assert "is closed" in past.result_str and "stopped or stopped_words" not in past.result_str


# ----------------------------------------------------------------------------- the sheet


async def test_the_sheet_says_that_homework_is_owed_and_a_close_after_it_brings_it(world):
    turn = await world.held()
    await world.phrase(turn, "toy phrase", meaning="toy")
    sheet = await turn.tool(op="send_sheet", scope="lesson")
    assert texts.SHEET_OWES_HOMEWORK.strip() in sheet.result_str
    assert texts.MESSAGE_KEPT.strip() in (await world.wrote(turn.lesson("close", homework_message=MESSAGE))).result_str


async def test_a_sheet_after_a_close_that_came_back_closes_with_that_closes_words(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=plan(part("toy warm up", "G05")), evidence=[verdict("G01")]))
    await stands(turn, "p1 finished alone")                                             # and G05 has no answer
    turn = await world.turn()
    await world.phrase(turn, "toy phrase", meaning="toy")
    assert (await turn.lesson("close", **ENDED)).failed
    sheet = await turn.tool(op="send_sheet", scope="lesson")
    assert texts.CLOSED_AS_SAID.strip() in sheet.result_str
    [lesson] = world.lessons()
    assert (lesson["closed_by"], lesson["record"]["ran"], lesson["record"]["stopped"]) == ("tutor", "cut_short", "outside")


# ----------------------------------------------------------------------------- what the state says


async def test_the_state_says_that_it_goes_out_by_itself_then_that_it_is_the_tutors_then_that_nobody_knows(world):
    await world.shut()
    note = (await world.turn()).note
    assert "HOMEWORK · of the lesson of Mon 2027-03-08, written, not given yet: code posts it" in note and "Toy task one." in note
    assert "homework set on" not in note and "nothing recorded of it yet" not in note
    turn = await world.turn()
    await world.wrote(turn.lesson("open", line="u1:l2"))
    assert "written, never given" in (await world.turn()).note                # a lesson open holds it back
    await world.moved(KeptState.LEFT)
    assert "written, never given" in (await world.turn()).note
    await world.wrote(turn.lesson("report", line="u1:l1", homework="Toy task one"))
    assert world.kept(0) is None and "HOMEWORK · set on Mon 2027-03-08, " in (await world.turn()).note


async def test_a_post_that_broke_off_is_never_called_set(world):
    await world.shut()
    await world.moved(KeptState.POSTING)
    assert "nobody knows whether they have it" in (await world.turn()).note
    await world.wrote((await world.turn()).lesson("record", evidence=[DONE]))
    assert world.evidence()[-1]["about"] == [world.lessons()[0]["id"]]
    assert "nobody knows" not in (await world.turn()).note


async def test_a_text_the_queue_lost_is_not_said_to_go_out_for_ever(world):
    await world.shut()
    world.night()
    assert "code posts it" in (await world.turn()).note
    world.night()
    assert "written, never given" in (await world.turn()).note


async def test_a_text_kept_for_the_day_is_waited_for_a_day_longer(world):
    await world.shut()
    facts = (await world.turn()).start.programme.facts
    kept = facts.recent_sittings[-1].kept_text
    for days, by_day, goes in ((1, False, True), (2, False, False), (2, True, True), (3, True, False)):
        assert goes_by_itself(replace(kept, by_day=by_day), replace(facts, day=DAY + timedelta(days=days))) is goes


async def test_the_fold_hears_whether_the_homework_is_an_errand(world):
    await world.shut()

    async def places():
        facts = (await world.turn()).start.programme.facts
        return fold_places(FoldTalk(programme=None, zone=ZONE, turns=(_Turn(),), days={1: DAY}, on_record={}, facts=facts))
    assert "written and not given yet; code gives it" in await places()
    await world.moved(KeptState.POSTING)
    assert "nobody knows whether they have it" in await places()


class _Turn:
    number, words, typed = 1, "toy", False


# ----------------------------------------------------------------------------- whose homework an answer is


async def test_an_answer_the_same_evening_belongs_to_tonights_homework(world):
    turn = await world.held()
    await world.wrote(turn.lesson("close", homework="Toy task one", **ENDED))
    world.night()
    turn = await world.held("G02")
    await world.wrote(turn.lesson("close", homework_message=MESSAGE, **ENDED))
    first, second = (s["id"] for s in world.lessons())
    await world.moved(KeptState.POSTING)
    await world.texts.given(USER, SLUG, second, _box(), DAY)

    async def answer():
        await world.wrote((await world.turn()).lesson("record", evidence=[DONE]))
        return next(e["about"] for e in reversed(world.evidence()) if e["evidence_kind"] == "learning:homework_done")
    assert await answer() == [second]
    assert await answer() == [first] and await answer() == [second]           # the one before it, and then the last again


def _box():
    from src.domain.coaching_types.learning.boxes import LESSON_BOX
    return LESSON_BOX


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
