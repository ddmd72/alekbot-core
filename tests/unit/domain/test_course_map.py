"""A Learning project's course map (`domain/course_map.py`): code reads only the parts, the item ids in their order and
the state lines it writes under an item; the rest of the file is the model's text."""
from datetime import date

import pytest

from src.domain.course_map import (
    ITEM_STATES,
    CourseMapError,
    item_id_of,
    parse_course_map,
    with_item_state,
)

DAY = date(2026, 3, 2)
MAP = """# Course map: a test language

## How to read it

Guidance only: no items here.

- not an item, a plain list line

## Grammar

### A1

- G01 · ser and estar · appears A1 · correct from A1
- G09a · the article · appears A1 · correct from A2
- G02 · the near future · appears A1 · correct from A2

## Sounds

- S01 · full final vowels · correct from A1
"""


def test_the_parts_holding_items_keep_their_items_in_file_order():
    course = parse_course_map(MAP)
    assert [(p.name, [i.item_id for i in p.items]) for p in course.parts] == [
        ("Grammar", ["G01", "G09a", "G02"]), ("Sounds", ["S01"])]
    assert course.item_ids == ("G01", "G09a", "G02", "S01")
    assert course.item("G09a").text == "the article · appears A1 · correct from A2"
    assert course.item("G01").state is None


@pytest.mark.parametrize("text, message", [
    ("# nothing\n\n## Grammar\n\nonly text\n", "no part holds an item"),
    ("## Grammar\n- G01 · one\n- G01 · again\n", "G01 is already on line 2"),
])
def test_a_text_without_items_or_with_an_id_twice_is_no_map(text, message):
    with pytest.raises(CourseMapError, match=message):
        parse_course_map(text)


def test_an_item_id_is_matched_without_case_and_kept_in_the_maps_spelling():
    course = parse_course_map(MAP)
    assert item_id_of(" g09A ", course) == "G09a" and item_id_of("G9a", course) is None
    assert item_id_of("", course) is None and item_id_of("B1", course) is None


def test_a_state_is_written_under_its_item_after_the_earlier_ones_and_read_back():
    first = with_item_state(MAP, "G09a", "another_round", "right in writing, wrong in a call", None, DAY)
    later = date(2026, 3, 20)
    second = with_item_state(first, "G09a", "passed", "four places on two words in a call", date(2026, 4, 20), later)
    lines = second.splitlines()
    at = lines.index("- G09a · the article · appears A1 · correct from A2")
    assert lines[at + 1:at + 4] == [
        "  - 2026-03-02 · another_round · right in writing, wrong in a call",
        "  - 2026-03-20 · passed · four places on two words in a call · next check 2026-04-20",
        "- G02 · the near future · appears A1 · correct from A2"]
    item = parse_course_map(second).item("G09a")
    assert [s.state for s in item.states] == ["another_round", "passed"]
    assert item.state.next_check == date(2026, 4, 20) and item.state.reason == "four places on two words in a call"
    # the item's neighbours keep no state, and the item after it still parses as an item
    assert parse_course_map(second).item("G02").states == ()


def test_the_same_state_written_again_on_the_same_day_changes_nothing():
    once = with_item_state(MAP, "S01", "assumed", "before the confirmed start", None, DAY)
    assert with_item_state(once, "S01", "assumed", "before the confirmed start", None, DAY) == once


@pytest.mark.parametrize("item, state, reason", [
    ("G99", "passed", "a reason"),            # not an item of the map
    ("G01", "done", "a reason"),              # not a state
    ("G01", "passed", "   "),                 # no reason
    ("G01", "passed", "a · b"),               # breaks the line
])
def test_a_state_off_the_map_or_without_a_reason_is_refused(item, state, reason):
    with pytest.raises(ValueError):
        with_item_state(MAP, item, state, reason, None, DAY)


def test_the_four_states_are_the_models_words():
    assert ITEM_STATES == ("passed", "another_round", "too_early", "assumed")
