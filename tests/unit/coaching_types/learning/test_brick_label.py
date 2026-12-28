"""How a brick is called after a sitting was read (`brick_label.py`, COACHING_PLATFORM_RFC §5.7): each row of its table, and what
holds over all of them. Every value is a marker."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from src.domain.coaching.api import FoldItem, FoldTurn
from src.domain.coaching_types.learning.brick_label import CORNER, SECOND_SENTENCE, apart, brick_labels, label_of, recounted
from src.domain.coaching_types.learning.fold_amends import amended
from src.domain.coaching_types.learning.fold_gaps import Shelf
from src.domain.coaching_types.learning.fold_writes import ALREADY, Observation
from src.domain.coaching_types.learning.lesson_rule import CourseThings
from src.domain.coaching_types.learning.pack import PackItem
from src.domain.coaching_types.learning.talk_answer import BrickReading, Quoted
from tests.support.coaching_store_kit import at, value
from tests.support.fold_talk_kit import THINGS, evidence, talk
from tests.support.learning_kit import DAY

BEFORE = DAY - timedelta(days=3)
ORDER = ("unknown", "shaky", "in_part", "known_paper", "known_use")


def _e(id_, verdict="right", on=DAY, words="", turn=1, span=None, **fields):
    kind, given = ("error", {}) if verdict == "error" else ("verdict", {"verdict": verdict})
    e = evidence(id_, kind, words or f"toy {id_}", turn if on == DAY else 90 + turn, **{"item": "T1", "skill": "writing", **given, **fields})
    return replace(e, envelope=replace(e.envelope, on=on, at=at(on)), source=replace(e.source, span=span))


def _held(mark, **fields):
    return value("v1", "learning:item_label", {"value": mark, **fields}, on=BEFORE, key="T1:writing") if mark else None


def _reading(mark="right", whole=False, missing="toy corner", quotes=()):
    return BrickReading("T1", mark, whole, "" if whole else missing, tuple(quotes))


def _label(held, record, now, mark="right", whole=False, missing="toy corner", **stood):
    record, now = tuple(_e(*e.split()) if isinstance(e, str) else e for e in record), now
    return label_of(_held(held, **stood), record, [e for e in record if e.envelope.id in now], _reading(mark, whole, missing))


OLD_RIGHT, OLD_MISS = _e("o1", on=BEFORE), _e("o2", "wrong", BEFORE)
R1, R2, MISS = _e("r1"), _e("r2"), _e("m1", "wrong")
PART = {"value": "in_part", "check": f"{CORNER}toy corner", "next_check": None}
WHOLE = {"value": "known_paper", "check": None, "next_check": None}
WITHOUT_CORNER = {**PART, "check": None}


@pytest.mark.parametrize("held, record, now, mark, whole, fields", [
    (None, (R1, R2), ("r1", "r2"), "right", True, WHOLE),
    (None, (OLD_RIGHT, R1), ("r1",), "right", True, WHOLE),                             # two meetings join
    ("in_part", (OLD_MISS, R1, R2), ("r1", "r2"), "right", True, WHOLE),                # a miss they came after
    (None, (R1, R2, MISS), ("r1", "r2"), "right", True, WITHOUT_CORNER),
    ("known_use", (R1, R2, MISS), ("r1", "r2"), "right", True, WITHOUT_CORNER),
    (None, (R1,), ("r1",), "right", True, WITHOUT_CORNER),                              # one quote shows no whole brick
    (None, (R1, R2), ("r1", "r2"), "right", False, PART),
    ("shaky", (OLD_MISS, R1), ("r1",), "right", False, PART), ("unknown", (R1,), ("r1",), "right", False, PART),
    ("assumed", (R1,), ("r1",), "right", False, PART), ("too_early", (R1,), ("r1",), "right", False, PART),
    ("known_paper", (OLD_RIGHT, R1), ("r1",), "right", False, None), ("known_use", (R1,), ("r1",), "right", True, None),
    ("known_use", (R1, R2), ("r1", "r2"), "right", True, None),
    ("known_paper", (OLD_RIGHT, R1, MISS), ("r1",), "right", False, None),              # the miss is the fold's to weigh
    (None, (OLD_RIGHT, MISS), ("m1",), "right", True, None),                            # called right, and nothing right shown
    (None, (R1, MISS), ("r1", "m1"), "doubtful", False, {"value": "shaky"}),
    ("known_paper", (OLD_RIGHT, MISS), ("m1",), "doubtful", False, {"value": "shaky"}),
    ("in_part", (OLD_RIGHT, R1), ("r1",), "doubtful", False, None),                     # only right words: nothing goes down
    ("too_early", (MISS,), ("m1",), "doubtful", False, None),
    (None, (MISS,), ("m1",), "wrong", False, {"value": "unknown"}),
    (None, (OLD_RIGHT, MISS), ("m1",), "wrong", False, {"value": "shaky"}),
    ("assumed", (MISS,), ("m1",), "wrong", False, {"value": "unknown"}), ("too_early", (MISS,), ("m1",), "wrong", False, None),
    ("shaky", (R1,), ("r1",), "wrong", False, None),                                    # called wrong, and nothing wrong shown
    (None, (OLD_RIGHT, OLD_MISS), (), "right", True, None), (None, (OLD_MISS,), (), "wrong", False, None)])
def test_each_row_of_the_table(held, record, now, mark, whole, fields):
    assert _label(held, record, now, mark, whole) == fields


def test_no_right_answer_lowers_a_label_whatever_the_mark_and_an_excused_brick_is_left():
    for held in ORDER:
        for mark in ("right", "doubtful", "wrong"):
            for whole in (True, False):
                got = _label(held, (OLD_MISS, OLD_RIGHT, R1, R2), ("r1", "r2"), mark, whole)
                assert got is None or ORDER.index(got["value"]) >= ORDER.index(held), (held, mark, whole)
    for mark, now in (("right", ("r1",)), ("wrong", ("m1",))):
        assert _label("shaky", (R1, MISS), now, mark, excused=True) is None


def test_the_corner_on_record_stays_when_the_reading_names_none():
    stood = {"check": f"{CORNER}toy old"}
    assert _label("in_part", (R1,), ("r1",), missing="", **stood) == {"value": "in_part", "next_check": None}
    assert _label("in_part", (R1,), ("r1",), whole=True, **stood) == WITHOUT_CORNER
    assert _label("shaky", (R1,), ("r1",), missing="", check="toy words") == WITHOUT_CORNER


def test_two_records_of_the_same_words_are_one_quote():
    whole = _e("t1", words="toy uno. toy dos.")
    assert [e.envelope.id for e in apart([whole, _e("a1", words="toy uno"), _e("a2", words="toy dos")])] == ["a1", "a2"]
    assert len(apart([whole, _e("a1", words="toy uno")])) == 1
    assert len(apart([whole, _e("a1", words="toy uno", turn=2)])) == 2
    assert len(apart([_e("s1", span=(0, 9), words="toy a"), _e("s2", span=(5, 14), words="toy b")])) == 1
    assert len(apart([_e("s1", span=(0, 9), words="toy"), _e("s2", span=(20, 29), words="toy")])) == 1
    assert len(apart([_e("s1", span=(0, 9), words="toy"), _e("s2", span=(20, 29), words="toy dos")])) == 2     # other words, apart


@pytest.mark.parametrize("again", ["Toy uno dos.", "toy uno dos", "*Toy uno dos*!"])
@pytest.mark.parametrize("turn, on", [(2, DAY), (1, BEFORE)])
def test_a_sentence_sent_again_is_no_second_quote_and_shows_no_whole_brick(again, turn, on):
    first, second = _e("a1", words="Toy uno dos.", span=(0, 12)), _e("a2", words=again, turn=turn, on=on, span=(20, 32))
    assert len(apart([first, second])) == 1
    assert _label(None, (first, second), ("a1", "a2"), whole=True) == WITHOUT_CORNER
    assert _label(None, (first, second, R1), ("a1", "a2"), whole=True) == WHOLE


# ----------------------------------------------------------------------------- over a talk

WORDS = "toy uno and toy dos"


def _talk(*record, now=()):
    on = {1: tuple(e for e in record if e.envelope.on == DAY and e.source.turn_ids == ("t-1",))}
    return replace(talk((WORDS, "Good."), ("toy later", "Good.")), evidence=tuple(record), on_record=on)


def _quote(text, shows="right", copied=False, turn=1):
    return Quoted(turn, text, shows, copied)


def _items(of, *readings, shelf=Shelf(), numbers=frozenset({1, 2})):
    return brick_labels(of, THINGS, shelf, readings, numbers)


def test_a_label_cites_the_answers_on_todays_words_whoever_wrote_them_and_what_makes_it_whole():
    tutor, other = _e("t1", words="toy uno"), _e("x1", words="and", item="OR1")
    of = _talk(OLD_RIGHT, tutor, other)
    [part] = _items(of, _reading(quotes=[_quote("toy uno")]))
    assert (part.kind, part.record, part.turn, part.quote) == ("label", "T1:writing", 0, "")
    assert part.fields == {**PART, "cites": ["t1"]} and part.why
    [whole] = _items(of, _reading(whole=True, quotes=[_quote("toy uno")]))
    assert whole.fields == {**WHOLE, "cites": ["t1", "o1"]}
    [wrong] = _items(_talk(_e("m1", "error", words="toy dos")), _reading("wrong", quotes=[_quote("toy dos", "wrong")]))
    assert wrong.fields["value"] == "unknown" and '"toy dos"' in wrong.why


@pytest.mark.parametrize("quotes, numbers", [
    ([_quote("toy uno", copied=True)], {1}), ([_quote("toy dos")], {1}), ([_quote("toy uno")], {2}), ([_quote("toy uno", turn=2)], {1, 2})])
def test_nothing_is_said_of_a_brick_with_no_free_quote_of_today_on_record(quotes, numbers):
    assert _items(_talk(_e("t1", words="toy uno")), _reading(quotes=quotes), numbers=numbers) == ()


def test_the_same_reading_twice_changes_nothing_and_the_rule_of_the_fold_takes_each_label():
    of = _talk(_e("a1", words="toy uno"), _e("a2", words="toy dos"))
    quotes = [_quote("toy uno"), _quote("toy dos")]
    for reading in (_reading(quotes=quotes), _reading(whole=True, quotes=quotes), _reading("doubtful", quotes=quotes)):
        def judged(shelf):
            [label] = _items(of, reading, shelf=shelf)
            return amended(FoldItem(label, FoldTurn(0, "", at(DAY)), "", DAY, of, None), THINGS, shelf)
        first = judged(Shelf())
        assert isinstance(first, Observation), first
        stored = value("v2", "learning:item_label", {k: v for k, v in first.record["fields"].items() if v is not None}, on=DAY, minute=59,
                       key="T1:writing")
        assert judged(Shelf((stored,))) is ALREADY


def test_of_two_answers_on_one_brick_the_first_with_words_on_record_counts():
    of = _talk(_e("a1", words="toy uno"))
    [label] = _items(of, _reading("wrong", quotes=[_quote("toy dos", "wrong")]), _reading(quotes=[_quote("toy uno")]), _reading(
        "doubtful", quotes=[_quote("toy uno")]))
    assert label.fields["value"] == "in_part"


# ----------------------------------------------------------------------------- speaking


def _spoken(id_, verdict="right", on=DAY, file="calls/toy.md", **more):
    e = _e(id_, verdict, on, skill="speaking", **more)
    return replace(e, source=replace(e.source, kind="file_quote", file=file, turn_ids=()))


def test_a_brick_whole_in_speaking_has_a_name_of_its_own_and_keeps_it_as_a_known_one_does():
    one, two = _spoken("r1"), _spoken("r2")
    assert label_of(None, (one, two), (one, two), _reading(whole=True), skill="speaking") == {**WHOLE, "value": "said_right"}
    assert label_of(_held("said_right"), (one,), (one,), _reading(), skill="speaking") is None
    miss = _spoken("m1", "wrong")
    assert label_of(_held("said_right"), (one, miss), (miss,), _reading("doubtful"), skill="speaking") == {"value": "shaky"}


TAUGHT = CourseThings((SimpleNamespace(code="toy", items=(PackItem(id="T1", part="grammar", half="A1", text="toy form"),), lists=(),
                                     errors=(), can_dos=(), checks=()),))


@pytest.mark.parametrize("held, answers, value_, day", [
    ("said_right", (("m1", "wrong"),), "unknown", 4), ("in_part", (("r1", "right"), ("m1", "wrong")), "shaky", 4),
    ("unknown", (("r1", "right"), ("r2", "right")), "in_part", None),           # never whole: nobody saw its corners
    ("said_right", (("r1", "right"),), None, None), (None, (("m1", "wrong"),), None, None)])
def test_a_lessons_call_counts_anew_the_labels_in_speaking_that_are_there(held, answers, value_, day):
    of = replace(talk(("", "Good.")), evidence=(
        _e("w1", "wrong"), _spoken("o1", "wrong", BEFORE, file="calls/other.md"), *(_spoken(i, v) for i, v in answers)))
    shelf = Shelf((value("v1", "learning:item_label", {"value": held}, on=BEFORE, key="T1:speaking"),) if held else ())
    found = recounted(of, TAUGHT, shelf, "calls/toy.md")
    assert [(w.record, w.fields["value"], w.fields.get("next_check"), w.fields["cites"]) for w in found] == ([] if value_ is None else [
        ("T1:speaking", value_, (DAY + timedelta(days=day)).isoformat() if day else None, [i for i, _ in answers])])
    assert recounted(of, TAUGHT, shelf, "calls/none.md") == ()


def _held_in_speech(mark):
    return Shelf((value("v1", "learning:item_label", {"value": mark}, on=BEFORE, key="T1:speaking"),))


def _miss_of(day):
    return _spoken("late", "wrong", DAY + timedelta(days=day), file="calls/next.md")


@pytest.mark.parametrize("answers", [(("r1", "right"),), (("m1", "wrong"),), (("r1", "right"), ("m1", "wrong"))])
def test_known_in_use_is_the_tutors_and_no_lessons_call_moves_it(answers):
    of = replace(talk(("", "Good.")), evidence=tuple(_spoken(i, v) for i, v in answers))
    assert recounted(of, TAUGHT, _held_in_speech("known_use"), "calls/toy.md") == ()


@pytest.mark.parametrize("held", ["unknown", "shaky", "in_part"])
def test_right_answers_of_a_call_counted_late_do_not_outweigh_a_miss_of_a_later_day(held):
    right = _spoken("r1")
    late = replace(talk(("", "Good.")), evidence=(right, _miss_of(1)))
    assert recounted(late, TAUGHT, _held_in_speech(held), "calls/toy.md") == ()
    same_day = replace(late, evidence=(right, _miss_of(0)))
    assert [w.fields["value"] for w in recounted(same_day, TAUGHT, _held_in_speech(held), "calls/toy.md")] == ["in_part"]


@pytest.mark.parametrize("held", [None, "unknown"])
def test_a_call_read_late_raises_nothing_over_a_miss_of_a_later_day(held):
    right = _spoken("r1", words="toy uno")
    of = replace(talk((WORDS, "Good.")), on_record={1: (right,)})
    shelf = _held_in_speech(held) if held else Shelf()
    read = _reading(quotes=[_quote("toy uno")])
    assert brick_labels(replace(of, evidence=(right, _miss_of(1))), THINGS, shelf, (read,), {1}, skill="speaking") == ()
    [label] = brick_labels(replace(of, evidence=(right,)), THINGS, shelf, (read,), {1}, skill="speaking")
    assert (label.record, label.fields["value"]) == ("T1:speaking", "in_part")


def test_a_brick_shown_whole_in_one_sentence_of_a_call_asks_for_a_second_one():
    one, other = _spoken("r1"), _spoken("r2")
    asks = {**PART, "check": f"{CORNER}{SECOND_SENTENCE}"}
    assert label_of(None, (one,), (one,), _reading(whole=True), skill="speaking") == asks
    assert label_of(_held("in_part", check="toy"), (one,), (one,), _reading(whole=True), skill="speaking") == asks
    assert label_of(None, (one,), (one,), _reading(), skill="speaking") == PART                  # its own corner stays
    miss = _spoken("m1", "wrong")
    assert label_of(None, (one, other, miss), (one, other), _reading(whole=True), skill="speaking") == WITHOUT_CORNER
