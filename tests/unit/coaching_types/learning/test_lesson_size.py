"""How large the last lessons were, as the tutor sees it when a lesson or a unit's lines are planned (COACHING_PLATFORM_RFC
§5.3.4; `lesson_size.py`). Whole evenings through the course's real hooks, then the shapes one evening does not have. Every
value is a marker."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.names import FALLBACK
from src.domain.coaching.standing import Standing
from src.domain.coaching_hooks import COACHING_PLAN_RUN_ORIGIN
from src.domain.coaching_types.learning.lesson_size import (_COUNTED, _UNCOUNTED, AGREED, LAST, NONE_YET, OF_THE_CHAT,
                                                            lesson_size)
from src.domain.coaching_types.learning.vocabulary import SENT_CALL_ORIGIN
from tests.support.coaching_store_kit import sitting
from tests.support.learning_kit import DAY, LESSON, facts, lesson
from tests.unit.coaching.write_world import item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld

PLAN = {"why": "Toy reason", "parts": [{"name": "toy one", "text": "Toy.", "turns": 2}, {"name": "toy two", "text": "Toy.", "turns": 3}]}
MINUTES = AGREED.format(minutes=25)


@pytest.fixture
async def world(kit_db):
    return await LessonWorld(kit_db).begin()


def _size(note):
    """The section's own lines."""
    lines = note.split("\n")
    at = next((n for n, line in enumerate(lines) if line.startswith(("SIZE OF", "LESSON LENGTH"))), None)
    if at is None:
        return []
    below = lines[at + 1:]
    return [lines[at], *below[:next((n for n, line in enumerate(below) if not line.startswith("  ")), len(below))]]


async def _agreed(world):
    await world.wrote((await world.turn()).coaching("intake", item(
        "set", attribute="learning:lesson_length", fields={"minutes": 25}, why="correction: toy")))


async def test_nothing_is_said_before_there_is_anything_to_say(world):
    assert _size((await world.turn()).note) == []
    await _agreed(world)
    assert _size((await world.turn()).note) == [NONE_YET.format(agreed=MINUTES)]


async def test_a_closed_lesson_says_what_it_held_and_an_open_one_counts_in_the_line_of_its_plans_turns_alone(world):
    await _agreed(world)
    turn = await world.turn()
    await world.wrote(turn.lesson("open", lesson_plan=PLAN))
    note = (await world.turn()).note
    assert _size(note) == []
    [turns] = [line for line in note.split("\n") if line.startswith("TURNS")]
    assert "p1 2/0 · p2 3/0" in turns and "5 planned, this is message 1 " in turns       # the message that opened it is none
    turn = await world.turn()
    await world.wrote(world.phrase(turn, "Toy phrase one"))
    await world.wrote(turn.lesson("close", line_ran="cut_short", stopped="too_much", homework="Toy homework"))
    assert _size((await world.turn()).note) == [LAST.format(agreed=MINUTES), (
        f"  Mon {DAY.isoformat()}, u1:l1: 3 messages of theirs; 0 of 2 parts finished; new phrases: 1; stopped before "
        "the line's end (the line held more than one evening can); has its call, which is still owed; homework set"), OF_THE_CHAT.format(size=_COUNTED)]
    world.night()
    await world.wrote((await world.turn()).lesson("open"))
    assert _size((await world.turn()).note) == []


async def test_the_planning_run_reads_it_and_the_days_message_does_not(world):
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    await world.wrote((await world.turn()).lesson("close", line_ran="yes"))
    assert _size((await world.turn(learner=False, origin="background:coaching_day")).note) == []
    planning = _size((await world.turn(learner=False, origin=COACHING_PLAN_RUN_ORIGIN)).note)
    assert "u1:l1: 2 messages of theirs; " in planning[1]


# ----------------------------------------------------------------------------- the shapes


def _told(*held):
    """The line of each lesson; under them stands how much of a lesson the chat takes, once."""
    *lines, chat = lesson_size(facts(sittings=held)).split("\n")[1:]
    assert chat in [OF_THE_CHAT.format(size=of) for of in (_COUNTED, _UNCOUNTED)]
    return lines


def test_a_lesson_from_before_the_count_shows_what_it_has():
    assert _told(lesson(DAY, words=("w1", "w2"))) == [
        f"  Mon {DAY.isoformat()}, u1:l1: new phrases: 2; ended by the tutor; no homework on record"]


@pytest.mark.parametrize("closer, said", [
    ("sheet", "ended with the phrase sheet"), ("day_end", "left open, closed by code at the day's end"),
    ("pause", "closed by code when a pause began"), ("toy_closer", "ended by toy_closer")])
def test_who_ended_it_is_said(closer, said):
    assert f"; {said};" in _told(replace(lesson(DAY), closed_by=closer))[0]


def test_a_call_has_no_messages_and_a_meeting_of_the_intake_no_line():
    call, trial = replace(lesson(DAY), origin=SENT_CALL_ORIGIN, messages=5), replace(lesson(DAY, "trial"), messages=4)
    assert "u1:l1: new phrases: 0; " in _told(call)[0] and "messages" not in _told(call)[0]        # those 5 are not the chat's
    assert ", a meeting of the intake: 4 messages of theirs; " in _told(trial)[0]


def test_a_record_code_alone_kept_is_no_lesson_and_only_the_last_three_are_shown():
    kept = replace(lesson(DAY), origin=FALLBACK, closed_by="day_end")
    held = [replace(lesson(DAY - timedelta(days=n)), messages=n) for n in range(1, 5)]
    assert [line.split(": ")[1].split(" ")[0] for line in _told(kept, *held)] == ["1", "2", "3"]


@pytest.mark.parametrize("messages", [None, 4])
def test_with_a_lesson_open_nothing_is_said_of_the_last_ones_either(messages):
    held, last = replace(sitting(2, DAY, box=LESSON), messages=messages), lesson(DAY - timedelta(days=1))
    shown = facts(sittings=(held, last))
    assert lesson_size(replace(shown, standing=Standing(since=DAY, sittings=(last, held)))) == ""
    assert _told(last) != []


@pytest.mark.parametrize("record, said", [
    ({"stopped": "too_much"}, "(the line held more than one evening can)"), ({"stopped": "stuck"}, "(the learner got no further with it)"),
    ({"stopped": "outside", "stopped_words": "toy"}, "(for something that has nothing to do with the line)"),
    ({"stopped_words": "toy guests came"}, '("toy guests came")'), ({"ran": "cut_short"}, "")])
def test_a_lesson_that_stopped_early_says_why_and_never_that_the_tutor_stopped_it(record, said):
    [line] = _told(lesson(DAY, **record))
    assert "; ".join(("new phrases: 0", f"stopped before the line's end {said}".rstrip(), "no homework")) in line


def test_a_lesson_code_ended_keeps_who_did_beside_the_words_and_nothing_is_said_of_a_count_there_is_not():
    held = replace(lesson(DAY, ran="cut_short", stopped_words="left without a word"), closed_by="fold")
    assert 'they fell silent ("left without a word")' in _told(held)[0]
    uncounted = lesson_size(facts(sittings=(held, replace(lesson(DAY), origin=SENT_CALL_ORIGIN, messages=5))))
    assert "messages are counted" not in uncounted and uncounted.endswith(OF_THE_CHAT.format(size=_UNCOUNTED))
    counted = lesson_size(facts(sittings=(replace(held, messages=4),)))
    assert "messages are counted" in counted and counted.endswith(OF_THE_CHAT.format(size=_COUNTED))
