"""The family fold (`src/domain/subproject_fold.py`): the Area "Home at 12 Oak Street" with its two goals, the Garden shed
(S1) and the Kitchen garden (S2); the closed-subprojects list."""
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.project_fold import ChildFold, FoldCheck, FoldOutput, ItemEdit, ItemOp, parse_fold_output
from src.domain.project_mode import ProjectModeEntry
from src.domain.project_template import SUBPROJECT_TAG
from src.domain.subproject import (
    REPLACED_OUTCOME,
    Subproject,
    SubprojectClose,
    SubprojectSummary,
)
from src.domain.subproject_fold import (
    CLOSED_SUBPROJECTS_FILE,
    FoldChild,
    apply_family_fold,
    render_closed_subprojects,
)

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
PARENT = PACKAGES.compose("oak-street", "area", extra_log_tags=("milestone",))
CHILD = PACKAGES.compose_child("oak-street-child", "goal")
T0 = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
DAY = date(2026, 12, 7)
SEQS = [1, 2]


def _sub(sid: str, title: str, mode: str, purpose: str, **over) -> Subproject:
    fields = dict(id=sid, title=title, description=purpose, template="goal", modes=[
        ProjectModeEntry(mode=mode, since=T0, generation=0)], created_at=T0, generation=1, proposal="K7")
    fields.update(over)
    return Subproject(**fields)


S1 = _sub("S1", "Garden shed", "goal-dispatcher", "A dry garden shed, felt 10 m2")
S2 = _sub("S2", "Kitchen garden", "goal-shaping", "Raised beds for the kitchen garden")
FAMILY = [FoldChild(S1, CHILD), FoldChild(S2, CHILD)]


def _sections(child: bool, tag: str = "") -> dict:
    sections = {"Focus": f"Focus {tag}".strip(), "Next step": "Order the felt."}
    if not child:
        sections.update({"Handoff": "Nothing open."})
    else:
        sections["Progress"] = "Walls are up."
    return sections


def _parent_fold(**over) -> FoldOutput:
    fields = dict(sections=_sections(False), items=(), log=(), keep=(), off_topic=(), status="active")
    fields.update(over)
    return FoldOutput(**fields)


def _part(**over) -> ChildFold:
    fields = dict(sections=_sections(True), items=(), status="active")
    fields.update(over)
    return ChildFold(**fields)


def _add(item_id: str, text: str) -> ItemEdit:
    return ItemEdit(op=ItemOp.ADD, item_id=item_id, text=text)


def _apply(fold: FoldOutput, parent_state: str = "", child_texts=None, children=FAMILY, **kw):
    return apply_family_fold(parent_state, fold, PARENT, children, child_texts or {}, SEQS, DAY, **kw)


def _full(**over) -> FoldOutput:
    over.setdefault("subprojects", {"S1": _part(), "S2": _part()})
    return _parent_fold(**over)


def test_a_full_output_writes_the_project_and_each_child():
    result = _apply(_full())
    assert result.violations == ()
    assert set(result.child_states) == {"S1", "S2"}
    assert "## Milestones" in result.child_states["S1"] and "## Decisions in force" not in result.child_states["S1"]
    assert "Walls are up." in result.child_states["S2"]
    assert "## Topics" in result.state_text
    assert result.child_statuses == {"S1": "active", "S2": "active"}


def test_a_part_missing_for_a_child_is_a_violation_and_the_child_is_not_applied():
    result = _apply(_parent_fold(subprojects={"S1": _part()}))
    assert [v.check for v in result.violations] == [FoldCheck.SUBPROJECT_PART_MISSING]
    assert "S2" in result.violations[0].detail
    assert set(result.child_states) == {"S1"}


def test_a_part_for_another_id_is_a_violation():
    result = _apply(_full(subprojects={"S1": _part(), "S2": _part(), "S9": _part()}))
    assert [v.check for v in result.violations] == [FoldCheck.SUBPROJECT_PART_UNKNOWN]
    assert "S9" in result.violations[0].detail and "S9" not in result.child_states


