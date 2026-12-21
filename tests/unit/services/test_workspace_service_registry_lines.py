"""A project's registry is checked when the agent writes it (PROJECT_CHANNELS_RFC §5.7): create, str_replace and insert
refuse a write that brings a line the fold cannot read, naming the line; `ProjectRegistryGuard` says which path is a
registry of which project."""
import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.project import AttachedModule, ProjectExecutionSetting
from src.domain.run_project import run_project_scope
from src.domain.user import PerformanceTier
from src.domain.workspace import WorkspaceCall
from src.services.project_registry_guard import ProjectRegistryGuard
from src.services.project_session_service import ProjectSessionService
from src.services.workspace_service import WorkspaceService
from tests.support.firestore_eval import EvalDb
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

USER = "u1"
SLUG = "garden-shed"
REVIEW = f"projects/{SLUG}/review.md"
SETTING = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")
GOOD = "Q1 · Shed roof pitch · - · - · 1 · 2026-11-02 · - · - · 0"
SECOND = "Q2 · Shed door hinge · - · - · 1 · 2026-11-02 · - · - · 0"
BROKEN = "Q2 · Shed door hinge"


class World:
    def __init__(self) -> None:
        self.projects = FirestoreProjectStore(EvalDb(), "eval_projects")
        self.sessions = ProjectSessionService(self.projects, draw_key=lambda: "amber-falcon-river")
        self.store = InMemoryWorkspaceStore()
        self.guard = ProjectRegistryGuard(self.projects, load_project_packages(PROJECT_PACKAGES_ROOT))
        self.service = WorkspaceService(self.store, registry_ledger=self.guard.ledger_for)

    async def create(self) -> None:
        await self.sessions.create_project(USER, SLUG, "goal", SETTING, modules=[AttachedModule(name="learning")])

    async def run(self, command: str, args: dict, known: dict = None):
        with run_project_scope(SLUG):
            return await self.service.run(WorkspaceCall(user_id=USER, origin="chat", fire_key=None,
                                                        known=dict(known or {})), command, args)


@pytest.fixture
async def world():
    w = World()
    await w.create()
    return w


class TestTheGuard:
    async def test_a_registry_of_the_project_is_its_ledger(self, world):
        ledger = await world.guard.ledger_for(USER, REVIEW)
        assert ledger is not None and ledger.id_prefix == "Q"

    @pytest.mark.parametrize("path", [f"projects/{SLUG}/state.md", f"projects/{SLUG}/notes/review.md",
                                      "projects/other-project/review.md", "scratch/review.md", "projects/review.md"])
    async def test_anything_else_is_not_judged(self, world, path):
        assert await world.guard.ledger_for(USER, path) is None


class TestAWriteToARegistry:
    async def test_create_with_a_line_that_does_not_parse_is_refused_and_nothing_is_written(self, world):
        r = await world.run("create", {"path": REVIEW, "content": f"# Review\n\n{GOOD}\n{BROKEN}\n"})
        assert r.failed
        assert r.text.startswith(f"Tool note: nothing was written: {REVIEW} is a project registry")
        assert f"line '{BROKEN}' does not parse as <id> · item · key_idea" in r.text
        assert world.store.live_text(USER, REVIEW) is None

    async def test_a_well_formed_create_is_written(self, world):
        r = await world.run("create", {"path": REVIEW, "content": f"# Review\n\n{GOOD}\n"})
        assert not r.failed, r.text
        assert world.store.live_text(USER, REVIEW) == f"# Review\n\n{GOOD}\n"

    async def test_str_replace_bringing_a_bad_line_is_refused(self, world):
        world.store.seed(USER, REVIEW, f"{GOOD}\n")
        r = await world.run("str_replace", {"path": REVIEW, "old_str": GOOD, "new_str": f"{GOOD}\n{BROKEN}"})
        assert r.failed and f"line '{BROKEN}'" in r.text
        assert world.store.live_text(USER, REVIEW) == f"{GOOD}\n"

    async def test_insert_bringing_a_bad_line_is_refused_and_a_good_one_is_written(self, world):
        world.store.seed(USER, REVIEW, f"{GOOD}\n")
        refused = await world.run("insert", {"path": REVIEW, "insert_line": -1, "insert_text": BROKEN})
        assert refused.failed and f"line '{BROKEN}'" in refused.text
        written = await world.run("insert", {"path": REVIEW, "insert_line": -1, "insert_text": SECOND})
        assert not written.failed, written.text
        assert SECOND in world.store.live_text(USER, REVIEW)

    async def test_a_bad_line_already_in_the_file_does_not_block_a_write(self, world):
        world.store.seed(USER, REVIEW, f"{BROKEN}\n")
        r = await world.run("insert", {"path": REVIEW, "insert_line": -1, "insert_text": GOOD})
        assert not r.failed, r.text

    async def test_an_overwrite_is_judged_against_the_file_it_replaces(self, world):
        entry = world.store.seed(USER, REVIEW, f"{BROKEN}\n")
        r = await world.run("create", {"path": REVIEW, "content": f"{BROKEN}\n{GOOD}\n"},
                            known={REVIEW: entry.generation})
        assert not r.failed, r.text

    async def test_each_bad_line_is_named_on_its_own_line(self, world):
        r = await world.run("create", {"path": REVIEW, "content": f"{GOOD}\n{BROKEN}\n{GOOD}\n"})
        assert r.failed
        head, *named = r.text.split("\n")
        assert head.endswith("this write brings lines they cannot read. Rewrite those lines and write again:")
        duplicate = f"- line '{GOOD}': Q1 already leads another line; a new record takes the next free id, Q3"
        assert named[0] == duplicate + ", and a change to Q1 edits its line in place"   # both new Q1 lines are named
        assert named[1].startswith(f"- line '{BROKEN}' does not parse as <id> · item")
        assert named[2] == duplicate + ", and a change to Q1 edits its line in place."

    async def test_a_file_that_is_not_a_registry_is_not_checked(self, world):
        r = await world.run("create", {"path": f"projects/{SLUG}/notes/review.md", "content": BROKEN})
        assert not r.failed, r.text


