"""The registries of a project (PROJECT_CHANNELS_RFC §5.5, §5.7): the fold's record edits by id, the repairs code makes,
the Leitner step once per item per fold. Which edit or text FIRES which check is the table of
`test_project_fold.py` (`CHECK_CASES`, one row per check); this file asserts what the registries become."""
import json
from datetime import date
from typing import Any, Dict, List, Optional

import pytest

from src.domain.project_checks import FoldCheck
from src.domain.project_registry import (
    RecordEdit,
    RecordOp,
    RegistryInput,
    RegistryResult,
    apply_registries,
    check_registry,
    parse_record_edits,
    read_registry,
)
from src.domain.project_template import parse_project_template
from tests.unit.domain.project_type_fixtures import (
    CASE_TEMPLATE, GOAL, GOAL_TEMPLATE, character, compose, event, mistake, review,
)

FOLD_DAY = date(2026, 11, 2)
CHARACTERS = "# Characters\n\n" + character(1, "Name one", "Alias one") + "\n" + character(2, "Name two") + "\n"
REVIEWS = review(1, "Item one", box="2", due="2026-11-05", reviewed="2026-11-01", result="pass") + "\n"
MISTAKES = mistake(1, "Mistake one", times="2") + "\n"


def _inputs(**changes: Any) -> Dict[str, RegistryInput]:
    inputs = {"characters.md": RegistryInput(CHARACTERS, seen=CHARACTERS),
              "review.md": RegistryInput(REVIEWS, seen=REVIEWS), "mistakes.md": RegistryInput(MISTAKES, seen=MISTAKES)}
    inputs.update(changes)
    return inputs


def _apply(edits: List[Dict[str, Any]], inputs: Optional[Dict[str, RegistryInput]] = None,
           template: Any = GOAL_TEMPLATE) -> RegistryResult:
    return apply_registries(template, inputs if inputs is not None else _inputs(),
                            parse_record_edits(json.loads(json.dumps(edits))), FOLD_DAY)


def _lines(result: RegistryResult, path: str) -> List[str]:
    return [line for line in result.texts[path].split("\n") if line and not line.startswith("#")]


# --- parsing the records -------------------------------------------------------------------------------------------

def test_record_edits_parse_into_their_fields():
    edits = parse_record_edits([
        {"op": "add", "id": "CH3", "fields": {"name": " Name three ", "role": "guide"}},
        {"op": "update", "id": "CH1", "fields": {"description": "One line."}},
        {"op": "deactivate", "id": "CH2"},
        {"op": "merge", "id": "CH4", "into": "CH1"},
    ])
    assert edits == (RecordEdit(RecordOp.ADD, "CH3", {"name": "Name three", "role": "guide"}),
                     RecordEdit(RecordOp.UPDATE, "CH1", {"description": "One line."}),
                     RecordEdit(RecordOp.DEACTIVATE, "CH2"), RecordEdit(RecordOp.MERGE, "CH4", into="CH1"))


@pytest.mark.parametrize("raw, message", [
    ({"op": "add"}, "'records' must be a list"),
    (["CH1"], "records[0] must be an object"),
    ([{"op": "add", "id": "CH1", "fields": {"name": "x"}, "why": "x"}], "records[0]: unknown field 'why'"),
    ([{"op": "delete", "id": "CH1"}], "records[0].op must be one of"),
    ([{"op": "add", "id": "ch1", "fields": {"name": "x"}}], "records[0].id must be a record id"),
    ([{"op": "add", "id": "CH1"}], "records[0].fields must be a non-empty object"),
    ([{"op": "update", "id": "CH1", "fields": {}}], "records[0].fields must be a non-empty object"),
    ([{"op": "add", "id": "CH1", "fields": {"Name": "x"}}], "'Name' is not a field name"),
    ([{"op": "add", "id": "CH1", "fields": {"name": 3}}], "records[0].fields['name'] must be one line"),
    ([{"op": "add", "id": "CH1", "fields": {"name": "a b"}}], "records[0].fields['name'] must be one line"),
    ([{"op": "add", "id": "CH1", "fields": {"name": "a · b"}}], "holds the field separator"),
    ([{"op": "deactivate", "id": "CH1", "fields": {"name": "x"}}], "a deactivate edit carries no fields"),
    ([{"op": "merge", "id": "CH2"}], "records[0].into must be a record id"),
    ([{"op": "update", "id": "CH2", "fields": {"name": "x"}, "into": "CH1"}], "only a merge edit names 'into'"),
])
def test_a_malformed_record_edit_is_a_shape_error_naming_the_field(raw, message):
    with pytest.raises(ValueError) as caught:
        parse_record_edits(raw)
    assert message in str(caught.value)


# --- applying edits ------------------------------------------------------------------------------------------------

def test_every_registry_of_the_template_must_be_given():
    inputs = _inputs()
    del inputs["mistakes.md"]
    with pytest.raises(ValueError, match="registry mistakes.md: no input given"):
        _apply([], inputs)


