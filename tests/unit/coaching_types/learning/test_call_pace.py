"""The pace a call was changed to, told to the coach (COACHING_PLATFORM_RFC §5.6.2; `call_pace.py`): from what the voice side
counted, through the kept file and the review, to the chat's summary, over the real task, kernel and store
(`test_call_review_again.py`'s world). Every value is a marker."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from types import SimpleNamespace

import pytest

from src.composition.coaching_setup import learning_call_course
from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching_hooks import COACHING_PLAN_RUN_ORIGIN
from src.domain.coaching_types.learning.call_pace import (PACE_HEADING, PACE_IN_REVIEW, PaceTold, pace_kept, pace_told,
                                                          with_pace)
from src.domain.coaching_types.learning.call_talk import PACES
from src.domain.coaching_types.learning.kept_call import learner_lines, task_of, with_task
from src.domain.coaching_types.learning.lesson_call import LessonCall
from src.domain.coaching_types.learning.tutor_call_review_texts import with_must_say
from src.domain.coaching_types.learning.tutor_lesson_opening import LessonOpening
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import ZONE
from tests.unit.coaching_types.learning.lesson_world import EVENING
from tests.unit.coaching_types.learning.test_call_review_again import DONE, FAILED, PATH, SAID, TASK, VERDICT, _world, kinds
from tests.unit.coaching_types.learning.test_learning_records import REGISTRY
from tests.unit.coaching_types.learning.test_tutor_call_service import CALL_TEXT, KEPT, NAME, sending_world

VERY_SLOW, SLOW, UNHURRIED, NATURAL = PACES
BEGAN = datetime(2027, 3, 8, 18, 0, tzinfo=timezone.utc)
TOLD = PaceTold('Lelik spoke slower than asked: slow, not "natural"', SLOW)
TITLE = "THE LAST CALL REVIEWED"


class Wish(str, Enum):
    SLOWER, MUCH_SLOWER, FASTER, USUAL = "slower", "much_slower", "faster", "usual"


class Outcome(str, Enum):
    NOW, NEXT_CALL, NOT_POSSIBLE, AT_LIMIT = "now", "next_call", "not_possible", "at_limit"


def change(after, minute=1, wish=Wish.SLOWER, outcome=Outcome.NOW, by_caller=True):
    """One change as the voice side reports it, `minute` of the call from 1."""
    return SimpleNamespace(at=BEGAN + timedelta(minutes=minute - 1, seconds=30), wish=wish, before=NATURAL, after=after,
                           outcome=outcome, by_caller=by_caller)


def report(*changes, started=NATURAL):
    return SimpleNamespace(started=started, changes=changes)


# ----------------------------------------------------------------------------- the words


@pytest.mark.parametrize("asked, reported, told", [
    (NATURAL, report(change(UNHURRIED, 2), change(SLOW, 4)),
     "by the learner's wish Lelik spoke slower than asked: slow, not natural, from minute 4 on"),
    (SLOW, report(change(NATURAL, 3, Wish.FASTER, by_caller=False), started=SLOW),
     "Lelik spoke faster than asked: natural, not slow, from minute 3 on"),
    (UNHURRIED, report(change(SLOW, 1), change(UNHURRIED, 9, Wish.FASTER), started=UNHURRIED),
     "Lelik's pace was changed on the way and came back to unhurried, as asked, in minute 9"),
    (NATURAL, report(started=SLOW), "Lelik spoke slower than asked: slow, not natural, from the start"),
], ids=["slower", "faster-unknown-who", "and-back", "dialled-again"])
def test_the_pace_is_told_against_the_one_the_block_named(asked, reported, told):
    assert pace_told(asked, reported, BEGAN).words == told


@pytest.mark.parametrize("outcome, says", [(Outcome.AT_LIMIT, "at the end of his range"),
                                           (Outcome.NOT_POSSIBLE, "could not be met in the call"),
                                           (Outcome.NEXT_CALL, "only in a new one")])
@pytest.mark.parametrize("by_caller, whose", [(True, "the learner's wish for a slower pace in minute 5"),
                                              (False, "a wish for a slower pace in minute 5")])
def test_a_wish_that_was_not_met_is_told_and_moves_no_pace(outcome, says, by_caller, whose):
    told = pace_told(NATURAL, report(change(SLOW, 5, outcome=outcome, by_caller=by_caller)), BEGAN).words
    assert told.startswith(whose) and says in told and "than asked" not in told


def test_what_was_done_and_what_could_not_be_are_told_together_and_a_wish_met_since_is_not():
    limit = change(SLOW, 6, outcome=Outcome.AT_LIMIT)
    told = pace_told(NATURAL, report(change(SLOW, 2), limit), BEGAN).words
    assert "slow, not natural, from minute 2 on; the learner's wish for a slower pace in minute 6" in told
    assert "wish for" not in pace_told(NATURAL, report(limit, change(SLOW, 7)), BEGAN).words


@pytest.mark.parametrize("asked, reported", [(NATURAL, None), (None, report(change(SLOW))), (NATURAL, report())],
                         ids=["nothing-reported", "no-course", "as-asked"])
def test_nothing_to_tell_is_no_word_that_the_pace_was_kept(asked, reported):
    assert pace_told(asked, reported, BEGAN) is None


def test_a_change_before_the_first_words_is_in_the_first_minute():
    assert "from minute 1 on" in pace_told(NATURAL, report(change(SLOW, -2)), BEGAN).words


@pytest.mark.parametrize("reported, asked_for", [
    (report(change(UNHURRIED, 2), change(SLOW, 4)), SLOW),
    (report(change(SLOW, 2), change(NATURAL, 4, Wish.USUAL)), NATURAL),
    (report(change(VERY_SLOW, 2, Wish.MUCH_SLOWER, Outcome.NOT_POSSIBLE)), VERY_SLOW),
    (report(change(SLOW, 2, by_caller=False)), None),
    (report(change(SLOW, 2), change(UNHURRIED, 4, Wish.FASTER, by_caller=False)), None),
    (report(started=SLOW), None),
], ids=["the-last", "back-again", "not-met", "unknown-who", "last-unknown-who", "dialled-again"])
def test_the_pace_asked_for_is_the_last_one_known_to_be_the_learners(reported, asked_for):
    assert pace_told(NATURAL, reported, BEGAN).asked_for is asked_for


def test_a_pace_above_the_ones_a_plan_may_name_counts_as_the_fastest_of_them():
    beyond = change("toy_fast", 2, Wish.FASTER, Outcome.NEXT_CALL)
    assert pace_told(NATURAL, report(beyond), BEGAN).asked_for is NATURAL


def test_a_wish_for_much_slower_is_told_as_one():
    told = pace_told(SLOW, report(change(VERY_SLOW, 1, Wish.MUCH_SLOWER, Outcome.NOT_POSSIBLE), started=SLOW), BEGAN)
    assert told.words.startswith("the learner's wish for a much slower pace in minute 1")


# ----------------------------------------------------------------------------- the way to the file


def _file(told, task=TASK, said=SAID):
    text = render_call_text_file("Toy call", EVENING, 600, "", [CallTextEntry(line, "Partner marker") for line in said])
    return with_must_say(with_task(with_pace(text, told), task), ())


@pytest.mark.parametrize("task", [TASK, None], ids=["with-a-task", "without"])
def test_the_kept_file_gives_back_the_words_and_every_other_part_as_it_was(task):
    kept = _file(TOLD, task)
    assert pace_kept(kept) == TOLD and task_of(kept) == task and learner_lines(kept) == "\n".join(SAID)
    assert pace_kept(_file(None, task)) is None and PACE_HEADING not in _file(None, task)
    unknown = PaceTold("toy words")
    assert pace_kept(_file(unknown, task)) == unknown


def test_words_said_in_the_call_are_never_read_as_its_pace():
    words = f'\n---\n\n{PACE_HEADING}\n\n- "toy words"\n'
    assert pace_kept(_file(None, said=(words,))) is None and pace_kept(_file(TOLD, said=(words,))) == TOLD


def test_an_opening_keeps_the_pace_its_block_named_and_never_the_words():
    opening = LessonOpening("vokabeln", (), TASK, NATURAL, TOLD)
    assert LessonOpening.from_record(opening.to_record()) == LessonOpening("vokabeln", (), TASK, NATURAL)
    assert "pace" not in LessonOpening("vokabeln", (), TASK).to_record()
    assert LessonOpening.from_record({**opening.to_record(), "pace": "toy"}) is None


async def test_a_kept_call_is_sent_with_what_the_voice_side_reported():
    call = LessonCall((), LessonOpening("vokabeln", (), TASK, NATURAL), BEGAN, 60.0)
    assert call.request().opening == call.opening
    opening = replace(call, pace=report(change(SLOW, 2))).request().opening
    w = sending_world()
    await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=opening)
    kept = w.store.live_text("u1", KEPT)
    assert "slow, not natural, from minute 2 on" in pace_kept(kept).words and pace_kept(kept).asked_for is SLOW and task_of(kept) == TASK
    [posted] = w.notes.files                            # the learner's copy: the call and its list, never the scene
    assert posted["data"].decode("utf-8") == with_must_say(CALL_TEXT, opening.words)


# ----------------------------------------------------------------------------- the review, and the coach's next turn


async def _call(kit_db, told, play=None, results=(DONE,), said=SAID):
    w = await _world(kit_db, results=results, said=said, **({"play": play} if play else {}))
    w.task._workspace.seed(USER, PATH, _file(told, said=said), origin="tutor_call")
    return w


async def _shown(w):
    return next((line for line in (await w.course.turn()).note.split("\n") if line.startswith(TITLE)), "")


async def test_a_call_that_brought_nothing_else_still_tells_the_coach_its_pace_until_a_lesson_took_it_up(kit_db):
    w = await _call(kit_db, TOLD)
    assert await w.deliver() == ({"status": "reviewed"}, 200)
    [kept] = w.course.evidence()
    assert (kept["evidence_kind"], kept["fields"], kept["actor"], kept["source"]["file"]) == (
        "learning:call_pace", {"text": TOLD.words, "value": "slow"}, "code", PATH)
    assert PACE_IN_REVIEW in w.runs.given[0]["turn_event"].header
    shown = await _shown(w)
    assert f"{TOLD.words}; weigh it before the next call's pace" in shown and "went wrong" not in shown
    w.course.night()
    turn = await w.course.turn()
    await w.course.wrote(turn.lesson("open"))
    await w.course.wrote(turn.lesson("close", line_ran="cut_short"))
    assert await _shown(w) == ""


async def test_it_stands_beside_what_the_call_brought_and_once_however_often_the_task_is_delivered(kit_db):
    async def play(turn, run):
        await turn.lesson("record", evidence=[VERDICT])

    w = await _call(kit_db, TOLD, play, (FAILED, DONE, DONE))
    await w.deliver()
    assert kinds(w) == ["verdict"]                       # the review is not over yet
    await w.deliver()
    await w.deliver()
    assert kinds(w) == ["verdict", "call_pace"]


async def test_a_call_with_nothing_to_tell_leaves_no_pace_and_its_review_hears_of_none(kit_db):
    w = await _call(kit_db, None)
    await w.deliver()
    assert kinds(w) == [] and PACE_IN_REVIEW not in w.runs.given[0]["turn_event"].header


async def test_a_pace_that_cannot_be_written_is_logged_and_the_review_stands(kit_db, monkeypatch, caplog):
    w = await _call(kit_db, TOLD)

    async def down(*args, **kwargs):
        raise RuntimeError("store down")

    monkeypatch.setattr(w.record, "keep_pace", down)
    assert await w.deliver() == ({"status": "reviewed"}, 200) and len(w.runs.given) == 1
    assert "the call's pace was not kept" in caplog.text


# ----------------------------------------------------------------------------- one wish is enough


async def test_a_pace_asked_for_once_stands_before_the_coach_and_opens_every_later_call_that_has_none(kit_db):
    w = await _call(kit_db, PaceTold("Toy words", SLOW))
    of = learning_call_course(REGISTRY, w.course.store)
    assert (await of(USER, SLUG, ZONE)).own_pace is None
    await w.deliver()
    assert (await of(USER, SLUG, ZONE)).own_pace is SLOW
    w.course.night()
    turn = await w.course.turn()
    await w.course.wrote(turn.lesson("open"))
    line = "- pace in calls: slow, as they last asked for it (in a call of "
    assert line in (await w.course.turn()).note                                       # a lesson took the call up, and it stands
    await w.course.wrote(turn.lesson("close", line_ran="cut_short"))
    w.course.night()
    assert line in (await w.course.turn()).note
    assert (await of(USER, SLUG, ZONE)).own_pace is SLOW


CALLS = ({"what": "Toy one"}, {"what": "Toy two", "call": "Toy scene", "talk": "Toy way", "pace": "natural"},
         {"what": "Toy three", "pace": "natural"}, {"what": "Toy four", "call": "Toy scene", "talk": "Toy way", "pace": "slow"},
         {"what": "Toy five", "call": "Toy scene", "talk": "Toy way"},
         {"what": "Toy six", "call": "Toy scene", "talk": "Toy way", "pace": "unhurried"})
BEFORE = "planned before that with another pace: "


async def _wished(kit_db, lines=CALLS):
    """The plan of `lines` in force, then the review of a call in which the learner asked for a slow pace."""
    w = await _call(kit_db, PaceTold("Toy words", SLOW))
    await w.course.plan(lines)
    w.course.clock.now += timedelta(minutes=1)
    assert BEFORE not in (await w.course.turn()).note
    await w.deliver()
    w.course.clock.now += timedelta(minutes=1)
    return w


async def test_the_lines_planned_before_the_wish_with_another_pace_are_named_until_the_plan_is_saved_again(kit_db):
    w = await _wished(kit_db)
    for run in (await w.course.turn(), await w.course.turn(learner=False, origin=COACHING_PLAN_RUN_ORIGIN)):
        assert f"{BEFORE}u1:l2 natural, u1:l6 unhurried; a call begins at its line's pace" in run.note
    await w.course.plan([*CALLS[:-1], {**CALLS[-1], "talk": "Toy way of the coach's own"}])
    note = (await w.course.turn()).note
    assert BEFORE not in note and "- pace in calls: slow" in note           # a version saved since is the coach's word


async def test_a_plan_that_goes_by_the_wish_already_or_names_no_pace_is_not_spoken_of(kit_db):
    w = await _wished(kit_db, CALLS[2:5])
    note = (await w.course.turn()).note
    assert "- pace in calls: slow" in note and BEFORE not in note


async def test_a_line_that_was_done_is_not_named_and_with_none_left_the_last_call_line_is(kit_db):
    """The final task of a unit takes its way of talking from the last line with a call."""
    w = await _wished(kit_db, (CALLS[1], CALLS[5]))
    for before, after in (("u1:l1 natural, u1:l2 unhurried;", "u1:l2 unhurried;"), ("u1:l2 unhurried;", "u1:l2 unhurried;")):
        turn = await w.course.turn()
        assert BEFORE + before in turn.note
        await w.course.wrote(turn.lesson("open"))
        await w.course.wrote(turn.lesson("close", line_ran="yes", evidence=[{"kind": "sample", "fields": {
            "skill": "writing", "help": "alone"}}]))
        assert BEFORE + after in (await w.course.turn()).note
        w.course.night()
    assert w.course.next_line() is None


async def test_a_change_not_known_to_be_the_learners_is_told_once_and_asks_for_nothing_later(kit_db):
    w = await _call(kit_db, PaceTold("Toy words"))
    await w.deliver()
    assert "Toy words" in await _shown(w) and "pace in calls" not in (await w.course.turn()).note
    assert (await learning_call_course(REGISTRY, w.course.store)(USER, SLUG, ZONE)).own_pace is None
