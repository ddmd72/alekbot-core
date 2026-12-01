"""The fold of a project session (PROJECT_CHANNELS_RFC §5.5): parsing the fold JSON, the state merge by section class,
and the post-fold checks. Every check has a row in the table below where it FIRES: a check that passes when it finds
nothing is the defect this file exists to catch."""
import json
from datetime import date
from typing import Any, Callable, Dict, List, Set

import pytest

from src.domain.project_fold import (
    FoldCheck,
    FoldViolation,
    ItemEdit,
    ItemOp,
    apply_fold,
    check_fold,
    check_state,
    parse_fold_output,
)
from src.domain.project_template import ProjectTemplate, parse_project_template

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
