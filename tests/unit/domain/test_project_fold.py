"""The fold of a project session (PROJECT_CHANNELS_RFC §5.5): parsing the fold JSON, the state merge by section class,
and the post-fold checks. Every check has a row in the table below where it FIRES: a check that passes when it finds
nothing is the defect this file exists to catch."""
import dataclasses
import json
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Sequence, Set

import pytest

from src.domain.project_fold import (
    FoldApplication,
    FoldCheck,
    FoldViolation,
    ItemEdit,
    ItemOp,
    apply_fold,
    check_fold,
    check_state,
    parse_fold_output,
    replace_section_body,
    section_body,
)
from src.domain.project_registry import RegistryInput, check_registry
from src.domain.project_thread_note import THREAD_MAX_CHARS
from src.domain.project_template import ProjectTemplate, parse_project_template
from tests.unit.domain.project_type_fixtures import (
    AREA_TEMPLATE,
    CASE_TEMPLATE,
    GOAL,
    GOAL_TEMPLATE,
    WORK_TEMPLATE,
    character,
    compose,
    event,
    mistake,
    review,
)

TEMPLATE: ProjectTemplate = parse_project_template({
    "name": "demo",
    "state": {
        "max_chars": 2000,
        "sections": [
            {"heading": "Passport", "class": "owner_only"},
            {"heading": "Focus", "class": "regenerated"},
            {"heading": "Topic plan", "class": "itemised", "id_prefix": "T", "max_items": 3},
            {"heading": "Recurring mistakes", "class": "itemised", "id_prefix": "M", "max_items": 2},
            {"heading": "Decisions in force", "class": "itemised", "id_prefix": "D", "max_items": 2},
            {"heading": "Open questions", "class": "owner_only"},
            {"heading": "Due", "class": "regenerated"},
            {"heading": "Next step", "class": "regenerated"},
            {"heading": "Handoff", "class": "regenerated"},
        ],
    },
    "log": {"tags": ["solved", "attempted", "decision", "retired"], "line_format": "- {date} [{tag}] {text}"},
    "ledgers": [{"path": "records.md", "id_prefix": "P"}, {"path": "review.md", "id_prefix": "Q"}],
})

STATE = """# Project state

## Passport
name: Demo project
goal: goal one
status: active

## Focus
Old focus text.

## Topic plan
T01 · Topic alpha · active · 4 · 1
T02 · Topic beta · planned · 0 · 0

## Recurring mistakes
M01 · mistake one · seen 3 · 2026-11-20 · rule one

## Decisions in force
D01 · decision one

## Open questions
Open question one?

## Due
Q001 due 2026-12-02

## Next step
Next step text one.

## Handoff
Handoff text one.
"""

SESSION = (1, 2, 3, 4)
FOLD_DAY = date(2026, 12, 1)
# Dated on FOLD_DAY: with no session start given, a model log line must fall on the fold day.
TODAY_LOG = "- 2026-12-01 [solved] P004 T01 two attempts (M01)"


def _fold(**changes: Any) -> Dict[str, Any]:
    """A fold that passes every check on STATE; `changes` replace its fields."""
    fold: Dict[str, Any] = {
        "sections": {"Focus": "Focus text one.", "Due": "Q001 due 2026-12-02", "Next step": "Start T02.",
                     "Handoff": "Nothing in flight."},
        "items": [],
        "log": [TODAY_LOG],
        "keep": [3],
        "off_topic": [2],
    }
    fold.update(changes)
    return fold


def _apply(fold: Dict[str, Any], state: str = STATE, session: Any = SESSION):
    return apply_fold(state, parse_fold_output(json.dumps(fold)), TEMPLATE, session, FOLD_DAY)


def _sections(**changes: str) -> Dict[str, str]:
    sections = dict(_fold()["sections"])
    sections.update(changes)
    return sections


# --- parsing the fold JSON -------------------------------------------------------------------------------------------

def test_a_valid_fold_parses_into_its_fields():
    fold = parse_fold_output(json.dumps(_fold(items=[
        {"op": "add", "id": "T03", "text": "· Topic gamma · planned · 0 · 0"}, {"op": "retire", "id": "M01"}])))

    assert fold.sections["Handoff"] == "Nothing in flight."
    assert fold.items == (ItemEdit(ItemOp.ADD, "T03", "· Topic gamma · planned · 0 · 0"), ItemEdit(ItemOp.RETIRE, "M01"))
    assert fold.log == (TODAY_LOG,)
    assert fold.keep == (3,) and fold.off_topic == (2,)


@pytest.mark.parametrize("raw, message", [
    ("not json", "not valid JSON"),
    ('{"sections": {}', "not valid JSON"),
    ("[]", "must be a JSON object"),
    (json.dumps({k: v for k, v in _fold().items() if k != "keep"}), "'keep' is required"),
    (json.dumps(_fold(extra=1)), "unknown field 'extra'"),
    (json.dumps(_fold(sections=["Focus"])), "'sections' must be an object"),
    (json.dumps(_fold(sections={"Focus": 3})), "sections['Focus'] must be text"),
    (json.dumps(_fold(sections={"Focus": "a\n## Injected"})), "must not hold a '## ' heading"),
    (json.dumps(_fold(items={"op": "add"})), "'items' must be a list"),
    (json.dumps(_fold(items=["T01"])), "items[0] must be an object"),
    (json.dumps(_fold(items=[{"op": "move", "id": "T01"}])), "items[0].op must be one of"),
    (json.dumps(_fold(items=[{"op": ["add"], "id": "T01", "text": "x"}])), "items[0].op must be one of"),
    (json.dumps(_fold(items=[{"id": "T01", "text": "x"}])), "items[0].op must be one of"),
    (json.dumps(_fold(items=[{"op": "add", "id": "t01", "text": "x"}])), "items[0].id must be an item id"),
    (json.dumps(_fold(items=[{"op": "add", "id": "T01 x", "text": "x"}])), "items[0].id must be an item id"),
    (json.dumps(_fold(items=[{"op": "add", "id": 7, "text": "x"}])), "items[0].id must be an item id"),
    (json.dumps(_fold(items=[{"op": "add", "id": "T03"}])), "items[0].text must be one non-empty line"),
    (json.dumps(_fold(items=[{"op": "update", "id": "T01", "text": "  "}])), "items[0].text must be one non-empty"),
    (json.dumps(_fold(items=[{"op": "update", "id": "T01", "text": "a\nb"}])), "items[0].text must be one non-empty"),
    (json.dumps(_fold(items=[{"op": "retire", "id": "T01", "text": "done"}])), "a retire edit carries no text"),
    (json.dumps(_fold(items=[{"op": "add", "id": "T03", "text": "x", "section": "Topic plan"}])),
     "items[0]: unknown field 'section'"),
    (json.dumps(_fold(log="- 2026-11-30 [solved] P004")), "'log' must be a list of text lines"),
    (json.dumps(_fold(log=[3])), "'log' must be a list of text lines"),
    (json.dumps(_fold(keep=["3"])), "'keep' must be a list of turn numbers"),
    (json.dumps(_fold(keep=[True])), "'keep' must be a list of turn numbers"),
    (json.dumps(_fold(off_topic=3)), "'off_topic' must be a list of turn numbers"),
])
def test_bad_json_or_shape_raises_value_error_naming_the_field(raw, message):
    with pytest.raises(ValueError) as caught:
        parse_fold_output(raw)
    assert message in str(caught.value)


# --- the merge -------------------------------------------------------------------------------------------------------

def test_a_clean_fold_replaces_regenerated_sections_and_leaves_the_rest_as_it_was():
    result = _apply(_fold())

    assert result.ok, result.violations
    expected = (STATE.replace("Old focus text.", "Focus text one.")
                .replace("Next step text one.", "Start T02.")
                .replace("Handoff text one.", "Nothing in flight."))
    assert result.state_text == expected  # owner-only, itemised, preamble: byte for byte
    assert result.log_lines == (TODAY_LOG,)


def test_items_merge_by_id_in_place_and_a_retired_item_becomes_a_log_line():
    result = _apply(_fold(items=[
        {"op": "update", "id": "T01", "text": "· Topic alpha · done · 6 · 0"},
        {"op": "add", "id": "T03", "text": "· Topic gamma · planned · 0 · 0"},
        {"op": "retire", "id": "M01"},
        {"op": "add", "id": "D02", "text": "· decision two"},
    ]))

    assert result.ok, result.violations
    assert ("## Topic plan\nT01 · Topic alpha · done · 6 · 0\nT02 · Topic beta · planned · 0 · 0\n"
            "T03 · Topic gamma · planned · 0 · 0\n\n## Recurring mistakes\n\n## Decisions in force\n"
            "D01 · decision one\nD02 · decision two\n") in result.state_text
    assert result.log_lines == (
        TODAY_LOG,
        "- 2026-12-01 [retired] M01 · mistake one · seen 3 · 2026-11-20 · rule one",
    )


def test_retire_removes_every_line_of_the_id():
    state = STATE.replace("T02 · Topic beta", "T01 · duplicate row\nT02 · Topic beta")
    result = _apply(_fold(items=[{"op": "retire", "id": "T01"}]), state=state)

    assert result.ok, result.violations
    assert "T01" not in result.state_text.split("## Recurring mistakes")[0]
    assert result.log_lines == (TODAY_LOG,
                                "- 2026-12-01 [retired] T01 · Topic alpha · active · 4 · 1",
                                "- 2026-12-01 [retired] T01 · duplicate row")


def test_preamble_and_unnamed_sections_are_carried_after_the_section_they_followed():
    state = STATE.replace("## Topic plan", "## Scratch\nkept as written\n\n## Topic plan")
    result = _apply(_fold(), state=state)

    assert result.ok, result.violations
    assert result.state_text.startswith("# Project state\n\n## Passport\n")
    assert "## Focus\nFocus text one.\n\n## Scratch\nkept as written\n\n## Topic plan\n" in result.state_text


def test_text_before_any_template_heading_stays_at_the_top():
    state = STATE.replace("## Passport", "## Draft\nloose note\n\n## Passport")
    result = _apply(_fold(), state=state)
    assert result.state_text.startswith("# Project state\n\n## Draft\nloose note\n\n## Passport\n")


def test_a_missing_template_section_is_recreated_in_order_and_takes_items():
    state = STATE.replace("## Decisions in force\nD01 · decision one\n\n", "")
    result = _apply(_fold(items=[{"op": "add", "id": "D02", "text": "· decision two"}]), state=state)

    assert result.ok, result.violations
    assert ("## Recurring mistakes\nM01 · mistake one · seen 3 · 2026-11-20 · rule one\n\n"
            "## Decisions in force\nD02 · decision two\n\n## Open questions\n") in result.state_text


def test_an_added_item_goes_after_the_text_of_a_section_with_no_item_yet():
    state = STATE.replace("D01 · decision one", "Only decisions the owner confirmed.")
    result = _apply(_fold(items=[{"op": "add", "id": "D01", "text": "· decision one"}]), state=state)

    assert result.ok, result.violations
    assert "## Decisions in force\nOnly decisions the owner confirmed.\nD01 · decision one\n" in result.state_text


def test_an_empty_regenerated_text_is_refused_and_the_old_body_kept():
    result = _apply(_fold(sections=_sections(Due="")))
    assert [(v.check, v.detail) for v in result.violations] == [
        (FoldCheck.REGENERATED_SECTION_EMPTY, "sections['Due'] is empty; say in words that there is nothing")]
    assert "## Due\nQ001 due 2026-12-02\n\n## Next step\n" in result.state_text


def test_an_owner_only_section_is_never_touched_even_with_stray_text():
    state = STATE.replace("Open question one?", "Open question one?\n  T09 not an item here")
    result = _apply(_fold(), state=state)
    assert "## Open questions\nOpen question one?\n  T09 not an item here\n" in result.state_text


# --- the checks: one row per firing case -----------------------------------------------------------------------------

Case = Callable[[], List[FoldViolation]]


def _apply_case(fold: Dict[str, Any], state: str = STATE, session: Any = SESSION) -> Case:
    return lambda: list(_apply(fold, state=state, session=session).violations)


def _check_fold_case(new_state: str, log: List[str]) -> Case:
    fold = parse_fold_output(json.dumps(_fold(log=log)))
    return lambda: check_fold(STATE, new_state, log, fold, TEMPLATE, SESSION)


_NO_TOPIC_ITEMS = STATE.replace("T01 · Topic alpha · active · 4 · 1\nT02 · Topic beta · planned · 0 · 0\n", "")


def _fold_today(**changes: Any) -> Dict[str, Any]:
    """A fold that passes every check on STATE, its log line dated on FOLD_DAY; `changes` replace its fields."""
    fold = _fold(log=[TODAY_LOG])
    fold.update(changes)
    return fold


def _result_case(fold: Dict[str, Any], state: str = STATE, **kwargs: Any) -> Case:
    """Violations and warnings of one fold together, so a row names exactly what fired and in which list."""
    def run() -> List[FoldViolation]:
        result = apply_fold(state, parse_fold_output(json.dumps(fold)), TEMPLATE, SESSION, FOLD_DAY, **kwargs)
        return list(result.violations) + list(result.warnings)
    return run


def _warning_case(fold: Dict[str, Any], state: str = STATE) -> Case:
    """The warnings of a fold that passes: a defect of the old state the merge repaired never blocks the fold."""
    def run() -> List[FoldViolation]:
        result = _apply(fold, state=state)
        assert result.ok, result.violations
        return list(result.warnings)
    return run


_DEMOTED = STATE.replace("## Topic plan", "### Topic plan")
_REPEATED_ITEMISED = STATE + "\n## Topic plan\nT09 · Topic delta · planned · 0 · 0\n"
_MISPLACED = STATE.replace("D01 · decision one", "D01 · decision one\nT05 · moved row")

