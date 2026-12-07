"""A subproject: one child entry on its parent's record, its close, the family's structure events and their log lines
(`src/domain/subproject.py`)."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from src.domain.project_mode import ProjectModeEntry
from src.domain.subproject import (
    MAX_OPEN_SUBPROJECTS,
    REPLACED_OUTCOME,
    SUBPROJECT_ID,
    SUBPROJECT_PURPOSE_MAX_CHARS,
    SUMMARY_FIELD_MAX_CHARS,
    StructureEvent,
    StructureEventKind,
    Subproject,
    SubprojectClose,
    SubprojectSummary,
    children_problem,
    next_subproject_id,
    purpose_problem,
    structure_line,
    subproject_state_path,
)

T0 = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
SHED_PURPOSE = "A dry garden shed: roofing felt on, door hung, lock fitted"
SUMMARY = SubprojectSummary(done="Walls up with Robin, 10 m2 of felt laid, door hung",
                            result="The shed is dry and locks", ending="Reached on 2027-02-06 when Peter fitted the lock")


def _mode(mode: str, generation: int = 0) -> ProjectModeEntry:
    return ProjectModeEntry(mode=mode, since=T0, generation=generation)


def _close(outcome: str = "reached") -> SubprojectClose:
    return SubprojectClose(outcome=outcome, summary=SUMMARY, closed_at=T0 + timedelta(days=60), generation=4,
                           proposal="K7")


def _child(sid: str = "S1", **over) -> Subproject:
    fields = dict(id=sid, title="Garden shed", description=SHED_PURPOSE, template="goal",
                  modes=[_mode("goal-dispatcher")], created_at=T0, generation=1, proposal="K7")
    fields.update(over)
    return Subproject(**fields)


@pytest.mark.parametrize("sid, ok", [
    ("S1", True), ("S9", True), ("S10", True), ("S999", True),
    ("S0", False), ("S01", False), ("S1000", False), ("s1", False), ("T1", False), ("S", False), ("S1 ", False),
])
def test_the_id_pattern(sid, ok):
    assert (SUBPROJECT_ID.fullmatch(sid) is not None) is ok
    if ok:
        assert _child(sid).id == sid
    else:
        with pytest.raises(ValidationError):
            _child(sid)


def test_the_next_id_is_one_past_the_highest_ever_and_skips_closed_ones():
    assert next_subproject_id([]) == "S1"
    closed = _child("S3", closed=_close())
    assert next_subproject_id([_child("S1"), closed]) == "S4"       # S3 is closed, never reused
    assert next_subproject_id([closed, _child("S10")]) == "S11"      # numeric, not lexical


def test_a_sixth_open_child_is_refused_and_closed_ones_do_not_count():
    five = [_child(f"S{n}") for n in range(1, MAX_OPEN_SUBPROJECTS + 1)]
    assert children_problem(five) is None
    assert children_problem(five + [_child("S6")]) == "6 subprojects are open, over the cap of 5"
    assert children_problem(five + [_child("S6", closed=_close())]) is None


def test_ids_are_unique():
    assert children_problem([_child("S1"), _child("S1", title="Kitchen garden")]) == "subproject ids are unique"


def test_replaces_names_a_child_closed_as_replaced():
    replaced = _child("S1", closed=_close(REPLACED_OUTCOME))
    successor = _child("S2", replaces="S1")
    assert children_problem([replaced, successor]) is None
    refusal = "S2 replaces S1, which is not a subproject closed as replaced"
    assert children_problem([_child("S1"), successor]) == refusal                          # open
    assert children_problem([_child("S1", closed=_close("reached")), successor]) == refusal  # closed otherwise
    assert children_problem([successor]) == refusal                                         # absent


def test_a_child_of_a_type_with_modes_has_one_of_its_type():
    with pytest.raises(ValidationError, match="a goal needs its mode"):
        _child(modes=[])
    with pytest.raises(ValidationError, match="area-topic is not a mode of a goal"):
        _child(modes=[_mode("area-topic")])
    with pytest.raises(ValidationError, match="generations of the mode history never decrease"):
        _child(modes=[_mode("goal-shaping", 3), _mode("goal-dispatcher", 2)])
    child = _child(modes=[_mode("goal-shaping"), _mode("goal-dispatcher", 2)])
    assert child.mode == "goal-dispatcher" and child.is_open
    assert _child(template="case", modes=[]).mode is None             # a type without modes takes none


def test_a_closed_child_is_not_open_and_its_outcome_is_one_word():
    assert not _child(closed=_close()).is_open
    assert _child(closed=_close(REPLACED_OUTCOME)).closed.outcome == REPLACED_OUTCOME
    for outcome in ("", "  ", "not reached"):
        with pytest.raises(ValidationError):
            _close(outcome)


def test_a_close_instant_is_aware():
    with pytest.raises(ValidationError, match="timezone-aware"):
        SubprojectClose(outcome="reached", summary=SUMMARY, closed_at=datetime(2027, 2, 6, 9, 0), generation=4,
                        proposal=None)


def test_a_child_has_no_children_and_no_unknown_field():
    with pytest.raises(ValidationError):
        _child(subprojects=[])


@pytest.mark.parametrize("value, ok", [
    ("x" * SUMMARY_FIELD_MAX_CHARS, True),
    ("x" * (SUMMARY_FIELD_MAX_CHARS + 1), False),
    ("", False),
    ("   ", False),
    ("Walls up with Robin\nfelt laid", False),
    ("Walls up with Robin\rfelt laid", False),
    ("## Focus", False),
])
def test_summary_fields_are_one_paragraph_within_the_cap(value, ok):
    for name in ("done", "result", "ending"):
        fields = {"done": "Walls up", "result": "Dry shed", "ending": "Reached", name: value}
        if ok:
            assert getattr(SubprojectSummary(**fields), name) == value
        else:
            with pytest.raises(ValidationError):
                SubprojectSummary(**fields)


@pytest.mark.parametrize("text, problem", [
    ("x" * SUBPROJECT_PURPOSE_MAX_CHARS, None),
    ("x" * (SUBPROJECT_PURPOSE_MAX_CHARS + 1), "purpose is 151 characters, over the cap of 150"),
    ("A dry garden shed\nwith a lock", "purpose holds a line break; it is one line"),
    ("A dry garden shed\r", "purpose holds a line break; it is one line"),
    ("", "purpose is empty"),
    ("  ", "purpose is empty"),
])
def test_purpose_problem(text, problem):
    assert purpose_problem(text) == problem


def test_a_record_holding_a_longer_or_broken_purpose_is_refused():
    with pytest.raises(ValidationError, match="over the cap of 150"):
        _child(description="x" * (SUBPROJECT_PURPOSE_MAX_CHARS + 1))
    with pytest.raises(ValidationError, match="line break"):
        _child(description="A dry garden shed\nwith a lock")


def test_the_state_path():
    # The file is named by the lower-case id: the workspace takes lower-case paths only.
    assert subproject_state_path("oak-street", "S2") == "projects/oak-street/subprojects/s2.md"


def _event(kind: StructureEventKind, subproject: str = "S1", proposal="K7", **over) -> StructureEvent:
    return StructureEvent(kind=kind, subproject=subproject, at=T0, proposal=proposal, **over)


@pytest.mark.parametrize("event, outcome, line", [
    (_event(StructureEventKind.OPENED, value="goal-dispatcher", title="Garden shed", template="goal"), {},
     "S1 opened: Garden shed (goal, goal-dispatcher), confirmed by the owner's press of a proposal"),
    (_event(StructureEventKind.OPENED, "S2", value="goal-shaping", title="Kitchen garden", template="goal",
            replaces="S1"), {},
     "S2 opened: Kitchen garden (goal, goal-shaping), replacing S1, confirmed by the owner's press of a proposal"),
    (_event(StructureEventKind.OPENED, "S3", proposal=None, title="Roof leak over Ana's room", template="case"), {},
     "S3 opened: Roof leak over Ana's room (case), confirmed by the owner's command"),
    (_event(StructureEventKind.MODE, value="goal-engineer", previous="goal-dispatcher"), {},
     "S1 goal-engineer (was goal-dispatcher), confirmed by the owner's press of a proposal"),
    (_event(StructureEventKind.MODE, proposal=None, value="goal-engineer", previous="goal-dispatcher"), {},
     "S1 goal-engineer (was goal-dispatcher), confirmed by the owner's command"),
    (_event(StructureEventKind.CLOSED, value="reached"), {},
     "S1 closed as reached, confirmed by the owner's press of a proposal"),
    (_event(StructureEventKind.RENAMED, proposal=None, value="Garden shed", previous="Shed"), {},
     "S1 renamed Garden shed (was Shed), confirmed by the owner's command"),
    (_event(StructureEventKind.MOVED, item="T3", source=""), {"new_item": "N4"},
     "T3 moved from the project to S1 as N4, confirmed by the owner's press of a proposal"),
    (_event(StructureEventKind.MOVED, "", item="M2", source="S2"), {"new_item": "M2"},
     "M2 moved from S2 to the project, confirmed by the owner's press of a proposal"),
])
def test_structure_line_for_each_kind(event, outcome, line):
    assert structure_line(event, **outcome) == line
    assert "K7" not in structure_line(event, **outcome)        # no draft code: the owner may be quoted the line


def test_a_moved_line_starts_with_the_id_that_left():
    event = _event(StructureEventKind.MOVED, "S2", item="T3", source="S1")
    assert structure_line(event, new_item="N1").split()[0] == "T3"


def test_a_rename_before_the_first_fold_logs_each_line_with_the_title_of_its_time():
    # The record's title is "Garden shed" by now; the open was "Shed": each line says what held at its own change.
    opened = _event(StructureEventKind.OPENED, value="goal-dispatcher", title="Shed", template="goal")
    renamed = _event(StructureEventKind.RENAMED, value="Garden shed", previous="Shed")
    assert [structure_line(e) for e in (opened, renamed)] == [
        "S1 opened: Shed (goal, goal-dispatcher), confirmed by the owner's press of a proposal",
        "S1 renamed Garden shed (was Shed), confirmed by the owner's press of a proposal"]


def test_a_move_the_fold_could_not_make_is_logged_as_staying_with_its_reason():
    event = _event(StructureEventKind.MOVED, item="T3", source="")
    assert structure_line(event, stayed="it is no longer in the project") == (
        "T3 stayed in the project, not moved to S1: it is no longer in the project; the move was confirmed by the "
        "owner's press of a proposal")
