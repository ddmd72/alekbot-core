"""The record tools' lines, built in code (decision project_catalogue_tool.md): the model gives what a record is about,
`write_record` gives the id, the dates, the status, the counts and the provenance, and every line it writes is one the
fold reads (`read_registry`) and the write-time check passes (`check_written_lines`)."""
from datetime import date
from typing import Any, Dict, Optional

import pytest

from src.domain.project_catalogue_write import (
    CATALOGUE_TOOL,
    LEARNING_TOOL,
    RecordOutcome,
    clean_value,
    drop_records_of,
    provenance_for,
    record_tool_for,
    tool_registries,
    write_record,
)
from src.domain.project_registry import check_written_lines, read_registry
from src.domain.project_template import LedgerFile
from tests.unit.domain.project_type_fixtures import GOAL, compose

TODAY = date(2026, 12, 8)
LATER = date(2026, 12, 9)
SLUG = "garden-shed"
FELT_FILE = f"projects/{SLUG}/materials/felt-quote.md"
TEMPLATE = compose(GOAL, ("catalogue", {"kind": "materials", "fields": ("ref", "use")}),
                   ("catalogue", {"kind": "suppliers", "fields": ("contact", "since:date")}), ("learning", {}))
MATERIALS_HEAD = "# MA<n> · name · aliases · ref · use · description · status · first_seen · last_updated · provenance\n"
FELT = ("MA1 · Roofing felt quote · felt quote · workspace:projects/garden-shed/materials/felt-quote.md · price the roof "
        "· - · active · 2026-12-01 · 2026-12-01 · owner")
SHED_PLAN = "MA2 · Shed plan · - · drive:dr1:abc · the shed's sizes · - · merged→MA1 · 2026-12-01 · 2026-12-02 · owner"


def _ledger(path: str) -> LedgerFile:
    return next(r for r in TEMPLATE.registries() if r.path == path)


def _write(path: str, text: str, args: Dict[str, Any], *, log: str = "", today: date = TODAY,
           provenance: str = "owner", live: Optional[list] = None) -> RecordOutcome:
    ledger = _ledger(path)
    outcome = write_record(TEMPLATE, ledger, text, log, args, today=today, provenance=provenance,
                           live_paths=[FELT_FILE] if live is None else live)
    if outcome.written:   # every line code writes is one the fold reads and the write-time check passes
        assert all(r.fields is not None for r in read_registry(outcome.text, ledger)), outcome.text
        assert check_written_lines(text, outcome.text, ledger) == []
        assert outcome.message.startswith("Tool note: ") and outcome.line in outcome.message
    else:
        assert outcome.text == text and outcome.message.startswith("Tool note: nothing was written: ")
    return outcome


def _record_lines(text: str) -> list:
    return [line for line in text.split("\n") if line and not line.startswith("#")]


# --- which tool writes which registry ---------------------------------------------------------------------------------

def test_the_catalogues_are_the_catalogue_tools_and_learnings_files_the_learning_tools():
    assert [r.path for r in tool_registries(TEMPLATE.registries(), CATALOGUE_TOOL)] == ["materials.md", "suppliers.md"]
    assert [r.path for r in tool_registries(TEMPLATE.registries(), LEARNING_TOOL)] == ["review.md", "mistakes.md"]
    assert {record_tool_for(r) for r in TEMPLATE.registries()} == {CATALOGUE_TOOL, LEARNING_TOOL}


def test_a_types_own_tool_on_a_ledger_wins_and_tool_registries_follows_it():
    # COACHING_PLATFORM_RFC §6.2 row 9: the host table holds the general tools only; a type's tool rides the ledger.
    from dataclasses import replace
    from src.domain.project_template import RegistryRole
    blocks = LedgerFile(path="topics.md", id_prefix="B", role=RegistryRole.BLOCKS, fields=TEMPLATE.registries()[0].fields)
    assert record_tool_for(blocks) is None
    owned = replace(blocks, tool="toy_record")
    registries = (*TEMPLATE.registries(), owned)
    assert record_tool_for(owned) == "toy_record"
    assert tool_registries(registries, "toy_record") == (owned,)
    assert [r.path for r in tool_registries(registries, CATALOGUE_TOOL)] == ["materials.md", "suppliers.md"]