def test_a_violation_of_a_child_names_the_child():
    result = _apply(_parent_fold(subprojects={"S1": _part(sections={"Focus": "x"}), "S2": _part()}))
    assert result.violations
    assert all(v.detail.startswith("subproject S1: ") for v in result.violations)
    assert {v.check for v in result.violations} == {FoldCheck.REGENERATED_SECTION_MISSING}


def test_an_item_id_in_a_child_and_the_project_is_a_duplicate():
    agenda = "check the felt · when it is dry · 2026-12-07"
    alone = _parent_fold(items=(_add("AG1", agenda),), subprojects={"S1": _part(), "S2": _part()})
    assert _apply(alone).violations == ()
    both = _parent_fold(items=(_add("AG1", agenda),),
                        subprojects={"S1": _part(items=(_add("AG1", agenda),)), "S2": _part()})
    result = _apply(both)
    assert [v.check for v in result.violations] == [FoldCheck.ITEM_ID_DUPLICATE]
    assert "AG1" in result.violations[0].detail and "S1" in result.violations[0].detail


def test_one_id_in_two_children_is_a_duplicate():
    both = _part(items=(_add("MS1", "felt laid · 2026-12-20 · open"),))
    result = _apply(_parent_fold(subprojects={"S1": both, "S2": both}))
    assert [v.check for v in result.violations] == [FoldCheck.ITEM_ID_DUPLICATE]


def test_a_duplicate_already_in_the_old_state_does_not_block():
    old = _apply(_full(subprojects={"S1": _part(items=(_add("MS1", "felt laid · 2026-12-20 · open"),)),
                                    "S2": _part(items=(_add("MS1", "beds · 2027-03-01 · open"),))}))
    assert [v.check for v in old.violations] == [FoldCheck.ITEM_ID_DUPLICATE]
    again = _apply(_full(), child_texts=dict(old.child_states), parent_state=old.state_text)
    assert not [v for v in again.violations if v.check is FoldCheck.ITEM_ID_DUPLICATE]


def test_a_childs_retire_is_written_to_the_log_with_the_childs_id_after_the_first_word():
    first = _apply(_full(subprojects={"S1": _part(items=(_add("MS2", "felt laid · 2026-12-20 · open"),)),
                                      "S2": _part()}))
    retire = ItemEdit(op=ItemOp.RETIRE, item_id="MS2", reason="moved")
    result = _apply(_full(subprojects={"S1": _part(items=(retire,)), "S2": _part()}),
                    child_texts=first.child_states)
    assert result.violations == ()
    assert "- 2026-12-07 [retired] MS2 (S1) felt laid · 2026-12-20 · open (reason: moved)" in result.log_lines


def test_an_append_to_a_child_types_notes_folder_under_the_area_passes():
    fold = _full(appends={"notes/felt.md": ("the felt is 10 m2",)})
    result = _apply(fold)
    assert result.violations == ()
    assert result.appends["notes/felt.md"][1:] == ("the felt is 10 m2",)
    assert [v.check for v in _apply(_full(appends={"elsewhere/x.md": ("x",)})).violations] == [
        FoldCheck.APPEND_OUTSIDE_NOTES]


def test_a_child_note_link_may_name_a_note_the_projects_part_appends():
    link = _add("N1", "felt · notes/felt.md")
    fold = _parent_fold(appends={"notes/felt.md": ("the felt is 10 m2",)},
                        subprojects={"S1": _part(items=(link,)), "S2": _part()})
    assert _apply(fold).violations == ()
    missing = _apply(_full(subprojects={"S1": _part(items=(link,)), "S2": _part()}))
    assert [v.check for v in missing.violations] == [FoldCheck.TOPIC_NOTE_MISSING]


def test_a_closing_child_takes_its_outcome_as_status_and_a_replaced_one_the_types_last_close_status():
    closing = [FoldChild(S1, CHILD, closing="reached"), FoldChild(S2, CHILD, closing=REPLACED_OUTCOME)]
    result = _apply(_full(), children=closing)
    assert result.violations == ()
    assert result.child_statuses == {"S1": "reached", "S2": "dropped"}
    assert "status: dropped" in result.child_states["S2"]


