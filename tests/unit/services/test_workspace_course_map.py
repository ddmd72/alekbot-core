"""A Learning project's course map through `WorkspaceService` (over the real `ProjectRegistryGuard`, the shipped
packages and an in-memory workspace store): a profile write whose language has a pack seeds the project once (the
phrase stages into topics.md, targets.md, the map last); `item_state` writes into the map; a target is checked against
it; a language with no pack seeds nothing and every map write is a `Tool error:`."""
from datetime import date

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.course_map import parse_course_map
from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
from src.domain.project import ProjectExecutionSetting
from src.domain.project_template import RegistryRole
from src.domain.topic_map import read_blocks
from src.domain.user import PerformanceTier
from src.domain.workspace import WorkspaceCall
from src.infrastructure.project_catalogue_tools import build_learner_record_declaration
from src.services.project_registry_guard import ProjectRegistryGuard
from src.services.project_session_service import ProjectSessionService
from src.services.workspace_service import WorkspaceService
from tests.support.firestore_eval import EvalDb
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"
SLUG = "linguas"
TODAY = date(2026, 12, 8)
MAP_FILE = f"projects/{SLUG}/course_map.md"
TOPICS = f"projects/{SLUG}/topics.md"
TARGETS = f"projects/{SLUG}/targets.md"
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")


class World:
    def __init__(self) -> None:
        self.projects = FirestoreProjectStore(EvalDb(), "eval_projects")
        self.sessions = ProjectSessionService(self.projects, draw_key=lambda: "amber-falcon-river")
        self.store = InMemoryWorkspaceStore()
        self.packages = load_project_packages(PROJECT_PACKAGES_ROOT)
        self.guard = ProjectRegistryGuard(self.projects, self.packages)
        self.service = WorkspaceService(self.store, registry_ledger=self.guard.ledger_for,
                                        registry_template=self.guard.catalogues, course_pack=self.guard.course_pack)

    async def record(self, args: dict):
        call = WorkspaceCall(user_id=USER, origin="chat", fire_key=None, record_tools=frozenset({LEARNER_RECORD_TOOL}))
        return await self.service.catalogue_record(call, SLUG, LEARNER_RECORD_TOOL, args, TODAY)

    def blocks(self):
        template = self.packages.compose(SLUG, "learning", [])
        return read_blocks(template.ledgers_with_role(RegistryRole.BLOCKS)[0], self.store.live_text(USER, TOPICS) or "")


@pytest.fixture
async def world():
    w = World()
    await w.sessions.create_project(USER, SLUG, "learning", SETTING)
    return w


async def test_a_profile_naming_a_language_with_a_pack_seeds_the_project_once(world):
    profile = await world.record({"kind": "profile", "op": "add", "language": "Spanish", "minutes_per_day": "15"})
    assert not profile.failed, profile.text
    assert "code added its course map to this project as course_map.md" in profile.text
    assert world.store.live_text(USER, MAP_FILE) == world.packages.course_pack("learning", "Spanish").map_text
    assert world.store.live_text(USER, TARGETS) == "# T<n> · item · why\n"
    blocks = world.blocks()
    assert blocks[0].name.startswith("F01-F04") and blocks[0].record_id == "B1"     # repair heads the queue
    assert len(blocks) == 19 and all(b.plan == "open" for b in blocks)
    # a later profile write finds the map and seeds nothing again
    again = await world.record({"kind": "profile", "op": "update", "minutes_per_day": "20"})
    assert not again.failed and "course map" not in again.text and len(world.blocks()) == 19


async def test_a_language_without_a_pack_seeds_nothing_and_every_map_write_is_a_tool_error(world):
    profile = await world.record({"kind": "profile", "op": "add", "language": "German"})
    assert not profile.failed and "course map" not in profile.text
    assert world.store.live_text(USER, MAP_FILE) is None and world.store.live_text(USER, TOPICS) is None
    for args in ({"op": "item_state", "item": "G01", "state": "passed", "reason": "a call showed it"},
                 {"kind": "target", "op": "add", "item": "G01"}):
        out = await world.record(args)
        assert out.failed and out.text.startswith("Tool error: nothing was written: this project holds no course map")
    assert world.store.live_text(USER, TARGETS) is None


async def test_item_states_and_targets_are_written_against_the_seeded_map(world):
    await world.record({"kind": "profile", "op": "add", "language": "español"})
    state = await world.record({"op": "item_state", "item": "G01", "state": "assumed",
                                "reason": "before the confirmed start"})
    assert not state.failed and state.text.startswith("Tool note: recorded assumed on G01")
    assert parse_course_map(world.store.live_text(USER, MAP_FILE)).item("G01").state.state == "assumed"
    unknown = await world.record({"op": "item_state", "item": "Z99", "state": "passed", "reason": "r"})
    assert unknown.failed and "Z99 is not an item" in unknown.text
    target = await world.record({"kind": "target", "op": "add", "item": "s02A", "why": "stress in cognates"})
    assert not target.failed and "T1 · S02a · stress in cognates" in world.store.live_text(USER, TARGETS)
    off = await world.record({"kind": "target", "op": "add", "item": "pharmacy"})
    assert off.failed and off.text.startswith("Tool error:") and "pharmacy is not an item" in off.text


def test_the_tool_declares_the_map_parameters_with_the_four_states():
    template = load_project_packages(PROJECT_PACKAGES_ROOT).compose(SLUG, "learning", [])
    props = build_learner_record_declaration(template.registries())["parameters"]["properties"]
    assert "target" in props["kind"]["enum"] and "item_state" in props["op"]["enum"]
    assert props["state"]["enum"] == ["passed", "another_round", "too_early", "assumed"]
    assert {"item", "reason", "next_check", "why"} <= set(props)
    assert props["records"]["items"]["properties"]["state"] == props["state"]