def test_an_unchanged_registry_has_no_new_text_and_its_records_are_read():
    result = _apply([])
    assert not result.violations and not result.warnings
    assert result.texts == {}
    assert [record_id for record_id, _ in result.records["characters.md"]] == ["CH1", "CH2"]
    assert dict(result.records["characters.md"])["CH1"]["aliases"] == "Alias one"


def test_add_appends_a_record_after_the_last_one_with_its_status_starting_at_the_first_value():
    result = _apply([{"op": "add", "id": "CH3", "fields": {"name": "Name three", "provenance": "member"}}])
    assert not result.violations, result.violations
    assert result.texts["characters.md"] == CHARACTERS.replace(
        character(2, "Name two") + "\n",
        character(2, "Name two") + "\nCH3 · Name three · - · - · - · active · - · - · member\n")


def test_add_of_a_review_item_gets_the_code_fields_box_one_due_today_no_lapses():
    result = _apply([{"op": "add", "id": "Q2", "fields": {"item": "Item two", "topic": "Topic alpha"}}])
    assert not result.violations, result.violations
    assert _lines(result, "review.md")[-1] == "Q2 · Item two · - · Topic alpha · 1 · 2026-11-02 · - · - · 0"


def test_add_to_an_empty_file_or_after_a_header_only():
    empty = _apply([{"op": "add", "id": "M2", "fields": {"what": "Mistake two"}}],
                   _inputs(**{"mistakes.md": RegistryInput("")}))
    assert empty.texts["mistakes.md"] == "M2 · - · - · - · - · Mistake two · - · - · - · - · open\n"
    header = _apply([{"op": "add", "id": "M2", "fields": {"what": "Mistake two"}}],
                    _inputs(**{"mistakes.md": RegistryInput("# Mistakes\n")}))
    assert header.texts["mistakes.md"].startswith("# Mistakes\nM2 · ")


def test_update_changes_only_the_fields_it_names():
    result = _apply([{"op": "update", "id": "CH2", "fields": {"description": "One line.", "aliases": "Alias two"}}])
    assert not result.violations, result.violations
    assert _lines(result, "characters.md")[1] == ("CH2 · Name two · Alias two · lead · One line. · active · 2026-11-01"
                                                  " · - · owner")


def test_update_writes_one_line_for_a_repeated_id():
    text = CHARACTERS + character(2, "Name two copy") + "\n"
    result = _apply([{"op": "update", "id": "CH2", "fields": {"name": "Name two"}}],
                    _inputs(**{"characters.md": RegistryInput(text, seen=CHARACTERS)}))
    assert not result.violations, result.violations
    assert [line.split(" · ")[1] for line in _lines(result, "characters.md")] == ["Name one", "Name two"]


def test_update_repairs_a_record_that_does_not_parse_when_it_gives_every_field():
    text = CHARACTERS.replace(character(2, "Name two"), "CH2 · Name two · broken")
    fields = {"name": "Name two", "aliases": "", "role": "lead", "description": "", "status": "active",
              "first_seen": "2026-11-01", "last_updated": "", "provenance": "owner"}
    result = _apply([{"op": "update", "id": "CH2", "fields": fields}],
                    _inputs(**{"characters.md": RegistryInput(text, seen=CHARACTERS)}))
    assert not result.violations, result.violations
    assert _lines(result, "characters.md")[1] == "CH2 · Name two · - · lead · - · active · 2026-11-01 · - · owner"


def test_deactivate_sets_the_inactive_status():
    result = _apply([{"op": "deactivate", "id": "CH2"}])
    assert not result.violations, result.violations
    assert _lines(result, "characters.md")[1] == character(2, "Name two", status="inactive")


def test_merge_keeps_the_older_record_with_the_others_names_as_aliases():
    text = CHARACTERS + character(3, "Name three", "alias one; Alias three") + "\n"
    result = _apply([{"op": "merge", "id": "CH3", "into": "CH1"}],
                    _inputs(**{"characters.md": RegistryInput(text, seen=CHARACTERS)}))
    assert not result.violations, result.violations
    lines = _lines(result, "characters.md")
    assert lines[0] == character(1, "Name one", "Alias one; Name three; Alias three")
    assert lines[2] == character(3, "Name three", "alias one; Alias three", status="merged→CH1")


def test_merge_in_a_registry_without_aliases_only_marks_the_duplicate():
    template = parse_project_template({
        "name": "demo", "state": {"max_chars": 100, "sections": [{"heading": "Focus", "class": "regenerated"}]},
        "log": {"tags": ["note"], "line_format": "- {date} [{tag}] {text}"},
        "ledgers": [{"path": "notes.md", "id_prefix": "NT", "fields": ["what", "status:active|merged"]}]})
    text = "NT1 · Note one · active\nNT2 · Note one again · active\n"
    result = apply_registries(template, {"notes.md": RegistryInput(text, seen=text)},
                              parse_record_edits([{"op": "merge", "id": "NT2", "into": "NT1"}]), FOLD_DAY)
    assert not result.violations, result.violations
    assert result.texts["notes.md"] == "NT1 · Note one · active\nNT2 · Note one again · merged→NT1\n"


