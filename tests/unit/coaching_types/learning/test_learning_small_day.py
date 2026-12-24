"""What a Learning course's day message leaves out (COACHING_PLATFORM_RFC §5.3.4, §5.4.6): on the way back, in a pause and
to a learner gone quiet nothing that was missed or left; on an ordinary day what only a chat needs. And the words that
fail now, before those that failed long ago. Whole runs of `day_course.py`; every value is a marker."""
from datetime import timedelta

import pytest

from src.domain.coaching_types.learning.learning_signal_finders import failing_now, find_signals
from src.domain.coaching_types.learning.strands import words as words_section
from src.domain.coaching_types.learning.word_lists import words_going
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from src.domain.project_registry import read_registry
from tests.support.learning_kit import WORDS, word, words_file
from tests.unit.coaching.write_world import DAY, item
from tests.unit.coaching_types.learning.day_course import DayCourse
from tests.unit.coaching_types.learning.lesson_world import verdict
from tests.unit.coaching_types.learning.test_learning_strands import _facts

F, P = WordResult.FAIL, WordResult.PASS
TUESDAY = DAY + timedelta(days=1)


def _ago(days):
    return DAY - timedelta(days=days)


def _stuck(id_, *marks, last=1, step=2, **fields):
    """A word answered with `marks`, the last of them `last` days ago."""
    return word(id_, due=_ago(0), history=tuple(
        HistoryEntry(_ago(last + step * (len(marks) - 1 - n)), mark) for n, mark in enumerate(marks)), **fields)


@pytest.fixture
async def course(kit_db):
    """A first evening on DAY left everything a message could weigh the learner down with: an answered item, items not
    reached, a homework, a word due; a day of theirs lies ahead, one is over, and they said how to be taught."""
    held = await DayCourse(kit_db).begin([{"what": "Toy line one", "items": ["G01", "G02"]},
                                          {"what": "Toy line two", "items": ["G04", "G05"]}])
    turn = await held.turn()
    await held.wrote(turn.lesson("open"))
    await held.wrote(turn.lesson("record", evidence=[verdict("G01")]))
    await held.wrote(turn.lesson("close", line_ran="cut_short", homework="Toy homework"))
    await held.wrote(turn.coaching(
        "client_message", item("add", attribute="events", fields={"text": "Toy day ahead", "date": _ago(-60).isoformat()}),
        item("add", attribute="events", fields={"text": "Toy day over", "date": _ago(1).isoformat()}),
        item("add", attribute="how_coached", value="Toy wish")))
    held.keep_words(word("W1", due=_ago(1)))
    await held.agree("tuesday", "friday")
    return held


async def _pause(course, start, back):
    await course.wrote((await course.turn()).coaching("pause", item("add", attribute="pauses", fields={
        "start": start.isoformat(), "span_kind": "pause", "break_kind": "ordinary", "practice": "a_little",
        "contact": "unsaid", "resumes_on": back.isoformat()})))


def _is_small(run):
    """The header, the day ahead under its title, the wish, today: nothing else."""
    lines = run.note.split("\n")
    assert [line.split(" ")[0] for line in lines[1:]] == ["LIFE", "-", "HOW", "today:"], run.note
    assert "Toy day ahead" in lines[2] and "Toy wish" in lines[3]
    return True


async def test_a_client_gone_quiet_and_the_comeback_read_the_day_ahead_their_wish_and_today(course):
    quiet, back = [await course.day(DAY + timedelta(days=n)) for n in (4, 7)]
    assert quiet.lines[0] == "row: practice" and "smaller message:" in "\n".join(quiet.lines)
    assert back.lines[0] == "row: comeback" and _is_small(quiet) and _is_small(back)
    assert "learning:daily-words-in-a-new-dress" not in [card.kind for card in quiet.cards]       # rounds unanswered


async def test_a_pause_names_no_agreed_day_and_the_welcome_is_not_missed_the_day_after(course):
    await course.wrote((await course.turn()).coaching(                        # an hour agreed: a message can invite
        "start", item("set", attribute="availability", key="window", fields={"value": "09:00"})))
    await _pause(course, TUESDAY + timedelta(days=1), DAY + timedelta(days=8))    # its third day a Friday, back on a Tuesday
    paused, welcome, after = [await course.day(DAY + timedelta(days=n)) for n in (4, 8, 9)]
    assert paused.lines[0] == "row: pause practice" and _is_small(paused) and "agreed day" not in paused.note
    assert welcome.lines[0] == "row: welcome" and _is_small(welcome)
    assert after.lines[0] == "row: practice" and "PROGRAMME" in after.note
    assert "agreed days with no sitting" not in after.note


