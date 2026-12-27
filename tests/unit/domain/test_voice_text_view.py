"""Where a tutor call's text left the learner's screen, as marks and as lines of the call's file
(`domain/voice_text_view`, VOICE_CALL_LIVE_TEXT_RFC §4.13)."""
from datetime import datetime
from itertools import product

import pytest

from src.domain.call_text_file import entries_from_turns
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching_types.learning.kept_call import learner_lines
from src.domain.voice_text_view import (
    CALL_PAGE_LINE, TextMark, Words, line_without_words, mark_line, marks_from_record, marks_joined, marks_to_record, without_mark_lines,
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
    assert _said(_file(TURNS, (AWAY, away_in, BACK, back_in))) == [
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


BACK_AFTER, BACK_WITHIN = TextMark(2, False, False, Words.AFTER), TextMark(2, False, False, Words.WITHIN)
AWAY_WITHIN = TextMark(2, False, True, Words.WITHIN)


def test_a_mark_placed_by_the_learners_words_keeps_its_place_in_the_record_and_an_older_one_has_none():
    marks = (AWAY, BACK_AFTER, AWAY_WITHIN)
    record = marks_to_record(marks)
    assert marks_from_record(record) == marks
    assert record[0] == {"turn": 1, "during": False, "away": True} and record[1]["words"] == "after"


@pytest.mark.parametrize("change", [{"words": "before"}, {"words": None}, {"words": []}, {"words": "after", "during": True}])
def test_a_place_nobody_knows_gives_no_mark_at_all(change):
    assert marks_from_record([*marks_to_record((AWAY,)), {"turn": 2, "during": False, "away": False, **change}]) == ()


def test_a_text_back_after_the_answer_stands_under_the_answer_and_above_the_reply():
    assert _said(_file(TURNS, (AWAY, BACK_AFTER))) == [
        "Toy greeting", mark_line(AWAY), "> Toy ready", "Toy passage", "> Toy answer", mark_line(BACK), "Toy reply"]


def test_a_change_while_they_speak_is_told_as_that_and_never_as_one_after_their_words():
    assert _said(_file(TURNS, (AWAY, BACK_WITHIN, AWAY_WITHIN)))[4:] == [
        "> Toy answer", mark_line(BACK_WITHIN), mark_line(AWAY_WITHIN), "Toy reply"]
    lines = {mark_line(m) for m in (AWAY, BACK, BACK_WITHIN, AWAY_WITHIN, TextMark(1, True, True), TextMark(1, True, False))}
    assert len(lines) == 6 and all(line.startswith(CALL_PAGE_LINE) for line in lines)


@pytest.mark.parametrize("mark", [BACK_AFTER, BACK_WITHIN])
def test_with_no_words_in_its_turn_the_mark_stands_before_whatever_comes_next(mark):
    late = [*TURNS[:2], {"request_text": " ", "response_text": "Toy reply"},
            {"request_text": "Toy answer", "response_text": "Toy end"}]
    assert _said(_file(late, (mark,)))[3:] == [line_without_words(mark), "Toy reply", "> Toy answer", "Toy end"]
    assert line_without_words(mark) == mark_line(BACK)
    assert _said(_file(TURNS[:2], (mark,)))[-1] == mark_line(BACK)


def test_the_copy_without_codes_lines_drops_those_by_the_learners_words_too():
    marked = _file(TURNS, (AWAY, BACK_AFTER, AWAY_WITHIN, BACK_WITHIN))
    assert without_mark_lines(marked) == _file(TURNS) and learner_lines(marked) == learner_lines(_file(TURNS))


def test_a_change_after_the_last_words_of_a_call_that_broke_off_does_not_move_into_the_call_that_went_on():
    away = TextMark(3, False, True, Words.AFTER)
    joined = marks_joined((BACK_AFTER, away), 3, (TextMark(0, False, True, Words.AFTER),))
    assert joined == (BACK_AFTER, TextMark(3, False, True), TextMark(3, False, False), TextMark(3, False, True, Words.AFTER))


def test_whatever_places_the_marks_name_their_lines_come_in_the_order_they_were_made():
    kinds = [(False, None), (False, Words.AFTER), (False, Words.WITHIN), (True, None)]
    places = [(turn, during, words) for turn in range(4) for during, words in kinds]
    told = {mark_line(TextMark(0, during, away, words)): away for away in (True, False) for during, words in kinds}
    gap = [TURNS[0], {"request_text": "", "response_text": ""}, {"request_text": "Toy answer", "response_text": ""}]
    for turns in (TURNS, gap):
        for first, second, third in product(places, repeat=3):
            marks = [TextMark(turn, during, away, words) for (turn, during, words), away in
                     ((first, True), (second, False), (third, True))]
            lines = [told[line] for line in _said(_file(turns, marks)) if line in told]
            assert lines == [True, False, True], marks