@pytest.mark.parametrize("edit", [
    {"op": "update", "id": "CH2", "fields": {"box": "3"}},
    {"op": "add", "id": "Q2", "fields": {"item": "Item two", "box": "3"}},
])
def test_a_failed_edit_leaves_the_registry_as_it_was(edit):
    result = _apply([edit])
    assert [v.check for v in result.violations] in ([FoldCheck.RECORD_FIELD_UNKNOWN], [FoldCheck.RECORD_CODE_FIELD])
    assert result.texts == {}


# --- repairs code makes --------------------------------------------------------------------------------------------

def test_a_record_removed_since_the_previous_fold_is_restored_with_a_warning():
    text = CHARACTERS.replace(character(1, "Name one", "Alias one") + "\n", "")
    result = _apply([], _inputs(**{"characters.md": RegistryInput(text, seen=CHARACTERS)}))
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_RECORD_RESTORED]
    assert _lines(result, "characters.md") == [character(2, "Name two"), character(1, "Name one", "Alias one")]


MATERIALS_TEMPLATE = compose(GOAL, ("catalogue", {"kind": "materials", "fields": ("ref", "use")}))
_HEAD = "# Materials\n\n"
MA_FILE = ("MA1 · Material one · - · workspace:projects/demo-project/materials/one.md · Use one · - · active · "
           "2026-11-01 · - · owner")
MA_DRIVE = "MA2 · Material two · - · drive:od1:item-2 · Use two · - · active · 2026-11-01 · - · owner"
MA_PAGE = "MA3 · Material three · - · https://example.org/page · Use three · - · active · 2026-11-01 · - · owner"
SEEN_MATERIALS = _HEAD + "\n".join((MA_FILE, MA_DRIVE, MA_PAGE)) + "\n"


def _materials(current: str, live_paths: Any) -> RegistryResult:
    return apply_registries(MATERIALS_TEMPLATE, {"materials.md": RegistryInput(current, seen=SEEN_MATERIALS)}, (),
                            FOLD_DAY, live_paths=live_paths)


def test_a_record_removed_with_its_deleted_file_stays_removed_with_no_warning():
    """The owner asked for the file to be deleted, and the agent removed its record with it: the record whose
    `workspace:` ref names no live file of the project's folder is not put back, and nothing is reported."""
    result = _materials(_HEAD + MA_DRIVE + "\n" + MA_PAGE + "\n", live_paths=["projects/demo-project/state.md"])
    assert not result.violations and not result.warnings, (result.violations, result.warnings)
    assert result.texts == {}                                   # the file stays as the agent left it
    assert [record_id for record_id, _ in result.records["materials.md"]] == ["MA2", "MA3"]
    assert check_registry(_HEAD + MA_DRIVE + "\n" + MA_PAGE + "\n", MATERIALS_TEMPLATE.registries()[0],
                          seen=SEEN_MATERIALS, live_paths=[]) == []


def test_a_record_removed_while_its_file_still_exists_is_restored_with_a_warning():
    result = _materials(_HEAD + MA_DRIVE + "\n" + MA_PAGE + "\n",
                        live_paths=["projects/demo-project/materials/one.md"])
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_RECORD_RESTORED]
    assert _lines(result, "materials.md") == [MA_DRIVE, MA_PAGE, MA_FILE]


@pytest.mark.parametrize("removed, kept", [(MA_DRIVE, (MA_FILE, MA_PAGE)), (MA_PAGE, (MA_FILE, MA_DRIVE))],
                         ids=["drive-ref", "web-ref"])
def test_a_removed_record_whose_ref_is_not_a_workspace_file_is_restored(removed, kept):
    result = _materials(_HEAD + "\n".join(kept) + "\n", live_paths=["projects/demo-project/materials/one.md"])
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_RECORD_RESTORED]
    assert _lines(result, "materials.md") == [*kept, removed]


def test_without_a_listing_every_removed_record_is_restored():
    result = _materials(_HEAD + MA_DRIVE + "\n" + MA_PAGE + "\n", live_paths=None)
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_RECORD_RESTORED]
    assert _lines(result, "materials.md") == [MA_DRIVE, MA_PAGE, MA_FILE]
    assert [v.check for v in check_registry(_HEAD + MA_DRIVE + "\n", MATERIALS_TEMPLATE.registries()[0],
                                            seen=SEEN_MATERIALS)] == [FoldCheck.REGISTRY_ID_VANISHED] * 2


def test_an_edited_chronology_row_is_restored_and_the_edit_quoted():
    seen = event(1, "2026-10-01", "Event one") + "\n"
    edited = event(1, "2026-10-01", "Event one, rewritten") + "\n" + event(1, "2026-10-01", "Event one") + "\n"
    result = apply_registries(CASE_TEMPLATE, {"chronology.md": RegistryInput(edited, seen=seen)}, (), FOLD_DAY)
    assert not result.warnings, result.warnings
    assert result.texts["chronology.md"] == seen
    assert [v.check for v in result.violations] == [FoldCheck.REGISTRY_ROW_CHANGED]
    assert "Event one, rewritten" in result.violations[0].detail