# --- catalogue: add ---------------------------------------------------------------------------------------------------

def test_an_add_of_a_material_writes_its_fields_in_order_with_code_owned_ones_filled():
    out = _write("materials.md", MATERIALS_HEAD, {
        "op": "add", "kind": "materials", "name": "Roofing felt quote", "aliases": ["felt quote"],
        "ref": f"workspace:{FELT_FILE}", "use": "price the roof", "description": "The supplier's quote for 10 m²"})
    assert out.written and out.record_id == "MA1"
    assert out.line == ("MA1 · Roofing felt quote · felt quote · workspace:projects/garden-shed/materials/felt-quote.md"
                        " · price the roof · The supplier's quote for 10 m² · active · 2026-12-08 · 2026-12-08 · owner")
    assert out.text == MATERIALS_HEAD + out.line + "\n"


def test_an_add_of_a_two_field_kind_writes_its_own_fields_in_their_place():
    out = _write("suppliers.md", "", {"op": "add", "name": "Example Hardware Co.", "contact": "the shop's desk",
                                      "since": "2026-11-30"}, provenance="reminder")
    assert out.line == ("SU1 · Example Hardware Co. · - · the shop's desk · 2026-11-30 · - · active · 2026-12-08 · "
                        "2026-12-08 · reminder")


def test_the_next_id_counts_the_highest_written_and_the_quarantined_ids_and_never_reuses_one():
    log = "- 2026-12-02 [quarantined] materials.md: MA7 · a line code moved out\n"
    out = _write("materials.md", MATERIALS_HEAD + FELT + "\n", {"op": "add", "name": "Shed door hinge"}, log=log)
    assert out.record_id == "MA8"


def test_a_name_or_alias_a_live_record_holds_writes_nothing_and_returns_that_record():
    text = MATERIALS_HEAD + FELT + "\n"
    for args in ({"op": "add", "name": "FELT  Quote"}, {"op": "add", "name": "Felt sample", "aliases": ["roofing felt quote"]}):
        out = _write("materials.md", text, args)
        assert not out.written
        assert "is already a name of MA1 in materials.md" in out.message and FELT in out.message
        assert out.message.endswith("To add to what it holds, update MA1.")


def test_a_merged_records_names_do_not_block_an_add():
    out = _write("materials.md", SHED_PLAN + "\n" + FELT.replace("MA1 · Roofing felt quote", "MA1 · Felt") + "\n",
                 {"op": "add", "name": "Shed plan"})
    assert out.written and out.record_id == "MA3"


@pytest.mark.parametrize("args, reason", [
    ({"op": "add", "aliases": ["felt"]}, "add needs the thing's name"),
    ({"op": "add", "name": "Felt", "aliases": ["felt, black"]}, "the alias 'felt, black' holds a comma or a semicolon"),
    ({"op": "add", "name": "Felt", "aliases": "felt; black"}, "the alias 'felt; black' holds a comma or a semicolon"),
    ({"op": "add", "name": "Felt", "status": "inactive"}, "a new record takes its first status from code"),
    ({"op": "remove", "name": "Felt"}, "op is add or update"),
    ({"op": "add", "name": "Felt", "contact": "the yard"}, "contact is not a field of materials"),
    ({"op": "add", "name": "Felt", "ref": "workspace:projects/garden-shed/materials/gone.md"},
     "workspace:projects/garden-shed/materials/gone.md names no file of this project's folder"),
    ({"op": "add", "name": "Felt sample", "ref": FELT_FILE},
     f"workspace:{FELT_FILE} is already the ref of MA1 in materials.md, which reads: {FELT}. To add to what it holds"),
])
def test_a_catalogue_add_is_refused_with_its_reason(args, reason):
    out = _write("materials.md", MATERIALS_HEAD + FELT + "\n", args)
    assert reason in out.message


def test_a_project_path_given_as_a_ref_becomes_a_workspace_ref_and_is_checked():
    out = _write("materials.md", "", {"op": "add", "name": "Felt quote", "ref": FELT_FILE})
    assert f" · workspace:{FELT_FILE} · " in out.line
    refused = _write("materials.md", "", {"op": "add", "name": "Felt quote", "ref": FELT_FILE}, live=[])
    assert not refused.written


