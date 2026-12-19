"""A Learning project's course map through `WorkspaceService` (over the real `ProjectRegistryGuard`, the shipped
packages and an in-memory workspace store): a profile write whose language has a pack seeds the project once (the
phrase stages into topics.md, targets.md, the map last); `item_state` writes into the map; a target is checked against
it; a language with no pack seeds nothing and every map write is a `Tool error:`."""
import logging
from datetime import date

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.course_map import parse_course_map
from src.domain.learner_record_texts import LEARNER_RECORD_TOOL
from src.domain.llm import ToolCall
from src.domain.project import ProjectExecutionSetting
from src.domain.project_template import RegistryRole
from src.domain.run_project import run_project_scope
from src.domain.topic_map import read_blocks
from src.domain.user import PerformanceTier
from src.domain.workspace import WorkspaceCall
from src.infrastructure.project_catalogue_tools import build_learner_record_declaration, make_learner_record_handler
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


# --- review round: the seed under a concurrent write, the read, the map and the targets through the workspace tool ----

OWN_BLOCK = "B1 · Around the town · Asking the way · open\n"


def _concurrent_topics(world):
    """A writer of another run that changes topics.md just before the seed's put lands."""
    return lambda: world.store.seed(USER, TOPICS, OWN_BLOCK)


async def _run(world, command: str, args: dict, *, known: dict = None, record_tools=frozenset()):
    call = WorkspaceCall(user_id=USER, origin="chat", fire_key=None, known=dict(known or {}), record_tools=record_tools)
    with run_project_scope(SLUG):
        return await world.service.run(call, command, args)


async def test_a_seed_that_meets_a_concurrent_write_reads_again_and_seeds(world):
    world.store.before_put = [lambda: None, _concurrent_topics(world)]     # the profile's put, then the seed's first
    profile = await world.record({"kind": "profile", "op": "add", "language": "Spanish"})
    assert not profile.failed and "code added its course map to this project as course_map.md" in profile.text
    assert world.store.live_text(USER, MAP_FILE) is not None
    names = [b.name for b in world.blocks()]
    assert names[0] == "Asking the way" and len(names) == 20                # the other run's block kept, stages added


async def test_a_conflict_that_persists_is_a_warning_and_a_tool_note_and_the_next_profile_write_seeds(world, caplog):
    world.store.before_put = [lambda: None, _concurrent_topics(world), _concurrent_topics(world)]
    with caplog.at_level(logging.INFO):
        profile = await world.record({"kind": "profile", "op": "add", "language": "Spanish"})
    assert not profile.failed
    assert "Tool note: the profile is written, and its language has a course pack (Spanish (Spain))" in profile.text
    assert "Code adds it at the next write of the profile." in profile.text
    assert world.store.live_text(USER, MAP_FILE) is None
    seed_logs = [r for r in caplog.records if "course map not seeded" in r.getMessage()]
    assert [r.levelno for r in seed_logs] == [logging.WARNING]
    again = await world.record({"kind": "profile", "op": "update", "minutes_per_day": "20"})
    assert "code added its course map" in again.text and world.store.live_text(USER, MAP_FILE) is not None


async def test_course_reads_the_map_with_states_and_targets_and_writes_nothing(world):
    none = await world.record({"op": "course"})
    assert not none.failed and none.text.startswith("Tool note: this project holds no course map (course_map.md)")
    await world.record({"kind": "profile", "op": "add", "language": "Spanish"})
    await world.record({"op": "item_state", "item": "G01", "state": "passed", "reason": "a call showed it"})
    await world.record({"kind": "target", "op": "add", "item": "G02", "why": "the next form"})
    before = {p: world.store.versions_of(USER, p) for p in (MAP_FILE, TARGETS, TOPICS)}
    shown = await world.record({"op": "course"})
    assert not shown.failed
    lines = shown.text.splitlines()
    assert "Grammar:" in lines and "Phrases:" in lines
    assert any(line.startswith("- G01 · ") and line.endswith("passed on 2026-12-08: a call showed it") for line in lines)
    assert "targets.md: 1 of 3 slots taken:" in lines and "- T1 · G02 · the next form" in lines
    assert {p: world.store.versions_of(USER, p) for p in before} == before


async def test_course_is_a_call_of_its_own_never_an_item_of_records(world):
    from src.domain.learner_record_texts import REASON_NOT_IN_RECORDS

    async def records(tool_call):
        raise AssertionError("an item of records reached the record path")
    handler = make_learner_record_handler(records, None)
    result = await handler(ToolCall(id="c1", name=LEARNER_RECORD_TOOL, args={"records": [{"op": "course"}]}))
    assert result.failed and REASON_NOT_IN_RECORDS in result.result_str and "course" in REASON_NOT_IN_RECORDS