def test_the_chronology_takes_new_rows():
    seen = event(1, "2026-10-01", "Event one") + "\n"
    fields = {"event_date": "2026-10-20", "entry_date": "2026-11-02", "event": "Event two", "provenance": "document"}
    result = apply_registries(CASE_TEMPLATE, {"chronology.md": RegistryInput(seen, seen=seen)},
                              parse_record_edits([{"op": "add", "id": "EV2", "fields": fields}]), FOLD_DAY)
    assert not result.violations, result.violations
    assert result.texts["chronology.md"].split("\n")[1] == "EV2 · 2026-10-20 · 2026-11-02 · Event two · - · document · -"


@pytest.mark.parametrize("box, due, lapses, fixed", [
    ("9", "2026-11-05", "0", "Q1 · Item one · - · - · 1 · 2026-11-05"),
    ("x", "2026-11-05", "0", "Q1 · Item one · - · - · 1 · 2026-11-05"),
    ("2", "soon", "0", "Q1 · Item one · - · - · 2 · 2026-11-02"),
    ("2", "2026-11-05", "-", "Q1 · Item one · - · - · 2 · 2026-11-05 · - · - · 0"),
])
def test_a_code_field_the_agent_broke_is_reset_with_a_warning(box, due, lapses, fixed):
    text = review(1, "Item one", box=box, due=due, lapses=lapses) + "\n"
    result = _apply([], _inputs(**{"review.md": RegistryInput(text, seen=text)}))
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_CODE_FIELD_RESET]
    assert result.texts["review.md"].startswith(fixed)


def test_a_line_led_by_no_id_is_kept_in_the_log_with_a_warning():
    text = CHARACTERS + "loose note\n"
    result = _apply([], _inputs(**{"characters.md": RegistryInput(text, seen=CHARACTERS)}))
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_LINE_QUARANTINED]
    assert result.log_lines == ("- 2026-11-02 [quarantined] characters.md: loose note",)
    assert result.texts == {"characters.md": CHARACTERS}


# --- the Leitner step ----------------------------------------------------------------------------------------------

def test_a_review_recorded_since_the_previous_fold_moves_its_item_once():
    seen = review(1, "Item one", box="2", due="2026-11-01", reviewed="2026-10-29", result="pass") + "\n"
    now = review(1, "Item one", box="2", due="2026-11-01", reviewed="2026-11-01", result="fail") + "\n"
    result = _apply([], _inputs(**{"review.md": RegistryInput(now, seen=seen)}))
    assert not result.violations, result.violations
    stepped = review(1, "Item one", box="1", due="2026-11-02", reviewed="2026-11-01", result="fail", lapses="1")
    assert result.texts["review.md"] == stepped + "\n"
    again = _apply([], _inputs(**{"review.md": RegistryInput(result.texts["review.md"], seen=result.texts["review.md"])}))
    assert again.texts == {}  # the next fold sees the same review: no second step


def test_a_retried_fold_steps_the_same_review_the_same_way():
    seen = review(1, "Item one") + "\n"
    now = review(1, "Item one", reviewed="2026-11-02", result="pass") + "\n"
    first = _apply([], _inputs(**{"review.md": RegistryInput(now, seen=seen)}))
    second = _apply([], _inputs(**{"review.md": RegistryInput(now, seen=seen)}))
    assert first.texts == second.texts
    assert first.texts["review.md"].startswith("Q1 · Item one · - · - · 2 · 2026-11-05 · 2026-11-02 · pass · 0")


def test_a_review_the_fold_records_on_a_flagged_record_is_stepped_and_one_with_no_date_counts_from_the_fold_day():
    # Q1's review is dated after the fold day (a check flags it), so the fold may record the review; the seen due is
    # not the stepped one, so the expected line shows the step happened and counted from the fold day.
    seen = review(1, "Item one", box="2", due="2026-11-09", reviewed="2026-11-01", result="pass") + "\n"
    flagged = review(1, "Item one", box="2", due="2026-11-09", reviewed="2026-11-03", result="pass") + "\n"
    result = _apply([{"op": "update", "id": "Q1", "fields": {"last_result": "partial", "last_reviewed": ""}}],
                    _inputs(**{"review.md": RegistryInput(flagged, seen=seen)}))
    assert not result.violations, result.violations
    assert result.texts["review.md"].startswith("Q1 · Item one · - · - · 2 · 2026-11-05 · - · partial · 0")


def test_an_item_never_reviewed_is_not_stepped_and_a_new_item_with_a_result_is():
    text = review(2, "Item two") + "\n" + review(3, "Item three", reviewed="2026-11-02", result="pass") + "\n"
    result = _apply([], _inputs(**{"review.md": RegistryInput(text, seen=None)}))
    assert not result.violations, result.violations
    assert _lines(result, "review.md") == [review(2, "Item two"), review(3, "Item three", box="2", due="2026-11-05",
                                                                          reviewed="2026-11-02", result="pass")]


