"""The moves of a restructure (`src/domain/subproject_moves.py`): the Area "Home at 12 Oak Street" and its goals, the
Garden shed (S1) and the Kitchen garden (S2)."""
from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.project_fold import item_lines
from src.domain.subproject_moves import (
    MOVE_HOMES,
    apply_moves,
    child_skeleton,
    family_free_ids,
    moved_line,
    plan_moves,
)

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
AREA = PACKAGES.compose("oak-street", "area")
GOAL = PACKAGES.compose_child("oak-street-s1", "goal")
GOAL2 = PACKAGES.compose_child("oak-street-s2", "goal")
AREA_SKELETON = PACKAGES.type_package("area").skeleton["state.md"]
GOAL_SKELETON = PACKAGES.type_package("goal").skeleton["state.md"]


def _with(state: str, template, heading: str, *lines: str) -> str:
    from src.domain.project_fold import insert_items
    return insert_items(state, template, heading, list(lines))


AREA_TEXT = _with(AREA_SKELETON, AREA, "Topics", "T3 · garden shed · topics/garden-shed.md", "T4 · gutters · -")
AREA_TEXT = _with(AREA_TEXT, AREA, "Ideas", "ID2 · a rain barrel by the shed")
AREA_TEXT = _with(AREA_TEXT, AREA, "Recurring checks", "RC1 · clean the gutters · 6m · -")
S1_TEXT = child_skeleton(GOAL_SKELETON, GOAL, "Purpose: a dry shed.")
S1_TEXT = _with(S1_TEXT, GOAL, "Milestones", "MS3 · roof on · 2026-12-20 · open", "MS4 · paint · - · open")
S2_TEXT = child_skeleton(GOAL_SKELETON, GOAL2, "Purpose: beds.")
TEXTS = {"": AREA_TEXT, "S1": S1_TEXT, "S2": S2_TEXT}
TEMPLATES = {"": AREA, "S1": GOAL, "S2": GOAL2}
FREE = family_free_ids(TEMPLATES, TEXTS, "")


def _plan(*requested, texts=None):
    return plan_moves(texts or TEXTS, TEMPLATES, list(requested), FREE)


def test_the_table_pairs_topics_with_notes_ideas_with_parked_and_agenda_with_agenda():
    assert MOVE_HOMES[("area", "Topics")] == {"area": "Topics", "goal": "Notes"}
    assert MOVE_HOMES[("goal", "Parked")] == {"goal": "Parked", "area": "Ideas"}
    assert MOVE_HOMES[("area", "Agenda")]["goal"] == "Agenda"
    assert "area" not in MOVE_HOMES[("goal", "Milestones")]
    assert ("area", "Decisions in force") not in MOVE_HOMES


def test_free_ids_count_every_contour_and_the_log():
    assert FREE["MS"] == "MS5" and FREE["T"] == "T5" and FREE["N"] == "N1"
    assert family_free_ids(TEMPLATES, TEXTS, "- 2026-12-01 [retired] N7 gone")["N"] == "N8"


def test_a_topic_moved_to_a_goal_becomes_the_next_note_with_its_link():
    plan = _plan(("T3", "S1"))
    assert plan.problems == [] and plan.stays == []
    [move] = plan.moves
    assert (move.item, move.source, move.target, move.target_heading, move.new_item) == ("T3", "", "S1", "Notes", "N1")
    assert moved_line(move.line, move.new_item) == "N1 · garden shed · topics/garden-shed.md"
    after = apply_moves(TEXTS, TEMPLATES, plan.moves)
    assert item_lines(after["S1"], GOAL, "Notes") == [("N1", "N1 · garden shed · topics/garden-shed.md")]
    assert "T3" not in [i for i, _ in item_lines(after[""], AREA, "Topics")]
    assert [i for i, _ in item_lines(after[""], AREA, "Topics")] == ["T4"]


def test_two_topics_take_two_successive_note_ids():
    plan = _plan(("T3", "S1"), ("T4", "S1"))
    assert [m.new_item for m in plan.moves] == ["N1", "N2"]


def test_an_idea_lands_in_parked_with_the_next_id():
    [move] = _plan(("ID2", "S2")).moves
    assert (move.target_heading, move.new_item) == ("Parked", "PK1")


def test_a_recurring_check_in_a_goal_stays_with_its_reason():
    plan = _plan(("RC1", "S1"))
    assert plan.moves == [] and plan.problems == []
    [stay] = plan.stays
    assert (stay.item, stay.source) == ("RC1", "")
    assert stay.reason == "a goal has no place for recurring checks; they belong to an area"


def test_milestones_have_no_place_in_the_area():
    [stay] = _plan(("MS3", "")).stays
    assert stay.reason == "an area has no place for milestones; they belong to a goal"


def test_a_decision_is_a_problem_and_so_is_an_unknown_id():
    texts = {**TEXTS, "": AREA_TEXT.replace("## Decisions in force\n", "## Decisions in force\nD2 · keep the oak · 2026-12-01 · -\n")}
    plan = _plan(("D2", "S1"), ("T99", "S1"), texts=texts)
    assert plan.moves == [] and len(plan.problems) == 2
    assert "D2 is under Decisions in force" in plan.problems[0]
    assert "T99 leads no line" in plan.problems[1]


def test_a_milestone_between_two_goals_keeps_its_id():
    [move] = _plan(("MS3", "S2")).moves
    assert (move.source, move.target, move.new_item) == ("S1", "S2", "MS3")
    after = apply_moves(TEXTS, TEMPLATES, [move])
    assert [i for i, _ in item_lines(after["S1"], GOAL, "Milestones")] == ["MS4"]
    assert [i for i, _ in item_lines(after["S2"], GOAL2, "Milestones")] == ["MS3"]


def test_parked_over_its_cap_is_a_problem():
    full = _with(S2_TEXT, GOAL2, "Parked", "PK1 · a", "PK2 · b", "PK3 · c")
    plan = _plan(("ID2", "S2"), texts={**TEXTS, "S2": full})
    assert plan.problems == ["Parked of S2 would hold 4 items, over its cap of 3"]


def test_an_item_sent_where_it_is_or_named_twice_or_to_no_contour_is_a_problem():
    plan = _plan(("MS3", "S1"), ("T3", "S1"), ("T3", "S1"), ("T4", "S9"))
    assert len(plan.problems) == 3 and len(plan.moves) == 1


def test_applying_the_moves_again_changes_nothing():
    plan = _plan(("T3", "S1"), ("MS3", "S2"))
    once = apply_moves(TEXTS, TEMPLATES, plan.moves)
    assert apply_moves(once, TEMPLATES, plan.moves) == once


def test_the_child_skeleton_has_the_brief_and_no_family_sections():
    text = child_skeleton(GOAL_SKELETON, GOAL, "Purpose: a dry shed.")
    assert "## Brief\nPurpose: a dry shed." in text
    for heading in ("Decisions in force", "Open questions", "Handoff"):
        assert f"## {heading}" not in text
    assert "## Milestones" in text and "## Next step" in text
