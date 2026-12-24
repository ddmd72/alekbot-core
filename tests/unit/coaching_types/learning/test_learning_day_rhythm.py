"""How much and how often a Learning course writes to a learner who does not answer (COACHING_PLATFORM_RFC §5.4.5,
§5.4.6): one easy word on a quiet day and another the next, and in a pause a message every third day unless they asked
otherwise. Whole days of `day_course.py`; every value is a marker."""
import re
from datetime import timedelta

import pytest

from src.domain.coaching.day_plan import DayPlan, DayRow
from src.domain.coaching.projection import DocName
from src.domain.coaching_types.learning.practice import compose
from src.domain.coaching_types.learning.word_lists import words_today
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from src.domain.project_registry import read_registry
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.learning_kit import WORDS, facts, lesson, word, words_file
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.day_course import DayCourse
from tests.unit.coaching_types.learning.lesson_world import EVENING

RIGHT, MISSED = WordResult.PASS, WordResult.FAIL
QUIET_DAYS = (4, 5, 6, 7)                       # smaller on the first three, then the comeback


def _word(id_, last, step=1, overdue=1):
    """A word due `overdue` days before DAY whose last answer was `last` (None: never answered)."""
    history = (HistoryEntry(DAY - timedelta(days=30), last),) if last is not None else ()
    return word(id_, step, DAY - timedelta(days=overdue), history=history)


def _asked(rows, since_last_answer):
    """The one word of each silent day after DAY, from the first."""
    records = read_registry(words_file(*rows), WORDS)
    days = [DAY + timedelta(days=n) for n in range(1, since_last_answer + 1)]
    return [words_today(records, day, DAY).smaller_ids for day in days]


@pytest.fixture
async def course(kit_db):
    return await DayCourse(kit_db).begin()


async def _set(course, part, value):
    await course.wrote((await course.turn()).coaching(
        "client_message", item("set", attribute="availability", key=part, fields={"value": value})))


async def _pause(course, first, back, contact="unsaid"):
    await course.wrote((await course.turn()).coaching("pause", item("add", attribute="pauses", fields={
        "start": (DAY + timedelta(days=first)).isoformat(), "span_kind": "pause", "break_kind": "ordinary",
        "practice": "a_little", "contact": contact, "resumes_on": (DAY + timedelta(days=back)).isoformat()})))


async def _rows(course, days):
    """The days of `days` a message went out on, with its row."""
    runs = [(n, await course.day(DAY + timedelta(days=n))) for n in days]
    return {n: run.lines[0].removeprefix("row: ") for n, run in runs if run.lines}


async def test_a_quiet_learner_is_asked_one_word_they_know_and_another_the_next_day(course):
    missed = [_word(f"W{n}", MISSED, overdue=20) for n in range(1, 6)]
    course.keep_words(*missed, _word("W10", None, overdue=15), *(_word(f"W{n}", RIGHT, step=2) for n in range(20, 24)))
    asked = []
    for n in QUIET_DAYS:
        run = await course.day(DAY + timedelta(days=n))
        asked.append(set(re.findall(r"\bW\d+\b", "\n".join(run.lines))))
    assert [len(words) for words in asked] == [1, 1, 1, 1], asked
    assert set.union(*asked) == {"W20", "W21", "W22", "W23"}


def test_the_words_that_held_longest_come_first():
    assert _asked([_word("W1", RIGHT, step=1), _word("W2", RIGHT, step=4), _word("W3", RIGHT, step=3)], 4) == [
        ("W2",), ("W3",), ("W1",), ("W2",)]


@pytest.mark.parametrize("rows, asked", [
    ([_word("W1", MISSED), _word("W2", RIGHT), _word("W3", RIGHT)], ["W2", "W3", "W2", "W3"]),     # two easy ones
    ([_word("W1", MISSED, 1), _word("W2", RIGHT), _word("W3", MISSED, 2)], ["W2", "W3", "W2", "W3"]),   # one: the next easiest too
    ([_word("W1", MISSED)], ["W1"] * 4),                                                            # nothing else is due
])
def test_no_word_comes_two_days_running_while_another_is_due(rows, asked):
    assert _asked(rows, 4) == [(id_,) for id_ in asked]


def test_a_word_that_falls_due_in_the_silence_joins_and_breaks_no_turn():
    late = word("W3", 5, DAY + timedelta(days=3), history=(HistoryEntry(DAY - timedelta(days=60), RIGHT),))
    assert _asked([_word("W1", RIGHT, step=2), _word("W2", RIGHT), late], 5) == [("W1",), ("W2",), ("W3",), ("W1",), ("W2",)]


def test_with_nothing_due_a_quiet_day_asks_no_word():
    assert _asked([word("W1", due=DAY + timedelta(days=9))], 1) == [()]


async def test_a_pause_brings_a_message_every_third_day_and_the_welcome_on_the_day_of_return(course):
    course.keep_words(_word("W1", RIGHT))
    await _pause(course, 1, 11)
    assert await _rows(course, range(1, 12)) == {
        3: "pause practice", 6: "pause practice", 9: "pause practice", 11: "welcome"}


async def test_a_learner_who_asks_for_it_daily_with_the_pause_gets_it_daily(course):
    course.keep_words(_word("W1", RIGHT))
    await _pause(course, 1, 5)
    await _set(course, "daily_message", "on")
    assert await _rows(course, range(1, 6)) == {n: "pause practice" for n in (1, 2, 3, 4)} | {5: "welcome"}