CHECK_CASES = [
    # (id, case, expected checks, a fragment of one detail)
    ("heading_missing", lambda: check_state(STATE.replace("## Due\n", ""), TEMPLATE),
     {FoldCheck.HEADING_MISSING}, "'## Due' is missing"),
    ("heading_missing_every_one", lambda: check_state("plain text, no sections\n", TEMPLATE),
     {FoldCheck.HEADING_MISSING}, "'## Passport' is missing"),
    ("heading_out_of_order", lambda: check_state(
        STATE.replace("## Passport", "## TMP").replace("## Focus", "## Passport").replace("## TMP", "## Focus"),
        TEMPLATE), {FoldCheck.HEADING_OUT_OF_ORDER}, "found ['Focus', 'Passport'"),
    ("heading_repeated_is_joined_with_a_warning", _warning_case(_fold(), state=STATE + "\n## Focus\nsecond copy\n"),
     {FoldCheck.HEADING_REPEATED}, "'## Focus' was repeated in the old state; the repeat was joined to the first"),
    ("state_over_cap", _apply_case(_fold(sections=_sections(Handoff="x" * 2000))),
     {FoldCheck.STATE_OVER_CAP}, "over the cap of 2000"),
    ("item_cap_exceeded", _apply_case(_fold(items=[{"op": "add", "id": "T03", "text": "a"},
                                                   {"op": "add", "id": "T04", "text": "b"}])),
     {FoldCheck.ITEM_CAP_EXCEEDED}, "'Topic plan' holds 4 items, over its cap of 3"),
    ("item_cap_exceeded_already_before", lambda: check_state(
        STATE.replace("M01 · mistake one", "M02 · mistake two\nM03 · mistake three\nM01 · mistake one"), TEMPLATE),
     {FoldCheck.ITEM_CAP_EXCEEDED}, "'Recurring mistakes' holds 3 items"),
    ("id_vanished_one", _check_fold_case(STATE.replace("T02 · Topic beta · planned · 0 · 0\n", ""), []),
     {FoldCheck.ID_VANISHED}, "item T02 left state.md"),
    ("id_vanished_every_item_of_a_section", _check_fold_case(_NO_TOPIC_ITEMS, []),
     {FoldCheck.ID_VANISHED}, "item T01 left state.md"),
    ("id_vanished_with_the_whole_section", _check_fold_case(
        STATE.replace("## Topic plan\nT01 · Topic alpha · active · 4 · 1\nT02 · Topic beta · planned · 0 · 0\n\n",
                      ""), []),
     {FoldCheck.ID_VANISHED, FoldCheck.HEADING_MISSING}, "item T02 left state.md"),
    ("id_vanished_while_another_id_is_retired", _check_fold_case(
        _NO_TOPIC_ITEMS, ["- 2026-12-01 [retired] T01 · Topic alpha"]),
     {FoldCheck.ID_VANISHED}, "item T02 left state.md"),
    ("id_vanished_named_by_a_non_retired_line", _check_fold_case(
        STATE.replace("T02 · Topic beta · planned · 0 · 0\n", ""), ["- 2026-12-01 [solved] T02 done"]),
     {FoldCheck.ID_VANISHED}, "item T02 left state.md"),
    ("retired_id_still_present", _apply_case(_fold(log=["- 2026-12-01 [retired] T01 · Topic alpha"])),
     {FoldCheck.LOG_RETIRED_BY_MODEL, FoldCheck.RETIRED_ID_STILL_PRESENT}, "item T01 has a [retired] log line"),
    ("log_line_format", _apply_case(_fold(log=["solved P004 on the second try"])),
     {FoldCheck.LOG_LINE_FORMAT}, "is not in the format '- {date} [{tag}] {text}'"),
    ("log_line_two_lines", _apply_case(_fold(log=["- 2026-11-30 [solved] P004\n- 2026-11-30 [solved] P005"])),
     {FoldCheck.LOG_LINE_FORMAT}, "is not in the format"),
    ("log_tag_unknown", _result_case(_fold(log=["- 2026-12-01 [celebrated] P004 entry one"])),
     {FoldCheck.LOG_TAG_UNKNOWN}, "tag 'celebrated' is not one of"),
    ("log_date_invalid", _apply_case(_fold(log=["- 2026-13-40 [solved] P004"])),
     {FoldCheck.LOG_DATE_INVALID}, "'2026-13-40' is not a date"),
    ("turn_not_in_session_keep", _apply_case(_fold(keep=[3, 9])),
     {FoldCheck.TURN_NOT_IN_SESSION}, "keep: 9 is not a turn"),
    ("turn_not_in_session_off_topic", _apply_case(_fold(off_topic=[0])),
     {FoldCheck.TURN_NOT_IN_SESSION}, "off_topic: 0 is not a turn"),
    ("turn_not_in_an_empty_session", _apply_case(_fold(), session=()),
     {FoldCheck.TURN_NOT_IN_SESSION}, "keep: 3 is not a turn"),
    ("regenerated_section_missing", _apply_case(_fold(sections={
        k: v for k, v in _fold()["sections"].items() if k != "Handoff"})),
     {FoldCheck.REGENERATED_SECTION_MISSING}, "sections['Handoff'] is missing"),
    ("section_not_regenerated_owner_only", _apply_case(_fold(sections=_sections(Passport="name: other"))),
     {FoldCheck.SECTION_NOT_REGENERATED}, "sections['Passport'] is not a regenerated section"),
    ("section_not_regenerated_unknown", _apply_case(_fold(sections=_sections(Mood="tired"))),
     {FoldCheck.SECTION_NOT_REGENERATED}, "sections['Mood']"),
    ("item_unknown_prefix", _apply_case(_fold(items=[{"op": "add", "id": "P017", "text": "a ledger row"}])),
     {FoldCheck.ITEM_UNKNOWN_PREFIX}, "item P017: no itemised section has its prefix"),
    ("item_add_exists", _apply_case(_fold(items=[{"op": "add", "id": "T01", "text": "· again"}])),
     {FoldCheck.ITEM_ADD_EXISTS}, "item T01 already exists"),
    ("item_unknown_id_update", _apply_case(_fold(items=[{"op": "update", "id": "T09", "text": "· x"}])),
     {FoldCheck.ITEM_UNKNOWN_ID}, "item T09 (update) is not in 'Topic plan'"),
    ("item_unknown_id_retire", _apply_case(_fold(items=[{"op": "retire", "id": "M07"}])),
     {FoldCheck.ITEM_UNKNOWN_ID}, "item M07 (retire) is not in 'Recurring mistakes'"),
    ("item_edited_twice", _apply_case(_fold(items=[{"op": "update", "id": "T01", "text": "· done"},
                                                   {"op": "retire", "id": "T01"}])),
     {FoldCheck.ITEM_EDITED_TWICE}, "item T01 is edited more than once"),
    # --- fix round: rows dated on FOLD_DAY, so each names only the check it is about
    ("heading_malformed_demoted", lambda: check_state(_DEMOTED, TEMPLATE),
     {FoldCheck.HEADING_MALFORMED}, "'### Topic plan' looks like the heading '## Topic plan'"),
    ("heading_malformed_no_space", lambda: check_state(STATE.replace("## Topic plan", "##Topic plan"), TEMPLATE),
     {FoldCheck.HEADING_MALFORMED}, "'##Topic plan'"),
    ("heading_malformed_in_model_text", _result_case(_fold_today(sections=_sections(Handoff="Done.\n### focus"))),
     {FoldCheck.HEADING_MALFORMED, FoldCheck.HEADING_OUT_OF_ORDER}, "'### focus' looks like the heading '## Focus'"),
    ("heading_malformed_in_old_state_is_a_warning", _result_case(_fold_today(), state=_DEMOTED),
     {FoldCheck.HEADING_MALFORMED}, "was read as '## Topic plan' and rewritten"),
    ("heading_repeated_in_old_state_is_a_warning", _result_case(_fold_today(), state=_REPEATED_ITEMISED),
     {FoldCheck.HEADING_REPEATED}, "'## Topic plan' was repeated in the old state"),
    ("item_in_wrong_section", lambda: check_state(_MISPLACED, TEMPLATE),
     {FoldCheck.ITEM_IN_WRONG_SECTION}, "'T05 · moved row' is under 'Decisions in force' but its id belongs to"),
    ("item_in_wrong_section_in_old_state_is_a_warning", _result_case(_fold_today(), state=_MISPLACED),
     {FoldCheck.ITEM_IN_WRONG_SECTION}, "moved to 'Topic plan'"),
    ("item_cap_counts_bulleted_items", lambda: check_state(
        STATE.replace("T02 · Topic", "- T03 · a\n* T04 · b\nT02 · Topic"), TEMPLATE),
     {FoldCheck.ITEM_CAP_EXCEEDED}, "'Topic plan' holds 4 items"),
    ("item_add_exists_bulleted", _result_case(
        _fold_today(items=[{"op": "add", "id": "T01", "text": "· again"}]),
        state=STATE.replace("T01 · Topic", "- T01 · Topic")),
     {FoldCheck.ITEM_ADD_EXISTS}, "item T01 already exists"),
    ("item_add_exists_in_a_repeated_section", _result_case(
        _fold_today(items=[{"op": "add", "id": "T09", "text": "· again"}]), state=_REPEATED_ITEMISED),
     {FoldCheck.ITEM_ADD_EXISTS, FoldCheck.HEADING_REPEATED}, "item T09 already exists"),
    ("id_vanished_under_a_demoted_heading", lambda: check_fold(
        _DEMOTED, STATE.replace("## Topic plan\nT01 · Topic alpha · active · 4 · 1\n"
                                "T02 · Topic beta · planned · 0 · 0\n", "## Topic plan\n"),
        [], parse_fold_output(json.dumps(_fold_today())), TEMPLATE, SESSION),
     {FoldCheck.ID_VANISHED}, "item T01 left state.md"),
    ("id_in_regenerated_section_is_a_warning", _result_case(
        _fold_today(), state=STATE.replace("Old focus text.", "T09 · Topic delta, add next")),
     {FoldCheck.ID_IN_REGENERATED_SECTION}, "T09 led a line of a regenerated section"),
    ("retired_id_still_present_code_guard", lambda: check_fold(
        STATE, STATE, ["- 2026-12-01 [retired] T01 · Topic alpha"],
        parse_fold_output(json.dumps(_fold_today())), TEMPLATE, SESSION),
     {FoldCheck.RETIRED_ID_STILL_PRESENT}, "item T01 has a [retired] log line"),
    ("item_id_reused", _result_case(_fold_today(items=[{"op": "add", "id": "T05", "text": "· Topic gamma"}]),
                                    retired_ids={"T05"}),
     {FoldCheck.ITEM_ID_REUSED}, "item T05 was retired earlier"),
    ("log_retired_by_model_with_its_edit", _result_case(_fold_today(
        items=[{"op": "retire", "id": "T02"}], log=[TODAY_LOG, "- 2026-12-01 [retired] T02 whatever"])),
     {FoldCheck.LOG_RETIRED_BY_MODEL}, "[retired] lines are written by code"),
    ("log_retired_by_model_for_no_item", _result_case(_fold_today(log=["- 2026-12-01 [retired] T77 never existed"])),
     {FoldCheck.LOG_RETIRED_BY_MODEL}, "[retired] lines are written by code"),
    ("log_date_before_the_fold_day", _result_case(_fold_today(log=["- 2026-11-30 [solved] P004"])),
     {FoldCheck.LOG_DATE_OUT_OF_RANGE}, "dated 2026-11-30, outside this session (2026-12-01 to 2026-12-01)"),
    ("log_date_after_the_fold_day", _result_case(_fold_today(log=["- 2026-12-02 [solved] P004"])),
     {FoldCheck.LOG_DATE_OUT_OF_RANGE}, "dated 2026-12-02"),
    ("log_date_before_the_session_start", _result_case(_fold_today(log=["- 2026-11-29 [solved] P004"]),
                                                       session_start=date(2026, 11, 30)),
     {FoldCheck.LOG_DATE_OUT_OF_RANGE}, "outside this session (2026-11-30 to 2026-12-01)"),
    ("turn_listed_twice_in_keep", _result_case(_fold_today(keep=[3, 3])),
     {FoldCheck.TURN_LISTED_TWICE}, "keep: turn 3 is already listed"),
    ("turn_listed_in_keep_and_off_topic", _result_case(_fold_today(keep=[2, 3], off_topic=[2])),
     {FoldCheck.TURN_LISTED_TWICE}, "off_topic: turn 2 is already listed"),
    ("regenerated_section_whitespace", _result_case(_fold_today(sections=_sections(Focus="   \n  "))),
     {FoldCheck.REGENERATED_SECTION_EMPTY}, "sections['Focus'] is empty"),
    ("regenerated_section_empty_string", _result_case(_fold_today(sections=_sections(Due=""))),
     {FoldCheck.REGENERATED_SECTION_EMPTY}, "sections['Due'] is empty"),
]


# --- C1: composed types, modules and registries (§5.7) ---------------------------------------------------------------
# Each type's state and registries below pass every check with its `_typed_fold`; a row changes one thing.

C1_DAY = date(2026, 11, 2)
C1_LOG = "- 2026-11-02 [progress] Milestone one moved"


def _state_of(template: ProjectTemplate, bodies: Dict[str, str]) -> str:
    return "# Project state\n\n" + "".join(f"## {h}\n{bodies.get(h, '')}\n\n" for h in template.headings())


GOAL_BODIES = {"Focus": "Focus one.", "Milestones": "MS1 · Milestone one · 2026-11-20 · open",
               "Progress": "Progress one.", "Decisions in force": "D1 · decision one\nD2 · decision two",
               "Next step": "Step one.", "Handoff": "Nothing in flight.",
               "Due": "MS1 · Milestone one · 2026-11-20 · in 18 days"}
GOAL_STATE = _state_of(GOAL_TEMPLATE, GOAL_BODIES)
AREA_STATE = _state_of(AREA_TEMPLATE, {
    "Focus": "Focus one.", "Topics": "T1 · Topic alpha · topics/topic-alpha.md",
    "Recurring checks": "RC1 · Check one · 1w · 2026-10-20", "Next step": "Step one.", "Handoff": "Nothing."})
CASE_STATE = _state_of(CASE_TEMPLATE, {
    "Focus": "Focus one.", "Current status": "Status one.", "Deadlines": "DL1 · 2026-11-10 · Deadline one · - · - · open",
    "Next step": "Step one.", "Handoff": "Nothing."})
WORK_STATE = _state_of(WORK_TEMPLATE, {"Focus": "Focus one.", "Canon": "C1 · Fact one · Unit one",
                                       "Next step": "Step one.", "Handoff": "Nothing."})
CHRONOLOGY = event(1, "2026-10-01", "Event one") + "\n"


def _goal_registries(**texts: str) -> Dict[str, RegistryInput]:
    """The Goal's registries, unchanged since the previous fold unless `texts` (keyed by the file stem) replaces one."""
    base = {"characters": "# Characters\n" + character(1, "Name one", "Alias one") + "\n" + character(2, "Name two"),
            "review": review(1, "Item one", box="2", due="2026-11-05", reviewed="2026-11-01", result="pass"),
            "mistakes": mistake(1, "Mistake one", times="2")}
    return {f"{stem}.md": RegistryInput(texts.get(stem, text), seen=text) for stem, text in base.items()}


_TYPED = {
    "goal": (GOAL_TEMPLATE, GOAL_STATE, {"Focus": "Focus one.", "Progress": "Progress two.", "Next step": "Step two.",
                                        "Handoff": "Nothing in flight."}, "active", C1_LOG),
    "area": (AREA_TEMPLATE, AREA_STATE, {"Focus": "Focus one.", "Next step": "Step two.", "Handoff": "Nothing."},
             "active", "- 2026-11-02 [note] Topic alpha extended"),
    "case": (CASE_TEMPLATE, CASE_STATE, {"Focus": "Focus one.", "Current status": "Status two.",
                                        "Next step": "Step two.", "Handoff": "Nothing."}, "open",
             "- 2026-11-02 [event] EV1 recorded"),
    "work": (WORK_TEMPLATE, WORK_STATE, {"Focus": "Focus one.", "Next step": "Step two.", "Handoff": "Nothing."},
             "active", "- 2026-11-02 [canon] C1 confirmed"),
}


def _typed_fold(kind: str, **changes: Any) -> Dict[str, Any]:
    """A fold that passes every check on that type's state; `changes` replace its fields (`status=None` drops it)."""
    _, _, sections, status, log = _TYPED[kind]
    fold: Dict[str, Any] = {"sections": dict(sections), "items": [], "log": [log], "keep": [3], "off_topic": [2],
                            "status": status}
    fold.update(changes)
    return {k: v for k, v in fold.items() if v is not None}


