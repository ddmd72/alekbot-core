"""What a finished lesson's reader is asked about, and the day what was missed is asked again (`talk_list.py`, `brick_label.py`;
COACHING_PLATFORM_RFC §5.7). Every value is a marker."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.domain.coaching_types.learning.brick_label import brick_labels, label_of
from src.domain.coaching_types.learning.fold_gaps import Shelf
from src.domain.coaching_types.learning.lesson_rule import CourseThings
from src.domain.coaching_types.learning.pack import PackItem
from src.domain.coaching_types.learning.talk_answer import BrickReading, Quoted
from src.domain.coaching_types.learning.talk_list import brick_calls
from tests.support.coaching_store_kit import at, value
from tests.support.fold_talk_kit import evidence, talk
from tests.support.learning_kit import DAY, facts

HALVES = ("A1", "A1+", "A2", "A2+", "B1")
THINGS = CourseThings((SimpleNamespace(
    code="toy", items=tuple(PackItem(id=f"{kind}{n}", part="grammar", half=half, text="toy") for n, half in enumerate(HALVES)
                            for kind in ("G", "H")), lists=(), can_dos=(), checks=(),
    errors=(SimpleNamespace(id="TX1", item="G4", retired=""),)),))
LANGUAGE, BEFORE = value("v1", "learning:language", {"value": "toy"}), DAY - timedelta(days=9)


def _level(mark, skill="writing"):
    return value(f"v-{skill}", "learning:level", {"value": mark}, key=skill)


def _label(id_, mark, skill="writing", **fields):
    return value(f"v-{id_}", "learning:item_label", {"value": mark, **fields}, on=BEFORE, key=f"{id_}:{skill}")


def _asked(*values, labels=(), answers=(), lesson=True, read_apart=True, on=1):
    of = replace(talk(("toy uno", "Good."), ("toy dos", "Good.")), facts=facts(LANGUAGE, *values), evidence=tuple(answers),
                 on_record={on: tuple(answers)})
    return [i for call in brick_calls(of, THINGS, Shelf(tuple(labels), read_apart=read_apart), {1}, lesson) for i in call.ids]


def test_a_lesson_asks_of_the_border_and_the_half_level_after_it():
    assert _asked(_level("A2"), _level("A1", "speaking")) == ["G2", "H2", "G3", "H3"]
    assert len(_asked(_level("A2"), lesson=False)) == 10


def test_below_the_border_only_what_has_something_still_to_come_is_asked():
    labels = (_label("G0", "unknown"), _label("H0", "shaky"), _label("G1", "in_part"), _label("H1", "assumed"),
              _label("G4", "shaky"), _label("H4", "known_use"))
    assert _asked(_level("A2"), labels=labels) == ["G0", "H0", "G1", "G2", "H2", "G3", "H3"]
    assert _asked(_level("A2"), labels=(_label("G0", "shaky", excused=True), _label("H0", "shaky", "speaking"))) == ["G2", "H2", "G3", "H3"]


def test_what_was_answered_in_the_lesson_is_asked_whatever_its_half_level():
    """The tutor leaves its label to this reading, so without it one taught from another level would have none."""
    answers = (evidence("ev-1", "verdict", "toy", item="G0", verdict="right", skill="writing"),
               evidence("ev-2", "error", "toy", mistake="TX1"),
               evidence("ev-3", "verdict", "toy", item="H0", verdict="right", skill="speaking"))
    assert _asked(_level("A2"), answers=answers) == ["G0", "G2", "H2", "G3", "H3", "G4"]
    assert _asked(_level("A2"), answers=answers, on=2) == ["G2", "H2", "G3", "H3"]                  # an answer of another turn


def test_past_the_last_half_level_only_what_is_still_to_come_is_asked():
    assert _asked(_level("beyond"), labels=(_label("G1", "shaky"),)) == ["G1"]
    assert _asked(_level("beyond")) == []


def test_with_no_level_the_frame_gives_the_border_and_with_neither_all_is_asked():
    frame = value("v-f", "frame", {"value": "B1"})
    assert _asked(frame) == ["G4", "H4"]
    assert len(_asked()) == 10


@pytest.mark.parametrize("lesson", [True, False])
def test_a_known_brick_missed_since_its_label_is_asked_where_nobody_else_can_lower_it(lesson):
    missed = (evidence("ev-1", "verdict", "toy", item="G2", verdict="wrong", skill="writing"),)
    known = (_label("G2", "known_paper"), _label("H2", "known_paper"))
    asked = _asked(_level("A2"), labels=known, answers=missed, lesson=lesson)
    assert "G2" in asked and "H2" not in asked
    assert "G2" not in _asked(_level("A2"), labels=known, answers=missed, lesson=lesson, read_apart=False)


def test_a_known_brick_whose_check_is_due_is_asked_whatever_its_half_level():
    due, later = (_label(id_, "known_paper", next_check=on) for id_, on in (("G0", DAY), ("H0", DAY + timedelta(days=1))))
    assert _asked(_level("A2"), labels=(due, later, _label("G2", "known_use", next_check=BEFORE))) == ["G0", "G2", "H2", "G3", "H3"]
    assert _asked(_level("A2"), labels=(due,), read_apart=False) == ["G2", "H2", "G3", "H3"]


# ----------------------------------------------------------------------------- the day it is asked again


@pytest.mark.parametrize("held, on, verdict, fields", [
    ("known_paper", DAY, "right", {"value": "known_paper", "next_check": None}),
    ("known_use", DAY - timedelta(days=2), "right", {"value": "known_use", "next_check": None}),
    ("known_paper", DAY + timedelta(days=1), "right", None), ("known_paper", DAY, "wrong", {"value": "unknown"})])
@pytest.mark.parametrize("whole", [True, False])
def test_a_right_answer_takes_away_the_check_that_was_due_of_a_known_brick_and_nothing_else(held, on, verdict, fields, whole):
    answer = evidence("ev-1", "verdict", "toy", item="G2", verdict=verdict, skill="writing")
    assert label_of(_label("G2", held, next_check=on), (answer,), (answer,), BrickReading("G2", verdict, whole, "", ())) == fields


def test_in_a_reading_of_both_the_words_decide_whether_a_day_is_set():
    record = tuple(evidence(f"ev-{id_}", "verdict", words, turn, item=id_, verdict="wrong", skill="writing")
                   for id_, words, turn in (("G2", "toy uno", 1), ("H2", "toy dos", 2)))
    of = replace(talk(("toy uno", "Good."), ("toy dos", "Good.")), evidence=record, on_record={1: record[:1], 2: record[1:]})
    readings = [BrickReading(id_, "wrong", False, "toy", (Quoted(turn, words, "wrong", False),))
                for id_, words, turn in (("G2", "toy uno", 1), ("H2", "toy dos", 2))]
    labels = brick_labels(of, THINGS, Shelf(), readings, {1, 2}, {2})
    assert [label.fields.get("next_check") for label in labels] == [None, (DAY + timedelta(days=4)).isoformat()]


def _labelled(mark, *verdicts, lesson=True, today=DAY, said_on=DAY):
    record = tuple(replace(e, envelope=replace(e.envelope, on=said_on, at=at(said_on))) for e in (
        evidence(f"ev-{n}", "verdict", words, item="G2", verdict=v, skill="writing") for n, (words, v) in enumerate(verdicts)))
    of = replace(talk((" and ".join(w for w, _ in verdicts), "Good.")), evidence=record, on_record={1: record})
    of = replace(of, facts=replace(of.facts, day=today))
    reading = BrickReading("G2", mark, True, "", tuple(Quoted(1, words, v, False) for words, v in verdicts))
    [label] = brick_labels(of, THINGS, Shelf((_label("G2", "shaky", next_check=DAY.isoformat()),)), [reading], {1}, {1} if lesson else ())
    return label.fields["value"], label.fields.get("next_check", "left as it was")


WRONG, RIGHT = ("toy uno", "wrong"), ("toy dos", "right")


def test_what_was_missed_in_a_lesson_is_asked_again_four_days_after_it():
    due = (DAY + timedelta(days=4)).isoformat()
    assert _labelled("wrong", WRONG) == ("unknown", due)
    assert _labelled("doubtful", WRONG, RIGHT) == ("shaky", due)


def test_a_reading_that_comes_late_sets_no_day_that_is_over():
    late = DAY + timedelta(days=6)
    assert _labelled("wrong", WRONG, today=late) == ("unknown", (late + timedelta(days=1)).isoformat())


def test_what_came_right_has_no_day_and_an_assessment_sets_none():
    assert _labelled("right", ("toy uno", "right"), RIGHT) == ("known_paper", None)
    assert _labelled("wrong", WRONG, lesson=False) == ("unknown", "left as it was")