def test_a_review_with_an_invalid_result_is_not_stepped_and_an_untouched_one_only_warns():
    text = review(1, "Item one", box="2", due="2026-11-05", reviewed="2026-11-02", result="maybe") + "\n"
    result = _apply([], _inputs(**{"review.md": RegistryInput(text, seen=REVIEWS)}))
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_LINE_MALFORMED]
    assert result.texts == {}


# --- the checks on one text ----------------------------------------------------------------------------------------

def test_a_clean_registry_passes_its_checks():
    ledger = GOAL_TEMPLATE.ledger_for_id("CH1")
    assert ledger is not None
    assert check_registry(CHARACTERS, ledger, seen=CHARACTERS) == []
    assert [r.record_id for r in read_registry("- " + character(5, "Name five"), ledger)] == ["CH5"]


def test_names_compare_without_case_or_extra_spaces_and_merged_records_are_left_out():
    ledger = GOAL_TEMPLATE.ledger_for_id("CH1")
    assert ledger is not None
    text = CHARACTERS + character(3, "name  ONE") + "\n"
    assert [v.check for v in check_registry(text, ledger, seen=CHARACTERS)] == [FoldCheck.REGISTRY_DUPLICATE_NAME]
    merged = CHARACTERS + character(3, "Name one", status="merged→CH1") + "\n"
    assert check_registry(merged, ledger, seen=CHARACTERS) == []


def test_only_a_record_new_since_the_previous_fold_is_checked_for_a_duplicate_name():
    ledger = GOAL_TEMPLATE.ledger_for_id("CH1")
    assert ledger is not None
    text = CHARACTERS + character(3, "Name two") + "\n"
    assert check_registry(text, ledger, seen=text) == []
    assert [v.detail for v in check_registry(text, ledger, seen=None)] == [
        "characters.md: new record CH2 shares a name or alias with CH3; merge the newer into the older",
        "characters.md: new record CH3 shares a name or alias with CH2; merge the newer into the older"]


# --- C1 review round: probes of checks that passed what they should refuse ---------------------------------------------

SEEN_LEECH = review(1, "Item one", box="3", due="2026-11-05", reviewed="2026-10-20", result="fail", lapses="5")


def _review_run(current: str, edits: Any = (), seen: str = SEEN_LEECH) -> RegistryResult:
    return _apply(list(edits), _inputs(**{"review.md": RegistryInput(current, seen=seen)}))


def _checks(result: RegistryResult) -> List[FoldCheck]:
    return [v.check for v in result.violations]


def test_a_blanked_lapse_count_comes_back_from_the_seen_record_before_the_step():
    now = review(1, "Item one", box="3", due="2026-11-05", reviewed="2026-11-01", result="fail", lapses="-")
    result = _review_run(now)
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_CODE_FIELD_RESET]
    assert result.texts["review.md"] == review(1, "Item one", box="1", due="2026-11-02", reviewed="2026-11-01",
                                               result="fail", lapses="6")  # a leech is never reset


def test_valid_code_fields_the_agent_changed_are_put_back():
    now = review(1, "Item one", box="5", due="2027-06-01", reviewed="2026-10-20", result="fail", lapses="0")
    result = _review_run(now)
    assert result.texts["review.md"] == SEEN_LEECH
    assert "had ['box', 'due', 'lapses'] changed" in result.warnings[0].detail


def test_a_malformed_review_line_repaired_by_the_fold_keeps_the_seen_code_fields():
    seen = review(1, "Item one", box="4", due="2026-11-20", reviewed="2026-11-01", result="pass", lapses="6")
    broken = seen + " · extra"
    untouched = _review_run(broken, seen=seen)
    assert not untouched.violations, untouched.violations
    assert [w.check for w in untouched.warnings] == [FoldCheck.REGISTRY_LINE_MALFORMED]
    assert untouched.texts == {}
    fields = {"item": "Item one", "key_idea": "-", "topic": "-", "last_reviewed": "2026-11-01", "last_result": "pass"}
    repaired = _review_run(broken, [{"op": "update", "id": "Q1", "fields": fields}], seen=seen)
    assert not repaired.violations, repaired.violations
    assert repaired.texts["review.md"] == seen


def test_a_review_item_new_since_the_previous_fold_starts_in_box_one():
    now = REVIEWS + review(2, "Item two", box="4", due="2026-11-06", lapses="3")
    result = _apply([], _inputs(**{"review.md": RegistryInput(now, seen=REVIEWS)}))
    assert result.texts["review.md"].split("\n")[1] == review(2, "Item two", box="1", due="2026-11-02", lapses="0")


def test_a_review_dated_after_the_fold_is_refused_and_not_stepped():
    now = review(1, "Item one", box="3", due="2026-11-05", reviewed="2062-11-01", result="pass", lapses="5")
    result = _review_run(now)
    assert _checks(result) == [FoldCheck.REGISTRY_DATE_IN_FUTURE]
    assert result.texts == {}