def _typed_apply(kind: str, fold: Dict[str, Any], *, state: Optional[str] = None,
                 registries: Optional[Dict[str, RegistryInput]] = None, session: Any = SESSION,
                 notes: Any = ("topics/topic-alpha.md",)) -> FoldApplication:
    template, base_state, _, _, _ = _TYPED[kind]
    if registries is None:
        registries = {"goal": _goal_registries(), "case": {"chronology.md": RegistryInput(CHRONOLOGY, seen=CHRONOLOGY)},
                      "area": {"sources.md": RegistryInput("", seen="")}, "work": {}}[kind]
    return apply_fold(state if state is not None else base_state, parse_fold_output(json.dumps(fold)), template,
                      session, C1_DAY, registries=registries, note_paths=notes, project_name="Demo project")


def _typed_case(kind: str, **changes: Any) -> Case:
    """Violations and warnings of one typed fold; keyword `state`, `registries`, `session`, `notes` go to the apply,
    the rest replace fold fields."""
    apply_keys = {k: changes.pop(k) for k in ("state", "registries", "session", "notes") if k in changes}

    def run() -> List[FoldViolation]:
        result = _typed_apply(kind, _typed_fold(kind, **changes), **apply_keys)
        return list(result.violations) + list(result.warnings)
    return run


def _registry_case(text: str, ledger_id: str, template: ProjectTemplate, seen: Optional[str]) -> Case:
    ledger = template.ledger_for_id(ledger_id)
    assert ledger is not None
    return lambda: check_registry(text, ledger, seen=seen)


_LONG_PROGRESS = GOAL_STATE.replace("Progress one.", "Progress line, long enough to count. " * 10)
_CH = "# Characters\n" + character(1, "Name one", "Alias one") + "\n" + character(2, "Name two")

CHECK_CASES += [
    ("section_is_code_view", _typed_case("goal", sections={**_TYPED["goal"][2], "Due": "Nothing due."}),
     {FoldCheck.SECTION_IS_CODE_VIEW}, "sections['Due'] is written by code"),
    ("regenerated_section_shrank_is_a_warning", _typed_case(
        "goal", state=_LONG_PROGRESS, session=tuple(range(1, 21)), sections={**_TYPED["goal"][2], "Progress": "Ok."}),
     {FoldCheck.REGENERATED_SECTION_SHRANK}, "'Progress' went from 310 to 3 characters after a 20-turn session"),
    ("item_fields_invalid_added", _typed_case("goal", items=[{"op": "add", "id": "MS2",
                                                              "text": "· Milestone two · someday · open"}]),
     {FoldCheck.ITEM_FIELDS_INVALID}, "item MS2: '· Milestone two · someday · open' does not parse as <id> · "
     "milestone · target:date · status"),
    ("item_fields_invalid_old_is_a_warning", _typed_case(
        "goal", state=GOAL_STATE.replace("2026-11-20 · open", "soon · open")),
     {FoldCheck.ITEM_FIELDS_INVALID}, "item MS1 does not parse"),
    ("status_missing", _typed_case("goal", status=None),
     {FoldCheck.STATUS_MISSING}, "status is missing; propose one of ['active', 'paused', 'reached', 'dropped']"),
    ("status_unknown", _typed_case("goal", status="finished"),
     {FoldCheck.STATUS_UNKNOWN}, "status 'finished' is not allowed here: one of"),
    ("status_unknown_on_an_untyped_template", _result_case(_fold_today(status="active")),
     {FoldCheck.STATUS_UNKNOWN}, "none (this template has no status)"),
    ("decision_retire_no_reason", _typed_case("goal", items=[{"op": "retire", "id": "D1"}]),
     {FoldCheck.DECISION_RETIRE_NO_REASON}, "retiring decision D1 needs a reason"),
    ("decision_superseder_unknown", _typed_case(
        "goal", items=[{"op": "retire", "id": "D1", "reason": "superseded by D9"}]),
     {FoldCheck.DECISION_SUPERSEDER_UNKNOWN}, "decision D1 is superseded by D9, which is not a decision in force"),
    ("append_outside_notes_no_notes", _typed_case("case", appends={"topics/topic-alpha.md": ["Point one."]}),
     {FoldCheck.APPEND_OUTSIDE_NOTES}, "the fold appends to no file in this template"),
    ("append_outside_notes_other_folder", _typed_case("area", appends={"chapters/one.md": ["Point one."]}),
     {FoldCheck.APPEND_OUTSIDE_NOTES}, "appends['chapters/one.md']: the fold appends to 'topics/<topic>.md'"),
    ("topic_note_missing", _typed_case("area", notes=()),
     {FoldCheck.TOPIC_NOTE_MISSING}, "topic T1: topics/topic-alpha.md is not an existing note"),
    ("topic_note_missing_no_link", _typed_case("area", items=[{"op": "add", "id": "T2", "text": "· Topic beta · -"}]),
     {FoldCheck.TOPIC_NOTE_MISSING}, "topic T2: no note link is not an existing note"),
    ("contradiction_flagged_is_a_warning", _typed_case(
        "work", log=["- 2026-11-02 [contradiction] C2 drafted against C1"]),
     {FoldCheck.CONTRADICTION_FLAGGED}, "flagged by the fold: C2 drafted against C1"),
    ("contradiction_not_logged", _typed_case("case", records=[{"op": "add", "id": "EV2", "fields": {
        "event_date": "2026-10-03", "entry_date": "2026-11-02", "event": "Event two, contradicts EV1",
        "provenance": "document"}}]),
     {FoldCheck.CONTRADICTION_NOT_LOGGED}, "chronology.md: EV2 contradicts EV1; add a [contradiction] log line"),
    ("record_unknown_prefix", _typed_case("goal", records=[{"op": "add", "id": "ZZ1", "fields": {"name": "x"}}]),
     {FoldCheck.RECORD_UNKNOWN_PREFIX}, "record ZZ1: no registry has its prefix; prefixes: ['CH', 'Q', 'M']"),
    ("record_add_exists", _typed_case("goal", records=[{"op": "add", "id": "CH1", "fields": {"name": "Name"}}]),
     {FoldCheck.RECORD_ADD_EXISTS}, "record CH1 already exists in characters.md"),
    ("record_unknown_id", _typed_case("goal", records=[{"op": "deactivate", "id": "CH9"}]),
     {FoldCheck.RECORD_UNKNOWN_ID}, "record CH9 (deactivate) is not in characters.md"),
    ("record_edited_twice", _typed_case("goal", records=[
        {"op": "update", "id": "CH2", "fields": {"role": "guide"}}, {"op": "deactivate", "id": "CH2"}]),
     {FoldCheck.RECORD_EDITED_TWICE}, "record CH2 is edited more than once"),
    ("record_field_unknown", _typed_case("goal", records=[{"op": "update", "id": "CH2", "fields": {"mood": "x"}}]),
     {FoldCheck.RECORD_FIELD_UNKNOWN}, "record CH2: characters.md has no field 'mood'"),
    ("record_field_invalid_missing_name", _typed_case("goal", records=[
        {"op": "add", "id": "CH3", "fields": {"role": "guide"}}]),
     {FoldCheck.RECORD_FIELD_INVALID}, "record CH3: 'name' = '' is not valid for 'name'"),
    ("record_field_invalid_date", _typed_case(
        "goal", registries=_goal_registries(
            review=review(1, "Item one", box="2", due="2026-11-05", reviewed="2026-11-03", result="pass")),
        records=[{"op": "update", "id": "Q1", "fields": {"last_reviewed": "yesterday"}}]),
     {FoldCheck.RECORD_FIELD_INVALID, FoldCheck.REGISTRY_DATE_IN_FUTURE},
     "'last_reviewed' = 'yesterday' is not valid for 'last_reviewed:date'"),
    ("record_field_invalid_unparsed_deactivate", _typed_case(
        "goal", registries=_goal_registries(characters=_CH + "\nCH3 · Name three"),
        records=[{"op": "deactivate", "id": "CH3"}]),
     {FoldCheck.RECORD_FIELD_INVALID, FoldCheck.REGISTRY_LINE_MALFORMED}, "record CH3 does not parse"),
    ("record_code_field", _typed_case("goal", records=[{"op": "update", "id": "Q1", "fields": {"box": "5"}}]),
     {FoldCheck.RECORD_CODE_FIELD}, "record Q1: 'box' is written by code"),
    ("record_status_invalid_merged_by_update", _typed_case("goal", records=[
        {"op": "update", "id": "CH2", "fields": {"status": "merged→CH1"}}]),
     {FoldCheck.RECORD_STATUS_INVALID}, "'merged' is set by a merge edit"),
    ("record_status_invalid_no_inactive", _typed_case("goal", records=[{"op": "deactivate", "id": "M1"}]),
     {FoldCheck.RECORD_STATUS_INVALID}, "record M1: mistakes.md has no 'inactive' status"),
    ("record_append_only", _typed_case("case", records=[{"op": "update", "id": "EV1", "fields": {"event": "x"}}]),
     {FoldCheck.RECORD_APPEND_ONLY}, "record EV1: chronology.md is append-only"),
    ("record_merge_invalid_into_newer", _typed_case("goal", records=[{"op": "merge", "id": "CH1", "into": "CH2"}]),
     {FoldCheck.RECORD_MERGE_INVALID}, "merge CH1 into CH2: CH2 is newer than CH1"),
    ("record_merge_invalid_into_itself", _typed_case("goal", records=[{"op": "merge", "id": "CH2", "into": "CH2"}]),
     {FoldCheck.RECORD_MERGE_INVALID}, "CH2 is not another readable record"),
    ("record_merge_invalid_into_merged", _typed_case(
        "goal", registries=_goal_registries(characters=_CH.replace("Alias one · lead · - · active",
                                                                   "Alias one · lead · - · merged→CH2")
                                            + "\n" + character(3, "Name three")),
        records=[{"op": "merge", "id": "CH3", "into": "CH1"}]),
     {FoldCheck.RECORD_MERGE_INVALID}, "CH1 is itself merged"),
    ("record_merge_invalid_no_merged_status", _typed_case(
        "goal", registries=_goal_registries(mistakes=mistake(1, "Mistake one") + "\n" + mistake(2, "Mistake two")),
        records=[{"op": "merge", "id": "M2", "into": "M1"}]),
     {FoldCheck.RECORD_MERGE_INVALID}, "mistakes.md has no 'merged' status"),
    ("registry_id_duplicate", _typed_case("goal", registries=_goal_registries(
        characters=_CH + "\n" + character(2, "Name two"))),
     {FoldCheck.REGISTRY_ID_DUPLICATE}, "characters.md: CH2 leads 2 lines"),
    ("registry_line_malformed", _typed_case("goal", registries=_goal_registries(
        characters=_CH.replace("Name two · - · lead", "Name two · lead"))),
     {FoldCheck.REGISTRY_LINE_MALFORMED}, "line 'CH2 · Name two · lead · - · active · 2026-11-01 · - · owner' does "
     "not parse as <id> · name · aliases · role"),
    ("registry_id_vanished", _registry_case(character(2, "Name two"), "CH1", GOAL_TEMPLATE, seen=_CH),
     {FoldCheck.REGISTRY_ID_VANISHED}, "characters.md: CH1 was there at the previous fold and is gone"),
    ("registry_row_changed", _registry_case(event(1, "2026-10-01", "Event one, edited"), "EV1", CASE_TEMPLATE,
                                            seen=CHRONOLOGY),
     {FoldCheck.REGISTRY_ROW_CHANGED}, "chronology.md: row EV1 changed since the previous fold"),
    ("registry_record_restored_is_a_warning", _typed_case("goal", registries=_goal_registries(
        characters=character(2, "Name two"))),
     {FoldCheck.REGISTRY_RECORD_RESTORED}, "CH1 had been removed since the previous fold; restored"),
    ("registry_merged_target_unknown", _typed_case("goal", registries=_goal_registries(
        characters=_CH.replace("Name two · - · lead · - · active", "Name two · - · lead · - · merged→CH9"))),
     {FoldCheck.REGISTRY_MERGED_TARGET_UNKNOWN}, "CH2 is merged into CH9, which is not another record"),
    ("registry_duplicate_name", _typed_case("goal", records=[
        {"op": "add", "id": "CH3", "fields": {"name": "alias ONE"}}]),
     {FoldCheck.REGISTRY_DUPLICATE_NAME}, "new record CH3 shares a name or alias with CH1"),
    ("registry_code_field_reset_is_a_warning", _typed_case("goal", registries=_goal_registries(
        review=review(1, "Item one", box="7", due="2026-11-05", reviewed="2026-11-01", result="pass"))),
     {FoldCheck.REGISTRY_CODE_FIELD_RESET}, "review.md: Q1 had an invalid ['box']; reset"),
    ("chronology_ref_unknown", _typed_case("case", records=[{"op": "add", "id": "EV2", "fields": {
        "event_date": "2026-10-03", "entry_date": "2026-11-02", "event": "Event two, corrects EV7",
        "provenance": "owner"}}]),
     {FoldCheck.CHRONOLOGY_REF_UNKNOWN}, "chronology.md: EV2 names EV7, which is not a row of this file"),
]

# --- C1 review round: the checks fail closed ---------------------------------------------------------------------------

_CYCLE = character(1, "Name one", status="merged→CH2") + "\n" + character(2, "Name two", status="merged→CH1")

CHECK_CASES += [
    ("item_id_duplicate_in_any_spelling", _typed_case("goal", state=GOAL_STATE.replace(
        "MS1 · Milestone one · 2026-11-20 · open",
        "MS1 · Milestone one · 2026-11-20 · open\nMS01 · Milestone copy · 2026-11-21 · open")),
     {FoldCheck.ITEM_ID_DUPLICATE}, "item MS1 leads 2 lines of state.md (['MS1', 'MS01'])"),
    ("item_id_not_canonical", _typed_case("goal", items=[{"op": "add", "id": "D03", "text": '· decision three · '
                                                          '2026-11-02 · "decision three"'}],
                                          log=[C1_LOG, "- 2026-11-02 [decision] D03 decision three"]),
     {FoldCheck.ITEM_ID_NOT_CANONICAL}, "item D03: write it D3 (no leading zero)"),
    ("record_review_by_fold", _typed_case("goal", records=[
        {"op": "update", "id": "Q1", "fields": {"last_result": "fail"}}]),
     {FoldCheck.RECORD_REVIEW_BY_FOLD}, "record Q1: 'last_result' is recorded by the agent in the session"),
    ("registry_merge_chain", _registry_case(_CYCLE, "CH1", GOAL_TEMPLATE, seen=_CYCLE),
     {FoldCheck.REGISTRY_MERGE_CHAIN}, "CH1 is merged into CH2, which is itself merged"),
    ("registry_date_in_future", _typed_case("goal", registries=_goal_registries(
        review=review(1, "Item one", box="2", due="2026-11-05", reviewed="2026-11-03", result="pass"))),
     {FoldCheck.REGISTRY_DATE_IN_FUTURE}, "review.md: Q1 was reviewed on 2026-11-03, after the fold day 2026-11-02"),
]


