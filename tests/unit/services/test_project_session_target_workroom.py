"""`ProjectSessionTarget.workroom` and `holds` (PROJECT_CHANNELS_RFC §5.8): where a project's own reminder fires. The real
project store on the evaluating Firestore fake, the binding port's fake with semantics."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.project import ProjectExecutionSetting
from src.domain.user import PerformanceTier
from src.services.project_session_service import ProjectSessionService
from src.services.project_session_target import ProjectSessionTarget, ProjectTarget
from tests.support.fact_review_world import FakeChannelBindings
from tests.support.firestore_eval import EvalDb

SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")


def _binding(owner: str = "u1", slug: str = "demo-project", channel: str = "C0PROJ1") -> ChannelBinding:
    return ChannelBinding(channel_id=channel, agent_type="project", intent="project", created_by=owner,
                          kind=BINDING_KIND_PROJECT, project_slug=slug)


@pytest.fixture
async def rig():
    store = FirestoreProjectStore(EvalDb(), "eval_projects")
    sessions = ProjectSessionService(store, draw_key=lambda: "k-1")
    bindings = FakeChannelBindings()
    await sessions.create_project("u1", "demo-project", "demo-template", SETTING)
    return SimpleNamespace(store=store, bindings=bindings, target=ProjectSessionTarget(bindings, sessions))


async def _bind(rig, binding: ChannelBinding = None) -> None:
    await rig.store.set_bound_channel("u1", "demo-project", "C0PROJ1")
    rig.bindings.bindings["C0PROJ1"] = binding or _binding()


async def test_a_bound_project_whose_binding_names_it_is_its_workroom(rig):
    await _bind(rig)

    found = await rig.target.workroom("u1", "demo-project")

    assert found == ProjectTarget("u1", "demo-project", channel_id="C0PROJ1", execution=SETTING,
                                  project_type="demo-template")
    assert found.session_id == "project:u1:demo-project"
    assert await rig.target.holds(found) is True


async def test_an_unbound_project_has_no_workroom(rig):
    assert await rig.target.workroom("u1", "demo-project") is None


async def test_a_missing_project_has_no_workroom(rig):
    assert await rig.target.workroom("u1", "other-project") is None


@pytest.mark.parametrize("binding", [
    None, _binding(slug="other-project"), _binding(owner="u2"),
    ChannelBinding(channel_id="C0PROJ1", agent_type="tutor", intent="tutor_chat", created_by="u1"),
])
async def test_a_channel_whose_binding_is_not_the_projects_is_no_workroom(rig, binding):
    await rig.store.set_bound_channel("u1", "demo-project", "C0PROJ1")
    if binding is not None:
        rig.bindings.bindings["C0PROJ1"] = binding

    assert await rig.target.workroom("u1", "demo-project") is None


async def test_read_errors_propagate(rig, monkeypatch):
    await _bind(rig)

    async def boom(*_args, **_kw):
        raise RuntimeError("down")

    monkeypatch.setattr(rig.bindings, "get", boom)
    with pytest.raises(RuntimeError):
        await rig.target.workroom("u1", "demo-project")
    with pytest.raises(RuntimeError):
        await rig.target.holds(ProjectTarget("u1", "demo-project", channel_id="C0PROJ1"))
    monkeypatch.setattr(rig.store, "get_project", boom)
    with pytest.raises(RuntimeError):
        await rig.target.workroom("u1", "demo-project")


async def test_holds_is_false_once_the_channel_is_unbound_or_rebound(rig):
    await _bind(rig)
    found = await rig.target.workroom("u1", "demo-project")

    rig.bindings.bindings["C0PROJ1"] = _binding(slug="other-project")
    assert await rig.target.holds(found) is False
    del rig.bindings.bindings["C0PROJ1"]
    assert await rig.target.holds(found) is False
    assert await rig.target.holds(ProjectTarget("u1", "demo-project")) is False   # no channel at all


async def test_is_workroom_raises_on_a_failed_read(rig, monkeypatch, caplog):
    async def boom(*_args, **_kw):
        raise RuntimeError("down")

    monkeypatch.setattr(rig.bindings, "get", boom)
    with pytest.raises(RuntimeError):
        await rig.target.is_workroom("C0PROJ1")
    assert "[ProjectTarget] binding lookup for C0PROJ1 failed" in caplog.text


# ------------------------------------------------------------------------------------------------ owner_slack_id

class _Users:
    def __init__(self, identities=None, fails=False, missing=False) -> None:
        self.identities, self.fails, self.missing = identities or {}, fails, missing

    async def get_user(self, user_id):
        if self.fails:
            raise RuntimeError("profile store down")
        return None if self.missing else SimpleNamespace(platform_identities=self.identities)


@pytest.mark.parametrize("users, expected", [
    (None, None),
    (_Users({"slack": "U0OWNER1"}), "U0OWNER1"),
    (_Users({"telegram": "t1"}), None),
    (_Users(missing=True), None),
    (_Users(fails=True), None),
], ids=["no_lookup", "slack", "no_slack_identity", "no_profile", "failed_read"])
async def test_the_owners_slack_id_is_their_slack_identity_or_none(users, expected):
    assert await ProjectSessionTarget(FakeChannelBindings(), MagicMock(), users).owner_slack_id("u1") == expected
