"""Which bricks a reader is asked about and how each stands in its list (`talk_list.py`, COACHING_PLATFORM_RFC §5.7). Every value is
a marker."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

from src.domain.coaching_types.learning.fold_gaps import Shelf
from src.domain.coaching_types.learning.lesson_rule import CourseThings
from src.domain.coaching_types.learning.pack import PackItem
from src.domain.coaching_types.learning.talk_list import BRICKS_A_CALL, brick_calls
from tests.support.coaching_store_kit import value
from tests.support.fold_talk_kit import evidence, talk
from tests.support.learning_kit import DAY


def _item(id_, half="A1", part="grammar", **more):
    return PackItem(id=id_, part=part, half=half, text=f"toy {id_}", **more)


def _things(*items):
    return CourseThings((SimpleNamespace(code="toy", items=items, lists=(), errors=(), can_dos=(), checks=()),
                         SimpleNamespace(code="other", items=(_item("G77"),), lists=(), errors=(), can_dos=(), checks=())))


def _label(id_, mark, skill="writing", **fields):
    return value(f"v-{id_}", "learning:item_label", {"value": mark, **fields}, key=f"{id_}:{skill}")


def _calls(things, *labels, of=None):
    return brick_calls(of or talk(("toy uno", "Good.")), things, Shelf(tuple(labels)), {1})


def test_every_form_and_phrase_of_every_half_level_is_asked_but_the_whole_ones():
    things = _things(_item("G03", "B2"), _item("G01"), _item("F01", part="phrase"), _item("S01", part="sound_produce"),
                     _item("G02", retired="gone"), _item("G04"), _item("G05"), _item("G06"))
    [call] = _calls(things, _label("G04", "known_paper"), _label("G05", "known_use"), _label("G06", "known_use", "speaking"),
                    _label("F01", "in_part"))
    assert call.ids == ("G01", "F01", "G06", "G03")
    assert call.text == "A1:\n- G01 · toy G01\n- F01 · toy F01\n  earlier: in_part\n- G06 · toy G06\nB2:\n- G03 · toy G03"


def test_a_long_list_is_parted_between_half_levels_as_evenly_as_they_allow():
    sizes = {"A1": 30, "A2": 60, "B1": 50, "B2": 40}
    things = _things(*(_item(f"G{n}{half}", half) for half, size in sizes.items() for n in range(size)))
    calls = _calls(things)
    assert [len(c.ids) for c in calls] == [90, 90] and not {*calls[0].ids} & {*calls[1].ids}
    assert "A2:" in calls[0].text and "A2:" not in calls[1].text and "B1:" in calls[1].text
    assert len(_calls(_things(*(_item(f"G{n}") for n in range(BRICKS_A_CALL + 5))))) == 1       # one half-level is never cut


def test_nothing_is_asked_when_every_brick_is_whole():
    assert _calls(_things(_item("G01")), _label("G01", "known_paper")) == ()


def test_a_label_brings_the_words_of_before_this_talk_and_the_corner_not_seen():
    def held(n, day, words, turn, verdict="right", skill="writing"):
        e = evidence(f"ev-{n}", "verdict", words, turn, item="G01", verdict=verdict, skill=skill)
        return replace(e, envelope=replace(e.envelope, on=day))
    old = DAY - timedelta(days=3)
    record = (held(1, old, "toy oldest", 7), held(2, old, "toy dos", 8, "wrong"), held(3, old, "toy tres", 9),
              held(4, old, "toy voice", 9, skill="speaking"), held(5, DAY, "toy now", 1))
    of = replace(talk(("toy now", "Good.")), evidence=record, on_record={1: record[-1:]})
    things = _things(_item("G01"), _item("G02"))
    said = _calls(things, _label("G01", "in_part", check="not seen yet: toy corner"), of=of)[0].text
    assert '\n  earlier: in_part · "toy dos" (wrong); "toy tres" (right) · not seen yet: toy corner\n' in said
    own = _calls(things, _label("G01", "shaky", check="toy words of the tutor's"), _label("G02", None, next_check=DAY), of=of)[0].text
    assert "tutor's" not in own and own.count("earlier:") == 1


def test_in_speaking_the_marks_of_writing_settle_nothing_and_only_the_bricks_still_wanted_are_asked():
    things = _things(_item("G01"), _item("G02"), _item("G03"), _item("G04"))
    shelf = Shelf((_label("G01", "known_paper"), _label("G02", "said_right", "speaking"), _label("G03", "in_part", "speaking")))
    of = talk(("toy uno", "Good."))
    [call] = brick_calls(of, things, shelf, {1}, skill="speaking")
    assert call.ids == ("G01", "G03", "G04") and "- G01 · toy G01\n- G03" in call.text and "earlier: in_part" in call.text
    [call] = brick_calls(of, things, shelf, {1}, skill="speaking", only=("G04", "G02"))
    assert call.ids == ("G04",)
    assert brick_calls(of, things, shelf, {1}, skill="speaking", only=()) == ()
