"""A template whose coaching programme keeps the Passport's status line (`status_owner: coaching`, COACHING_PLATFORM_RFC
§5.4.5, §5.7): the pack flag and its refusals, the composed template's flag, and the fold that carries the line
through, refuses a status of its own and still takes the owner's close."""
import copy
import json
from datetime import date
from typing import Any, Dict, Optional

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.domain.project_checks import FoldCheck
from src.domain.project_composition import parse_type_pack
from src.domain.project_fold import RegistryInput, apply_fold, parse_fold_output, passport_status
from src.domain.project_template import TemplateError, parse_project_template
from tests.unit.domain.project_type_fixtures import GOAL as GOAL_PACK

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
LEARNING = PACKAGES.compose("toy-drills", "learning", [])
GOAL = PACKAGES.compose("toy-goal", "goal", [])
SKELETON = PACKAGES.types["learning"].skeleton["state.md"]
DAY = date(2026, 12, 1)
REGISTRIES = {ledger.path: RegistryInput("", seen="") for ledger in LEARNING.registries()}


def _state(status: str) -> str:
    head = "## Passport\nWritten by code at the first fold."
    assert head in SKELETON
    return SKELETON.replace(head, f"## Passport\nname: toy-drills\ntype: learning\nstatus: {status}\n"
                                  "last fold: 2026-11-10")


def _fold(state: str, status: Optional[str], *, closing: bool = False):
    output: Dict[str, Any] = {"sections": {"Focus": "Toy focus.", "Next step": "Toy step.", "Handoff": "Toy handoff."},
                              "items": [], "log": [], "keep": [1], "off_topic": []}
    if status is not None:
        output["status"] = status
    return apply_fold(state, parse_fold_output(json.dumps(output)), LEARNING, (1,), DAY, registries=REGISTRIES,
                      closing=closing)


def test_learning_composes_with_the_programme_as_the_status_owner_and_a_plain_type_without():
    assert LEARNING.status_owner == "coaching"
    assert GOAL.status_owner is None


@pytest.mark.parametrize("proposed", [None, "paused"])
def test_the_fold_carries_the_passport_status_through_and_takes_no_status_of_its_own(proposed):
    result = _fold(_state("paused"), proposed)
    assert result.violations == () and result.status == "paused"
    assert passport_status(result.state_text, LEARNING) == "paused"


def test_a_status_that_differs_from_the_passport_is_refused_with_the_line_it_says():
    result = _fold(_state("paused"), "active")
    assert [v.check for v in result.violations] == [FoldCheck.STATUS_UNKNOWN]
    assert "kept by its coaching programme (the Passport says paused)" in result.violations[0].detail


def test_the_owners_closing_fold_still_sets_its_outcome():
    result = _fold(_state("active"), "stopped", closing=True)
    assert result.violations == () and result.status == "stopped"
    assert passport_status(result.state_text, LEARNING) == "stopped"


def test_a_first_fold_needs_no_status_and_leaves_the_line_for_the_mirror():
    result = _fold(SKELETON, None)
    assert result.violations == () and result.status is None
    assert passport_status(result.state_text, LEARNING) is None


def _pack(**changes: Any) -> Dict[str, Any]:
    raw = copy.deepcopy(GOAL_PACK)
    raw.update(changes)
    return raw


def test_the_pack_flag_is_read_and_refused_off_a_coaching_pack_or_with_another_owner():
    assert parse_type_pack(_pack(coaching=True, status_owner="coaching")).status_owner == "coaching"
    assert parse_type_pack(_pack(coaching=True)).status_owner is None
    with pytest.raises(TemplateError, match="pack.status_owner: only 'coaching', on a pack that says coaching: true"):
        parse_type_pack(_pack(status_owner="coaching"))
    with pytest.raises(TemplateError, match="pack.status_owner: only 'coaching'"):
        parse_type_pack(_pack(coaching=True, status_owner="kernel"))


def test_a_template_takes_the_flag_only_with_a_type():
    raw = {"name": "toy", "state": {"max_chars": 10000, "sections": [{"heading": "Focus", "class": "regenerated"}]},
           "log": {"tags": ["note"], "line_format": "- {date} [{tag}] {text}"}, "status_owner": "coaching"}
    with pytest.raises(TemplateError, match="status_owner: only 'coaching', with a type"):
        parse_project_template(raw)