def test_the_fold_records_a_review_only_on_a_record_a_check_flagged():
    unflagged = _apply([{"op": "update", "id": "Q1", "fields": {"last_reviewed": "2026-11-02", "last_result": "pass"}}])
    assert _checks(unflagged) == [FoldCheck.RECORD_REVIEW_BY_FOLD, FoldCheck.RECORD_REVIEW_BY_FOLD]
    added = _apply([{"op": "add", "id": "Q2", "fields": {"item": "Item two", "last_result": "pass"}}])
    assert _checks(added) == [FoldCheck.RECORD_REVIEW_BY_FOLD]
    future = review(1, "Item one", box="3", due="2026-11-05", reviewed="2062-11-01", result="pass", lapses="5")
    repaired = _review_run(future, [{"op": "update", "id": "Q1", "fields": {"last_reviewed": "2026-10-20",
                                                                         "last_result": "fail"}}])
    assert not repaired.violations, repaired.violations
    assert repaired.texts["review.md"] == SEEN_LEECH


def test_an_edited_chronology_row_is_a_violation_quoting_the_edit_until_a_new_row_corrects_it():
    seen = event(1, "2026-10-01", "Event one")
    edited = event(1, "2026-10-01", "Event one, moved to 2026-12-01")
    result = apply_registries(CASE_TEMPLATE, {"chronology.md": RegistryInput(edited, seen=seen)}, (), FOLD_DAY)
    assert _checks(result) == [FoldCheck.REGISTRY_ROW_CHANGED]
    assert "Event one, moved to 2026-12-01" in result.violations[0].detail
    assert result.texts["chronology.md"] == seen
    correction = {"event_date": "2026-10-01", "entry_date": "2026-11-02", "event": "Corrects EV1: moved to 2026-12-01",
                  "provenance": "owner"}
    corrected = apply_registries(CASE_TEMPLATE, {"chronology.md": RegistryInput(edited, seen=seen)},
                                 parse_record_edits([{"op": "add", "id": "EV2", "fields": correction}]), FOLD_DAY)
    assert not corrected.violations, corrected.violations
    assert [w.check for w in corrected.warnings] == [FoldCheck.REGISTRY_RECORD_RESTORED]


@pytest.mark.parametrize("line", ["EV2: 2026-10-05 something", "| EV2 | 2026-10-05 | x |", "loose note"])
def test_a_line_that_is_not_a_record_is_refused_in_a_written_file_and_quarantined_by_the_fold(line):
    seen = event(1, "2026-10-01", "Event one")
    ledger = CASE_TEMPLATE.ledger_for_id("EV1")
    assert ledger is not None
    assert [v.check for v in check_registry(seen + "\n" + line, ledger, seen=seen)] == [
        FoldCheck.REGISTRY_LINE_NOT_RECORD]
    result = apply_registries(CASE_TEMPLATE, {"chronology.md": RegistryInput(seen + "\n" + line, seen=seen)}, (),
                              FOLD_DAY)
    assert _checks(result) == []
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_LINE_QUARANTINED]
    assert result.log_lines == (f"- 2026-11-02 [quarantined] chronology.md: {line}",)
    assert result.texts == {"chronology.md": seen}


@pytest.mark.parametrize("word", ["Contradicts", "CORRECTS", "contradicts"])
def test_a_chronology_reference_is_read_in_any_case(word):
    seen = event(1, "2026-10-01", "Event one")
    text = seen + "\n" + event(2, "2026-10-02", f"{word} EV99")
    result = apply_registries(CASE_TEMPLATE, {"chronology.md": RegistryInput(text, seen=seen)}, (), FOLD_DAY)
    assert _checks(result) == [FoldCheck.CHRONOLOGY_REF_UNKNOWN]


@pytest.mark.parametrize("text, edit, problem", [
    (CHARACTERS + character(3, "Name three", status="merged→CH2") + "\n",
     {"op": "merge", "id": "CH3", "into": "CH1"}, "CH3 is already merged"),
    (CHARACTERS.replace(character(2, "Name two"), character(2, "Name two", status="inactive"))
     + character(3, "Name three") + "\n", {"op": "merge", "id": "CH3", "into": "CH2"}, "CH2 is inactive"),
])
def test_a_merge_names_a_live_record_and_a_merged_record_is_never_merged_again(text, edit, problem):
    result = _apply([edit], _inputs(**{"characters.md": RegistryInput(text, seen=text)}))
    assert _checks(result) == [FoldCheck.RECORD_MERGE_INVALID]
    assert problem in result.violations[0].detail


def test_a_dash_is_an_empty_value_so_a_required_name_given_as_dash_is_refused():
    result = _apply([{"op": "add", "id": "CH3", "fields": {"name": "-", "role": "guide"}}])
    assert [(v.check, v.detail) for v in result.violations] == [
        (FoldCheck.RECORD_FIELD_INVALID, "record CH3: 'name' = '' is not valid for 'name'")]


