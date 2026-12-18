"""`learner_record`'s writes that rest on the course map (`domain/course_record_write.py`, through
`learner_record_write` for a target): a state or a target names an item of the project's map, at most three slots, and
both are refused with a `Tool error:` in a project with no map."""
from datetime import date

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.course_map import parse_course_map
from src.domain.course_record_write import write_item_state
from src.domain.learner_record_write import write_learner_record
from src.domain.project_registry import read_registry
from src.domain.project_template import ProjectType, RegistryRole

DAY = date(2026, 3, 2)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
TARGETS = TEMPLATE.ledgers_with_role(RegistryRole.TARGETS)[0]
MAP = "## Grammar\n\n- G01 · ser and estar\n- G09a · the article\n- G02 · the near future\n\n## Sounds\n\n- S01 · vowels\n"


def test_a_state_is_written_under_the_item_and_answered_with_its_line():
    out = write_item_state(MAP, {"op": "item_state", "item": "g09A", "state": "Passed",
                                 "reason": "four places on two words in a call", "next_check": "2026-04-13"}, DAY)
    assert out.written and out.record_id == "G09a"
    assert out.message == ("Tool note: recorded passed on G09a in course_map.md, now: 2026-03-02 · passed · four places "
                           "on two words in a call · next check 2026-04-13")
    assert parse_course_map(out.text).item("G09a").state.state == "passed"
    again = write_item_state(out.text, {"op": "item_state", "item": "G09a", "state": "passed",
                                        "reason": "four places on two words in a call", "next_check": "2026-04-13"}, DAY)
    assert again.written and again.text == out.text and "nothing was written again" in again.message


@pytest.mark.parametrize("map_text, args, reason", [
    (None, {"item": "G01", "state": "passed", "reason": "r"}, "holds no course map"),
    ("", {"item": "G01", "state": "passed", "reason": "r"}, "holds no course map"),
    (MAP, {"item": "G77", "state": "passed", "reason": "r"}, "G77 is not an item of this project's course map"),
    (MAP, {"item": "the article", "state": "passed", "reason": "r"}, "is not an item"),
    (MAP, {"state": "passed", "reason": "r"}, "name the map's item"),
    (MAP, {"item": "G01", "state": "learnt", "reason": "r"}, "state is one of"),
    (MAP, {"item": "G01", "state": "passed"}, "carries reason"),
    (MAP, {"item": "G01", "state": "passed", "reason": "r", "next_check": "2026-03-02"}, "a day after today"),
    (MAP, {"item": "G01", "state": "passed", "reason": "r", "next_check": "soon"}, "a day after today"),
    (MAP, {"item": "G01", "state": "passed", "reason": "r", "word": "x"}, "item_state takes item, state"),
    (MAP, {"item": "G01", "state": "passed", "reason": "r", "kind": "word"}, "item_state takes item, state"),
    ("## Grammar\nno items at all\n", {"item": "G01", "state": "passed", "reason": "r"}, "no longer reads"),
])
def test_a_state_off_the_map_is_a_tool_error_with_nothing_written(map_text, args, reason):
    out = write_item_state(map_text, {"op": "item_state", **args}, DAY)
    assert not out.written and out.text == (map_text or "")
    assert out.message.startswith("Tool error: nothing was written: ") and reason in out.message


def _target(text: str, args: dict, map_text=MAP):
    return write_learner_record(TEMPLATE, TARGETS, text, "", {"kind": "target", **args}, today=DAY, map_text=map_text)


def test_a_target_holds_a_map_item_in_the_maps_spelling_and_a_slot_changes_by_update():
    added = _target("", {"op": "add", "item": "g09a", "why": "the next form"})
    assert added.written and added.line == "T1 · G09a · the next form"
    changed = _target(added.text, {"op": "update", "id": "T1", "item": "S01"})
    assert changed.written and changed.line == "T1 · S01 · the next form"
    kept = _target(changed.text, {"op": "update", "id": "T1", "why": "a call showed it"})
    assert kept.written and kept.line == "T1 · S01 · a call showed it"


def test_a_fourth_slot_a_held_item_an_item_off_the_map_and_any_target_without_a_map_are_refused():
    text = ""
    for item in ("G01", "G09a", "G02"):
        text = _target(text, {"op": "add", "item": item}).text
    assert [r.record_id for r in read_registry(text, TARGETS)] == ["T1", "T2", "T3"]
    for args, reason, map_text in [
        ({"op": "add", "item": "S01"}, "already has 3 targets (T1, T2, T3)", MAP),
        ({"op": "update", "id": "T1", "item": "G02"}, "G02 is already the target of slot T3", MAP),
        ({"op": "update", "id": "T1", "item": "G77"}, "G77 is not an item", MAP),
        ({"op": "update", "id": "T1", "why": "x"}, "holds no course map", None),
    ]:
        out = _target(text, args, map_text)
        assert not out.written and out.text == text, args
        assert out.message.startswith("Tool error: nothing was written: ") and reason in out.message, out.message
    assert not _target("", {"op": "add"}).written