async def test_a_daily_message_agreed_before_the_pause_was_about_ordinary_days(course):
    course.keep_words(_word("W1", RIGHT))
    await _set(course, "daily_message", "on")
    course.clock.now += timedelta(minutes=5)
    await _pause(course, 1, 5)
    assert await _rows(course, range(1, 6)) == {3: "pause practice", 5: "welcome"}


async def test_one_who_wants_no_messages_gets_none_in_the_pause(course):
    course.keep_words(_word("W1", RIGHT))
    await _pause(course, 1, 7)
    await _set(course, "daily_message", "off")
    assert await _rows(course, range(1, 8)) == {}


async def test_a_limit_of_none_a_day_holds_on_the_third_day_too(course):
    course.keep_words(_word("W1", RIGHT))
    await _pause(course, 1, 5)
    await _set(course, "limit", 0)
    assert await _rows(course, range(1, 5)) == {}


async def _change(course, fields):
    course.clock.now += timedelta(minutes=5)
    [entry] = (await course.store.read_projection(USER, SLUG, ("pauses",))).docs[DocName("pauses")].values
    await course.wrote((await course.turn()).coaching("pause", item("set", attribute="pauses", key=entry.key, fields=fields)))


def _on_day(course, n):
    course.clock.now = EVENING + timedelta(days=n)


async def test_no_practice_comes_on_the_eve_of_the_welcome(course):
    course.keep_words(_word("W1", RIGHT))
    await _pause(course, 1, 7)
    assert await _rows(course, range(1, 9)) == {3: "pause practice", 7: "welcome", 8: "practice"}


async def test_the_wish_for_a_daily_message_outlives_a_change_of_the_return(course):
    course.keep_words(_word("W1", RIGHT))
    await _pause(course, 1, 4)
    await _set(course, "daily_message", "on")
    _on_day(course, 2)
    await _change(course, {"resumes_on": (DAY + timedelta(days=6)).isoformat()})
    assert await _rows(course, range(3, 7)) == {3: "pause practice", 4: "pause practice", 5: "pause practice", 6: "welcome"}


async def test_an_ordinary_daily_message_is_not_meant_for_a_pause_whose_return_changed(course):
    course.keep_words(_word("W1", RIGHT))
    await _set(course, "daily_message", "on")
    course.clock.now += timedelta(minutes=5)
    await _pause(course, 1, 4)
    _on_day(course, 2)
    await _change(course, {"resumes_on": (DAY + timedelta(days=8)).isoformat()})
    assert await _rows(course, range(3, 9)) == {3: "pause practice", 6: "pause practice", 8: "welcome"}


async def test_the_wish_counts_when_it_is_written_before_the_pause_in_one_turn(course):
    course.keep_words(_word("W1", RIGHT))
    turn = await course.turn()
    await course.wrote(turn.coaching("client_message", item(
        "set", attribute="availability", key="daily_message", fields={"value": "on"})))
    await course.wrote(turn.coaching("pause", item("add", attribute="pauses", fields={
        "start": (DAY + timedelta(days=1)).isoformat(), "span_kind": "pause", "break_kind": "ordinary",
        "practice": "a_little", "contact": "unsaid", "resumes_on": (DAY + timedelta(days=4)).isoformat()})))
    assert await _rows(course, range(1, 5)) == {n: "pause practice" for n in (1, 2, 3)} | {4: "welcome"}


async def test_back_before_the_day_they_named_the_days_run_as_ever(course):
    course.keep_words(_word("W1", RIGHT))
    await _pause(course, 1, 10)
    _on_day(course, 4)
    await _change(course, {"resumes_on": (DAY + timedelta(days=5)).isoformat()})
    assert await _rows(course, range(5, 13)) == {
        5: "welcome", **{n: "practice" for n in range(6, 12)}, 12: "comeback"}


async def test_a_pause_told_after_quiet_days_starts_its_own_count(course):
    course.keep_words(_word("W1", RIGHT))
    before = await _rows(course, range(1, 6))
    _on_day(course, 5)
    await _pause(course, 6, 10)
    assert before == {n: "practice" for n in range(1, 6)}
    assert await _rows(course, range(6, 12)) == {8: "pause practice", 10: "welcome", 11: "practice"}


def test_a_quiet_day_with_no_word_due_asks_one_phrase_and_the_lessons_take_turns():
    held = (lesson(DAY - timedelta(days=2), phrases="toy one"), lesson(DAY - timedelta(days=1), phrases="toy two"))
    days = [compose(facts(sittings=held, day=DAY + timedelta(days=n)), DayPlan(DayRow.PRACTICE, smaller=True))
            for n in (4, 5, 6)]
    assert all(len(lines) == 2 and lines[0].startswith("smaller: ") for lines in days)
    assert days[0] == days[2] and {lines[1].split(": ")[1] for lines in days} == {'"toy one"', '"toy two"'}


def test_a_long_silence_is_worked_out_again_from_a_fortnight_back_alone():
    rows = read_registry(words_file(*(_word(f"W{n}", RIGHT) for n in range(1, 4))), WORDS)
    day = DAY + timedelta(days=100)
    assert words_today(rows, day, DAY).smaller_ids == words_today(rows, day, day - timedelta(days=15)).smaller_ids != ()
