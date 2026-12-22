"""A Learning project's course map (`domain/coaching_types/learning/course_map.py`): code reads only the parts, the item
ids in their order; the rest of the file is the model's text."""
import re
from pathlib import Path

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.composition.coaching_setup import learning_packs
from src.domain.coaching_types.learning.course_map import (
    CourseMapError,
    correct_from_of,
    item_id_of,
    parse_course_map,
)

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


SPANISH_MAP = Path(__file__).parents[4] / "src/skills/projects/types/learning/packs/es/course_map.md"


@pytest.mark.parametrize("text, level", [
    ("ser and estar · appears A1 · correct from A1 · check: tell about your day", "A1"),
    ("the article · appears A1 · correct from A2", "A2"),
    ("the article in frequent frames · correct from A1, in frequent frames · check: what you have", "A1"),
    ("usted · correct from A1 in set phrases, A2 everywhere", "A1"),
    ("estar with adjectives · correct from B1; at A2 only the right form in your answer", "B1"),
    ("the subjunctive · correct from B1 ◆ (no data either way)", "B1"),
    ("relative clauses · correct from B1-B2, by each form's level", "B1-B2"),
])
def test_an_items_correct_from_level_is_the_first_level_its_line_writes(text, level):
    assert correct_from_of(text) == level
    assert parse_course_map(f"## Grammar\n- G01 · {text}\n").item("G01").correct_from == level


@pytest.mark.parametrize("text", [
    "linking words · appears A1-A2 · never corrected: the appearance counts",
    "the conditional · correct from: the PCIC level",
    "single and rolled r · from A2 · call",
    "weak d between vowels · recognise from A1 · chat",
    "a phrase stage with no level at all",
])
def test_an_item_without_a_correct_from_level_is_still_an_item_with_none(text):
    item = parse_course_map(f"## Grammar\n- G01 · {text}\n").item("G01")
    assert item is not None and item.text == text and item.correct_from is None


def test_the_spanish_pack_parses_and_its_levels_are_the_ones_it_writes():
    lines = {item.item_id: item.text for part in parse_course_map(SPANISH_MAP.read_text(encoding="utf-8")).parts
             for item in part.items}
    pack = next(p for p in learning_packs(load_project_packages(PROJECT_PACKAGES_ROOT)) if p.code == "es")
    assert [item.id for item in pack.items] == list(lines)
    assert {item.correct_from for item in pack.items} == {"A1", "A2", "B1", "B2", None}
    for item in pack.items:
        written = re.findall(r"correct from:? ((?:A1|A2|B1|B2)\b\S*)", lines[item.id])
        if item.correct_from is not None:
            assert re.sub(r"[.,;:]+$", "", written[0]) == item.correct_from, item.id     # the first, and no range (B1-B2)
        else:
            assert written == [], item.id
    # a mistake here is only ever recast (G13 goes by its verb); a phrase has no level of its own
    assert {i.id for i in pack.items if i.part == "grammar" and i.correct_from is None} == {
        "G08", "G13", "G17", "G19", "G24", "G41", "G168"}
    assert {i.correct_from for i in pack.items if i.part == "phrase"} == {None}
