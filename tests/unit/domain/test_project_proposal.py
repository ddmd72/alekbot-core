"""A projects specialist's proposal (`domain/project_proposal.py`) and its draft (`domain/project_draft.py`): the shape
checks of a new project and of an execution setting, the identity key of a proposal, and a draft's payload read by its
kind."""
import pytest
from pydantic import ValidationError

from src.domain.project import ProjectExecutionSetting
from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind
from src.domain.project_owner_text import BRIEF_MAX_CHARS, REASON_MAX_CHARS, OwnerTextPayload
from src.domain.project_proposal import (
    ArchivePayload,
    BindPayload,
    ModePayload,
    ProjectPlace,
    ProjectPlaceKind,
    ProposalChannel,
    RenamePayload,
    StructurePayload,
    execution_problem,
    new_project_problem,
    proposal_key,
)
from src.domain.user import PerformanceTier as T
from src.domain.user import lift_to_floor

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
    (ProjectExecutionSetting(provider="alpha", tier=T.ECO, thinking_effort="extreme"), "thinking effort 'extreme'"),
])
def test_an_execution_smart_cannot_run_on_is_refused(setting, fragment):
    assert fragment in execution_problem(setting, ("alpha", "beta"))


def test_an_execution_smart_runs_on_passes():
    assert execution_problem(ProjectExecutionSetting(provider="beta", tier=T.ULTRA, thinking_effort="xhigh"),
                             ("alpha", "beta")) is None
    assert execution_problem(ProjectExecutionSetting(provider="beta", tier=T.ECO), ("beta",)) is None


@pytest.mark.parametrize("tier, refused", [
    (T.ECO, True), (T.BALANCED, True), (T.PERFORMANCE, False), (T.ULTRA, False),
])
def test_a_tier_below_the_providers_project_floor_is_refused(tier, refused):
    floors = {"beta": T.PERFORMANCE}
    problem = execution_problem(ProjectExecutionSetting(provider="beta", tier=tier), ("alpha", "beta"), floors)

    assert (problem is not None) is refused
    if refused:
        assert "'performance' or above" in problem and repr(tier.value) in problem
    # another provider has no floor: every offered tier passes
    assert execution_problem(ProjectExecutionSetting(provider="alpha", tier=tier), ("alpha", "beta"), floors) is None


@pytest.mark.parametrize("tier, floor, lifted", [
    (T.ECO, T.PERFORMANCE, T.PERFORMANCE),
    (T.BALANCED, T.PERFORMANCE, T.PERFORMANCE),
    (T.PERFORMANCE, T.PERFORMANCE, T.PERFORMANCE),
    (T.ULTRA, T.PERFORMANCE, T.ULTRA),
    (T.TIER2, T.PERFORMANCE, T.PERFORMANCE),      # a slot off the ladder is not vouched for
    (T.ECO, None, T.ECO),
    (T.TIER1, None, T.TIER1),
])
def test_lift_to_floor(tier, floor, lifted):
    assert lift_to_floor(tier, floor) is lifted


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


SHED_CLOSE = {"id": "S1", "outcome": "reached",
              "summary": {"done": "Felt laid, door hung", "result": "The shed is dry", "ending": "Reached"}}
STRUCTURE = {
    "opens": [{"id": "S2", "title": "Kitchen garden", "aliases": ["beds"], "description": "Beds on the lawn",
               "template": "goal", "mode": "goal-shaping", "mode_reason": "the result is not yet checkable",
               "brief": "Purpose: beds for radishes, lettuce and peas", "replaces": None}],
    "closes": [SHED_CLOSE],
    "moves": [{"item": "T3", "source": "", "target": "S2", "target_heading": "Next step",
               "line": "- T3 measure the lawn"}],
    "stays": [{"item": "C2", "source": "", "reason": "a recurring check has no place in a goal"}],
    "children_digest": "c0ffee", "channel_id": "C0PROJ1", "origin": "slack:C0PROJ1",
}


@pytest.mark.parametrize("kind", ["subproject", "restructure", "close_subproject"])
def test_a_structure_draft_reads_its_payload_by_its_kind(kind):
    draft = ProjectDraft(**{**_bind_data(STRUCTURE), "slug": "oak-street", "kind": kind})
    assert isinstance(draft.payload, StructurePayload) and draft.kind is ProjectDraftKind(kind)
    assert draft.payload.closes[0].summary.done == "Felt laid, door hung"
    assert ProjectDraft(**draft.model_dump(mode="json")) == draft
    with pytest.raises(ValidationError):                          # a structure payload under `bind` is refused
        ProjectDraft(**_bind_data(STRUCTURE))


def test_a_structure_payload_refuses_a_malformed_summary():
    closes = [{**SHED_CLOSE, "summary": {**SHED_CLOSE["summary"], "done": "Felt laid\nDoor hung"}}]
    with pytest.raises(ValidationError):
        StructurePayload(**{**STRUCTURE, "closes": closes})


@pytest.mark.parametrize("kind, payload", [
    ("archive", {"outcome": "closed", "origin": "slack:C0PROJ1", "subproject_closes": [SHED_CLOSE],
                 "children_digest": "c0ffee"}),
    ("mode", {"mode": "goal-engineer", "previous": "goal-dispatcher", "channel_id": "C0PROJ1",
              "origin": "slack:C0PROJ1", "subproject": "S1"}),
    ("rename", {"title": "Garden shed", "previous_title": "Shed", "origin": "slack:C0PROJ1", "subproject": "S1"}),
    ("brief", {"text": "Purpose: a dry shed", "base": "0", "heading": "Brief", "subproject": "S1"}),
])
def test_a_draft_naming_a_child_round_trips(kind, payload):
    draft = ProjectDraft(**{**_bind_data(payload), "slug": "oak-street", "kind": kind})
    assert ProjectDraft(**draft.model_dump(mode="json")) == draft
    assert draft.payload.model_dump(mode="json") == {**draft.payload.model_dump(mode="json"), **payload}


def test_a_draft_stored_before_subprojects_names_no_child():
    archive = ArchivePayload(outcome="closed", origin="slack:C0PROJ1")
    assert archive.subproject_closes == [] and archive.children_digest is None
    assert ModePayload(mode="area-topic", channel_id="C0PROJ1", origin="slack:C0PROJ1").subproject is None
    assert RenamePayload(title="The Skoda", origin="slack:C0PROJ1").subproject is None


def test_an_owner_text_draft_still_reads_as_before():
    draft = ProjectDraft(user_id="u1", slug="herb-bed", kind=ProjectDraftKind.BRIEF, origin=DraftOrigin.FOLD,
                         reason="r", generation=2, payload={"text": "t", "base": "0", "heading": "Brief"})
    assert draft.payload == OwnerTextPayload(text="t", base="0", heading="Brief")