def test_a_padded_record_id_is_refused_in_the_fold_and_in_a_written_file_and_quarantined_on_a_clash():
    with pytest.raises(ValueError, match=r"records\[0\]\.id must be a record id: .* no leading zero"):
        parse_record_edits([{"op": "add", "id": "CH01", "fields": {"name": "Other"}}])
    line = "CH01 · Other · - · lead · - · active · - · - · owner"
    ledger = GOAL_TEMPLATE.ledger_for_id("CH1")
    assert ledger is not None
    assert [v.check for v in check_registry(CHARACTERS + line + "\n", ledger, seen=CHARACTERS)] == [
        FoldCheck.REGISTRY_LINE_MALFORMED]
    result = _apply([], _inputs(**{"characters.md": RegistryInput(CHARACTERS + line + "\n", seen=CHARACTERS)}))
    assert _checks(result) == []
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_LINE_QUARANTINED]
    assert result.log_lines == (f"- 2026-11-02 [quarantined] characters.md: {line}",)
    assert result.texts == {"characters.md": CHARACTERS}


def test_aliases_compare_split_at_semicolons_and_commas():
    result = _apply([{"op": "add", "id": "CH3", "fields": {"name": "Name three", "aliases": "Alias x, Name one"}}])
    assert _checks(result) == [FoldCheck.REGISTRY_DUPLICATE_NAME]


def test_a_record_whose_seen_line_was_broken_starts_its_code_fields_over():
    broken_seen = SEEN_LEECH + " · extra"
    result = _review_run(SEEN_LEECH, seen=broken_seen)
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_CODE_FIELD_RESET]
    # no valid seen values: the record counts as new (box 1, no lapses), and its review is stepped from there
    assert result.texts["review.md"] == review(1, "Item one", box="1", due="2026-10-21", reviewed="2026-10-20",
                                               result="fail", lapses="1")


def test_an_update_that_leaves_a_malformed_line_invalid_changes_nothing():
    broken = SEEN_LEECH + " · extra"
    fields = {"item": "Item one", "key_idea": "-", "topic": "-", "last_reviewed": "2026-11-01", "last_result": "maybe"}
    result = _review_run(broken, [{"op": "update", "id": "Q1", "fields": fields}])
    assert FoldCheck.RECORD_FIELD_INVALID in _checks(result)
    assert "review.md" not in result.texts  # the registry is left as it was



# --- C1 review round 3: a defect the registry already holds never blocks the fold ------------------------------------

def test_a_line_that_is_not_a_record_is_moved_to_the_log_with_its_text():
    chronology = event(1, "2026-10-01", "Event one")
    stray = chronology + "\nEV2: 2026-10-05 something"
    add = [{"op": "add", "id": "EV2", "fields": {"event_date": "2026-10-05", "entry_date": "2026-11-02",
                                                "event": "something", "provenance": "owner"}}]
    result = _apply(add, {"chronology.md": RegistryInput(stray, seen=chronology)}, template=CASE_TEMPLATE)
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_LINE_QUARANTINED]
    assert result.log_lines == ("- 2026-11-02 [quarantined] chronology.md: EV2: 2026-10-05 something",)
    assert _lines(result, "chronology.md") == [chronology, event(2, "2026-10-05", "something").replace(
        "2026-10-05 · 2026-10-05", "2026-10-05 · 2026-11-02")]


def test_a_malformed_new_chronology_row_is_quarantined_and_a_malformed_seen_one_restored():
    chronology = event(1, "2026-10-01", "Event one")
    broken = event(1, "2026-10-01", "Event one") + " · extra\nEV2 · someday · x"
    result = _apply([], {"chronology.md": RegistryInput(broken, seen=chronology)}, template=CASE_TEMPLATE)
    assert result.log_lines == ("- 2026-11-02 [quarantined] chronology.md: EV2 · someday · x",)
    assert [v.check for v in result.violations] == [FoldCheck.REGISTRY_ROW_CHANGED]  # the fold can add a correction
    assert result.texts["chronology.md"] == chronology


@pytest.mark.parametrize("padded", ["CH02", "CH00"])
def test_a_padded_id_that_cannot_become_canonical_is_quarantined(padded):
    line = character(2, "Name copy").replace("CH2", padded)
    result = _apply([], _inputs(**{"characters.md": RegistryInput(CHARACTERS + line, seen=CHARACTERS)}))
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_LINE_QUARANTINED]
    assert result.log_lines == (f"- 2026-11-02 [quarantined] characters.md: {line}",)


def test_a_new_review_item_takes_the_values_code_gives_never_the_agents():
    now = REVIEWS + review(2, "Item two", box="4", due="2099-01-01", lapses="3") + "\n"
    now += review(3, "Item three", box="5", due="2099-01-01", reviewed="2026-11-02", result="pass", lapses="2")
    result = _apply([], _inputs(**{"review.md": RegistryInput(now, seen=REVIEWS)}))
    assert not result.violations, result.violations
    assert _lines(result, "review.md")[1:] == [
        review(2, "Item two"),
        review(3, "Item three", box="2", due="2026-11-05", reviewed="2026-11-02", result="pass")]