async def test_an_ordinary_day_leaves_the_line_after_the_next_and_the_ids_of_past_lessons_to_a_chat(course):
    chat, day = (await course.turn()).note, (await course.day(TUESDAY)).note
    [then] = [line for line in chat.split("\n") if line.startswith("  then: ")]
    assert "Toy line two" in then and "Toy line two" not in day
    [held] = [line for line in day.split("\n") if "Toy homework" in line]
    [whole] = [line for line in chat.split("\n") if "Toy homework" in line]
    assert "items G01" in whole and "G01" not in held
    assert "right: G01" in day                                               # of the line at hand the answers stay


async def test_wherever_words_are_asked_the_page_of_their_meanings_is_named(course):
    await _pause(course, DAY + timedelta(days=8), DAY + timedelta(days=12))
    for n in (1, 4, 7, 10, 12):                                               # ordinary, smaller, comeback, pause, welcome
        asked = [line for line in (await course.day(DAY + timedelta(days=n))).lines if "W1" in line or "WORDS" in line]
        assert any("client/words.md" in line for line in asked), n


# ----------------------------------------------------------------------------- the words that fail now


def _records(*rows):
    return read_registry(words_file(*rows), WORDS)


@pytest.mark.parametrize("marks, now", [
    ((P, F, F, F), True), ((P, F, F, F, P), True),
    ((P, F, F, F, P, P), False),                                              # its last two answers are right
    ((P, F, F, F, *[P] * 8, F), False),                                       # an old story, and one slip of today
    ((P, F, F, F, *[P] * 6, F), True),                                        # three of the last ten, one of them the last
])
def test_a_word_keeps_failing_only_while_it_fails_now(marks, now):
    [record] = _records(_stuck("W1", *marks))
    assert (failing_now(record, DAY) is not None) is now


@pytest.mark.parametrize("marks, now", [((F, F), True), ((F, F, P), True), ((F, F, P, P), False), ((F, P), False)])
def test_a_word_taken_up_once_fails_again_after_two_new_misses(marks, now):
    """The measure of thirty days ago handled the misses before it."""
    [record] = _records(_stuck("W1", *marks, measure=f"{_ago(30).isoformat()} toy measure"))
    assert (failing_now(record, DAY) is not None) is now


def test_the_words_missed_last_take_the_places_and_stand_first_in_the_chats_line():
    rows = [_stuck(f"W{n}", P, F, F, F, last=30 - n) for n in range(1, 6)]
    assert [s.subject for s in find_signals(_records(*rows), DAY)] == ["W5", "W4", "W3"]
    assert [f.word.record_id for f in words_going(_records(*rows), DAY).failing] == ["W5", "W4", "W3", "W2", "W1"]
    assert 'keep failing, 5: W5 "toy W5"' in words_section(_facts(*rows))


async def test_the_words_still_due_after_a_lesson_wait_for_the_next_day(course):
    course.clock.now += timedelta(hours=12)                                         # Tuesday, before the message
    turn = await course.turn()
    await course.wrote(turn.lesson("open"))
    await course.wrote(turn.lesson("close", line_ran="cut_short"))
    course.keep_words(word("W1", due=_ago(1)))
    assert (await course.day(TUESDAY)).answer == {"skipped": "row nothing"}
    after = await course.day(TUESDAY + timedelta(days=1))
    assert any(line.startswith("words due today") and "W1" in line for line in after.lines)


async def test_a_lesson_the_tutor_closed_was_held_though_nobody_opened_it(course):
    """The tutor taught and closed it without opening it: a second invitation the same evening is one too many."""
    course.clock.now += timedelta(hours=12)                                         # Tuesday, before the message
    turn = await course.turn()
    await course.wrote(course.phrase(turn, "Toy phrase one"))
    await course.wrote(turn.lesson("close", line_ran="yes"))
    assert (course.lessons()[-1]["origin"], course.lessons()[-1]["closed_by"]) == ("fallback", "tutor")
    assert (await course.day(TUESDAY)).answer == {"skipped": "row nothing"}
    await course.day(TUESDAY + timedelta(days=1))
    assert "agreed days with no sitting" not in (await course.turn()).note