def test_a_drive_or_web_ref_is_never_checked_against_the_folder():
    assert _write("materials.md", "", {"op": "add", "name": "Felt guide", "ref": "https://example.org/felt"},
                  live=[]).written


def test_separators_and_line_breaks_inside_a_value_are_normalised_never_refused():
    out = _write("materials.md", "", {"op": "add", "name": "Felt · quote", "use": "price\nthe  roof ·",
                                      "description": "· ten m² · black"})
    assert out.line.startswith("MA1 · Felt - quote · - · - · price the roof · ten m² - black · active")
    assert clean_value("-") == "" and clean_value(" a b ") == "a b"


def test_empty_parameters_count_as_not_given():
    out = _write("materials.md", "", {"op": "add", "kind": "materials", "name": "Felt", "aliases": [], "ref": "",
                                      "use": "", "description": "", "status": "", "id": ""})
    assert out.line == "MA1 · Felt · - · - · - · - · active · 2026-12-08 · 2026-12-08 · owner"


# --- catalogue: update ------------------------------------------------------------------------------------------------

def test_an_update_changes_only_the_fields_given_and_dates_the_change_today():
    out = _write("materials.md", MATERIALS_HEAD + FELT + "\n", {"op": "update", "id": "ma1", "use": "order the felt"},
                 today=LATER, provenance="worker")
    assert out.line == FELT.replace("price the roof", "order the felt").replace(
        "2026-12-01 · 2026-12-01 · owner", "2026-12-01 · 2026-12-09 · owner")   # provenance unchanged


def test_an_update_merges_aliases_without_repeats_or_the_canonical_name():
    out = _write("materials.md", FELT + "\n", {"op": "update", "id": "MA1",
                                                "aliases": ["Felt Quote", "shed felt", "roofing felt quote"]})
    assert out.line.startswith("MA1 · Roofing felt quote · felt quote; shed felt · ")
    renamed = _write("materials.md", FELT + "\n", {"op": "update", "id": "MA1", "name": "Felt quote"})
    assert renamed.line.startswith("MA1 · Felt quote · - · ")   # the old alias is the new name now


def test_status_inactive_is_set_by_update_and_merged_never_is():
    assert _write("materials.md", FELT + "\n", {"op": "update", "id": "MA1", "status": "Inactive"}).line.split(
        " · ")[6] == "inactive"
    for status in ("merged", "merged→MA2"):
        out = _write("materials.md", FELT + "\n", {"op": "update", "id": "MA1", "status": status})
        assert "status is one of active, inactive; a merge is the fold's" in out.message


@pytest.mark.parametrize("text, args, reason", [
    (FELT, {"op": "update", "use": "x"}, "update names the record to change by its id"),
    (FELT, {"op": "update", "id": "MA9", "use": "x"}, "MA9 is not a record of materials.md"),
    (FELT, {"op": "update", "id": "MA1"}, "update names at least one field to change"),
    (SHED_PLAN + "\n" + FELT, {"op": "update", "id": "MA2", "use": "x"}, "MA2 was merged into MA1"),
    ("MA1 · Felt · broken", {"op": "update", "id": "MA1", "use": "x"}, "MA1's line in materials.md does not read"),
])
def test_an_update_is_refused_with_its_reason(text, args, reason):
    assert reason in _write("materials.md", text + "\n", args).message


# --- learning: review -------------------------------------------------------------------------------------------------

def test_a_review_item_starts_in_box_one_due_today_and_its_review_is_dated_by_code():
    added = _write("review.md", "", {"op": "add", "kind": "review", "item": "Shed roof pitch",
                                     "key_idea": "felt needs a slope", "topic": "roof"})
    assert added.line == "Q1 · Shed roof pitch · felt needs a slope · roof · 1 · 2026-12-08 · - · - · 0"
    reviewed = _write("review.md", added.text, {"op": "update", "id": "Q1", "result": "Pass"}, today=LATER)
    assert reviewed.line == "Q1 · Shed roof pitch · felt needs a slope · roof · 1 · 2026-12-08 · 2026-12-09 · pass · 0"