def _padded(line: str) -> str:
    return line.replace("Q1 ", "Q01 ", 1)


def test_a_padded_row_of_the_previous_fold_is_kept_under_its_canonical_id_with_its_code_fields():
    seen = _padded(SEEN_LEECH)
    result = _review_run(seen, seen=seen)
    assert not result.violations, result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_ID_CANONICALISED]
    assert result.texts["review.md"] == SEEN_LEECH


def test_a_padded_row_with_a_changed_code_field_gets_it_back_from_the_seen_row_under_the_canonical_id():
    seen = _padded(SEEN_LEECH)
    now = _padded(review(1, "Item one", box="5", due="2026-11-05", reviewed="2026-10-20", result="fail", lapses="5"))
    result = _review_run(now, seen=seen)
    assert not result.violations, result.violations
    assert sorted(w.check.value for w in result.warnings) == sorted(
        [FoldCheck.REGISTRY_ID_CANONICALISED.value, FoldCheck.REGISTRY_CODE_FIELD_RESET.value])
    reset = next(w for w in result.warnings if w.check is FoldCheck.REGISTRY_CODE_FIELD_RESET)
    assert "['box']" in reset.detail
    assert result.texts["review.md"] == SEEN_LEECH


# --- Learning's words: the fold validates the word clock and never recomputes it ---------------------------------------

def _learning_template() -> Any:
    from src.adapters.filesystem_project_template_loader import load_project_packages
    from src.composition.project_setup import PROJECT_PACKAGES_ROOT
    from src.domain.project_template import ProjectType
    return load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])


WORD_SEEN = ("W1 · das Haus · the house · say · - · 2026-10-01 · 2 · 2026-11-03 · - · 0 · "
             "2026-10-01 pass, 2026-10-30 pass · - · -\n")
# The record tool wrote a fail since the previous fold: the clock moved between folds.
WORD_NOW = ("W1 · das Haus · the house · say · - · 2026-10-01 · 1 · 2026-11-02 · 2026-11-02 · 1 · "
            "2026-10-01 pass, 2026-10-30 pass, 2026-11-01 fail · - · -\n")


def _learning_run(words: str, seen: str, edits: Optional[List[Dict[str, Any]]] = None) -> RegistryResult:
    # every registry of the template gets an input (the runner passes an absent file as ""): topics.md and targets.md
    # are empty here
    inputs = {"words.md": RegistryInput(words, seen=seen), "topics.md": RegistryInput("", seen=""),
              "journal.md": RegistryInput("", seen=""), "profile.md": RegistryInput("", seen=""),
              "targets.md": RegistryInput("", seen="")}
    return _apply(edits or [], inputs, template=_learning_template())


# WORD_SEEN and WORD_NOW are written without the trailing `block` and `origin`: a line from before they existed reads.
def test_the_fold_keeps_the_clock_the_record_tool_wrote_since_the_previous_fold():
    result = _learning_run(WORD_NOW, WORD_SEEN)
    assert not result.violations and not result.warnings
    assert "words.md" not in result.texts and dict(result.records["words.md"])["W1"]["step"] == "1"


def test_a_word_whose_clock_does_not_hold_together_is_kept_as_written_out_of_the_views_with_a_warning():
    broken = WORD_NOW.replace(" · 1 · 2026-10-01 pass", " · 0 · 2026-10-01 pass")   # lapses no longer count the fail
    result = _learning_run(broken, WORD_SEEN)
    assert not result.violations
    assert [w.check for w in result.warnings] == [FoldCheck.REGISTRY_LINE_MALFORMED]
    assert "words.md" not in result.texts and result.records["words.md"] == ()


def test_a_word_the_fold_adds_starts_its_clock_and_the_fold_never_writes_one():
    added = _learning_run(WORD_SEEN, WORD_SEEN, [{"op": "add", "id": "W2", "fields": {"word": "der Tisch"}}])
    assert not added.violations
    # the line ends with the word's block, its origin and the hold's two days, all empty: the fold names no block and
    # never sets the others
    assert _lines(added, "words.md")[-1] == (
        f"W2 · der Tisch · - · - · - · {FOLD_DAY} · 0 · {FOLD_DAY} · - · 0 · - · - · - · - · - · - · -")
    for field in ("due", "parked_until", "dropped", "corrected", "said_in_call"):
        refused = _learning_run(WORD_SEEN, WORD_SEEN, [{"op": "update", "id": "W1", "fields": {field: "2026-12-01"}}])
        assert [v.check for v in refused.violations] == [FoldCheck.RECORD_CODE_FIELD], field
    refused = _learning_run(WORD_SEEN, WORD_SEEN, [{"op": "update", "id": "W1", "fields": {"origin": "call"}}])
    assert [v.check for v in refused.violations] == [FoldCheck.RECORD_CODE_FIELD]
