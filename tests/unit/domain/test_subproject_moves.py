"""The moves of a restructure (`src/domain/subproject_moves.py`): the Area "Home at 12 Oak Street" and its goals, the
Garden shed (S1) and the Kitchen garden (S2)."""
from datetime import datetime, timezone

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.project_fold import item_lines
from src.domain.subproject import StructureEvent, StructureEventKind
from src.domain.subproject_moves import (
    MOVE_HOMES,
    apply_structure,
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
T1 = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)


def _plan(*requested, texts=None):
    return plan_moves(texts or TEXTS, TEMPLATES, list(requested))


def test_the_table_pairs_topics_with_notes_ideas_with_parked_and_agenda_with_agenda():
    assert MOVE_HOMES[("area", "Topics")] == {"area": "Topics", "goal": "Notes"}
    assert MOVE_HOMES[("goal", "Parked")] == {"goal": "Parked", "area": "Ideas"}
    assert MOVE_HOMES[("area", "Agenda")]["goal"] == "Agenda"
    assert "area" not in MOVE_HOMES[("goal", "Milestones")]
    assert ("area", "Decisions in force") not in MOVE_HOMES


def test_free_ids_count_every_contour_and_the_log():
    assert FREE["MS"] == "MS5" and FREE["T"] == "T5" and FREE["N"] == "N1"
    assert family_free_ids(TEMPLATES, TEXTS, "- 2026-12-01 [retired] N7 gone")["N"] == "N8"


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


def test_parked_over_its_cap_is_a_problem():
    full = _with(S2_TEXT, GOAL2, "Parked", "PK1 · a", "PK2 · b", "PK3 · c")
    plan = _plan(("ID2", "S2"), texts={**TEXTS, "S2": full})
    assert plan.problems == ["Parked of S2 would hold 4 items, over its cap of 3"]


def test_an_item_sent_where_it_is_or_named_twice_or_to_no_contour_is_a_problem():
    plan = _plan(("MS3", "S1"), ("T3", "S1"), ("T3", "S1"), ("T4", "S9"))
    assert len(plan.problems) == 3 and len(plan.moves) == 1


def test_the_child_skeleton_has_the_brief_and_no_family_sections():
    text = child_skeleton(GOAL_SKELETON, GOAL, "Purpose: a dry shed.")
    assert "## Brief\nPurpose: a dry shed." in text
    for heading in ("Decisions in force", "Open questions", "Handoff"):
        assert f"## {heading}" not in text
    assert "## Milestones" in text and "## Next step" in text


# ------------------------------------------------------------------------------------------------ the fold's moves
# The press records a MOVED event (the item, its source, its target); the fold applies it (`apply_structure`).

def _moved(item: str, target: str, source: str = "") -> StructureEvent:
    return StructureEvent(kind=StructureEventKind.MOVED, subproject=target, at=T1, proposal="K7", item=item,
                          source=source)


def _applied(*events: StructureEvent, texts=None, log_text: str = "", **kw):
    return apply_structure(texts or TEXTS, TEMPLATES, list(events), log_text=log_text, **kw)


def _ids(text: str, template, heading: str):
    return [i for i, _ in item_lines(text, template, heading)]


def test_the_fold_keeps_the_id_of_an_item_moved_to_the_same_prefix():
    applied = _applied(_moved("MS3", "S2", source="S1"))
    assert _ids(applied.texts["S1"], GOAL, "Milestones") == ["MS4"]
    assert item_lines(applied.texts["S2"], GOAL2, "Milestones") == [("MS3", "MS3 · roof on · 2026-12-20 · open")]
    assert applied.lines == ("MS3 moved from S1 to S2, confirmed by the owner's press of a proposal",)
    assert applied.left == ()


def test_the_fold_gives_an_item_of_another_prefix_the_next_free_id_of_the_family():
    # N7 was retired earlier (the log): the fold's ids go on from there, and a topic and an idea each take theirs.
    applied = _applied(_moved("T3", "S1"), _moved("T4", "S1"), _moved("ID2", "S2"),
                       log_text="- 2026-12-01 [retired] N7 an old note")
    assert item_lines(applied.texts["S1"], GOAL, "Notes") == [
        ("N8", "N8 · garden shed · topics/garden-shed.md"), ("N9", "N9 · gutters · -")]
    assert item_lines(applied.texts["S2"], GOAL2, "Parked") == [("PK1", "PK1 · a rain barrel by the shed")]
    assert _ids(applied.texts[""], AREA, "Topics") == [] and _ids(applied.texts[""], AREA, "Ideas") == []
    assert applied.lines[0] == "T3 moved from the project to S1 as N8, confirmed by the owner's press of a proposal"
    assert applied.left == ("T3", "T4", "ID2")


def test_an_item_the_fold_does_not_find_stays_and_its_line_says_why():
    gone = AREA_TEXT.replace("T3 · garden shed · topics/garden-shed.md\n", "")
    applied = _applied(_moved("T3", "S1"), _moved("MS3", "S1", source="S2"), texts={**TEXTS, "": gone})
    assert applied.texts == {**TEXTS, "": gone}
    assert applied.lines == (
        "T3 stayed in the project, not moved to S1: it is no longer in the project; the move was confirmed by the "
        "owner's press of a proposal",
        "MS3 stayed in S2, not moved to S1: it is in S1 already; the move was confirmed by the owner's press of a "
        "proposal")
    assert applied.left == ()


def test_a_closing_or_full_target_and_a_section_with_no_home_keep_the_item_where_it_is():
    full = _with(S2_TEXT, GOAL2, "Parked", "PK1 · a", "PK2 · b", "PK3 · c")
    applied = _applied(_moved("T3", "S1"), _moved("ID2", "S2"), _moved("RC1", "S2"), texts={**TEXTS, "S2": full},
                       closing={"S1"})
    assert applied.texts == {**TEXTS, "S2": full}
    assert [line.split(": ", 1)[1].split(";")[0] for line in applied.lines] == [
        "S1 is not open at this fold", "Parked of S2 is full", "a goal has no place for recurring checks"]


def test_a_new_child_starts_from_its_skeleton_and_takes_its_items():
    applied = _applied(_moved("T4", "S2"), texts={**TEXTS, "S2": ""}, starts={"S2": S2_TEXT})
    assert "## Brief\nPurpose: beds." in applied.texts["S2"]
    assert item_lines(applied.texts["S2"], GOAL2, "Notes") == [("N1", "N1 · gutters · -")]
    # A child whose file holds text keeps it: the start is for a file the fold writes the first time.
    assert _applied(starts={"S1": "## Brief\nother"}).texts["S1"] == S1_TEXT


def test_the_same_inputs_give_the_same_texts_and_lines():
    events = (_moved("T3", "S1"), _moved("MS3", "S2", source="S1"), _moved("T9", "S1"))
    assert _applied(*events) == _applied(*events)
    assert _applied(*events).texts != TEXTS
