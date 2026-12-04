"""The fold output's shape held by code (PROJECT_CHANNELS_RFC §5.5): an item's text with a copy of its own id in front
is taken as the text after it; a log entry given as `{date, tag, text}` is rendered in the template's line format and
then checked like any line; a field failure names the shape of the text, not of the state line."""
import json
from datetime import date

import pytest

from src.domain.project_fold import FoldCheck, LogEntry, apply_fold, parse_fold_output
from tests.unit.domain.test_project_fold import (
    FOLD_DAY, K_BARE, K_LOG, SESSION, STATE, TEMPLATE, _fold, _k_add, _k_apply, _k_checks, _typed_apply, _typed_fold,
)

DECISION = 'Decision three · 2026-11-02 · "decision three holds"'


def _apply(fold, template=TEMPLATE, state=STATE, **kwargs):
    return apply_fold(state, parse_fold_output(json.dumps(fold)), template, SESSION, FOLD_DAY, **kwargs)


class TestTheItemsOwnId:
    def test_a_leading_copy_of_the_items_own_id_is_taken_off(self):
        fold = parse_fold_output(json.dumps(_fold(items=[
            {"op": "update", "id": "T01", "text": "T01 · Topic alpha · done · 4 · 1"}])))
        assert fold.items[0].text == "Topic alpha · done · 4 · 1"

    def test_the_merge_writes_the_id_once(self):
        result = _apply(_fold(items=[{"op": "update", "id": "T01", "text": "T01 · Topic alpha · done · 4 · 1"}]))
        assert result.ok, result.violations
        assert "T01 Topic alpha · done · 4 · 1" in result.state_text.splitlines()
        assert "T01 · " not in result.state_text

    @pytest.mark.parametrize("text", ["T02 · Topic alpha · done · 4 · 1", "T01", "T01 ·", "Topic T01 · done"])
    def test_another_id_a_bare_id_or_an_id_inside_the_text_stays(self, text):
        fold = parse_fold_output(json.dumps(_fold(items=[{"op": "update", "id": "T01", "text": text}])))
        assert fold.items[0].text == text

    def test_a_field_failure_names_the_fields_after_the_id(self):
        result = _typed_apply("goal", _typed_fold("goal", items=[
            {"op": "add", "id": "MS2", "text": "Milestone two · someday · open"}]))
        [failure] = [v for v in result.violations if v.check is FoldCheck.ITEM_FIELDS_INVALID]
        assert "'milestone · target:date! · status'" in failure.detail and "<id>" not in failure.detail


class TestLogEntries:
    def test_an_entry_object_is_parsed_into_its_parts(self):
        fold = parse_fold_output(json.dumps(_fold(log=[
            {"date": "2026-12-01", "tag": "solved", "text": "P004 T01 two attempts"}, "- 2026-12-01 [solved] P005"])))
        assert fold.log == (LogEntry(date(2026, 12, 1), "solved", "P004 T01 two attempts"),
                            "- 2026-12-01 [solved] P005")

    def test_entries_are_rendered_in_the_templates_format_in_order(self):
        result = _apply(_fold(log=[{"date": "2026-12-01", "tag": "solved", "text": "P004 T01 two attempts"},
                                   "- 2026-12-01 [attempted] P005"]))
        assert result.ok, result.violations
        assert result.log_lines[:2] == ("- 2026-12-01 [solved] P004 T01 two attempts", "- 2026-12-01 [attempted] P005")

    def test_an_entry_with_an_unknown_tag_fails_the_tag_check(self):
        result = _apply(_fold(log=[{"date": "2026-12-01", "tag": "musing", "text": "a thought"}]))
        assert {v.check for v in result.violations} == {FoldCheck.LOG_TAG_UNKNOWN}

    def test_an_entry_dated_outside_the_session_fails_the_range_check(self):
        result = _apply(_fold(log=[{"date": "2026-11-20", "tag": "solved", "text": "P004"}]))
        assert {v.check for v in result.violations} == {FoldCheck.LOG_DATE_OUT_OF_RANGE}

    def test_a_retired_entry_is_still_the_models_and_refused(self):
        result = _apply(_fold(log=[{"date": "2026-12-01", "tag": "retired", "text": "T02 gone"}]))
        assert FoldCheck.LOG_RETIRED_BY_MODEL in {v.check for v in result.violations}

    def test_a_decision_entry_logs_the_added_decision(self):
        entry = {"date": "2026-11-02", "tag": "decision", "text": "D3 taken on the owner's word"}
        logged = _k_apply(K_BARE, items=[_k_add(DECISION)], log=(K_LOG, entry))  # type: ignore[arg-type]
        assert logged.ok, logged.violations
        unlogged = _k_apply(K_BARE, items=[_k_add(DECISION)], log=(K_LOG,))
        assert _k_checks(unlogged) == {FoldCheck.DECISION_NOT_LOGGED}

    def test_a_decision_with_its_own_id_in_front_folds_as_without_it(self):
        result = _k_apply(K_BARE, items=[_k_add(f"D3 · {DECISION}")],
                          log=(K_LOG, "- 2026-11-02 [decision] D3 taken on the owner's word"))
        assert result.ok, result.violations
        assert f"D3 {DECISION}" in result.state_text.splitlines()

    @pytest.mark.parametrize("entry, message", [
        ({"date": "2026-12-1", "tag": "solved", "text": "x"}, "log[0].date must be an ISO date"),
        ({"date": 20261201, "tag": "solved", "text": "x"}, "log[0].date must be an ISO date"),
        ({"date": "2026-12-01", "tag": "solved"}, "log[0] must hold exactly date, tag and text"),
        ({"date": "2026-12-01", "tag": "solved", "text": "x", "seq": 3}, "log[0] must hold exactly date, tag and text"),
        ({"date": "2026-12-01", "tag": "", "text": "x"}, "log[0].tag must be one non-empty line"),
        ({"date": "2026-12-01", "tag": "solved", "text": "a\nb"}, "log[0].text must be one non-empty line"),
    ])
    def test_a_malformed_entry_is_a_shape_error(self, entry, message):
        with pytest.raises(ValueError) as caught:
            parse_fold_output(json.dumps(_fold(log=[entry])))
        assert message in str(caught.value)