@pytest.mark.parametrize("args, reason", [
    ({"op": "add", "key_idea": "a slope"}, "add needs the item to recall"),
    ({"op": "add", "item": "Shed roof pitch"}, "this item is already Q1 in review.md"),
    ({"op": "add", "item": "Shed door hinge", "result": "pass"}, "a review result is recorded with update"),
    ({"op": "update", "id": "Q1", "result": "maybe"}, "result must be one of pass, partial, fail"),
    ({"op": "update", "id": "Q1", "box": "3"}, "box is not a field of review"),
    ({"op": "update", "id": "Q1", "seen_again": True}, "seen_again is not a field of review"),
])
def test_a_review_write_is_refused_with_its_reason(args, reason):
    text = "Q1 · Shed roof pitch · felt needs a slope · roof · 1 · 2026-12-08 · - · - · 0\n"
    assert reason in _write("review.md", text, args).message


# --- learning: mistakes -----------------------------------------------------------------------------------------------

def test_a_mistake_is_dated_today_seen_once_and_open_and_seen_again_raises_its_count():
    added = _write("mistakes.md", "", {"op": "add", "kind": "mistakes", "what": "Cut the felt short",
                                       "cause": "Careless", "why": "measured once", "prevention_rule": "measure twice"})
    assert added.line == ("M1 · 2026-12-08 · - · - · careless · Cut the felt short · measured once · - · measure twice"
                          " · 1 · open")
    again = _write("mistakes.md", added.text, {"op": "update", "id": "M1", "seen_again": True}, today=LATER)
    assert again.line.endswith(" · measure twice · 2 · open") and again.line.startswith("M1 · 2026-12-08 · ")
    fixed = _write("mistakes.md", again.text, {"op": "update", "id": "M1", "status": "fixed", "seen_again": False})
    assert fixed.line.endswith(" · 2 · fixed")


def test_a_mistake_seen_again_is_reopened_since_its_prevention_did_not_hold():
    fixed = "M1 · 2026-12-01 · - · - · careless · Cut the felt short · - · - · measure twice · 1 · fixed\n"
    again = _write("mistakes.md", fixed, {"op": "update", "id": "M1", "seen_again": True, "status": "fixed"})
    assert again.line.endswith(" · measure twice · 2 · open")


@pytest.mark.parametrize("args, reason", [
    ({"op": "add", "cause": "time"}, "add needs what went wrong"),
    ({"op": "add", "what": "Late felt order", "cause": "luck"}, "cause must be one of concept, method"),
    ({"op": "add", "what": "Late felt order", "seen_again": True}, "seen_again is for a recorded mistake"),
    ({"op": "add", "what": "Late felt order", "times_seen": "3"}, "times_seen is not a field of mistakes"),
])
def test_a_mistake_write_is_refused_with_its_reason(args, reason):
    assert reason in _write("mistakes.md", "", args).message


# --- provenance, a deleted file's records ---------------------------------------------------------------------------

@pytest.mark.parametrize("origin, provenance", [
    ("chat", "owner"), ("voice:ask_alek", "owner"), ("voice:send_to_chat", "owner"),
    ("background:external_task_deliver", "worker"), ("background:execute_reminder", "reminder"),
    ("background:daily_email_review", "email"), ("background:project_draft_event", "project_draft_event"),
    ("background:unknown", "unknown"),
])
def test_provenance_comes_from_the_runs_origin(origin, provenance):
    assert provenance_for(origin) == provenance


def test_a_deleted_files_records_are_dropped_and_others_kept():
    other = FELT.replace("MA1", "MA3").replace("Roofing felt quote", "Felt sample").replace("felt quote", "-").replace(
        "felt-quote.md", "felt-sample.md")
    text = MATERIALS_HEAD + FELT + "\n" + other + "\n"
    kept, dropped = drop_records_of(text, _ledger("materials.md"), FELT_FILE)
    assert dropped == ["MA1"] and kept == MATERIALS_HEAD + other + "\n"
    assert drop_records_of(text, _ledger("review.md"), FELT_FILE) == (text, [])
