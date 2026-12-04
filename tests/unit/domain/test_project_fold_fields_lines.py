"""What code writes from the fold's fields (PROJECT_CHANNELS_RFC §5.5): a `·` that is not the separator stays in a
value (an owner's words copied into a basis may hold one), and a decision's `[decision]` line is dated from its
`since` when that day is inside the session."""
import json
from datetime import date
from typing import Any, Dict

import pytest

from src.domain.project_fold import FoldCheck, apply_fold, parse_fold_output
from src.domain.project_registry import RegistryInput
from tests.unit.domain.test_project_fold import K_BARE, K_DAY, K_GOAL_BODIES, K_LOG, K_SECTIONS, K_SESSION, _k_state

OWNER_TURNS = {2: "Keep the 3·4 shed plan as it is."}


def _apply(items, session_start: date = K_DAY):
    fold: Dict[str, Any] = {"sections": K_SECTIONS, "items": list(items), "log": [K_LOG], "keep": [],
                            "off_topic": [], "status": "active"}
    registries = {ledger.path: RegistryInput("", seen="") for ledger in K_BARE.registries()}
    return apply_fold(_k_state(K_BARE, K_GOAL_BODIES), parse_fold_output(json.dumps(fold)), K_BARE, K_SESSION, K_DAY,
                      session_start=session_start, registries=registries, project_name="Demo project",
                      owner_turns_by_seq=OWNER_TURNS)


def _milestone(name: str) -> Dict[str, Any]:
    return {"op": "update", "id": "MS1", "fields": {"milestone": name, "target": "2026-11-20", "status": "open"}}


class TestTheSeparator:
    def test_a_dot_inside_a_value_is_written_and_read_back(self):
        result = _apply([_milestone("The 3·4 plan, a ·draft")])
        assert result.ok, result.violations
        assert "MS1 The 3·4 plan, a ·draft · 2026-11-20 · open" in result.state_text.splitlines()

    def test_an_owner_span_holding_a_dot_folds(self):
        decision = {"op": "add", "id": "D3", "fields": {"decision": "Keep the plan", "since": "2026-11-02",
                                                        "basis": {"turn": 2, "quote": "the 3·4 shed plan"}}}
        result = _apply([decision])
        assert result.ok, result.violations
        assert 'D3 Keep the plan · 2026-11-02 · "the 3·4 shed plan"' in result.state_text.splitlines()

    @pytest.mark.parametrize("name", ["One · two", "trailing ·", "·leading"])
    def test_the_separator_or_a_dot_at_a_values_edge_fails_the_item(self, name):
        [failure] = _apply([_milestone(name)]).violations
        assert failure.check is FoldCheck.ITEM_FIELDS_INVALID
        assert failure.detail == ("item MS1: field 'milestone' holds '·' where it separates fields: ' · ' inside the "
                                  "value, or '·' at its start or end")


class TestTheDecisionLineDate:
    def test_a_since_inside_the_session_dates_the_decision_line(self):
        decision = {"op": "add", "id": "D3", "fields": {"decision": "Keep the plan", "since": "2026-10-31",
                                                        "basis": {"turn": 2, "quote": "Keep the 3·4 shed plan"}}}
        result = _apply([decision], session_start=date(2026, 10, 30))
        assert result.ok, result.violations
        assert "- 2026-10-31 [decision] D3 Keep the plan" in result.log_lines
