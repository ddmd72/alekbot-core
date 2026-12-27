"""The reader's answer as items (`talk_answer.py`, COACHING_PLATFORM_RFC §5.7): what does not read is left out and counted, never
guessed. Every value is a marker."""
import pytest

from src.domain.coaching_types.learning.talk_answer import BrickReading, Quoted, brick_writes, read_answer

LISTED = ("G01", "F02")


def _quote(m=3, text="toy uno", shows="right", copied=False):
    return {"m": m, "text": text, "shows": shows, "copied": copied}


def _entry(id_="G01", mark="right", covers="part", missing="toy corner", quotes=(_quote(),)):
    return {"id": id_, "mark": mark, "covers": covers, "missing": missing, "quotes": list(quotes)}


def _read(*entries):
    return read_answer({"bricks": list(entries)}, LISTED)


def test_an_entry_becomes_one_item_a_quote_over_its_message():
    answer = _read(_entry("g01", quotes=[_quote(), _quote("4", " toy dos ", "wrong")]), _entry("F02", "Doubtful", "whole", "kept not"))
    assert answer.bricks[0] == BrickReading("G01", "right", False, "toy corner", (
        Quoted(3, "toy uno", "right", False), Quoted(4, "toy dos", "wrong", False)))
    assert answer.bricks[1].whole and answer.bricks[1].missing == ""
    assert [(w.place, w.turn, w.kind, w.quote, dict(w.fields)) for w in brick_writes(answer)] == [
        (1, 3, "brick", "toy uno", {"item": "G01", "verdict": "right"}), (2, 4, "brick", "toy dos", {"item": "G01", "verdict": "wrong"}),
        (3, 3, "brick", "toy uno", {"item": "F02", "verdict": "right"})]


def test_what_is_not_on_the_list_or_does_not_read_is_dropped_and_counted():
    answer = _read(_entry("G99"), _entry("G98"), _entry(), _entry(mark="wrong"), _entry("F02", "maybe"), _entry("F02", covers="most"),
                   _entry("F02", quotes=[]), _entry("F02", quotes=[_quote(0), _quote("M1"), _quote(True), _quote(text=" "), _quote(shows="?"), 7]), 7)
    assert [b.id for b in answer.bricks] == ["G01"] and answer.bricks[0].mark == "right"
    assert (answer.unlisted, answer.unread) == (2, 6)


def test_a_copied_right_quote_is_no_item_and_one_not_said_to_be_free_is_copied():
    unsaid = {k: v for k, v in _quote(text="toy tres").items() if k != "copied"}
    answer = _read(_entry(quotes=[_quote(copied=True), unsaid, _quote(text="toy dos", shows="wrong", copied=True)]))
    assert [w.quote for w in brick_writes(answer)] == ["toy dos"] and len(answer.bricks[0].quotes) == 3


def test_at_most_two_quotes_a_brick_are_taken_and_the_same_one_once():
    quotes = [_quote(copied=True, text="toy cero"), _quote(), _quote(), _quote(text="toy dos"), _quote(text="toy tres")]
    assert [w.quote for w in brick_writes(_read(_entry(quotes=quotes)))] == ["toy uno", "toy dos"]


@pytest.mark.parametrize("answer", [None, [], "toy", {}, {"bricks": None}, {"bricks": {"id": "G01"}}])
def test_an_answer_with_no_list_is_none(answer):
    with pytest.raises(ValueError):
        read_answer(answer, LISTED)


def test_an_empty_list_is_an_answer():
    assert brick_writes(read_answer({"bricks": []}, LISTED)) == ()