# --- C1 review round 3: a defect of the old state never blocks the fold ----------------------------------------------

_PADDED_CH3 = character(3, "Name three").replace("CH3", "CH03")

CHECK_CASES += [
    ("registry_line_not_record_in_a_written_file", _registry_case(_CH + "\nloose note", "CH1", GOAL_TEMPLATE, seen=_CH),
     {FoldCheck.REGISTRY_LINE_NOT_RECORD}, "characters.md: line 'loose note' is led by no CH id"),
    ("registry_line_quarantined_is_a_warning", _typed_case("goal", registries=_goal_registries(
        characters=_CH + "\nloose note")),
     {FoldCheck.REGISTRY_LINE_QUARANTINED}, "characters.md: line 'loose note' is led by no CH id; moved to the log"),
    ("registry_id_canonicalised_is_a_warning", _typed_case("goal", registries=_goal_registries(
        characters=_CH + "\n" + _PADDED_CH3)),
     {FoldCheck.REGISTRY_ID_CANONICALISED}, "characters.md: CH03 was written with a leading zero; renamed CH3"),
    ("log_quarantined_by_model", _typed_case("goal", log=[C1_LOG, "- 2026-11-02 [quarantined] characters.md: x"]),
     {FoldCheck.LOG_RETIRED_BY_MODEL}, "[quarantined] lines are written by code"),
]


# --- knowledge kept across sessions: a decision's basis, a material's ref ---------------------------------------------

OWNER_SAID = ("From now on decision three holds.",)
_D3_LOG = "- 2026-11-02 [decision] D3 taken on the owner's word"
MATERIALS_TEMPLATE = compose(GOAL, ("catalogue", {"kind": "materials", "fields": ("ref", "use")}))
_MA1 = ("MA1 · Material one · - · workspace:projects/demo-project/materials/one.md · Use one · - · active · "
        "2026-11-01 · - · owner")


def _decision_case(text: str, *, log: Any = (C1_LOG, _D3_LOG), owner_turns: Any = OWNER_SAID,
                   template: ProjectTemplate = GOAL_TEMPLATE) -> Case:
    def run() -> List[FoldViolation]:
        fold = _typed_fold("goal", items=[{"op": "add", "id": "D3", "text": text}], log=list(log))
        result = apply_fold(GOAL_STATE, parse_fold_output(json.dumps(fold)), template, SESSION, C1_DAY,
                            registries=_goal_registries(), project_name="Demo project", owner_turns=owner_turns)
        return list(result.violations) + list(result.warnings)
    return run


# Code writes the `[decision]` line of each decision added (`render_items`); only a template whose log takes no
# `decision` tag leaves it unwritten, and there the check still refuses the decision.
_NO_DECISION_TAG = dataclasses.replace(GOAL_TEMPLATE, log_tags=tuple(t for t in GOAL_TEMPLATE.log_tags
                                                                     if t != "decision"))


def _material_case(paths: Any) -> Case:
    def run() -> List[FoldViolation]:
        state = _state_of(MATERIALS_TEMPLATE, GOAL_BODIES)
        result = apply_fold(state, parse_fold_output(json.dumps(_typed_fold("goal"))), MATERIALS_TEMPLATE, SESSION,
                            C1_DAY, registries={"materials.md": RegistryInput(_MA1, seen="")},
                            project_name="Demo project", project_paths=paths)
        return list(result.violations) + list(result.warnings)
    return run


CHECK_CASES += [
    ("decision_basis_ungrounded", _decision_case("Decision three · 2026-11-02 · the owner wants it"),
     {FoldCheck.DECISION_BASIS_UNGROUNDED}, "decision D3: basis 'the owner wants it' is neither the owner's words"),
    ("decision_quote_not_owners", _decision_case('Decision three · 2026-11-02 · "decision four holds"'),
     {FoldCheck.DECISION_QUOTE_NOT_OWNERS}, "decision D3: the quote 'decision four holds' is not in any owner turn"),
    ("decision_without_owner_turn", _decision_case('Decision three · 2026-11-02 · "decision three holds"',
                                                   owner_turns=()),
     {FoldCheck.DECISION_WITHOUT_OWNER_TURN}, "decision D3: this session holds no owner turn"),
    ("decision_not_logged", _decision_case('Decision three · 2026-11-02 · "decision three holds"', log=(C1_LOG,),
                                           template=_NO_DECISION_TAG),
     {FoldCheck.DECISION_NOT_LOGGED}, "decision D3 is added without a [decision] log line naming D3"),
    ("material_ref_missing", _material_case(()),
     {FoldCheck.MATERIAL_REF_MISSING}, "materials.md: MA1: workspace:projects/demo-project/materials/one.md names no "
     "file of this project's folder"),
]


# --- ways of working: the Now list's cap, the agent's own Agenda ------------------------------------------------------

W_AGENDA_TEMPLATE = compose(GOAL)     # the Goal fixture holds the Agenda: move! · trigger! · since:date!, cap 5
W_AGENDA_STATE = _state_of(W_AGENDA_TEMPLATE, {**GOAL_BODIES, "Agenda": "AG1 · Move one · Trigger one · 2026-11-01"})


def _agenda_case(retire: Dict[str, Any]) -> Case:
    fold = _typed_fold("goal", items=[retire])
    return lambda: list(apply_fold(W_AGENDA_STATE, parse_fold_output(json.dumps(fold)), W_AGENDA_TEMPLATE, SESSION,
                                   C1_DAY, registries={}, project_name="Demo project").violations)


CHECK_CASES += [
    ("regenerated_section_too_long", _typed_case("goal", sections={
        **_TYPED["goal"][2], "Next step": "Task one.\nTask two.\nTask three.\nTask four."}),
     {FoldCheck.REGENERATED_SECTION_TOO_LONG}, "sections['Next step'] holds 4 lines, over its cap of 3"),
    ("agenda_retire_no_reason", _agenda_case({"op": "retire", "id": "AG1"}),
     {FoldCheck.AGENDA_RETIRE_NO_REASON}, "retiring agenda item AG1 needs a reason"),
]


CHECK_CASES += [
    ("status_set_by_close_only", _typed_case("goal", status="reached"),
     {FoldCheck.STATUS_SET_BY_CLOSE_ONLY}, "status 'reached' is set only by the owner's close"),
]


CHECK_CASES += [
    ("thread_too_long",
     lambda: list(apply_fold(STATE, parse_fold_output(json.dumps(_fold(thread="x" * (THREAD_MAX_CHARS + 1)))),
                             TEMPLATE, SESSION, FOLD_DAY).violations),
     {FoldCheck.THREAD_TOO_LONG}, f"thread is {THREAD_MAX_CHARS + 1} characters, over the cap of {THREAD_MAX_CHARS}"),
]


# --- a family's fold: the area with one open goal subproject (the Garden shed, S1) -----------------------------------

def _family_case(parts: Dict[str, Any]) -> Case:
    """Violations and warnings of the area's typed fold with `parts` as its `subprojects` key, folding S1."""
    from datetime import datetime, timezone

    from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
    from src.domain.project_mode import ProjectModeEntry
    from src.domain.subproject import Subproject
    from src.domain.subproject_fold import FoldChild, apply_family_fold

    def run() -> List[FoldViolation]:
        at = datetime(2026, 11, 1, tzinfo=timezone.utc)
        shed = Subproject(id="S1", title="Garden shed", description="A dry garden shed, felt 10 m2", template="goal",
                          modes=[ProjectModeEntry(mode="goal-dispatcher", since=at, generation=0)], created_at=at,
                          generation=1, proposal="K7")
        child = FoldChild(shed, load_project_packages(PROJECT_PACKAGES_ROOT).compose_child("demo-project", "goal"))
        result = apply_family_fold(AREA_STATE, parse_fold_output(json.dumps(_typed_fold("area", subprojects=parts))),
                                   AREA_TEMPLATE, [child], {}, SESSION, C1_DAY,
                                   registries={"sources.md": RegistryInput("", seen="")},
                                   note_paths=("topics/topic-alpha.md",), project_name="Demo project")
        return list(result.violations) + list(result.warnings)
    return run


_SHED_PART = {"sections": {"Focus": "The roof.", "Progress": "Walls are up.", "Next step": "Order the felt."},
              "items": [], "status": "active"}

CHECK_CASES += [
    ("subproject_part_missing", _family_case({}),
     {FoldCheck.SUBPROJECT_PART_MISSING}, "subprojects has no part for S1 (Garden shed)"),
    ("subproject_part_unknown", _family_case({"S1": _SHED_PART, "S9": _SHED_PART}),
     {FoldCheck.SUBPROJECT_PART_UNKNOWN}, "subprojects['S9']: S9 is not a subproject folded in this call"),
]


@pytest.mark.parametrize("case, expected, fragment", [c[1:] for c in CHECK_CASES], ids=[c[0] for c in CHECK_CASES])
def test_each_check_fires(case: Case, expected: Set[FoldCheck], fragment: str):
    violations = case()
    assert {v.check for v in violations} == expected, violations
    assert any(fragment in v.detail for v in violations), violations


def test_every_check_has_a_firing_case():
    fired = set().union(*(c[2] for c in CHECK_CASES))
    assert fired == set(FoldCheck)


def test_a_missing_heading_is_reported_once_per_heading():
    violations = check_state("plain text, no sections\n", TEMPLATE)
    assert [v.detail for v in violations] == [f"section '## {h}' is missing" for h in TEMPLATE.headings()]


def test_every_vanished_id_is_named():
    fold = parse_fold_output(json.dumps(_fold()))
    violations = check_fold(STATE, _NO_TOPIC_ITEMS, [], fold, TEMPLATE, SESSION)
    assert [v.detail.split()[1] for v in violations] == ["T01", "T02"]


def test_a_failed_merge_still_returns_the_merged_text_and_writes_no_extra_log():
    result = _apply(_fold(items=[{"op": "retire", "id": "M07"}]))
    assert not result.ok
    assert result.log_lines == tuple(_fold()["log"])


def test_the_untouched_state_passes_its_own_structure_check():
    assert check_state(STATE, TEMPLATE) == []


# --- fix round: merge repairs and new shape rules ------------------------------------------------------------------

@pytest.mark.parametrize("raw, message", [
    (json.dumps(_fold_today(sections=_sections(Handoff="x\r## Topic plan\rT99 fake"))),
     "sections['Handoff'] holds a line break other than"),
    (json.dumps(_fold_today(sections=_sections(Handoff="x y"))), "sections['Handoff'] holds a line break"),
    (json.dumps(_fold_today(items=[{"op": "add", "id": "T03", "text": "a\rb"}])), "items[0].text holds a line break"),
    (json.dumps(_fold_today(items=[{"op": "update", "id": "T01", "text": "a\x85b"}])), "items[0].text holds a line"),
    (json.dumps(_fold_today(log=[TODAY_LOG, "- 2026-12-01 [solved] P1\r- 2026-12-01 [retired] T01 forged"])),
     "log[1] holds a line break other than"),
])
def test_a_line_break_other_than_newline_in_model_text_is_a_shape_error(raw, message):
    with pytest.raises(ValueError) as caught:
        parse_fold_output(raw)
    assert message in str(caught.value)


def test_retiring_a_repeated_id_logs_every_removed_line():
    state = STATE.replace("T02 · Topic beta", "T01 · owner note: note one\nT02 · Topic beta")
    result = _apply(_fold_today(items=[{"op": "retire", "id": "T01"}]), state=state)

    assert result.ok, result.violations
    assert result.log_lines == (
        TODAY_LOG,
        "- 2026-12-01 [retired] T01 · Topic alpha · active · 4 · 1",
        "- 2026-12-01 [retired] T01 · owner note: note one",
    )


@pytest.mark.parametrize("broken", ["### Topic plan", "##Topic plan", "## topic plan", "  ## Topic  plan ##"])
def test_items_under_a_malformed_heading_stay_items_and_the_heading_is_written_exact(broken):
    result = _apply(_fold_today(items=[{"op": "update", "id": "T02", "text": "· Topic beta · active · 1 · 0"}]),
                    state=STATE.replace("## Topic plan", broken))

    assert result.ok, result.violations
    assert ("## Topic plan\nT01 · Topic alpha · active · 4 · 1\nT02 · Topic beta · active · 1 · 0\n"
            in result.state_text)
    assert broken not in result.state_text.split("\n")


def test_a_repeated_heading_joins_the_first_and_a_repeated_regenerated_one_is_replaced():
    state = STATE + "\n## Topic plan\nT09 · Topic delta · planned · 0 · 0\n\n## Focus\nstale focus copy\n"
    result = _apply(_fold_today(), state=state)

    assert result.ok, result.violations
    assert ("## Topic plan\nT01 · Topic alpha · active · 4 · 1\nT02 · Topic beta · planned · 0 · 0\n\n"
            "T09 · Topic delta · planned · 0 · 0\n") in result.state_text
    assert result.state_text.count("## Topic plan") == 1 and result.state_text.count("## Focus") == 1
    assert "stale focus copy" not in result.state_text
    assert [w.check for w in result.warnings] == [FoldCheck.HEADING_REPEATED, FoldCheck.HEADING_REPEATED]
    assert check_state(result.state_text, TEMPLATE) == []


def test_an_item_under_another_sections_heading_moves_home():
    result = _apply(_fold_today(), state=_MISPLACED)

    assert result.ok, result.violations
    assert ("## Topic plan\nT01 · Topic alpha · active · 4 · 1\nT02 · Topic beta · planned · 0 · 0\n"
            "T05 · moved row\n\n## Recurring mistakes") in result.state_text
    assert "## Decisions in force\nD01 · decision one\n\n## Open questions" in result.state_text


def test_a_bulleted_item_is_edited_by_id_and_retired_in_canonical_form():
    state = STATE.replace("T01 · Topic", "- T01 · Topic").replace("M01 · mis", "* M01 · mis")
    result = _apply(_fold_today(items=[{"op": "update", "id": "T01", "text": "· Topic alpha · done · 6 · 0"},
                                       {"op": "retire", "id": "M01"}]), state=state)

    assert result.ok, result.violations
    assert "## Topic plan\nT01 · Topic alpha · done · 6 · 0\nT02" in result.state_text
    assert result.log_lines[-1] == ("- 2026-12-01 [retired] M01 · mistake one · seen 3 · 2026-11-20 · "
                                    "rule one")


def test_plain_lines_in_an_itemised_section_count_for_nothing_and_hide_no_id():
    ideas = "\n".join(f"plain line {i}" for i in range(5))
    result = _apply(_fold_today(items=[{"op": "retire", "id": "T02"}]),
                    state=STATE.replace("T02 · Topic beta", ideas + "\nT02 · Topic beta"))

    assert result.ok, result.violations  # five plain lines, cap 3: they are not items
    assert result.log_lines[-1] == "- 2026-12-01 [retired] T02 · Topic beta · planned · 0 · 0"


def test_a_log_line_dated_within_the_session_passes():
    fold = parse_fold_output(json.dumps(_fold_today(log=["- 2026-11-30 [solved] P004", TODAY_LOG])))
    result = apply_fold(STATE, fold, TEMPLATE, SESSION, FOLD_DAY, session_start=date(2026, 11, 30))
    assert result.ok, result.violations


