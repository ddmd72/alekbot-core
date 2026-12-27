"""Where a tutor call's text left the learner's screen, as marks and as lines of the call's file
(`domain/voice_text_view`, VOICE_CALL_LIVE_TEXT_RFC §4.13)."""
from datetime import datetime

import pytest

from src.domain.call_text_file import entries_from_turns
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching_types.learning.kept_call import learner_lines
from src.domain.voice_text_view import (
    CALL_PAGE_LINE, TextMark, mark_line, marks_from_record, marks_joined, marks_to_record, without_mark_lines,
)

STARTED = datetime(2026, 3, 2, 10, 0)
AWAY, BACK = TextMark(1, False, True), TextMark(2, False, False)
TURNS = [{"request_text": "", "response_text": "Toy greeting"},
         {"request_text": "Toy ready", "response_text": "Toy passage"},
         {"request_text": "Toy answer", "response_text": "Toy reply"}]


def _file(turns, marks=()):
    return render_call_text_file("Toy call", STARTED, 60, "", entries_from_turns(turns, marks))


def _said(text):
    return [line for line in text.partition("---\n")[2].split("\n") if line]


def test_the_marks_survive_their_record():
    marks = (AWAY, TextMark(1, True, False))
    assert marks_from_record(marks_to_record(marks)) == marks


@pytest.mark.parametrize("raw", [
    None, "x", {}, [1], [{"turn": 1}], [{"turn": -1, "during": False, "away": True}],
    [{"turn": True, "during": False, "away": True}], [{"turn": 1, "during": 0, "away": True}],
    [*marks_to_record((AWAY,)), {"turn": 1, "during": False, "away": "no"}]])
def test_a_record_of_another_shape_gives_no_mark_at_all(raw):
    assert marks_from_record(raw) == ()


def test_the_file_has_each_mark_where_the_text_changed():
    away_in, back_in = TextMark(1, True, True), TextMark(2, True, False)
    assert _said(_file(TURNS, (AWAY, BACK, away_in, back_in))) == [
        "Toy greeting", mark_line(AWAY), "> Toy ready", "Toy passage", mark_line(away_in),
        mark_line(BACK), "> Toy answer", "Toy reply", mark_line(back_in)]
    assert len({mark_line(m) for m in (AWAY, BACK, away_in, back_in)}) == 4


def test_a_glance_between_two_lines_leaves_both_its_marks():
    again = TextMark(2, False, True)
    assert _said(_file(TURNS, (AWAY, BACK, again)))[4:7] == [mark_line(BACK), mark_line(again), "> Toy answer"]


def test_the_marks_of_a_turn_with_no_words_and_of_the_calls_end_are_not_lost():
    silent = [TURNS[0], {"request_text": "", "response_text": ""}, TURNS[2]]
    assert _said(_file(silent, (AWAY, TextMark(1, True, False)))) == [
        "Toy greeting", mark_line(AWAY), mark_line(TextMark(1, True, False)), "> Toy answer", "Toy reply"]
    assert _said(_file(TURNS, (TextMark(3, False, True),)))[-1] == mark_line(AWAY)


def test_nobody_can_say_a_line_of_codes_and_the_copy_without_them_is_the_file_as_it_was():
    forged = [{"request_text": mark_line(AWAY), "response_text": mark_line(AWAY)}]
    assert not any(line.startswith(CALL_PAGE_LINE) for line in _file(forged).split("\n"))
    assert without_mark_lines(_file(forged)) == _file(forged)
    marked = _file(TURNS, (AWAY, TextMark(1, True, False), BACK, TextMark(2, False, True), TextMark(3, False, False)))
    assert without_mark_lines(marked) == _file(TURNS) and learner_lines(marked) == learner_lines(_file(TURNS))


def test_a_call_dialled_again_begins_with_its_text_shown():
    assert marks_joined((AWAY,), 3, (AWAY,)) == (AWAY, TextMark(3, False, False), TextMark(4, False, True))
    assert marks_joined((AWAY, BACK), 3, ()) == (AWAY, BACK)
    assert marks_joined((), 3, (AWAY,)) == (TextMark(4, False, True),)
