"""A projects specialist's proposal (`domain/project_proposal.py`) and its draft (`domain/project_draft.py`): the shape
checks of a new project and of an execution setting, the identity key of a proposal, and a draft's payload read by its
kind."""
import pytest
from pydantic import ValidationError

from src.domain.project import ProjectExecutionSetting
from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind
from src.domain.project_owner_text import BRIEF_MAX_CHARS, REASON_MAX_CHARS, OwnerTextPayload
from src.domain.project_proposal import (
    BindPayload,
    ProjectPlace,
    ProjectPlaceKind,
    ProposalChannel,
    execution_problem,
    new_project_problem,
    proposal_key,
)
from src.domain.user import PerformanceTier as T

REASONS = {"type_reason": "it ends", "modules_reason": "none needed", "model_reason": "cheap enough"}


@pytest.mark.parametrize("slug, brief, reasons, fragment", [
    ("Herb_Bed", "Purpose: x", REASONS, "cannot name a project"),
    ("list", "Purpose: x", REASONS, "cannot name a project"),
    ("herb-bed", "  \n", REASONS, "brief is empty"),
    ("herb-bed", "x" * (BRIEF_MAX_CHARS + 1), REASONS, "over the cap"),
    ("herb-bed", "Purpose: x\n## Focus", REASONS, "starts with '## '"),
    ("herb-bed", "Purpose: x", {**REASONS, "model_reason": ""}, "model_reason is empty"),
    ("herb-bed", "Purpose: x", {**REASONS, "type_reason": "y" * (REASON_MAX_CHARS + 1)}, "type_reason is"),
])
def test_a_malformed_new_project_is_refused_with_its_reason(slug, brief, reasons, fragment):
    assert fragment in new_project_problem(slug, brief, reasons)


def test_a_well_formed_new_project_passes():
    assert new_project_problem("herb-bed", "Purpose: a herb bed\nDone when: -", REASONS) is None


@pytest.mark.parametrize("setting, fragment", [
    (ProjectExecutionSetting(provider="delta", tier=T.BALANCED), "provider 'delta'"),
    (ProjectExecutionSetting(provider="alpha", tier=T.TIER1), "tier 'tier1'"),
    (ProjectExecutionSetting(provider="alpha", tier=T.ECO, thinking_effort="max"), "thinking effort 'max'"),
])
def test_an_execution_smart_cannot_run_on_is_refused(setting, fragment):
    assert fragment in execution_problem(setting, ("alpha", "beta"))


def test_an_execution_smart_runs_on_passes():
    assert execution_problem(ProjectExecutionSetting(provider="beta", tier=T.ULTRA, thinking_effort="xhigh"),
                             ("alpha", "beta")) is None
    assert execution_problem(ProjectExecutionSetting(provider="beta", tier=T.ECO), ("beta",)) is None


def test_the_key_names_what_the_save_writes_where_it_was_proposed():
    key = proposal_key("create", "slack:C1", {"slug": "a", "modules": [1, 2]})
    assert key == proposal_key("create", "slack:C1", {"modules": [1, 2], "slug": "a"})
    assert len({key, proposal_key("bind", "slack:C1", {"slug": "a", "modules": [1, 2]}),
                proposal_key("create", "slack:C2", {"slug": "a", "modules": [1, 2]}),
                proposal_key("create", "slack:C1", {"slug": "b", "modules": [1, 2]})}) == 4


def test_the_place_key_is_the_platform_and_the_channel():
    assert ProjectPlace(ProjectPlaceKind.UNBOUND, "slack", "C1", "channel").origin == "slack:C1"


def _bind_data(payload):
    return {"user_id": "u1", "slug": "herb-bed", "kind": "bind", "origin": "model", "reason": "r", "generation": 0,
            "payload": payload}


def test_a_stored_draft_reads_its_payload_by_its_kind():
    channel = {"platform": "slack", "channel_id": "C1", "channel_type": "channel"}
    draft = ProjectDraft(**_bind_data({"channel": channel, "origin": "slack:C1"}))
    assert draft.payload == BindPayload(channel=ProposalChannel(**channel), origin="slack:C1")
    assert ProjectDraft(**draft.model_dump(mode="json")) == draft


@pytest.mark.parametrize("payload", [
    {"text": "t", "base": "0", "heading": "Brief"},                       # an owner text's shape under `bind`
    OwnerTextPayload(text="t", base="0", heading="Brief"),
])
def test_a_payload_of_another_kinds_shape_is_refused(payload):
    with pytest.raises(ValidationError):
        ProjectDraft(**_bind_data(payload))


def test_an_unknown_kind_is_refused_by_the_kind_itself():
    with pytest.raises(ValidationError):
        ProjectDraft(**{**_bind_data({}), "kind": "rename"})


def test_an_owner_text_draft_still_reads_as_before():
    draft = ProjectDraft(user_id="u1", slug="herb-bed", kind=ProjectDraftKind.BRIEF, origin=DraftOrigin.FOLD,
                         reason="r", generation=2, payload={"text": "t", "base": "0", "heading": "Brief"})
    assert draft.payload == OwnerTextPayload(text="t", base="0", heading="Brief")