def test_a_replaced_child_of_a_type_with_no_close_status_is_refused():
    bare = replace(CHILD, close_statuses=())
    with pytest.raises(ValueError, match="close status"):
        _apply(_full(), children=[FoldChild(S1, bare, closing=REPLACED_OUTCOME), FoldChild(S2, CHILD)])


def test_the_structure_lines_follow_the_projects_other_code_lines_and_are_the_projects_own():
    first = _apply(_full())
    old = first.state_text.replace("## Topics\n", "## Topics\nT1 · gutters · topics/gutters.md\n")
    lines = [(DAY, "S1 opened: Garden shed (goal, goal-dispatcher), confirmed by the owner's press of a proposal")]
    result = _apply(_full(items=(ItemEdit(op=ItemOp.RETIRE, item_id="T1"),)), parent_state=old,
                    structure_lines=lines)
    assert result.violations == ()
    assert [line.split("]")[0] for line in result.log_lines] == ["- 2026-12-07 [retired", "- 2026-12-07 [subproject"]
    assert result.log_lines[1].endswith("S1 opened: Garden shed (goal, goal-dispatcher), confirmed by the owner's "
                                        "press of a proposal")


def test_a_model_log_line_tagged_subproject_is_refused():
    fold = _full(log=(f"- 2026-12-07 [{SUBPROJECT_TAG}] S1 opened",))
    assert [v.check for v in _apply(fold).violations] == [FoldCheck.LOG_RETIRED_BY_MODEL]


def test_a_child_types_log_tag_is_accepted_on_the_parent_through_extra_tags():
    assert _apply(_full(log=("- 2026-12-07 [milestone] MS1 reached",))).violations == ()


def test_the_same_inputs_give_the_same_output_twice():
    fold = _full(appends={"notes/felt.md": ("x",)})
    assert _apply(fold) == _apply(fold)


def test_the_output_parses_with_its_parts():
    raw = ('{"sections": {}, "items": [], "log": [], "keep": [], "off_topic": [], "subprojects": '
           '{"S1": {"sections": {"Focus": "x"}, "items": [], "status": "active"}}}')
    assert parse_fold_output(raw).subprojects["S1"].status == "active"


# --- the closed list ------------------------------------------------------------------------------------------------

def _closed(sid: str, title: str, outcome: str = "reached") -> Subproject:
    summary = SubprojectSummary(done="Walls up with Robin, felt laid", result="The shed is dry and locks",
                                ending="Reached when the lock was fitted")
    close = SubprojectClose(outcome=outcome, summary=summary, closed_at=T0 + timedelta(days=116), generation=4,
                            proposal="K7")
    return _sub(sid, title, "goal-dispatcher", "A dry shed", closed=close)


def test_the_closed_list_renders_each_closed_child_in_id_order_and_nothing_for_none():
    assert render_closed_subprojects([S1, S2], "oak-street") == ""
    text = render_closed_subprojects([_closed("S3", "Rain tank"), S1, _closed("S1", "Garden shed", "dropped")],
                                     "oak-street")
    assert text == (
        "## S1 · Garden shed · goal, goal-dispatcher · closed 2027-04-02 as dropped\n"
        "Done: Walls up with Robin, felt laid\nCame of it: The shed is dry and locks\n"
        "Ended: Reached when the lock was fitted\nFinal state: projects/oak-street/subprojects/s1.md\n\n"
        "## S3 · Rain tank · goal, goal-dispatcher · closed 2027-04-02 as reached\n"
        "Done: Walls up with Robin, felt laid\nCame of it: The shed is dry and locks\n"
        "Ended: Reached when the lock was fitted\nFinal state: projects/oak-street/subprojects/s3.md\n")


def test_the_closed_list_file_is_under_the_subprojects_folder():
    assert CLOSED_SUBPROJECTS_FILE == "subprojects/closed.md"