def test_an_id_not_retired_earlier_may_be_added():
    fold = parse_fold_output(json.dumps(_fold_today(items=[{"op": "add", "id": "T03", "text": "· Topic gamma"}])))
    result = apply_fold(STATE, fold, TEMPLATE, SESSION, FOLD_DAY, retired_ids={"T05"})
    assert result.ok, result.violations


# --- C1: the fold on composed types ----------------------------------------------------------------------------------

def test_the_fold_json_takes_status_records_and_appends():
    fold = parse_fold_output(json.dumps(_typed_fold(
        "area", status=" dormant ", records=[{"op": "deactivate", "id": "SR1"}],
        appends={"topics/topic-alpha.md": ["Point one.", "Point two."]},
        items=[{"op": "retire", "id": "T1", "reason": "covered elsewhere"}])))
    assert fold.status == "dormant"
    assert [(r.op.value, r.record_id) for r in fold.records] == [("deactivate", "SR1")]
    assert fold.appends == {"topics/topic-alpha.md": ("Point one.", "Point two.")}
    assert fold.items == (ItemEdit(ItemOp.RETIRE, "T1", reason="covered elsewhere"),)


@pytest.mark.parametrize("changes, message", [
    ({"status": 3}, "fold output: status must be one non-empty line"),
    ({"status": "  "}, "fold output: status must be one non-empty line"),
    ({"records": {}}, "'records' must be a list"),
    ({"appends": ["topics/a.md"]}, "'appends' must be an object of note path -> lines"),
    ({"appends": {"topics/a.md": []}}, "appends['topics/a.md'] must be a non-empty list of lines"),
    ({"appends": {"topics/a.md": ["a\rb"]}}, "appends['topics/a.md'][0] holds a line break other than"),
    ({"appends": {"topics/a.md": ["a\nb"]}}, "appends['topics/a.md'][0] must be one non-empty line"),
    ({"items": [{"op": "retire", "id": "D1", "reason": ""}]}, "items[0].reason must be one non-empty line"),
    ({"items": [{"op": "add", "id": "D3", "text": "· decision three", "reason": "x"}]},
     "items[0]: only a retire edit carries a reason"),
])
def test_a_bad_typed_field_is_a_shape_error_naming_it(changes, message):
    with pytest.raises(ValueError) as caught:
        parse_fold_output(json.dumps(_typed_fold("goal", **changes)))
    assert message in str(caught.value)


@pytest.mark.parametrize("kind", ["goal", "area", "case", "work"])
def test_each_types_clean_fold_passes_without_a_warning(kind):
    result = _typed_apply(kind, _typed_fold(kind))
    assert result.ok, result.violations
    assert result.warnings == ()
    assert result.status == _TYPED[kind][3]
    assert result.registry_texts == {} and result.appends == {}


def test_the_goals_code_views_are_written_by_code():
    result = _typed_apply("goal", _typed_fold("goal", items=[
        {"op": "add", "id": "MS2", "text": "· Milestone two · 2026-11-04 · open"}]))
    assert result.ok, result.violations
    assert ("## Passport\nname: Demo project\ntype: goal\nstatus: active\nlast fold: 2026-11-02\n"
            "open items: 4 (Milestones 2, Decisions in force 2)\ndue: 1, nearest 2026-11-04 (in 2 days)\n\n"
            "## Brief\n") in result.state_text
    assert "## Due\nMS2 · Milestone two · 2026-11-04 · in 2 days\n\n## Milestones\n" in result.state_text
    assert "## Recurring mistakes\nM1 · Mistake one · seen 2 · Rule one\n\n## Handoff\n" in result.state_text


def test_code_views_equal_the_views_apply_fold_writes():
    from src.domain.project_fold import code_views, item_ids
    from src.domain.project_registry import read_registry
    result = _typed_apply("goal", _typed_fold("goal"))
    assert result.ok, result.violations
    template = GOAL_TEMPLATE
    records = {}
    for ledger in template.registries():
        text = result.registry_texts.get(ledger.path, _goal_registries()[ledger.path].current)
        records[ledger.path] = tuple((r.record_id, r.fields) for r in read_registry(text, ledger) if r.fields)
    views = code_views(result.state_text, template, "active", C1_DAY, records, "Demo project")
    assert set(views) == {"Passport", "Due", "Recurring mistakes"}
    for heading, text in views.items():
        assert f"## {heading}\n{text.strip()}\n" in result.state_text
    assert {"MS1", "D1", "D2"} <= item_ids(result.state_text, template)


def test_a_review_due_within_the_learning_window_shows_in_due():
    reviews = review(1, "Item one", box="2", due="2026-11-04")
    registries = {**_goal_registries(), "review.md": RegistryInput(reviews, seen=reviews)}
    result = _typed_apply("goal", _typed_fold("goal"), registries=registries)
    assert result.ok, result.violations
    assert "## Due\nQ1 · Item one · 2026-11-04 · in 2 days\n" in result.state_text


def test_the_cases_due_and_gaps_come_from_deadlines_and_the_chronology():
    chronology = CHRONOLOGY + event(2, "2026-06-01", "Event two") + "\n"
    result = _typed_apply("case", _typed_fold("case"),
                          registries={"chronology.md": RegistryInput(chronology, seen=chronology)})
    assert result.ok, result.violations
    assert "## Due\nDL1 · Deadline one · 2026-11-10 · in 8 days\n" in result.state_text
    assert "## Gaps\n2026-06-01 to 2026-10-01: no events for 122 days\n" in result.state_text


def test_the_areas_due_lists_a_recurring_check_past_its_cadence_and_a_work_has_no_due():
    area = _typed_apply("area", _typed_fold("area"))
    assert "## Due\nRC1 · Check one · 2026-10-27 · 6 days overdue\n" in area.state_text
    work = _typed_apply("work", _typed_fold("work"))
    assert "## Due" not in work.state_text and "## Passport\nname: Demo project\ntype: work\n" in work.state_text


def test_a_superseded_decision_retires_with_its_reason_in_the_log():
    result = _typed_apply("goal", _typed_fold("goal", items=[
        {"op": "retire", "id": "D1", "reason": "superseded by D2"}]))
    assert result.ok, result.violations
    assert result.log_lines[-1] == "- 2026-11-02 [retired] D1 · decision one (reason: superseded by D2)"


def test_a_retired_item_listed_in_the_old_due_view_raises_no_warning():
    result = _typed_apply("goal", _typed_fold("goal", items=[
        {"op": "retire", "id": "MS1", "reason": "dropped by the owner"}]))
    assert result.ok, result.violations
    assert result.warnings == ()
    assert "## Due\nNothing due.\n" in result.state_text


def test_an_append_creates_the_note_a_new_topic_links():
    fold = _typed_fold("area", items=[{"op": "add", "id": "T2", "text": "· Topic beta · topics/topic-beta.md"}],
                       appends={"topics/topic-beta.md": ["Point one."]})
    result = _typed_apply("area", fold)
    assert result.ok, result.violations
    assert result.appends == {"topics/topic-beta.md": ("### 2026-11-02 (fold)", "Point one.")}


def test_a_logged_contradiction_passes_and_stays_flagged():
    fold = _typed_fold("case", log=["- 2026-11-02 [contradiction] EV2 contradicts EV1; both kept"], records=[
        {"op": "add", "id": "EV2", "fields": {"event_date": "2026-10-03", "entry_date": "2026-11-02",
                                              "event": "Event two, contradicts EV1", "provenance": "member"}}])
    result = _typed_apply("case", fold)
    assert result.ok, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.CONTRADICTION_FLAGGED]
    assert result.registry_texts["chronology.md"].endswith(
        "EV2 · 2026-10-03 · 2026-11-02 · Event two, contradicts EV1 · - · member · -\n")


def test_a_registry_edit_comes_back_as_the_new_text():
    result = _typed_apply("goal", _typed_fold("goal", records=[
        {"op": "add", "id": "CH3", "fields": {"name": "Name three", "provenance": "member"}}]))
    assert result.ok, result.violations
    assert list(result.registry_texts) == ["characters.md"]
    assert result.registry_texts["characters.md"].endswith(
        "\nCH3 · Name three · - · - · - · active · - · - · member")


def test_a_template_registry_without_input_is_a_caller_error():
    with pytest.raises(ValueError, match="registry characters.md: no input given"):
        _typed_apply("goal", _typed_fold("goal"), registries={})


# --- C1 review round: probes of checks that passed what they should refuse ---------------------------------------------

def _checks(result: FoldApplication) -> Set[FoldCheck]:
    return {v.check for v in result.violations}


# Whether a field may be empty is the template's word only (`!`); the type's FOLD.md tells the model when to leave the
# date its Due view reads empty (a Goal milestone with no target is `-`), and the view skips such an item. The Area
# template marks its cadence `!` (owner, 2026-12-08): test_an_area_check_without_a_cadence_is_refused.
# A `!` field stays enforced: test_the_agenda_holds_five_moves_with_a_trigger_and_a_day_and_retires_each_with_its_reason.
@pytest.mark.parametrize("kind, heading, item, line", [
    ("case", "Deadlines", {"op": "add", "id": "DL2", "text": "- · Deadline two · - · - · open"},
     "DL2 - · Deadline two · - · - · open"),
    ("goal", "Milestones", {"op": "add", "id": "MS2", "text": "Milestone two · - · open"},
     "MS2 Milestone two · - · open"),
])
def test_an_item_without_the_date_its_due_view_reads_folds_and_is_never_due(kind, heading, item, line):
    result = _typed_apply(kind, _typed_fold(kind, items=[item]))
    assert result.ok, result.violations
    assert _checks(result) == set() and list(result.warnings) == []
    assert line in result.state_text.split(f"## {heading}")[1].split("##")[0].splitlines()
    assert item["id"] not in result.state_text.split("## Due")[1].split("##")[0]


@pytest.mark.parametrize("op, item_id", [("add", "RC2"), ("update", "RC1")])
def test_an_area_check_without_a_cadence_is_refused(op, item_id):
    result = _typed_apply("area", _typed_fold("area", items=[{"op": op, "id": item_id, "text": "Check two · - · -"}]))
    assert not result.ok
    assert _checks(result) == {FoldCheck.ITEM_FIELDS_INVALID}


def test_an_old_area_check_without_a_cadence_folds_with_a_warning_and_is_never_due():
    old_line = "RC1 · Check one · - · 2026-10-20"
    old = AREA_STATE.replace("RC1 · Check one · 1w · 2026-10-20", old_line)
    assert old != AREA_STATE
    result = _typed_apply("area", _typed_fold("area"), state=old)
    assert result.ok, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.ITEM_FIELDS_INVALID]
    assert old_line in result.state_text.split("## Recurring checks")[1].split("##")[0].splitlines()
    assert "RC1" not in result.state_text.split("## Due")[1].split("##")[0]


def test_an_old_milestone_without_a_target_folds_without_a_warning_and_is_never_due():
    result = _typed_apply("goal", _typed_fold("goal"), state=GOAL_STATE.replace("2026-11-20 · open", "- · open"))
    assert result.ok, result.violations
    assert list(result.warnings) == []
    assert "MS1 · Milestone one · - · open" in result.state_text.split("## Milestones")[1].split("##")[0].splitlines()
    assert "MS1" not in result.state_text.split("## Due")[1].split("##")[0]


@pytest.mark.parametrize("reason", ["Superseded by D99", "SUPERSEDED  BY D99", "superseded by D99"])
def test_superseded_by_is_read_in_any_case(reason):
    result = _typed_apply("goal", _typed_fold("goal", items=[{"op": "retire", "id": "D1", "reason": reason}]))
    assert _checks(result) == {FoldCheck.DECISION_SUPERSEDER_UNKNOWN}


def test_the_superseder_must_be_a_decision_in_force_not_an_id_elsewhere():
    in_brief = GOAL_STATE.replace("## Brief\n", "## Brief\nD9 owner note\n")
    result = _typed_apply("goal", _typed_fold("goal", items=[
        {"op": "retire", "id": "D1", "reason": "superseded by D9"}]), state=in_brief)
    assert _checks(result) == {FoldCheck.DECISION_SUPERSEDER_UNKNOWN}
    assert "D9 owner note" in result.state_text
    retired_too = _typed_apply("goal", _typed_fold("goal", items=[
        {"op": "retire", "id": "D1", "reason": "superseded by D2"}, {"op": "retire", "id": "D2", "reason": "dropped"}]))
    assert _checks(retired_too) == {FoldCheck.DECISION_SUPERSEDER_UNKNOWN}


def test_a_padded_id_is_the_same_id_as_its_number():
    typed = apply_fold(GOAL_STATE, parse_fold_output(json.dumps(_typed_fold("goal", items=[
        {"op": "add", "id": "D01", "text": '· decision one again · 2026-11-02 · "decision one again"'}],
        log=[C1_LOG, "- 2026-11-02 [decision] D01 decision one again"]))), GOAL_TEMPLATE, SESSION, C1_DAY,
        registries=_goal_registries(), retired_ids=("D1",))
    assert _checks(typed) == {FoldCheck.ITEM_ADD_EXISTS, FoldCheck.ITEM_ID_REUSED, FoldCheck.ITEM_ID_NOT_CANONICAL}
    b1 = _apply(_fold_today(items=[{"op": "add", "id": "T1", "text": "· Topic alpha again"}]))
    assert _checks(b1) == {FoldCheck.ITEM_ADD_EXISTS}  # B1 keeps its own spelling (T01), but the number is one id
    twice = _apply(_fold_today(items=[{"op": "update", "id": "T01", "text": "· Topic alpha · done · 6 · 0"},
                                      {"op": "retire", "id": "T1"}]))
    assert _checks(twice) == {FoldCheck.ITEM_EDITED_TWICE}


def test_an_old_item_outside_its_section_moves_home_with_a_warning_and_cannot_be_added_again():
    renamed = GOAL_STATE.replace("## Milestones\nMS1", "## Milestones\n\n## Milestones (Q4)\nMS1")
    result = _typed_apply("goal", _typed_fold("goal"), state=renamed)
    assert not result.violations, result.violations
    assert [(w.check, w.detail) for w in result.warnings] == [(
        FoldCheck.ITEM_IN_WRONG_SECTION, "line 'MS1 · Milestone one · 2026-11-20 · open' of the old state stood under "
        "'Milestones (Q4)'; moved to 'Milestones'")]
    assert "## Milestones\nMS1 · Milestone one · 2026-11-20 · open\n" in result.state_text
    again = _typed_apply("goal", _typed_fold("goal", items=[
        {"op": "add", "id": "MS1", "text": "· Milestone copy · 2026-11-03 · open"}]), state=renamed)
    assert _checks(again) == {FoldCheck.ITEM_ADD_EXISTS}
    assert [w.check for w in again.warnings] == [FoldCheck.ITEM_IN_WRONG_SECTION]


def test_an_id_led_line_before_the_first_heading_is_free_text_to_the_state_check():
    assert check_state("D7 stray decision\n" + STATE, TEMPLATE) == []