class TestARegistryOnlyAToolWrites:
    """A registry whose template says `writer: tool` (COACHING_PLATFORM_RFC §5.7) refuses every text write of the
    workspace tool, in a run that declares no record tool too; the learning module's registries are marked so here (no
    shipped template sets the flag yet)."""

    @pytest.fixture
    async def tool_only(self):
        from dataclasses import replace
        w = World()
        packages = load_project_packages(PROJECT_PACKAGES_ROOT)
        learning = packages.modules["learning"]
        marked = replace(learning, spec=replace(learning.spec, ledgers=tuple(
            {**entry, "writer": "tool"} for entry in learning.spec.ledgers)))
        w.guard = ProjectRegistryGuard(w.projects, replace(packages, modules={**packages.modules, "learning": marked}))
        w.service = WorkspaceService(w.store, registry_ledger=w.guard.ledger_for)
        await w.create()
        return w

    @pytest.mark.parametrize("command, args", [
        ("create", {"path": REVIEW, "content": f"# Review\n\n{GOOD}\n"}),
        ("str_replace", {"path": REVIEW, "old_str": GOOD, "new_str": f"{GOOD}\n{SECOND}"}),
        ("insert", {"path": REVIEW, "insert_line": -1, "insert_text": SECOND}),
    ])
    async def test_a_text_write_is_refused_and_nothing_is_written(self, tool_only, command, args):
        tool_only.store.seed(USER, REVIEW, f"{GOOD}\n")
        r = await tool_only.run(command, args, known={REVIEW: 1})
        assert r.failed and r.text.startswith(f"Tool note: nothing was written: {REVIEW} is a project registry whose "
                                              "records only its project's own tool writes"), r.text
        assert tool_only.store.live_text(USER, REVIEW) == f"{GOOD}\n"

    async def test_a_file_of_the_project_that_is_no_registry_is_still_written(self, tool_only):
        r = await tool_only.run("create", {"path": f"projects/{SLUG}/plan.md", "content": "Order the timber.\n"})
        assert not r.failed, r.text


class TestTheShippedWordsLedger:
    """Learning's shipped template says `writer: tool` on its words ledger (COACHING_PLATFORM_RFC §6.3 P5b2): every
    text write of the workspace tool to words.md is refused, a well-formed line included; the fold's word edits keep
    their own rules (§5.6.2)."""

    WORDS = "projects/vokabeln/words.md"
    LINE = "W1 · das Haus · the house · say · - · 2026-11-02 · 0 · 2026-11-02 · - · 0 · - · - · - · - · -"

    @pytest.fixture
    async def learner(self):
        w = World()
        await w.sessions.create_project(USER, "vokabeln", "learning", SETTING)
        return w

    @pytest.mark.parametrize("command, args", [
        ("create", {"path": WORDS, "content": f"{LINE}\n"}),
        ("insert", {"path": WORDS, "insert_line": -1, "insert_text": LINE}),
    ])
    async def test_a_text_write_to_the_words_file_is_refused_and_nothing_is_written(self, learner, command, args):
        with run_project_scope("vokabeln"):
            r = await learner.service.run(WorkspaceCall(user_id=USER, origin="chat", fire_key=None, known={}),
                                          command, args)
        assert r.failed and r.text.startswith(f"Tool note: nothing was written: {self.WORDS} is a project registry "
                                              "whose records only its project's own tool writes"), r.text
        assert not learner.store.versions_of(USER, self.WORDS)
