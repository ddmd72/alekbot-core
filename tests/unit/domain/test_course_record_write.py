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


# --- review round: the reason's own limit, the full slots named, the workspace write check, the read ------------------

def test_a_reason_over_the_limit_is_refused_with_a_message_naming_the_limit():
    from src.domain.learner_record_texts import MAX_MEASURE_CHARS
    out = write_item_state(MAP, {"op": "item_state", "item": "G01", "state": "another_round",
                                 "reason": "x" * (MAX_MEASURE_CHARS + 1)}, DAY)
    assert not out.written and out.text == MAP
    assert out.message.startswith("Tool error: nothing was written: ")
    assert f"at most {MAX_MEASURE_CHARS} characters" in out.message and "carries reason" not in out.message
    fits = write_item_state(MAP, {"op": "item_state", "item": "G01", "state": "another_round",
                                  "reason": "x" * MAX_MEASURE_CHARS}, DAY)
    assert fits.written


def test_the_full_slots_refusal_names_the_item_each_slot_holds():
    text = ""
    for item in ("G01", "G09a", "S01"):
        text = _target(text, {"op": "add", "item": item}).text
    out = _target(text, {"op": "add", "item": "G02"})
    assert not out.written
    assert "T1 holds G01, T2 holds G09a, T3 holds S01" in out.message


@pytest.mark.parametrize("old, new, map_text, expected", [
    ("", "T1 · G01 · the first form\n", MAP, []),
    ("", "T1 · G77 · off the map\n", MAP, ["G77 is not an item of this project's course map"]),
    ("", "T1 · g09A · spelled otherwise\n", MAP, ["g09A is written G09a in course_map.md"]),
    ("", "T1 · G01 · no map here\n", None, ["holds no course map"]),
    ("", "T1 · G01 · a\n", "## Grammar\nno items\n", ["no longer reads as a course map"]),
    ("T1 · G01 · a\nT2 · G09a · b\nT3 · G02 · c\n", "T1 · G01 · a\nT2 · G09a · b\nT3 · G02 · c\nT4 · S01 · d\n", MAP,
     ["would hold 4 targets"]),
    ("T1 · G01 · a\nT2 · G09a · b\nT3 · G02 · c\n", "T1 · S01 · a\nT2 · G09a · b\nT3 · G02 · c\n", MAP, []),
    ("T1 · G77 · written before\n", "T1 · G77 · written before\nT2 · G01 · new\n", MAP, []),
])
def test_a_workspace_write_to_targets_is_held_to_the_slots_and_the_map(old, new, map_text, expected):
    from src.domain.course_record_write import targets_write_problems
    problems = targets_write_problems(old, new, TARGETS, map_text)
    assert len(problems) == len(expected), problems
    for problem, part in zip(problems, expected):
        assert part in problem, problem


def test_course_shows_each_part_in_order_with_the_latest_state_and_the_targets():
    from src.domain.course_record_write import course_result
    text = write_item_state(MAP, {"op": "item_state", "item": "G01", "state": "another_round",
                                  "reason": "the copula dropped twice"}, DAY).text
    text = write_item_state(text, {"op": "item_state", "item": "G01", "state": "passed", "reason": "a call showed it",
                                   "next_check": "2026-04-13"}, date(2026, 3, 9))
    shown = course_result(text.text, TARGETS, "# T<n> · item · why\nT1 · G02 · the next form\n")
    lines = shown.splitlines()
    assert lines[0].startswith("Tool note: the course map as course_map.md holds it now, 2 parts")
    assert lines[1:] == [
        "Grammar:",
        "- G01 · ser and estar · passed on 2026-03-09: a call showed it · next check 2026-04-13",
        "- G09a · the article · no state recorded",
        "- G02 · the near future · no state recorded",
        "Sounds:",
        "- S01 · vowels · no state recorded",
        "targets.md: 1 of 3 slots taken:",
        "- T1 · G02 · the next form",
    ]


@pytest.mark.parametrize("targets_text, head", [
    ("", "targets.md: no target yet; the learner keeps up to 3."),
    ("T1 · G01 · a\nT2 · S01 · b\n", "targets.md: 2 of 3 slots taken:"),
    ("T1 · G01 · a\nT2 · S01 · b\nT3 · G02 · c\n", "targets.md: all 3 slots taken:"),
])
def test_course_says_how_many_slots_are_taken(targets_text, head):
    from src.domain.course_record_write import course_result
    lines = course_result(MAP, TARGETS, targets_text).splitlines()
    assert head in lines and all("no state recorded" in line for line in lines if line.startswith("- G"))


@pytest.mark.parametrize("map_text, note", [
    (None, "Tool note: this project holds no course map (course_map.md), so there are no item states and no targets"),
    ("", "Tool note: this project holds no course map (course_map.md), so there are no item states and no targets"),
    ("## Grammar\nno items\n", "Tool note: course_map.md no longer reads as a course map"),
])
def test_course_without_a_readable_map_says_so(map_text, note):
    from src.domain.course_record_write import course_result
    assert course_result(map_text, TARGETS, "T1 · G01 · a\n").startswith(note)


def test_course_prints_the_level_the_stage_corrects_up_to_when_it_is_known():
    from src.domain.course_record_write import course_result
    shown = course_result(MAP, TARGETS, "", "A2").splitlines()
    assert shown[1] == "Stage corrects up to: A2." and shown[2] == "Grammar:"
    assert not [line for line in course_result(MAP, TARGETS, "").splitlines() if line.startswith("Stage")]