@pytest.mark.parametrize("link", ["xtopics/topic-alpha.md", "topics/topic-alpha.md.bak", "topics/topic-alpha.mdx"])
def test_a_topic_link_counts_only_when_it_is_exactly_a_note_path(link):
    result = _typed_apply("area", _typed_fold("area"), state=AREA_STATE.replace("topics/topic-alpha.md", link))
    assert [(v.check, v.detail.split(" is ")[0]) for v in result.violations] == [
        (FoldCheck.TOPIC_NOTE_MISSING, "topic T1: no note link")]


def test_zero_width_and_blank_padding_does_not_hide_a_shrink():
    padded = "Ok." + "​" * 400 + " " * 400 + "⁠" * 50
    result = _typed_apply("goal", _typed_fold("goal", sections={**_TYPED["goal"][2], "Progress": padded}),
                          state=_LONG_PROGRESS, session=tuple(range(1, 21)))
    assert [w.check for w in result.warnings] == [FoldCheck.REGENERATED_SECTION_SHRANK]
    assert "went from 310 to 3 characters" in result.warnings[0].detail


def test_a_template_without_a_decision_section_still_folds():
    template = parse_project_template({
        "name": "bare",
        "state": {"max_chars": 2000, "sections": [
            {"heading": "Topic plan", "class": "itemised", "id_prefix": "T", "max_items": 3},
            {"heading": "Focus", "class": "regenerated"}]},
        "log": {"tags": ["solved", "retired"], "line_format": "- {date} [{tag}] {text}"},
        "ledgers": [],
    })
    state = "# Project state\n\n## Topic plan\nT01 · Topic alpha\n\n## Focus\nOld focus text.\n"
    fold = {"sections": {"Focus": "Focus text one."}, "items": [{"op": "add", "id": "T02", "text": "· Topic beta"}],
            "log": ["- 2026-12-01 [solved] T01 done"], "keep": [1, 2], "off_topic": [3, 4]}
    result = apply_fold(state, parse_fold_output(json.dumps(fold)), template, SESSION, FOLD_DAY)
    assert not result.violations, result.violations
    assert "T02 · Topic beta" in result.state_text



def test_a_registry_line_code_cannot_read_moves_to_the_log_and_the_fold_passes():
    result = _typed_apply("goal", _typed_fold("goal"), registries=_goal_registries(characters=_CH + "\nloose note"))
    assert not result.violations, result.violations
    assert result.log_lines[-1] == "- 2026-11-02 [quarantined] characters.md: loose note"
    assert result.registry_texts["characters.md"] == _CH


def test_a_padded_record_id_becomes_canonical_and_the_fold_can_edit_it():
    result = _typed_apply("goal", _typed_fold("goal", records=[
        {"op": "update", "id": "CH3", "fields": {"role": "guide"}}]),
        registries=_goal_registries(characters=_CH + "\n" + _PADDED_CH3))
    assert not result.violations, result.violations
    assert result.registry_texts["characters.md"].split("\n")[-1] == character(3, "Name three").replace(
        "lead", "guide")


def test_owner_text_and_the_text_before_the_first_heading_are_not_read_for_ids():
    brief = WORK_STATE.replace("## Brief\n", "## Brief\nC1 stays free text in the owner's brief.\n")
    work = _typed_apply("work", _typed_fold("work"), state=brief)
    assert (work.violations, work.warnings) == ((), ())
    preamble = GOAL_STATE.replace("# Project state\n", "# Project state\nD7 draft owner note\n")
    goal = _typed_apply("goal", _typed_fold("goal", items=[
        {"op": "add", "id": "D7", "text": '· decision seven · 2026-11-02 · "decision seven"'}],
        log=[C1_LOG, "- 2026-11-02 [decision] D7 decision seven"]), state=preamble)
    assert (goal.violations, goal.warnings) == ((), ())
    assert "D7 draft owner note" in goal.state_text


@pytest.mark.parametrize("item", [{"op": "update", "id": "MS1", "text": "· Milestone one · 2026-11-21 · open"},
                                  {"op": "retire", "id": "MS1"}])
def test_an_old_item_under_an_unknown_heading_moves_home_where_the_fold_can_edit_it(item):
    renamed = GOAL_STATE.replace("## Milestones\nMS1", "## Milestones\n\n## Milestones (Q4)\nMS1")
    result = _typed_apply("goal", _typed_fold("goal", items=[item]), state=renamed)
    assert not result.violations, result.violations
    assert [w.detail for w in result.warnings] == [
        "line 'MS1 · Milestone one · 2026-11-20 · open' of the old state stood under 'Milestones (Q4)'; moved to "
        "'Milestones'"]
    assert "## Milestones (Q4)" in result.state_text


# --- the owner texts (decision project_owner_texts_by_draft.md): the fold proposes them in owner_drafts, never writes
# them; the owner's save replaces one section's body by the fold's own reading of the document.

def test_owner_drafts_are_parsed_and_never_merged_into_the_state():
    drafts = [{"target": "brief", "text": "Goal: ship the demo.", "reason": "The owner set the goal today."},
              {"target": "rules", "text": "Answer in short lines.\n", "reason": "The owner asked for it."}]
    fold = parse_fold_output(json.dumps(_fold(owner_drafts=drafts)))
    assert [(d.target.value, d.text, d.reason) for d in fold.owner_drafts] == [
        ("brief", "Goal: ship the demo.", "The owner set the goal today."),
        ("rules", "Answer in short lines.\n", "The owner asked for it.")]
    result = apply_fold(STATE, fold, TEMPLATE, SESSION, FOLD_DAY)
    assert result.ok, result.violations
    assert "Goal: ship the demo." not in result.state_text and "Answer in short lines." not in result.state_text
    assert parse_fold_output(json.dumps(_fold())).owner_drafts == ()


@pytest.mark.parametrize("drafts,error", [
    ({"target": "brief"}, "must be a list"),
    ([{"target": "brief", "text": "x"}], "exactly target, text and reason"),
    ([{"target": "log", "text": "x", "reason": "y"}], "'brief' or 'rules'"),
    ([{"target": "brief", "text": 1, "reason": "y"}], "must be strings"),
    ([{"target": "rules", "text": "a", "reason": "y"}, {"target": "rules", "text": "b", "reason": "y"}],
     "at most one per target"),
    ([{"target": "brief", "text": "Goal.\n## Focus\nx", "reason": "y"}], "starts with '## '"),
    ([{"target": "brief", "text": " ", "reason": "y"}], "text is empty"),
    ([{"target": "brief", "text": "x" * 4001, "reason": "y"}], "over the cap of 4000"),
    ([{"target": "rules", "text": "x" * 8001, "reason": "y"}], "over the cap of 8000"),
    ([{"target": "rules", "text": "x", "reason": ""}], "reason is empty"),
    ([{"target": "rules", "text": "x", "reason": "y" * 401}], "over the cap of 400"),
])
def test_a_malformed_owner_draft_fails_the_parse_naming_the_entry(drafts, error):
    with pytest.raises(ValueError, match="owner_drafts") as raised:
        parse_fold_output(json.dumps(_fold(owner_drafts=drafts)))
    assert error in str(raised.value)


# --- the thread: where the conversation stopped, for the next generation's note --------------------------------------
# Optional on purpose: the token that asks for it ships after the code, so a fold without it is valid.

def test_the_thread_is_optional_parsed_when_present_and_never_merged_into_the_state():
    thread = "The owner asked for the venue list; the bot sent three options. Which one he prefers is open."
    with_thread = parse_fold_output(json.dumps(_fold(thread=f"  {thread}\n")))
    assert with_thread.thread == thread
    assert parse_fold_output(json.dumps(_fold())).thread is None
    assert parse_fold_output(json.dumps(_fold(thread=" "))).thread is None
    assert parse_fold_output(json.dumps(_fold(thread=None))).thread is None
    result = apply_fold(STATE, with_thread, TEMPLATE, SESSION, FOLD_DAY)
    assert result.ok, result.violations
    assert "venue list" not in result.state_text and not any("venue list" in line for line in result.log_lines)


@pytest.mark.parametrize("thread, error", [(3, "'thread' must be text"), (["a"], "'thread' must be text"),
                                           ("a b", "thread holds a line break other than")])
def test_a_thread_that_is_not_text_fails_the_parse(thread, error):
    with pytest.raises(ValueError, match="thread") as raised:
        parse_fold_output(json.dumps(_fold(thread=thread)))
    assert error in str(raised.value)


def test_a_thread_at_the_cap_passes():
    fold = parse_fold_output(json.dumps(_fold(thread="x" * THREAD_MAX_CHARS)))
    assert apply_fold(STATE, fold, TEMPLATE, SESSION, FOLD_DAY).ok


def test_a_section_body_is_read_and_replaced_alone():
    assert section_body(STATE, TEMPLATE, "Open questions") == "Open question one?"
    new = replace_section_body(STATE, TEMPLATE, "Open questions", "\nFirst question?\nSecond question?\n")
    assert new == STATE.replace("## Open questions\nOpen question one?\n",
                                "## Open questions\nFirst question?\nSecond question?\n")
    assert section_body(new, TEMPLATE, "Open questions") == "First question?\nSecond question?"
    assert check_state(new, TEMPLATE) == check_state(STATE, TEMPLATE)


def test_a_missing_section_reads_none_and_is_not_replaced():
    without = STATE.replace("## Open questions\nOpen question one?\n\n", "")
    assert section_body(without, TEMPLATE, "Open questions") is None
    assert replace_section_body(without, TEMPLATE, "Open questions", "x") is None


def test_the_replace_reads_a_malformed_heading_as_the_fold_does_and_writes_it_back_exact():
    malformed = STATE.replace("## Open questions", "### open questions")
    assert section_body(malformed, TEMPLATE, "Open questions") == "Open question one?"
    new = replace_section_body(malformed, TEMPLATE, "Open questions", "Changed?")
    assert "## Open questions\nChanged?\n" in new and "### open questions" not in new


def test_a_section_a_module_brings_that_the_template_no_longer_holds_is_dropped_and_its_ids_count_for_nothing():
    # A detached module's sections stay in state.md until the next fold, which drops them (RFC 5.7, detach).
    state = STATE.replace("## Topic plan", "## Left over\nT01 · Topic alpha copy\nM07 · gone with it\n\n## Scratch\n"
                                           "kept as written\n\n## Topic plan")
    result = apply_fold(state, parse_fold_output(json.dumps(_fold())), TEMPLATE, SESSION, FOLD_DAY,
                        dropped_headings=["Left over", "Due"])
    assert result.ok, result.violations
    assert "## Left over" not in result.state_text and "M07" not in result.state_text
    assert "## Scratch\nkept as written\n" in result.state_text          # an owner's own section stays
    assert "## Due\nQ001 due 2026-12-02" in result.state_text            # a heading the template holds is never dropped


def test_the_module_headings_are_every_modules_sections_and_due():
    from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
    assert load_project_packages(PROJECT_PACKAGES_ROOT).module_headings() == {"Recurring mistakes", "Due"}


# --- knowledge kept across sessions (alek-ops design project_lead_rails.md §6): a decision dated and grounded in the
# owner's word, the notes hub of a type with notes, every note batch dated, a material's workspace ref. The firing case
# of each new check is in CHECK_CASES above; these are the behaviour around them.

K_DAY = date(2026, 11, 2)
K_SESSION = (1, 2, 3, 4)
K_SECTIONS = {"Focus": "Focus one.", "Progress": "Progress two.", "Next step": "Step two.", "Handoff": "Nothing."}
K_LOG = "- 2026-11-02 [progress] Milestone one moved"
K_OWNER_SAID = ("From now on   Decision Three holds.", "And the weekly review stays as it is.")
K_NOTES_GOAL = GOAL     # the Goal fixture has the notes folder notes/ and its hub, Notes (subject · note)
K_NOTES_TEMPLATE = compose(K_NOTES_GOAL)
K_REF_ONE = "workspace:projects/demo-project/materials/one.md"


def _k_state(template: ProjectTemplate, bodies: Dict[str, str]) -> str:
    return "".join(f"## {h}\n{bodies.get(h, '')}\n\n" for h in template.headings())


K_GOAL_BODIES = {"Focus": "Focus one.", "Milestones": "MS1 · Milestone one · 2026-11-20 · open",
               "Progress": "Progress one.", "Next step": "Step one.", "Handoff": "Nothing.",
               "Decisions in force": ('D1 · Decision one · 2026-10-01 · "decision one holds"\n'
                                      "D2 · decision two written before decisions had fields")}


def _k_material(number: int, ref: str) -> str:
    return f"MA{number} · Material {number} · - · {ref} · Use {number} · - · active · 2026-11-01 · - · owner"


def _k_apply(template: ProjectTemplate, *, items: Sequence[Dict[str, Any]] = (), log: Sequence[str] = (K_LOG,),
           state: Optional[str] = None, owner_turns: Any = K_OWNER_SAID, registries: Any = None,
           appends: Optional[Dict[str, List[str]]] = None, note_paths: Sequence[str] = (),
           project_paths: Any = None) -> FoldApplication:
    fold: Dict[str, Any] = {"sections": K_SECTIONS, "items": list(items), "log": list(log), "keep": [],
                            "off_topic": [], "status": "active"}
    if appends is not None:
        fold["appends"] = appends
    if registries is None:
        registries = {ledger.path: RegistryInput("", seen="") for ledger in template.registries()}
    return apply_fold(state if state is not None else _k_state(template, K_GOAL_BODIES),
                      parse_fold_output(json.dumps(fold)), template, K_SESSION, K_DAY, registries=registries,
                      note_paths=note_paths, project_name="Demo project", owner_turns=owner_turns,
                      project_paths=project_paths)


def _k_checks(result: FoldApplication) -> set:
    return {v.check for v in (*result.violations, *result.warnings)}


def _k_add(text: str, item_id: str = "D3") -> Dict[str, Any]:
    return {"op": "add", "id": item_id, "text": text}


K_D3_LOG = "- 2026-11-02 [decision] D3 taken on the owner's word"
K_BARE = compose(GOAL)


# --- a decision dated and grounded -----------------------------------------------------------------------------------

def test_a_quote_found_in_an_owner_turn_passes_whatever_its_spacing_case_and_quote_marks():
    for basis in ('"decision three holds"', "“From now on Decision   Three holds.”",
                  "«decision three holds»", '"from now on" and "the weekly review stays"'):
        result = _k_apply(K_BARE, items=[_k_add(f"Decision three · 2026-11-02 · {basis}")], log=(K_LOG, K_D3_LOG))
        assert result.ok, (basis, result.violations)
    assert "Decision three · 2026-11-02 · \"decision three holds\"" in _k_apply(
        K_BARE, items=[_k_add('Decision three · 2026-11-02 · "decision three holds"')], log=(K_LOG, K_D3_LOG)).state_text


def test_a_basis_with_one_quote_not_the_owners_is_refused_even_beside_a_found_one():
    result = _k_apply(K_BARE, items=[_k_add('Decision three · 2026-11-02 · "decision three holds", "and a member line"')],
                    log=(K_LOG, K_D3_LOG))
    assert [v.check for v in result.violations] == [FoldCheck.DECISION_QUOTE_NOT_OWNERS]
    assert "'and a member line'" in result.violations[0].detail


def test_the_owners_yes_to_a_proposal_is_a_grounded_basis():
    result = _k_apply(K_BARE, items=[_k_add("Decision three · 2026-11-02 · Accepted your proposal: review every Monday")],
                    log=(K_LOG, K_D3_LOG))
    assert result.ok, result.violations