@pytest.mark.parametrize("command, args", [
    ("create", {"path": MAP_FILE, "content": "## Grammar\n- G01 · blank\n"}),
    ("str_replace", {"path": MAP_FILE, "old_str": "## Grammar", "new_str": "## Grammatik"}),
    ("insert", {"path": MAP_FILE, "insert_line": -1, "insert_text": "  - 2026-12-08 · passed · by hand"}),
    ("delete", {"path": MAP_FILE}),
    ("rename", {"path": MAP_FILE, "new_path": f"projects/{SLUG}/old_map.md"}),
    ("rename", {"path": f"projects/{SLUG}/notes.md", "new_path": MAP_FILE}),
    ("copy", {"path": MAP_FILE, "source": f"workspace:projects/{SLUG}/notes.md"}),
    ("restore", {"path": MAP_FILE, "generation": 1}),
])
async def test_no_workspace_command_changes_the_course_map_and_its_states_stay(world, command, args):
    await world.record({"kind": "profile", "op": "add", "language": "Spanish"})
    await world.record({"op": "item_state", "item": "G01", "state": "passed", "reason": "a call showed it"})
    world.store.seed(USER, f"projects/{SLUG}/notes.md", "## Grammar\n- G01 · notes\n")
    kept = world.store.live_text(USER, MAP_FILE)
    out = await _run(world, command, args, known={MAP_FILE: world.store.versions_of(USER, MAP_FILE)[-1].generation})
    assert out.failed and out.text.startswith(f"Tool error: nothing was changed: {MAP_FILE} is the place of this "
                                              "project's course map")
    assert "learner_record op item_state" in out.text and "learner_record op course" in out.text
    assert world.store.live_text(USER, MAP_FILE) == kept
    again = await world.record({"kind": "profile", "op": "update", "minutes_per_day": "25"})
    assert "course map" not in again.text
    assert parse_course_map(world.store.live_text(USER, MAP_FILE)).item("G01").state.state == "passed"


async def test_a_project_with_no_map_cannot_get_one_through_the_workspace_tool(world):
    await world.record({"kind": "profile", "op": "add", "language": "German"})
    out = await _run(world, "create", {"path": MAP_FILE, "content": "## Grammar\n- G01 · by hand\n"})
    assert out.failed and out.text.startswith("Tool error: nothing was changed:")
    assert world.store.live_text(USER, MAP_FILE) is None


async def test_a_course_map_file_of_another_project_type_is_not_judged():
    w = World()
    await w.sessions.create_project(USER, SLUG, "goal", SETTING)
    out = await _run(w, "create", {"path": MAP_FILE, "content": "the route of the walk\n"})
    assert not out.failed and w.store.live_text(USER, MAP_FILE) == "the route of the walk\n"


async def test_a_workspace_write_to_targets_is_held_to_the_slots_and_the_map(world):
    await world.record({"kind": "profile", "op": "add", "language": "Spanish"})
    off = await _run(world, "insert", {"path": TARGETS, "insert_line": -1, "insert_text": "T1 · Z99 · off the map"})
    assert off.failed and off.text.startswith(f"Tool error: nothing was written: {TARGETS} holds the learner's targets")
    assert "Z99 is not an item of this project's course map" in off.text
    for n, item in enumerate(("G01", "G02", "S01"), 1):
        ok = await _run(world, "insert", {"path": TARGETS, "insert_line": -1, "insert_text": f"T{n} · {item} · why"})
        assert not ok.failed, ok.text
    fourth = await _run(world, "insert", {"path": TARGETS, "insert_line": -1, "insert_text": "T4 · G09a · why"})
    assert fourth.failed and "would hold 4 targets" in fourth.text
    swapped = await _run(world, "str_replace", {"path": TARGETS, "old_str": "T3 · S01", "new_str": "T3 · G09a"})
    assert not swapped.failed, swapped.text
    assert world.store.live_text(USER, TARGETS).splitlines()[1:] == ["T1 · G01 · why", "T2 · G02 · why",
                                                                     "T3 · G09a · why"]


async def test_a_workspace_target_in_a_project_with_no_map_is_refused(world):
    await world.record({"kind": "profile", "op": "add", "language": "German"})
    out = await _run(world, "create", {"path": TARGETS, "content": "T1 · G01 · why\n"})
    assert out.failed and "holds no course map" in out.text and world.store.live_text(USER, TARGETS) is None


async def test_course_prints_the_level_the_projects_mode_corrects_up_to(world):
    await world.record({"kind": "profile", "op": "add", "language": "Spanish", "minutes_per_day": "15"})
    async def mode_of(user_id, slug):
        return "learning-grammar"

    world.service = WorkspaceService(world.store, registry_ledger=world.guard.ledger_for,
                                     registry_template=world.guard.catalogues, course_pack=world.guard.course_pack,
                                     project_mode=mode_of, stage_level=world.guard.stage_level)
    shown = await world.record({"op": "course"})
    assert "Stage corrects up to: B1." in shown.text.splitlines()
