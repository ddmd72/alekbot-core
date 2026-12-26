"""The pilot's composition (`composition/playbook_pilot_setup.py`, `infrastructure/project_flags.py`): the knob read
once, off by default and then nothing is touched; on, the tree is loaded and installed, the workspace serves the
playbook root, the project block carries no template skill (an own-cards-only type keeps its own text) and each user's Smart gets a pilot with its own selector."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT
from src.agents.agent_runtime import AgentRuntime
from src.composition.playbook_pilot_setup import install_playbook_pilot, playbook_skill_source, user_playbook_pilot
from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.composition.project_setup import project_skill_source
from src.domain.chain_selection import Cutoff, ListCutoff
from src.domain.exceptions import PlaybookError
from src.domain.workspace import WorkspaceCall
from src.infrastructure.playbook_pilot import PlaybookPilot
from src.infrastructure.project_flags import playbook_pilot_enabled
from src.services.workspace_service import WorkspaceService
from tests.support.scripted_llm import ScriptedLLM, execution_context, text
from tests.unit.agents.test_playbook_selector_agent import _Builder
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

STUB = Path(__file__).resolve().parents[3] / "scripts" / "validation" / "playbook_pilot" / "stub_playbook"
KNOB = "PROJECT_PLAYBOOK_PILOT"


@pytest.mark.parametrize("value, enabled", [
    (None, False), ("", False), ("0", False), ("false", False), ("off", False), ("2", False),
    ("1", True), ("true", True), (" YES ", True), ("On", True),
])
def test_the_knob_is_off_unless_set_to_a_true_word(monkeypatch, value, enabled):
    monkeypatch.delenv(KNOB, raising=False)
    if value is not None:
        monkeypatch.setenv(KNOB, value)
    assert playbook_pilot_enabled() is enabled


class TestInstall:
    def test_off_touches_nothing(self, monkeypatch):
        monkeypatch.delenv(KNOB, raising=False)
        service = WorkspaceService(InMemoryWorkspaceStore())
        container = SimpleNamespace(workspace_service=service, playbook_pilot=None)
        assert install_playbook_pilot(container, STUB) is None
        assert container.workspace_service is service and container.playbook_pilot is None

    async def test_on_installs_the_pilot_and_a_workspace_that_serves_the_playbook(self, monkeypatch):
        monkeypatch.setenv(KNOB, "1")
        container = SimpleNamespace(workspace_service=WorkspaceService(InMemoryWorkspaceStore()), playbook_pilot=None)
        bundle = install_playbook_pilot(container, STUB)
        assert container.playbook_pilot is bundle.pilot and bundle.pilot.playbook is bundle.playbook
        result = await container.workspace_service.run(
            WorkspaceCall(user_id="usr-1", origin="chat", fire_key=None, playbook=True), "view",
            {"path": "playbook/goal/stub-goal.md"})
        assert result.text.startswith("<stub-goal>")

    def test_on_without_a_workspace_still_installs_the_pilot(self, monkeypatch):
        monkeypatch.setenv(KNOB, "true")
        container = SimpleNamespace(workspace_service=None, playbook_pilot=None)
        bundle = install_playbook_pilot(container, STUB)
        assert container.workspace_service is None and container.playbook_pilot is bundle.pilot

    def test_a_broken_tree_fails_startup(self, monkeypatch, tmp_path):
        monkeypatch.setenv(KNOB, "1")
        (tmp_path / "stray.md").write_text("x")
        with pytest.raises(PlaybookError):
            install_playbook_pilot(SimpleNamespace(workspace_service=None, playbook_pilot=None), tmp_path)


class TestSkillSource:
    PROJECT = SimpleNamespace(template="goal", modules=[], record_id="usr-1:garden-shed")
    PACKAGES = SimpleNamespace(skill_text=lambda template, modules: "the template procedure")

    def test_the_pilot_carries_no_template_skill(self, monkeypatch):
        monkeypatch.setenv(KNOB, "1")
        bundle = install_playbook_pilot(SimpleNamespace(workspace_service=None), STUB)
        assert playbook_skill_source(bundle, self.PACKAGES)(self.PROJECT) is None

    def test_an_own_cards_only_type_keeps_its_own_text_alone_under_the_pilot(self, monkeypatch):
        monkeypatch.setenv(KNOB, "1")
        bundle = install_playbook_pilot(SimpleNamespace(workspace_service=None), STUB)
        packages = load_project_packages(PROJECT_PACKAGES_ROOT)
        project = SimpleNamespace(template="learning", modules=[], record_id="usr-1:garden-shed")
        own = packages.type_skill_text("learning")
        assert own.strip() and packages.common_text.strip() and packages.common_text not in own
        assert playbook_skill_source(bundle, packages)(project) == (own, own)

    def test_the_learning_body_under_the_pilot_opens_with_the_skills_first_heading_not_frontmatter(self, monkeypatch):
        monkeypatch.setenv(KNOB, "1")
        bundle = install_playbook_pilot(SimpleNamespace(workspace_service=None), STUB)
        packages = load_project_packages(PROJECT_PACKAGES_ROOT)
        project = SimpleNamespace(template="learning", modules=[], record_id="usr-1:garden-shed")
        _version, body = playbook_skill_source(bundle, packages)(project)
        assert not body.startswith("---") and body.startswith("# Working in a Learning project")
        assert "name: project-learning" not in body

    @pytest.mark.parametrize("template", ["goal", "area", "work", "case"])
    def test_every_other_type_still_carries_no_template_skill_under_the_pilot(self, monkeypatch, template):
        monkeypatch.setenv(KNOB, "1")
        bundle = install_playbook_pilot(SimpleNamespace(workspace_service=None), STUB)
        packages = load_project_packages(PROJECT_PACKAGES_ROOT)
        project = SimpleNamespace(template=template, modules=[], record_id="usr-1:garden-shed")
        assert playbook_skill_source(bundle, packages)(project) is None

    def test_without_the_pilot_a_learning_project_gets_the_composed_text(self):
        packages = load_project_packages(PROJECT_PACKAGES_ROOT)
        project = SimpleNamespace(template="learning", modules=[], record_id="usr-1:garden-shed")
        assert playbook_skill_source(None, packages)(project) == project_skill_source(packages)(project)

    def test_without_the_pilot_the_packages_text_stays(self):
        assert playbook_skill_source(None, self.PACKAGES)(self.PROJECT) == ("the template procedure",) * 2


class TestUserPilot:
    def test_off_is_none(self):
        assert user_playbook_pilot(None, None, None, _Builder(), "usr-1", AgentRuntime()) is None

    async def test_each_user_gets_a_copy_whose_selector_is_the_selector_agent(self):
        llm = ScriptedLLM([text(json.dumps({"entries": ["goal/stub-goal.md"]}))])
        built = []

        class Context:
            def build(self, agent_type, effective):
                built.append((agent_type, effective))
                return execution_context(llm, agent_type)

        shared = PlaybookPilot(install_bundle().playbook)
        effective = object()
        copy = user_playbook_pilot(shared, Context(), effective, _Builder(), "usr-1", AgentRuntime())
        assert copy is not shared and copy.playbook is shared.playbook
        assert built == [("playbook_selector", effective)]
        trace = await copy.begin(user_id="usr-1", slug="garden-shed", project_type="goal", generation=1,
                                 run_origin="chat", owner_turn=True)
        assert await copy.select(trace, "the step is done", account_id="acc-1") == ["playbook/goal/stub-goal.md"]
        assert len(llm.requests) == 1                              # one call for both groups


def install_bundle():
    from src.adapters.filesystem_playbook_loader import load_playbook
    return SimpleNamespace(playbook=load_playbook(STUB))


class TestHistoryReader:
    """The selector's history: the current generation's owner and background turns from the project store."""

    @staticmethod
    async def _world():
        from src.adapters.firestore_project_store import FirestoreProjectStore
        from src.domain.project import ProjectExecutionSetting
        from src.domain.user import PerformanceTier
        from src.services.project_session_service import ProjectSessionService
        from tests.support.firestore_eval import EvalDb
        store = FirestoreProjectStore(EvalDb(), "eval_projects")
        sessions = ProjectSessionService(store, draw_key=lambda: "amber-falcon-river")
        await sessions.create_project("u1", "demo-project", "demo-template", ProjectExecutionSetting(
            provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="medium"))
        return store, sessions

    @staticmethod
    async def _owner(sessions, n: int, text: str, answer: str, tools: str = "Tool call: workspace({})"):
        started = await sessions.mark_owner_turn_start("u1", "demo-project")
        await sessions.append_owner_turn("u1", "demo-project", turn_id=f"C0:{n}", started_at=started, text=text,
                                         tool_activity=tools, answer=answer, prompt_tokens=10)

    async def test_owner_and_background_turns_in_order_without_tool_activity_or_members(self):
        from src.composition.playbook_pilot_setup import project_history_reader
        from src.domain.playbook import PlaybookHistoryTurn
        _, sessions = await self._world()
        await self._owner(sessions, 1, "plan the week", "Monday: topic alpha", tools="SECRET TOOL RESULT")
        await sessions.append_member_turn("u1", "demo-project", turn_id="C0:m", author_user_id="u2",
                                          author_display_name="Member", text="member words", prompt_text="[Member] x")
        await sessions.append_background_turn("u1", "demo-project", turn_id="reminder:1", text="reminder",
                                              tool_activity="", answer="Topic beta starts now", prompt_tokens=None)
        read = project_history_reader(sessions)
        got = await read("u1", "demo-project")
        assert got == [PlaybookHistoryTurn("plan the week", "Monday: topic alpha"),
                       PlaybookHistoryTurn("", "Topic beta starts now")]
        assert "SECRET" not in repr(got) and "member" not in repr(got)

    async def test_only_the_current_generation_is_read(self):
        from datetime import datetime, timezone
        from src.composition.playbook_pilot_setup import project_history_reader
        from src.domain.project import PendingFold, SessionCut
        store, sessions = await self._world()
        await self._owner(sessions, 1, "old words", "old answer")
        await self._owner(sessions, 2, "kept words", "kept answer")
        next_seq = (await sessions.load_session("u1", "demo-project")).project.session.next_seq
        await store.save_pending_fold("u1", "demo-project", PendingFold(
            fold_id="f1", generation=0, active_from_seq=next_seq, kept_seqs=[2], output={},
            stored_at=datetime(2026, 11, 2, tzinfo=timezone.utc)))
        assert await store.commit_cut("u1", "demo-project", SessionCut(
            fold_id="f1", expected_generation=0, active_from_seq=next_seq, kept_seqs=[2]))
        await self._owner(sessions, 3, "new words", "new answer")
        got = await project_history_reader(sessions)("u1", "demo-project")
        assert [(t.owner_text, t.answer) for t in got] == [("kept words", "kept answer"), ("new words", "new answer")]

    async def test_a_missing_project_is_an_empty_history(self):
        from src.composition.playbook_pilot_setup import project_history_reader
        _, sessions = await self._world()
        assert await project_history_reader(sessions)("u1", "missing") == []


# -- the ranking mode (PROJECT_PLAYBOOK_RANKING) -------------------------------------------------------------------------

RANKING_KNOB = "PROJECT_PLAYBOOK_RANKING"


@pytest.mark.parametrize("value, enabled", [
    (None, False), ("", False), ("0", False), ("off", False), ("2", False),
    ("1", True), ("true", True), (" YES ", True), ("On", True),
])
def test_the_ranking_knob_is_off_unless_set_to_a_true_word(monkeypatch, value, enabled):
    from src.infrastructure.project_flags import playbook_ranking_enabled
    monkeypatch.delenv(RANKING_KNOB, raising=False)
    if value is not None:
        monkeypatch.setenv(RANKING_KNOB, value)
    assert playbook_ranking_enabled() is enabled


@pytest.mark.parametrize("name, cutoff", [
    # The primary engine: the owner's rank cut (2026-12-08) over a 0.5 pass bar.
    ("_TURN_START_CUTOFF", Cutoff(outcome=2, min_mass=0.5, max_moments=3, top_min=0.70, gaps=(0.10, 0.05))),
    ("_IN_RUN_CUTOFF", Cutoff(outcome=2, min_mass=0.5, max_moments=3, top_min=0.70, gaps=(0.10, 0.05))),
    # The fallback engine (a point scale): the absolute threshold, point 2.0 or more, five files at most.
    ("_FALLBACK_CUTOFF", Cutoff(outcome=2, min_mass=1.0, max_moments=5)),
    ("_FALLBACK_IN_RUN_CUTOFF", Cutoff(outcome=2, min_mass=1.0, max_moments=5)),
    # The cards that name a list: the best of each list at 0.70 (a point of 2.0 on the fallback), three hints in all; the best of
    # what code counted (the lesson's list) comes beside those three, over the same bar.
    ("_LIST_CUTOFF", ListCutoff(Cutoff(outcome=2, min_mass=0.5, max_moments=1, top_min=0.70), max_moments=3,
                                 beside=frozenset({"lesson"}))),
    ("_FALLBACK_LIST_CUTOFF", ListCutoff(Cutoff(outcome=2, min_mass=1.0, max_moments=1), max_moments=3,
                                          beside=frozenset({"lesson"}))),
    # A learner's message, by titles: the best card of each of the four classes, the first at 0.70, each next at most 0.15
    # below the one before it; on the fallback, whose point has no share to compare, the best of each at point 2.0.
    ("_TITLE_CUTOFF", ListCutoff(
        Cutoff(outcome=2, min_mass=0.2, max_moments=1), max_moments=4,
        across=Cutoff(outcome=2, min_mass=0.2, max_moments=4, top_min=0.70, gaps=(0.15, 0.15, 0.15)))),
    ("_FALLBACK_TITLE_CUTOFF", ListCutoff(Cutoff(outcome=2, min_mass=1.0, max_moments=1), max_moments=4)),
])
def test_the_ranking_cutoffs(name, cutoff):
    from src.composition import playbook_pilot_setup
    assert getattr(playbook_pilot_setup, name) == cutoff


class TestInstallRanked:
    @staticmethod
    def _container():
        return SimpleNamespace(workspace_service=WorkspaceService(InMemoryWorkspaceStore()), playbook_pilot=None,
                               prompt_content_store=None)

    async def test_on_installs_a_ranked_pilot_and_a_workspace_serving_the_moment_tree(self, monkeypatch):
        monkeypatch.setenv(KNOB, "1")
        monkeypatch.setenv(RANKING_KNOB, "1")
        container = self._container()
        bundle = install_playbook_pilot(container, STUB, gemini_api_key="test-key")
        assert bundle.pilot.ranked and container.playbook_pilot is bundle.pilot
        assert "playbook/moments/index.md" in bundle.playbook.files and "playbook/events/after-fold.md" in bundle.playbook.files
        call = WorkspaceCall(user_id="usr-1", origin="chat", fire_key=None, playbook=True)
        result = await container.workspace_service.run(call, "view", {"path": "playbook/events/after-fold.md"})
        shipped = (MOMENT_PLAYBOOK_PACKAGE_ROOT / "events" / "after-fold.md").read_text(encoding="utf-8")
        assert result.text == f"<after-fold>\n{shipped.rstrip(chr(10))}\n</after-fold>"
        # The moment added with the rewritten cards is served, without the ranker's `Rank:` line the bot never reads.
        new = "advice-missed_by_owner-message"
        assert f"playbook/moments/{new}.md" in bundle.playbook.files
        lines = (MOMENT_PLAYBOOK_PACKAGE_ROOT / "moments" / f"{new}.md").read_text(encoding="utf-8").split("\n")
        assert lines[0].startswith("When: ") and lines[1].startswith("Rank: ")
        result = await container.workspace_service.run(call, "view", {"path": f"playbook/moments/{new}.md"})
        expected = "\n".join([lines[0], *lines[2:]]).rstrip("\n")
        assert result.text == f"<{new}>\n{expected}\n</{new}>" and "Rank: " not in result.text

    def test_the_ranked_pilot_carries_both_rankers_and_the_registrys_result_natures(self, monkeypatch):
        from src.domain.result_nature import ResultNature
        monkeypatch.setenv(KNOB, "1")
        monkeypatch.setenv(RANKING_KNOB, "1")
        pilot = install_playbook_pilot(self._container(), STUB, gemini_api_key="test-key").pilot
        assert pilot._ranker.__name__ == "rank_run_start" and pilot._result_ranker.__name__ == "rank_in_run"
        assert pilot._result_natures["search_web"] is ResultNature.WEB_CONTENT
        copy = pilot.with_selector(None)
        assert copy._result_ranker == pilot._result_ranker and copy._result_natures == pilot._result_natures

    def test_a_ranked_pilot_builds_no_selector_for_a_user(self, monkeypatch):
        monkeypatch.setenv(KNOB, "1")
        monkeypatch.setenv(RANKING_KNOB, "1")
        bundle = install_playbook_pilot(self._container(), STUB, gemini_api_key="test-key")

        class NoBuild:
            def build(self, *args):
                raise AssertionError("a selector agent was built")

        assert user_playbook_pilot(bundle.pilot, NoBuild(), object(), _Builder(), "usr-1", AgentRuntime()) is bundle.pilot

    def test_on_with_an_empty_key_fails_startup(self, monkeypatch):
        monkeypatch.setenv(KNOB, "1")
        monkeypatch.setenv(RANKING_KNOB, "1")
        container = self._container()
        with pytest.raises(ValueError):
            install_playbook_pilot(container, STUB, gemini_api_key="")
        assert container.playbook_pilot is None

    def test_without_a_fallback_the_install_succeeds_and_warns(self, monkeypatch, caplog):
        monkeypatch.setenv(KNOB, "1")
        monkeypatch.setenv(RANKING_KNOB, "1")
        with caplog.at_level("WARNING"):
            bundle = install_playbook_pilot(self._container(), STUB, gemini_api_key="test-key")
        assert bundle.pilot.ranked
        assert "chain ranking has no fallback engine" in caplog.text

    def test_with_a_fallback_the_install_succeeds_and_does_not_warn(self, monkeypatch, caplog):
        monkeypatch.setenv(KNOB, "1")
        monkeypatch.setenv(RANKING_KNOB, "1")
        with caplog.at_level("WARNING"):
            bundle = install_playbook_pilot(self._container(), STUB, gemini_api_key="test-key",
                                            fallback_llm=ScriptedLLM([]))
        assert bundle.pilot.ranked
        assert "no fallback engine" not in caplog.text

    def test_the_ranking_knob_alone_does_nothing_without_the_pilot(self, monkeypatch):
        monkeypatch.delenv(KNOB, raising=False)
        monkeypatch.setenv(RANKING_KNOB, "1")
        assert install_playbook_pilot(self._container(), STUB, gemini_api_key="test-key") is None

    def test_off_keeps_the_selector_pilot(self, monkeypatch):
        monkeypatch.setenv(KNOB, "1")
        monkeypatch.delenv(RANKING_KNOB, raising=False)
        bundle = install_playbook_pilot(self._container(), STUB, gemini_api_key="test-key")
        assert not bundle.pilot.ranked and bundle.playbook.get("playbook/goal/stub-goal.md") is not None


# -- the generation reader (the after-fold mark from storage) -----------------------------------------------------------

def _stored_turn(seq: int, kind, text: str = "", answer: str = ""):
    from datetime import datetime, timezone
    from src.domain.project import ProjectTurn
    return ProjectTurn(seq=seq, kind=kind, text=text, answer=answer, created_at=datetime(2026, 12, 5, tzinfo=timezone.utc),
                       started_at=datetime(2026, 12, 5, tzinfo=timezone.utc) if kind.value == "owner" else None,
                       author_user_id="u2" if kind.value == "member" else None,
                       author_display_name="Member" if kind.value == "member" else None)


class _FakeSessions:
    """`load_session` over one stored session: the generation, `active_from_seq`, the turns, the state snapshot and
    the fold date."""

    def __init__(self, generation: int, active_from_seq: int, turns, kept_seqs=(), state_snapshot="", folded_at=None,
                 last_finished_owner_turn_started_at=None):
        state = SimpleNamespace(generation=generation, active_from_seq=active_from_seq, kept_seqs=list(kept_seqs),
                                folded_at=folded_at,
                                last_finished_owner_turn_started_at=last_finished_owner_turn_started_at)
        self.session = SimpleNamespace(project=SimpleNamespace(session=state), turns=list(turns),
                                       state_snapshot=state_snapshot, subproject_snapshots={})

    async def load_session(self, user_id, slug):
        return self.session if slug == "garden-shed" else None


class TestGenerationReader:
    OWNER_WORDS = "The roofing felt is ordered, 10 m²."

    @staticmethod
    def _read(sessions):
        from src.composition.playbook_pilot_setup import project_generation_reader
        return project_generation_reader(sessions)("u1", "garden-shed")

    @staticmethod
    def _kinds():
        from src.domain.project import TurnKind
        return TurnKind

    async def test_generation_zero_is_not_after_a_fold(self):
        K = self._kinds()
        got = await self._read(_FakeSessions(0, 1, []))
        assert got.after_fold is False and got.turns == ()
        assert (await self._read(_FakeSessions(0, 1, [_stored_turn(1, K.OWNER, self.OWNER_WORDS, "Noted.")]))).after_fold is False

    async def test_a_generation_holding_only_kept_turns_is_after_a_fold(self):
        K = self._kinds()
        kept = _stored_turn(2, K.OWNER, self.OWNER_WORDS, "Noted.")
        got = await self._read(_FakeSessions(2, 5, [kept], kept_seqs=[2]))
        assert got.after_fold is True

    async def test_a_member_turn_does_not_end_it(self):
        K = self._kinds()
        turns = [_stored_turn(2, K.OWNER, "kept", "kept answer"), _stored_turn(5, K.MEMBER, "member words")]
        assert (await self._read(_FakeSessions(2, 5, turns, kept_seqs=[2]))).after_fold is True

    @pytest.mark.parametrize("kind_name", ["OWNER", "BACKGROUND"])
    async def test_an_owner_or_background_turn_of_its_own_ends_it(self, kind_name):
        K = self._kinds()
        turns = [_stored_turn(2, K.OWNER, "kept", "kept answer"), _stored_turn(5, getattr(K, kind_name), "x", "y")]
        assert (await self._read(_FakeSessions(2, 5, turns, kept_seqs=[2]))).after_fold is False

    async def test_the_turns_are_mapped_as_the_history_reader_maps_them(self):
        from src.composition.playbook_pilot_setup import project_history_reader
        from src.domain.playbook import PlaybookHistoryTurn
        K = self._kinds()
        sessions = _FakeSessions(2, 5, [_stored_turn(2, K.OWNER, self.OWNER_WORDS, "Noted."),
                                        _stored_turn(5, K.MEMBER, "member words"),
                                        _stored_turn(6, K.BACKGROUND, "reminder", "The felt is due.")], kept_seqs=[2])
        got = await self._read(sessions)
        assert got.turns == (PlaybookHistoryTurn(self.OWNER_WORDS, "Noted."), PlaybookHistoryTurn("", "The felt is due."))
        assert list(got.turns) == await project_history_reader(sessions)("u1", "garden-shed")

    async def test_a_missing_project_is_none(self):
        from src.composition.playbook_pilot_setup import project_generation_reader
        assert await project_generation_reader(_FakeSessions(0, 1, []))("u1", "missing") is None

    async def test_a_real_store_after_a_cut_reads_after_fold_until_an_owner_turn_is_stored(self):
        from datetime import datetime, timezone
        from src.domain.project import PendingFold, SessionCut
        store, sessions = await TestHistoryReader._world()
        await TestHistoryReader._owner(sessions, 1, "old words", "old answer")
        await TestHistoryReader._owner(sessions, 2, "kept words", "kept answer")
        next_seq = (await sessions.load_session("u1", "demo-project")).project.session.next_seq
        await store.save_pending_fold("u1", "demo-project", PendingFold(
            fold_id="f1", generation=0, active_from_seq=next_seq, kept_seqs=[2], output={},
            stored_at=datetime(2026, 11, 2, tzinfo=timezone.utc)))
        assert await store.commit_cut("u1", "demo-project", SessionCut(
            fold_id="f1", expected_generation=0, active_from_seq=next_seq, kept_seqs=[2]))
        from src.composition.playbook_pilot_setup import project_generation_reader
        read = project_generation_reader(sessions)
        assert (await read("u1", "demo-project")).after_fold is True
        await TestHistoryReader._owner(sessions, 3, "new words", "new answer")
        assert (await read("u1", "demo-project")).after_fold is False

    @pytest.mark.parametrize("kind_name, stored", [("OWNER", True), ("MEMBER", False), ("BACKGROUND", False)])
    async def test_owner_turn_stored_counts_owner_turns_only(self, kind_name, stored):
        K = self._kinds()
        got = await self._read(_FakeSessions(0, 1, [_stored_turn(1, getattr(K, kind_name), "x", "y")]))
        assert got.owner_turn_stored is stored

    async def test_a_real_store_reads_the_last_owner_turn_mark_across_a_cut_and_only_owner_turns_move_it(self):
        from datetime import datetime, timezone
        from src.composition.playbook_pilot_setup import project_generation_reader
        from src.domain.project import PendingFold, SessionCut
        store, sessions = await TestHistoryReader._world()
        read = project_generation_reader(sessions)
        fresh = await read("u1", "demo-project")
        assert (fresh.owner_turn_stored, fresh.last_owner_turn_at) == (False, None)
        await sessions.append_member_turn("u1", "demo-project", turn_id="C0:m", author_user_id="u2",
                                          author_display_name="Member", text="member words", prompt_text="[Member] x")
        await sessions.append_background_turn("u1", "demo-project", turn_id="reminder:1", text="reminder",
                                              tool_activity="", answer="Topic beta starts now", prompt_tokens=None)
        others = await read("u1", "demo-project")
        assert (others.owner_turn_stored, others.last_owner_turn_at) == (False, None)
        await TestHistoryReader._owner(sessions, 1, "The roofing felt is ordered, 10 m².", "Noted.")
        mark = (await sessions.load_session("u1", "demo-project")).project.session.last_finished_owner_turn_started_at
        owned = await read("u1", "demo-project")
        assert mark is not None and (owned.owner_turn_stored, owned.last_owner_turn_at) == (True, mark)
        next_seq = (await sessions.load_session("u1", "demo-project")).project.session.next_seq
        await store.save_pending_fold("u1", "demo-project", PendingFold(
            fold_id="f1", generation=0, active_from_seq=next_seq, kept_seqs=[], output={},
            stored_at=datetime(2026, 11, 2, tzinfo=timezone.utc)))
        assert await store.commit_cut("u1", "demo-project", SessionCut(
            fold_id="f1", expected_generation=0, active_from_seq=next_seq, kept_seqs=[]))
        folded = await read("u1", "demo-project")
        assert (folded.owner_turn_stored, folded.last_owner_turn_at) == (False, mark)   # no cut resets the mark


class TestGenerationReaderWiring:
    @staticmethod
    def _container():
        return SimpleNamespace(workspace_service=WorkspaceService(InMemoryWorkspaceStore()), playbook_pilot=None,
                               prompt_content_store=None)

    async def test_the_ranked_pilot_gets_the_reader_and_the_selector_pilot_does_not(self, monkeypatch):
        monkeypatch.setenv(KNOB, "1")
        sessions = _FakeSessions(2, 5, [])
        monkeypatch.setenv(RANKING_KNOB, "1")
        ranked = install_playbook_pilot(self._container(), STUB, sessions, gemini_api_key="test-key")
        assert ranked.pilot._generation_reader is not None
        monkeypatch.delenv(RANKING_KNOB, raising=False)
        selector = install_playbook_pilot(self._container(), STUB, sessions, gemini_api_key="test-key")
        assert selector.pilot._generation_reader is None


# -- the cards whose moment code counts --------------------------------------------------------------------------------

def test_the_signal_cards_are_those_the_registered_types_declare():
    from src.composition.playbook_pilot_setup import coaching_signal_cards
    from src.domain.coaching.registry import CoachingRegistry
    from tests.unit.coaching.write_world import REGISTRY
    cards = coaching_signal_cards(REGISTRY)
    assert list(cards.cards()) == ["cards/streak.md"] and cards.kind_of("cards/streak.md") == "toy:streak"
    assert list(coaching_signal_cards(CoachingRegistry.build([])).cards()) == []


def test_a_declared_card_the_tree_lacks_is_reported_and_the_pilot_installs(monkeypatch, caplog):
    from src.domain.code_signal import SignalCards
    monkeypatch.setenv(KNOB, "1")
    monkeypatch.setenv(RANKING_KNOB, "1")
    container = SimpleNamespace(workspace_service=None, playbook_pilot=None, prompt_content_store=None)
    bundle = install_playbook_pilot(container, STUB, gemini_api_key="k",
                                    signal_cards=SignalCards([("toy:gone", "playbook/moments/gone.md")]))
    assert bundle.pilot.ranked and "playbook/moments/gone.md" in caplog.text


@pytest.mark.slow
async def test_the_application_hands_the_pilot_the_cards_of_its_own_registered_types(monkeypatch):
    from src.composition import application_graph, project_setup
    from tests.support import prod_graph
    from tests.support.shipped_coaching_types import take_registration_back
    from tests.unit.coaching.write_world import REGISTRY
    given = []
    take_registration_back(monkeypatch)     # the registry below holds the toy type alone; the services must agree with it
    monkeypatch.setattr(project_setup, "build_coaching_kernel", lambda packages, packs=None: REGISTRY)
    monkeypatch.setattr(application_graph, "install_playbook_pilot", lambda *a, **k: given.append(k.get("signal_cards")))
    graph = await prod_graph.build(monkeypatch)
    try:
        assert [list(cards.cards()) for cards in given] == [["cards/streak.md"]]
    finally:
        await graph.app.shutdown()