def test_an_accepted_proposal_with_no_wording_is_ungrounded():
    result = _k_apply(K_BARE, items=[_k_add("Decision three · 2026-11-02 · accepted your proposal:")], log=(K_LOG, K_D3_LOG))
    assert _k_checks(result) == {FoldCheck.DECISION_BASIS_UNGROUNDED}


def test_a_decision_needs_its_date_and_basis():
    for text in ("Decision three", "Decision three · someday · \"decision three holds\"",
                 "Decision three · 2026-11-02 · -"):
        result = _k_apply(K_BARE, items=[_k_add(text)], log=(K_LOG, K_D3_LOG))
        assert FoldCheck.ITEM_FIELDS_INVALID in _k_checks(result), text


def test_a_decision_quoting_an_inbox_item_shown_in_an_owner_turn_is_not_the_owners_word():
    # PROJECT_INBOX_RFC §4.6, R2: the item's text sits in the turn's model message (its `Inbox note:`), never in the
    # owner turn's `text`, which is all the fold checks a quote against (`_owner_turns_by_seq`).
    from datetime import datetime, timezone

    from src.domain.project import ProjectTurn, TurnKind
    from src.domain.project_inbox_texts import inbox_note
    from src.services.project_fold_task import _owner_turns_by_seq
    from tests.support.project_inbox_items import inbox_item

    note = inbox_note([inbox_item("decision three holds", quote="decision three holds")], lambda: "abcdef0123456789")
    at = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)
    turn = ProjectTurn(kind=TurnKind.OWNER, created_at=at, started_at=at, seq=4, text="What came in for the shed?",
                       tool_activity=note, answer="The felt order came in.", prompt_text=f"{note}\n\nThe felt order.")
    result = _k_apply(K_BARE, items=[_k_add('Decision three · 2026-11-02 · "decision three holds"')],
                      log=(K_LOG, K_D3_LOG), owner_turns=tuple(_owner_turns_by_seq([turn], [4]).values()))
    assert [v.check for v in result.violations] == [FoldCheck.DECISION_QUOTE_NOT_OWNERS]


def test_without_the_owner_turns_the_form_is_checked_but_not_the_quote():
    quoted = _k_apply(K_BARE, items=[_k_add('Decision three · 2026-11-02 · "words nobody wrote"')], log=(K_LOG, K_D3_LOG),
                    owner_turns=None)
    assert quoted.ok, quoted.violations
    bare = _k_apply(K_BARE, items=[_k_add("Decision three · 2026-11-02 · words nobody wrote")], log=(K_LOG, K_D3_LOG),
                  owner_turns=None)
    assert _k_checks(bare) == {FoldCheck.DECISION_BASIS_UNGROUNDED}


def test_an_update_that_keeps_the_basis_is_not_checked_again():
    update = {"op": "update", "id": "D1", "text": 'Decision one, worded better · 2026-10-01 · "decision one holds"'}
    result = _k_apply(K_BARE, items=[update], owner_turns=("A turn about something else.",))
    assert result.ok, result.violations
    assert 'Decision one, worded better · 2026-10-01 · "decision one holds"' in result.state_text


def test_an_update_with_a_new_basis_is_grounded_again_and_needs_no_log_line():
    update = {"op": "update", "id": "D1", "text": 'Decision one · 2026-11-02 · "decision one moves"'}
    assert _k_checks(_k_apply(K_BARE, items=[update])) == {FoldCheck.DECISION_QUOTE_NOT_OWNERS}
    grounded = {"op": "update", "id": "D1", "text": 'Decision one · 2026-11-02 · "decision three holds"'}
    assert _k_apply(K_BARE, items=[grounded]).ok


def test_a_log_line_naming_another_id_or_under_another_tag_is_not_the_added_decisions_and_code_writes_it():
    text = 'Decision three · 2026-11-02 · "decision three holds"'
    code_line = "- 2026-11-02 [decision] D3 Decision three"
    other_id = "- 2026-11-02 [decision] D33 is another one"
    other = _k_apply(K_BARE, items=[_k_add(text)], log=(K_LOG, other_id))
    assert other.ok, other.violations
    assert [line for line in other.log_lines if "[decision]" in line] == [other_id, code_line]
    other_tag = "- 2026-11-02 [progress] D3 taken"
    wrong_tag = _k_apply(K_BARE, items=[_k_add(text)], log=(K_LOG, other_tag))
    assert wrong_tag.ok, wrong_tag.violations
    assert other_tag in wrong_tag.log_lines
    assert [line for line in wrong_tag.log_lines if "[decision]" in line] == [code_line]


def test_a_session_with_no_owner_turn_adds_no_decision_but_may_retire_one():
    added = _k_apply(K_BARE, items=[_k_add("Decision three · 2026-11-02 · accepted your proposal: x")], log=(K_LOG, K_D3_LOG),
                   owner_turns=())
    assert _k_checks(added) == {FoldCheck.DECISION_WITHOUT_OWNER_TURN}
    retired = _k_apply(K_BARE, items=[{"op": "retire", "id": "D2", "reason": "dropped"}], owner_turns=())
    assert retired.ok, retired.violations


def test_a_decision_line_written_before_decisions_had_fields_stays_valid_and_unreported():
    result = _k_apply(K_BARE)
    assert result.ok and not result.warnings, (result.violations, result.warnings)
    assert "D2 · decision two written before decisions had fields" in result.state_text


def test_an_older_decision_line_is_given_its_fields_by_an_update():
    alone = _k_apply(K_BARE, items=[{"op": "update", "id": "D2", "text": "decision two, still in force"}])
    assert _k_checks(alone) == {FoldCheck.ITEM_FIELDS_INVALID}
    fielded = _k_apply(K_BARE, items=[{"op": "update", "id": "D2",
                                   "text": "Decision two · 2026-11-02 · \"the weekly review stays\""}])
    assert fielded.ok, fielded.violations


def test_a_decision_line_of_two_fields_is_still_reported_unreadable():
    state = _k_state(K_BARE, {**K_GOAL_BODIES, "Decisions in force": "D1 · decision one · 2026-10-01"})
    assert FoldCheck.ITEM_FIELDS_INVALID in {w.check for w in _k_apply(K_BARE, state=state).warnings}


# --- the notes of a type with notes, every batch dated -----------------------------------------------------------------

def test_a_goal_notes_item_links_a_note_that_exists_or_is_created_now():
    item = {"op": "add", "id": "N1", "text": "Subject one · notes/subject-one.md"}
    missing = _k_apply(K_NOTES_TEMPLATE, items=[item])
    assert [(v.check, v.detail) for v in missing.violations] == [
        (FoldCheck.TOPIC_NOTE_MISSING, "subject N1: notes/subject-one.md is not an existing note; link "
         "'notes/<subject>.md' and append to it to create it")]
    assert _k_apply(K_NOTES_TEMPLATE, items=[item], note_paths=("notes/subject-one.md",)).ok
    created = _k_apply(K_NOTES_TEMPLATE, items=[item], appends={"notes/subject-one.md": ["Point one."]})
    assert created.ok, created.violations


def test_a_template_without_notes_has_no_hub_check():
    state = _k_state(K_BARE, {**K_GOAL_BODIES, "Risks": "RK1 · risk one · topics/nowhere.md"})
    assert _k_apply(K_BARE, state=state).ok


def test_each_note_batch_is_led_by_a_line_with_the_fold_date():
    result = _k_apply(K_NOTES_TEMPLATE, appends={"notes/subject-one.md": ["Point one.", "Point two."],
                                             "notes/subject-two.md": ["Point three."]})
    assert result.ok, result.violations
    assert result.appends == {"notes/subject-one.md": ("### 2026-11-02 (fold)", "Point one.", "Point two."),
                              "notes/subject-two.md": ("### 2026-11-02 (fold)", "Point three.")}


# --- a material's ref ------------------------------------------------------------------------------------------------

def _k_materials(current: str, seen: Optional[str]) -> Dict[str, RegistryInput]:
    return {"materials.md": RegistryInput(current, seen=seen)}


def test_a_workspace_ref_to_a_file_of_the_project_passes():
    result = _k_apply(MATERIALS_TEMPLATE, registries=_k_materials(_k_material(1, K_REF_ONE), ""),
                    project_paths=("projects/demo-project/materials/one.md",))
    assert result.ok, result.violations


def test_a_ref_outside_the_project_folder_or_to_nothing_is_refused():
    for ref in ("workspace:references/one.md", "workspace:projects/demo-project/materials/two.md"):
        result = _k_apply(MATERIALS_TEMPLATE, registries=_k_materials(_k_material(1, ref), ""),
                        project_paths=("projects/demo-project/materials/one.md",))
        assert _k_checks(result) == {FoldCheck.MATERIAL_REF_MISSING}, ref


def test_drive_refs_urls_and_an_empty_ref_are_not_workspace_refs():
    lines = "\n".join([_k_material(1, "drive:abc:123"), _k_material(2, "https://example.com/one"), _k_material(3, "-")])
    assert _k_apply(MATERIALS_TEMPLATE, registries=_k_materials(lines, ""), project_paths=()).ok


def test_a_ref_unchanged_since_the_previous_fold_is_left_alone_and_a_changed_one_is_checked():
    seen = _k_material(1, K_REF_ONE)
    assert _k_apply(MATERIALS_TEMPLATE, registries=_k_materials(seen, seen), project_paths=()).ok
    changed = _k_material(1, "workspace:projects/demo-project/materials/two.md")
    assert _k_checks(_k_apply(MATERIALS_TEMPLATE, registries=_k_materials(changed, seen), project_paths=())) == {
        FoldCheck.MATERIAL_REF_MISSING}


def test_a_ref_the_fold_writes_is_checked_too():
    update = {"op": "add", "id": "MA1", "fields": {"name": "Material one", "ref": K_REF_ONE}}
    fold: Dict[str, Any] = {"sections": K_SECTIONS, "items": [], "log": [K_LOG], "keep": [], "off_topic": [],
                            "status": "active", "records": [update]}
    result = apply_fold(_k_state(MATERIALS_TEMPLATE, K_GOAL_BODIES), parse_fold_output(json.dumps(fold)),
                        MATERIALS_TEMPLATE, K_SESSION, K_DAY, registries=_k_materials("", ""), project_name="Demo project",
                        project_paths=())
    assert {v.check for v in result.violations} == {FoldCheck.MATERIAL_REF_MISSING}


def test_without_a_listing_no_ref_is_checked():
    assert _k_apply(MATERIALS_TEMPLATE, registries=_k_materials(_k_material(1, K_REF_ONE), ""), project_paths=None).ok


def test_the_decision_fields_are_the_core_for_every_composed_type():
    decisions = GOAL_TEMPLATE.section_with_prefix("D")
    assert decisions is not None
    assert [spec.spec_text() for spec in decisions.fields] == ["decision!", "since:date!", "basis!"]


# --- ways of working on the shipped Goal and Area: the Now list, Parked, the Agenda, waits in Due, a legacy state ------

def _w_shipped(project_type: str) -> ProjectTemplate:
    from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
    return load_project_packages(PROJECT_PACKAGES_ROOT).compose("demo-project", project_type)


W_GOAL = _w_shipped("goal")
W_AREA = _w_shipped("area")
W_BODIES = {
    "goal": {"Focus": "Cycle goal one, until 2026-11-08.", "Milestones": "MS1 · Milestone one · 2026-11-30 · open",
             "Progress": "Progress one.", "Next step": "Step one.", "Handoff": "Nothing."},
    "area": {"Focus": "Cycle goal one, until 2026-11-08.", "Topics": "T1 · Topic one · topics/topic-one.md",
             "Recurring checks": "RC1 · Check one · 1w · 2026-10-30", "Next step": "Step one.", "Handoff": "Nothing."},
}
W_SECTIONS = {"goal": {"Focus": "Cycle goal one, until 2026-11-08.", "Progress": "Progress two.",
                       "Next step": "Step two.", "Handoff": "Nothing."},
              "area": {"Focus": "Cycle goal one, until 2026-11-08.", "Next step": "Step two.", "Handoff": "Nothing."}}
W_LOG = {"goal": "- 2026-11-02 [progress] Milestone one moved", "area": "- 2026-11-02 [check] Check one done"}


def _w_apply(kind: str, *, bodies: Optional[Dict[str, str]] = None, state: Optional[str] = None,
             **fold_changes: Any) -> FoldApplication:
    template = W_GOAL if kind == "goal" else W_AREA
    fold: Dict[str, Any] = {"sections": dict(W_SECTIONS[kind]), "items": [], "log": [W_LOG[kind]], "keep": [],
                            "off_topic": [], "status": "active"}
    fold.update(fold_changes)
    text = state if state is not None else _state_of(template, {**W_BODIES[kind], **(bodies or {})})
    return apply_fold(text, parse_fold_output(json.dumps(fold)), template, SESSION, C1_DAY, registries={},
                      note_paths=("topics/topic-one.md",), project_name="Demo project")


def _w_checks(result: FoldApplication) -> Set[FoldCheck]:
    return {v.check for v in (*result.violations, *result.warnings)}


@pytest.mark.parametrize("kind", ["goal", "area"])
def test_next_step_takes_a_now_list_of_three_lines_and_blank_lines_do_not_count(kind):
    now_list = "Task one, today.\n\nTask two, tomorrow.\nTask three, on 2026-11-04.\n"
    result = _w_apply(kind, sections={**W_SECTIONS[kind], "Next step": now_list})
    assert result.ok, result.violations
    assert section_body(result.state_text, W_GOAL if kind == "goal" else W_AREA, "Next step") == now_list.strip()
    longer = _w_apply(kind, sections={**W_SECTIONS[kind], "Next step": now_list + "Task four."})
    assert _w_checks(longer) == {FoldCheck.REGENERATED_SECTION_TOO_LONG}


@pytest.mark.parametrize("kind", ["goal", "area"])
def test_the_agenda_holds_five_moves_with_a_trigger_and_a_day_and_retires_each_with_its_reason(kind):
    moves = "\n".join(f"AG{n} · Move {n} · Trigger {n} · 2026-11-01" for n in range(1, 6))
    added = _w_apply(kind, bodies={"Agenda": moves}, items=[
        {"op": "add", "id": "AG6", "text": "· Move six · Trigger six · 2026-11-02"}])
    assert FoldCheck.ITEM_CAP_EXCEEDED in _w_checks(added)
    unreadable = _w_apply(kind, items=[{"op": "add", "id": "AG1", "text": "· Move one · - · 2026-11-02"}])
    assert _w_checks(unreadable) == {FoldCheck.ITEM_FIELDS_INVALID}
    retired = _w_apply(kind, bodies={"Agenda": moves}, items=[
        {"op": "retire", "id": "AG2", "reason": "the move was made"}])
    assert retired.ok, retired.violations
    assert "- 2026-11-02 [retired] AG2 · Move 2 · Trigger 2 · 2026-11-01 (reason: the move was made)" in retired.log_lines
    assert _w_checks(_w_apply(kind, bodies={"Agenda": moves}, items=[{"op": "retire", "id": "AG2"}])) == {
        FoldCheck.AGENDA_RETIRE_NO_REASON}


