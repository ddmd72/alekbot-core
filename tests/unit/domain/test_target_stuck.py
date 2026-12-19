"""The stuck threshold of a course-map item (`domain/target_stuck.py`): rounds that ended another_round, a state inside
the gap an amendment of its round, the run restarting after any other state. States are written through the map's own
code (`course_map.with_item_state`), never typed as lines."""
from datetime import date, timedelta
from typing import List, Optional, Tuple

import pytest

from src.domain.course_map import ItemState, MapItem, parse_course_map, with_item_state
from src.domain.target_stuck import ItemKind, StuckFinding, item_kind, stuck_finding

MAP = ("## Grammar\n- G01 · a test form\n\n## Sounds\n- S01 · a test sound\n- H01 · a heard feature\n\n"
       "## Phrases\n- F01 · a test phrase\n")
START = date(2026, 10, 5)
ROUND = "another_round"


def item_with(item_id: str, states: List[Tuple[int, str]]) -> MapItem:
    """The map's item after `states` ((days after START, state)) were written through `with_item_state`."""
    text = MAP
    for number, (offset, state) in enumerate(states):
        text = with_item_state(text, item_id, state, f"a test reason {number}", None, START + timedelta(days=offset))
    found = parse_course_map(text).item(item_id)
    assert found is not None
    return found


def rounds(*offsets: int) -> List[Tuple[int, str]]:
    return [(offset, ROUND) for offset in offsets]


def found(kind: ItemKind, n: int, first: int, last: int) -> StuckFinding:
    return StuckFinding(kind, n, START + timedelta(days=first), START + timedelta(days=last))


@pytest.mark.parametrize("item_id, states, expected", [
    ("G01", rounds(0, 14), found(ItemKind.FORM, 2, 0, 14)),
    ("G01", rounds(0, 13), None),
    ("G01", rounds(0, 14, 14), None),                                  # a state the same day as round 2 closes it
    ("G01", rounds(0, 14, 20), None),                                  # an amendment 6 days after round 2
    ("G01", rounds(0, 3), None),
    ("G01", [(0, "passed")] + rounds(10, 24), found(ItemKind.FORM, 2, 10, 24)),   # the run restarts after passed
    ("G01", rounds(0, 14) + [(15, "too_early")], None),
    ("G01", rounds(0, 14) + [(15, "passed")], None),
    ("G01", rounds(0, 14, 28), None),
    ("G01", rounds(0, 14, 28, 42), found(ItemKind.FORM, 4, 0, 42)),
    ("G01", rounds(0, 14, 20, 28, 42), found(ItemKind.FORM, 4, 0, 42)),   # the amendment closed it; two more rounds
    ("G01", rounds(0, 14, 28, 29), None),
    ("G01", [(0, "assumed")] + rounds(1, 15), found(ItemKind.FORM, 2, 1, 15)),
    ("G01", rounds(0), None),
    ("G01", [], None),
    ("S01", rounds(0, 14, 28), None),
    ("S01", rounds(0, 14, 28, 42), found(ItemKind.SOUND, 4, 0, 42)),
    ("S01", rounds(0, 14, 28, 42, 56, 70), None),
    ("S01", rounds(0, 14, 28, 42, 56, 70, 84, 98), found(ItemKind.SOUND, 8, 0, 98)),
    ("S01", rounds(0, 14, 28, 42, 43), None),
    ("S01", [], None),
    ("H01", rounds(0, 14, 28, 42, 56, 70), None),
    ("F01", rounds(0, 14, 28, 42, 56, 70), None),
    ("H01", [], None),
])
def test_an_item_is_stuck_only_at_the_rounds_of_its_kind_counted_with_the_gap(
        item_id: str, states: List[Tuple[int, str]], expected: Optional[StuckFinding]) -> None:
    assert stuck_finding(item_with(item_id, states)) == expected


@pytest.mark.parametrize("item_id, expected", [
    ("G01", ItemKind.FORM), ("G09a", ItemKind.FORM), ("S01", ItemKind.SOUND), ("H01", None), ("F01", None),
    ("GR01", None), ("", None),
])
def test_the_kind_comes_from_the_id_letters(item_id: str, expected: Optional[ItemKind]) -> None:
    assert item_kind(item_id) == expected


def test_a_hand_built_item_with_a_state_other_than_a_round_last_is_not_stuck() -> None:
    item = MapItem("G01", "a test form", (ItemState(START, ROUND, "r"), ItemState(START + timedelta(days=14), "passed", "r")))
    assert stuck_finding(item) is None