def test_a_goal_parks_at_most_three_ideas_and_an_area_keeps_its_ideas_as_its_parked_list():
    parked = "PK1 · Idea one\nPK2 · Idea two\nPK3 · Idea three"
    full = _w_apply("goal", bodies={"Parked": parked}, items=[{"op": "add", "id": "PK4", "text": "Idea four"}])
    assert _w_checks(full) == {FoldCheck.ITEM_CAP_EXCEEDED}
    displaced = _w_apply("goal", bodies={"Parked": parked}, items=[
        {"op": "retire", "id": "PK1", "reason": "a newer idea displaced it"},
        {"op": "add", "id": "PK4", "text": "Idea four"}])
    assert displaced.ok, displaced.violations
    ideas = W_AREA.section_with_prefix("ID")
    assert W_GOAL.section_with_prefix("PK").max_items == 3 and ideas is not None and ideas.max_items == 3


def test_the_goal_due_view_lists_a_wait_on_its_chase_day_and_the_passport_counts_it():
    waits = ("WF1 · owner · Send draft one · 2026-10-20 · 2026-11-02\n"
             "WF2 · Person one · Reply one · 2026-10-25 · 2026-11-09")
    result = _w_apply("goal", bodies={"Waiting for": waits})
    assert result.ok, result.violations
    assert section_body(result.state_text, W_GOAL, "Due") == "WF1 · owner: Send draft one · 2026-11-02 · today"
    assert "due: 1, nearest 2026-11-02 (today)" in (section_body(result.state_text, W_GOAL, "Passport") or "")


@pytest.mark.parametrize("kind, missing", [("goal", ("Parked", "Agenda")), ("area", ("Agenda",))])
def test_a_state_written_before_parked_and_the_agenda_folds_and_gains_them_in_order(kind, missing):
    template = W_GOAL if kind == "goal" else W_AREA
    legacy = _state_of(template, W_BODIES[kind])
    for heading in missing:
        legacy = legacy.replace(f"## {heading}\n\n\n", "")
    assert all(f"## {h}\n" not in legacy for h in missing)
    result = _w_apply(kind, state=legacy, items=[{"op": "add", "id": "AG1",
                                                 "text": "· Move one · Trigger one · 2026-11-02"}])
    assert result.ok, result.violations
    assert check_state(result.state_text, template) == []
    assert section_body(result.state_text, template, "Agenda") == "AG1 · Move one · Trigger one · 2026-11-02"


# --------------------------------------------------------------------------------------- the owner's close of a project

def _goal_state_with_status(status: str) -> str:
    from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
    skeleton = load_project_packages(PROJECT_PACKAGES_ROOT).types["goal"].skeleton["state.md"]
    head = "## Passport\nWritten by code at the first fold."
    assert head in skeleton
    return skeleton.replace(head, f"## Passport\nname: herb-bed\ntype: goal\nstatus: {status}\nlast fold: 2026-11-10")


def test_the_passport_status_line_is_set_and_every_other_line_kept():
    from src.domain.project_fold import with_passport_status
    state = _goal_state_with_status("active")
    new = with_passport_status(state, GOAL_TEMPLATE, "reached")
    assert new is not None and new == state.replace("status: active", "status: reached")


def test_the_passport_status_is_read_from_the_status_line_and_none_without_one():
    from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
    from src.domain.project_fold import passport_status
    skeleton = load_project_packages(PROJECT_PACKAGES_ROOT).types["goal"].skeleton["state.md"]
    assert passport_status(_goal_state_with_status("paused"), GOAL_TEMPLATE) == "paused"
    assert passport_status(_goal_state_with_status("-"), GOAL_TEMPLATE) is None
    assert passport_status(skeleton, GOAL_TEMPLATE) is None and passport_status("", GOAL_TEMPLATE) is None


def test_a_passport_without_a_status_line_or_with_the_same_status_is_left_alone():
    from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
    from src.domain.project_fold import with_passport_status
    skeleton = load_project_packages(PROJECT_PACKAGES_ROOT).types["goal"].skeleton["state.md"]
    assert with_passport_status(skeleton, GOAL_TEMPLATE, "reached") is None     # never folded: no status line yet
    assert with_passport_status(_goal_state_with_status("reached"), GOAL_TEMPLATE, "reached") is None


def test_the_last_fold_takes_the_outcome_as_its_status_and_proposes_no_owner_text():
    from src.domain.project_fold import as_closing
    output = {"sections": {}, "items": [], "log": [], "keep": [], "off_topic": [], "status": "active",
              "owner_drafts": [{"target": "brief", "text": "Purpose: a new aim.", "reason": "The owner said so."}]}
    fold = parse_fold_output(json.dumps(output))
    assert fold.owner_drafts
    closed, stored = as_closing(fold, output, "dropped")
    assert (closed.status, closed.owner_drafts, closed.sections, closed.log) == ("dropped", (), fold.sections, fold.log)
    assert stored == {k: v for k, v in output.items() if k != "owner_drafts"} | {"status": "dropped"}
    assert parse_fold_output(json.dumps(stored)) == closed        # what is stored re-applies as the same fold
    assert output["status"] == "active" and "owner_drafts" in output       # the call's own output is untouched


# --- a final status comes only from the owner's close ------------------------------------------------------------------

@pytest.mark.parametrize("kind, final", [("goal", "reached"), ("goal", "dropped"), ("area", "closed")])
def test_an_ordinary_fold_may_not_set_a_final_status(kind: str, final: str):
    result = _typed_apply(kind, _typed_fold(kind, status=final))
    assert [v.check for v in result.violations] == [FoldCheck.STATUS_SET_BY_CLOSE_ONLY]


@pytest.mark.parametrize("kind, live", [("goal", "active"), ("goal", "paused"), ("area", "active"), ("area", "dormant")])
def test_an_ordinary_fold_keeping_a_live_status_passes(kind: str, live: str):
    assert _typed_apply(kind, _typed_fold(kind, status=live)).violations == ()


@pytest.mark.parametrize("kind, final", [("goal", "reached"), ("goal", "dropped"), ("area", "closed")])
def test_the_closing_fold_still_sets_the_outcome(kind: str, final: str):
    template, state, _, _, _ = _TYPED[kind]
    fold = parse_fold_output(json.dumps(_typed_fold(kind, status="active")))
    from src.domain.project_fold import as_closing
    closed, _stored = as_closing(fold, {}, final)
    registries = {"goal": _goal_registries(), "area": {"sources.md": RegistryInput("", seen="")}}[kind]
    result = apply_fold(state, closed, template, SESSION, C1_DAY, registries=registries,
                        note_paths=("topics/topic-alpha.md",), project_name="Demo project", closing=True)
    assert result.violations == () and result.status == final


# --- the awaiting-answers list's outcomes: optional, parsed, never part of the files -----------------------------------------------

ASK_OUTCOMES = [{"id": "A1", "outcome": "answered"},
                {"id": "A2", "outcome": "not-needed", "note": " the felt was bought\nin town instead "}]


def test_awaiting_answers_outcomes_are_optional_and_parse_into_verdicts():
    assert parse_fold_output(json.dumps(_fold())).awaiting_answers_outcomes == ()
    assert parse_fold_output(json.dumps(_fold(awaiting_answers_outcomes=[]))).awaiting_answers_outcomes == ()
    verdicts = parse_fold_output(json.dumps(_fold(awaiting_answers_outcomes=ASK_OUTCOMES))).awaiting_answers_outcomes
    assert [(v.entry_id, v.outcome.value, v.note) for v in verdicts] == [
        ("A1", "answered", None), ("A2", "not-needed", "the felt was bought in town instead")]


def test_a_repeated_awaiting_answers_id_keeps_the_first():
    raw = [{"id": "A1", "outcome": "answered"}, {"id": "A1", "outcome": "not-needed"}, {"id": "A3", "outcome": "answered", "note": None}]
    verdicts = parse_fold_output(json.dumps(_fold(awaiting_answers_outcomes=raw))).awaiting_answers_outcomes
    assert [(v.entry_id, v.outcome.value) for v in verdicts] == [("A1", "answered"), ("A3", "answered")]


@pytest.mark.parametrize("raw", [
    "A1", {"id": "A1", "outcome": "answered"}, ["A1"], [{"id": "A1"}], [{"outcome": "answered"}],
    [{"id": "A1", "outcome": "answered", "extra": 1}], [{"id": "A1", "outcome": "done"}],
    [{"id": "W1", "outcome": "answered"}], [{"id": "A", "outcome": "answered"}], [{"id": "A1x", "outcome": "answered"}],
    [{"id": "A١", "outcome": "answered"}], [{"id": 1, "outcome": "answered"}],
    [{"id": "A1", "outcome": "answered", "note": 3}],
])
def test_a_bad_awaiting_answers_outcomes_shape_fails_the_parse(raw):
    with pytest.raises(ValueError, match="awaiting_answers_outcomes"):
        parse_fold_output(json.dumps(_fold(awaiting_answers_outcomes=raw)))


def test_a_note_over_the_limit_is_cut_not_refused():
    raw = [{"id": "A1", "outcome": "answered", "note": "x" * 250}]
    (verdict,) = parse_fold_output(json.dumps(_fold(awaiting_answers_outcomes=raw))).awaiting_answers_outcomes
    assert verdict.note == "x" * 200


def test_the_awaiting_answers_outcomes_never_enter_the_files():
    plain = _apply(_fold())
    swept = _apply(_fold(awaiting_answers_outcomes=ASK_OUTCOMES))
    assert swept.ok and plain.ok
    assert (swept.state_text, swept.log_lines, swept.registry_texts, swept.appends, swept.status) == (
        plain.state_text, plain.log_lines, plain.registry_texts, plain.appends, plain.status)
    assert "felt" not in swept.state_text and not any("felt" in line for line in swept.log_lines)


# --- the [mode] lines: code's, one per confirmed mode change ---------------------------------------------------------

MODE_TEXT = "goal-dispatcher (was goal-shaping), confirmed by the owner's press of proposal K7"


def test_a_mode_line_is_written_after_the_folds_own_lines_though_the_template_lacks_the_tag():
    assert "mode" not in TEMPLATE.log_tags
    result = apply_fold(STATE, parse_fold_output(json.dumps(_fold_today())), TEMPLATE, SESSION, FOLD_DAY,
                        mode_lines=[(FOLD_DAY, MODE_TEXT)])
    assert result.ok, result.violations
    assert result.log_lines == (TODAY_LOG, f"- 2026-12-01 [mode] {MODE_TEXT}")


def test_a_model_log_line_tagged_mode_is_refused():
    fold = _fold_today(log=[TODAY_LOG, "- 2026-12-01 [mode] goal-dispatcher"])
    result = apply_fold(STATE, parse_fold_output(json.dumps(fold)), TEMPLATE, SESSION, FOLD_DAY)
    assert FoldCheck.LOG_RETIRED_BY_MODEL in {v.check for v in result.violations}
    assert any("[mode] lines are written by code" in v.detail for v in result.violations)


# --- subprojects: the output key and the text operations (SP3) ----------------------------------------------------------

_PART = {"sections": {"Focus": "x"}, "items": [{"op": "add", "id": "MS3", "text": "felt · 2026-12-20 · open"}],
         "status": "active"}


def _raw_with(subprojects: Any) -> str:
    return json.dumps({"sections": {}, "items": [], "log": [], "keep": [], "off_topic": [], "subprojects": subprojects})


def test_the_subprojects_key_parses_into_one_part_per_child():
    from src.domain.project_fold import ChildFold
    parts = parse_fold_output(_raw_with({"S1": _PART, "S2": {"sections": {"Focus": "y"}}})).subprojects
    assert parts["S1"] == ChildFold(sections={"Focus": "x"},
                                    items=(ItemEdit(op=ItemOp.ADD, item_id="MS3", text="felt · 2026-12-20 · open"),),
                                    status="active")
    assert parts["S2"] == ChildFold(sections={"Focus": "y"}, items=(), status=None)
    assert parse_fold_output(json.dumps({"sections": {}, "items": [], "log": [], "keep": [],
                                         "off_topic": []})).subprojects == {}


@pytest.mark.parametrize("subprojects, named", [
    ({"S1": {**_PART, "log": []}}, "'log'"),
    ({"S1": {**_PART, "keep": [1]}}, "'keep'"),
    ({"T1": _PART}, "'T1'"),
    ({"S0": _PART}, "'S0'"),
    ({"S1": []}, "S1"),
    ([], "object"),
])
def test_a_bad_part_is_refused_naming_it(subprojects, named):
    with pytest.raises(ValueError, match="subprojects") as refused:
        parse_fold_output(_raw_with(subprojects))
    assert named in str(refused.value)


_SKELETON = ("## Passport\nWritten by code.\n\n## Topic plan\nT1 · first\nT3 · third\n\n## Decisions in force\n"
             "D1 kept\n\n## Open questions\nfree text\n\n## Stray\nT9 not here\n")


def test_item_lines_are_the_id_and_the_line_of_a_section():
    from src.domain.project_fold import item_lines
    assert item_lines(_SKELETON, TEMPLATE, "Topic plan") == [("T1", "T1 · first"), ("T3", "T3 · third")]
    assert item_lines(_SKELETON, TEMPLATE, "Passport") == []
    assert item_lines(_SKELETON, TEMPLATE, "No such section") == []


def test_remove_items_takes_the_lines_of_those_ids_and_nothing_else():
    from src.domain.project_fold import remove_items
    out = remove_items(_SKELETON, TEMPLATE, ["T3", "D1"])
    assert out == _SKELETON.replace("T3 · third\n", "").replace("D1 kept\n", "")
    assert remove_items(_SKELETON, TEMPLATE, []) == _SKELETON


def test_insert_items_puts_the_lines_after_the_sections_last_item_and_round_trips_with_remove():
    from src.domain.project_fold import insert_items, item_lines, remove_items
    out = insert_items(_SKELETON, TEMPLATE, "Topic plan", ["T4 · fourth"])
    assert [i for i, _ in item_lines(out, TEMPLATE, "Topic plan")] == ["T1", "T3", "T4"]
    assert out.index("T4 · fourth") == out.index("T3 · third\n") + len("T3 · third\n")
    assert remove_items(out, TEMPLATE, ["T4"]) == _SKELETON
    empty = "## Topic plan\n\n## Decisions in force\n"
    assert insert_items(empty, TEMPLATE, "Topic plan", ["T1 · a"]) == "## Topic plan\nT1 · a\n\n## Decisions in force\n"


def test_insert_items_refuses_a_section_that_is_not_there():
    from src.domain.project_fold import insert_items
    with pytest.raises(ValueError, match="no itemised section"):
        insert_items(_SKELETON, TEMPLATE, "Focus", ["x"])
    with pytest.raises(ValueError, match="no section"):
        insert_items("## Topic plan\nT1 · a\n", TEMPLATE, "Decisions in force", ["D1 x"])


def test_drop_sections_keeps_only_the_templates_headings():
    from src.domain.project_fold import drop_sections
    out = drop_sections("preface\n" + _SKELETON, TEMPLATE)
    assert "preface" not in out and "## Stray" not in out and "T9" not in out
    assert out == _SKELETON.split("\n\n## Stray")[0] + "\n"
