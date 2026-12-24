"""`ProjectFoldTask` (PROJECT_CHANNELS_RFC §5.5; card B4 §4): the real `FirestoreProjectStore` on `kit_db`, the in-memory
workspace store under the real `WorkspaceService`, the shipped type and module packages, and a scripted fold call
(`run_fold`). Assertions are on what ends up stored: workspace versions, the project record, the pending fold, the
baseline, the owner notices.

Outside writers are simulated at the workspace boundary: a hook runs right before the fold's write to one path (the
store's `put`), as a concurrent writer or a crash would."""
import inspect
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional

import pytest

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.domain.agent import AgentResponse
from src.domain.exceptions import WorkspaceRefused
from src.domain.llm import UsageMetadata
from src.domain.project import (
    AttachedModule,
    FoldBaseline,
    ModeChange,
    Project,
    ProjectExecutionSetting,
    ProjectTurnDraft,
    TurnKind,
)
from src.domain.project_catalogue import section_text
from src.domain.project_fold import insert_items, item_lines, parse_fold_output
from src.domain.project_mode import ProjectModeEntry
from src.domain.subproject import (
    StructureChange,
    StructureEvent,
    StructureEventKind,
    Subproject,
    SubprojectClose,
    SubprojectSummary,
    subproject_state_path,
)
from src.domain.subproject_fold import CLOSED_SUBPROJECTS_FILE
from src.domain.project_fold_request import FoldCallResult
from src.domain.project_fold_task_keys import FOLD_ORIGIN
from src.domain.project_template import ProjectType
from src.domain.ui_messages import UIMessage
from src.domain.user import PerformanceTier
from src.domain.workspace import WorkspaceEntry
from src.services import project_fold_task as task_module
from src.services.project_fold_files import ProjectFoldFiles
from src.services.project_fold_task import FoldSideServices, ProjectFoldTask
from src.services.workspace_service import WorkspaceService
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
PROJECTS = "eval_projects"
U, SLUG = "u1", "demo-project"
REC = f"{U}:{SLUG}"
BASE = f"projects/{SLUG}/"
STATE, LOG, REVIEW, MISTAKES = BASE + "state.md", BASE + "log.md", BASE + "review.md", BASE + "mistakes.md"
NOTE = BASE + "topics/topic-alpha.md"
T0 = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)
NOW = datetime(2026, 11, 2, 10, 0, tzinfo=timezone.utc)
PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
GOAL_SKELETON = PACKAGES.types[ProjectType.GOAL].skeleton
AREA_SKELETON = PACKAGES.types[ProjectType.AREA].skeleton
LEARNING = PACKAGES.modules["learning"].skeleton
SECTIONS = {"Focus": "Topic alpha.", "Progress": "Progress one.", "Next step": "Step one.",
            "Handoff": "Nothing in flight."}
AREA_SECTIONS = {k: v for k, v in SECTIONS.items() if k != "Progress"}
Q1_ADD = {"op": "add", "id": "Q1", "fields": {"item": "Item one", "key_idea": "Idea one", "topic": "alpha"}}
# A decision as the fold writes it: since its day, and the owner's words quoted from a turn of the folded session.
D1_TEXT = 'the venue changed · 2026-11-02 · "Owner message"'


def _fold(**over: Any) -> Dict[str, Any]:
    fold: Dict[str, Any] = {"sections": dict(SECTIONS), "status": "active",
                            "items": [{"op": "add", "id": "D1", "text": D1_TEXT}], "records": [Q1_ADD],
                            "log": ["- 2026-11-02 [decision] D1 the venue changed"], "keep": [], "off_topic": []}
    fold.update(over)
    return fold


def _quiet(**over: Any) -> Dict[str, Any]:
    """A later fold that edits nothing by id."""
    fields: Dict[str, Any] = {"items": [], "records": [], "log": ["- 2026-11-02 [progress] Topic alpha went on"]}
    fields.update(over)
    return _fold(**fields)


def _success(fold: Dict[str, Any]) -> AgentResponse:
    result = FoldCallResult(fold=parse_fold_output(json.dumps(fold)), output=fold, frame_owner_seq=1,
                            frame_generation=0, usage=UsageMetadata(), calls=1)
    return AgentResponse.success(task_id="t", agent_id="project_fold_agent_u1", result=result)


def _failure(code: str) -> AgentResponse:
    return AgentResponse.failure(task_id="t", agent_id="project_fold_agent_u1",
                                 error=f"Agent failed. Last error: {code}: detail")


class HookedWorkspaceStore(InMemoryWorkspaceStore):
    """The fake with hooks that run right before a put to one path (an outside writer, a crash)."""

    def __init__(self) -> None:
        super().__init__()
        self.hooks: Dict[str, List[Callable[[], Any]]] = {}

    async def put(self, user_id, path, data, meta, if_generation_match):
        hooks = self.hooks.get(path)
        if hooks:
            outcome = hooks.pop(0)()
            if inspect.isawaitable(outcome):
                await outcome
        return await super().put(user_id, path, data, meta, if_generation_match)

    def erase(self, path: str, generation: int) -> None:
        """The bucket's lifecycle deleted that version (noncurrent, past 50 newer or 90 days)."""
        self.objects[(U, path)] = [item for item in self.objects[(U, path)] if item[0].generation != generation]

    def drop_live(self, path: str) -> None:
        live = self._live(U, path)
        live[0] = live[0].model_copy(update={"live": False, "deleted_at": self._tick()})


def _crash() -> None:
    raise RuntimeError("the instance died")


class World:
    def __init__(self, kit_db, *, project_type: str = "goal", modules=(("learning", {}),)) -> None:
        self.db = kit_db(indexes=INDEXES_FILE, groups={PROJECTS: "development_projects"})
        self.store = FirestoreProjectStore(self.db, PROJECTS)
        self.ws = HookedWorkspaceStore()
        self.files = ProjectFoldFiles(WorkspaceService(self.ws), self.ws)
        self.project_type, self.modules = project_type, list(modules)
        self.answers: List[Any] = []
        self.calls: List[Dict[str, Any]] = []
        self.notices: List[tuple] = []
        self.now = NOW
        self.mono = 0.0
        self.call_seconds = 0.0
        self.users = SimpleNamespace(get_user=self._get_user)
        self.task = ProjectFoldTask(
            store=self.store, files=self.files, packages=PACKAGES, run_fold=self._run_fold, user_repo=self.users,
            notifications=self, agent_budget_s=1320, clock=lambda: self.now, monotonic=lambda: self.mono,
            nonce=lambda: "n0nce0001")
        self.next_turn = 1

    async def _get_user(self, user_id: str):
        return SimpleNamespace(is_active=True, account_id="a1", config=SimpleNamespace(timezone="UTC")) if user_id == U else None

    async def notify_ui_notice(self, user_id: str, account_id: str, message: UIMessage, **fields: str) -> bool:
        self.notices.append((message, fields))
        return True

    async def ui_text(self, user_id: str, message: UIMessage, **fields: str) -> str:
        return f"{message.value}: " + ", ".join(f"{k}={v}" for k, v in fields.items())

    async def _run_fold(self, user_id, account_id, slug, seqs, blocks, live_state, check=None) -> AgentResponse:
        self.calls.append({"seqs": list(seqs), "blocks": dict(blocks), "live_state": live_state,
                           "account_id": account_id})
        self.mono += self.call_seconds
        if not self.answers:
            raise AssertionError("an unscripted fold call")
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, AgentResponse) else _success(answer)

    async def create(self) -> None:
        skeleton = GOAL_SKELETON if self.project_type == "goal" else AREA_SKELETON
        project = Project(user_id=U, slug=SLUG, template=self.project_type, created_at=T0,
                          execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE),
                          provenance_key="amber-falcon-river",
                          modules=[AttachedModule(name=n, params=dict(p)) for n, p in self.modules])
        assert await self.store.create_project(project, state_snapshot=skeleton["state.md"])
        self.ws.seed(U, STATE, skeleton["state.md"], origin="project_create")
        self.ws.seed(U, LOG, skeleton["log.md"], origin="project_create")
        if any(n == "learning" for n, _ in self.modules):
            self.ws.seed(U, REVIEW, LEARNING["review.md"], origin="project_create")
            self.ws.seed(U, MISTAKES, LEARNING["mistakes.md"], origin="project_create")

    async def turns(self, count: int = 2, at: datetime = T0) -> None:
        for _ in range(count):
            n = self.next_turn
            self.next_turn += 1
            await self.store.append_turn(U, SLUG, ProjectTurnDraft(
                kind=TurnKind.OWNER, created_at=at + timedelta(minutes=n), started_at=at + timedelta(minutes=n),
                text=f"Owner message {n} about Q1", tool_activity="Tool call: workspace({})\n\nTool result: ok",
                answer=f"Answer {n}", prompt_text=f"Answer {n}"), f"turn-{n}")

    async def project(self) -> Project:
        project = await self.store.get_project(U, SLUG)
        assert project is not None
        return project

    async def deliver(self, trigger: str = "idle", *, seq: Optional[int] = None, generation: Optional[int] = None,
                      retry: int = 0):
        state = (await self.project()).session
        payload = {"user_id": U, "slug": SLUG, "trigger": trigger,
                   "generation": state.generation if generation is None else generation,
                   "seq": (state.last_owner_seq or 0) if seq is None else seq}
        headers = {"X-CloudTasks-TaskName": "projects/p/tasks/t", "X-CloudTasks-TaskRetryCount": str(retry)}
        return await self.task(payload, headers)

    def before_put(self, path: str, hook: Callable[[], Any]) -> None:
        self.ws.hooks.setdefault(path, []).append(hook)

    def live(self, path: str) -> Optional[str]:
        return self.ws.live_text(U, path)

    def versions(self, path: str) -> List[WorkspaceEntry]:
        return self.ws.versions_of(U, path)

    def fold_versions(self, path: str, fold_id: Optional[str] = None) -> List[WorkspaceEntry]:
        return [v for v in self.versions(path) if v.origin == FOLD_ORIGIN and (fold_id is None or v.fire == fold_id)]

    def archive_paths(self) -> List[str]:
        return [p for (_, p) in self.ws.objects if p.startswith(BASE + "archive/")]

    def notice_kinds(self) -> List[UIMessage]:
        return [m for m, _ in self.notices]


async def _world(kit_db, turns: int = 2, **kw: Any) -> World:
    world = World(kit_db, **kw)
    await world.create()
    await world.turns(turns)
    return world


# ------------------------------------------------------------------------------------------------ flow

async def test_idle_fold_is_superseded_by_a_later_owner_turn(kit_db):
    world = await _world(kit_db)
    assert await world.deliver(seq=1) == ({"status": "superseded"}, 200)
    assert world.calls == [] and await world.store.get_pending_fold(U, SLUG) is None


async def test_idle_fold_is_superseded_by_an_owner_turn_in_progress(kit_db):
    world = await _world(kit_db)
    await world.store.mark_owner_turn_started(U, SLUG, NOW - timedelta(minutes=2))
    assert await world.deliver() == ({"status": "superseded"}, 200)
    world.now = NOW + timedelta(minutes=31)      # that turn died without being stored: it stops counting
    world.answers = [_fold()]
    assert await world.deliver() == ({"status": "folded"}, 200)


async def test_ceiling_fold_runs_although_a_later_owner_turn_exists(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    assert await world.deliver("ceiling", seq=1) == ({"status": "folded"}, 200)
    assert (await world.project()).session.generation == 1


async def test_a_fold_enqueued_before_a_cut_answers_stale(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    assert await world.deliver("new", generation=0, seq=2) == ({"status": "stale"}, 200)
    assert len(world.calls) == 1


async def test_session_without_new_turns_answers_empty(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold(keep=[2])]
    assert (await world.deliver())[0]["status"] == "folded"
    assert await world.deliver("new", seq=2) == ({"status": "empty"}, 200)
    assert len(world.calls) == 1


async def test_payload_user_and_project_are_checked_first(kit_db):
    world = await _world(kit_db)
    assert (await world.task({"user_id": U, "slug": SLUG, "trigger": "soon"}, {}))[1] == 400
    assert (await world.task({"user_id": U, "slug": SLUG, "trigger": "idle", "generation": True, "seq": 1}, {}))[1] \
        == 400
    assert await world.task({"user_id": "u9", "slug": SLUG, "trigger": "new", "generation": 0, "seq": 1}, {}) == (
        {"status": "skipped"}, 200)
    assert await world.task({"user_id": U, "slug": "other", "trigger": "new", "generation": 0, "seq": 1}, {}) == (
        {"status": "no_project"}, 200)


@pytest.mark.parametrize("code", ["fold_stale_frame", "fold_no_frame"])
async def test_stale_or_missing_frame_answers_200_and_stores_nothing(kit_db, code):
    world = await _world(kit_db)
    world.answers = [_failure(code)]
    assert await world.deliver() == ({"status": "stale_frame"}, 200)
    assert await world.store.get_pending_fold(U, SLUG) is None
    assert world.fold_versions(STATE) == [] and (await world.project()).session.generation == 0


@pytest.mark.parametrize("code,status", [("fold_no_project", "no_project"), ("fold_turns_missing", "stale"),
                                         ("fold_bad_input", "failed")])
async def test_refusals_that_a_retry_cannot_change_answer_200(kit_db, code, status):
    world = await _world(kit_db)
    world.answers = [_failure(code)]
    assert await world.deliver() == ({"status": status}, 200)
    assert await world.store.get_pending_fold(U, SLUG) is None


async def test_paid_retries_stop_at_the_delivery_cap(kit_db):
    world = await _world(kit_db)
    world.answers = [RuntimeError("provider down"), TimeoutError(), RuntimeError("provider down")]
    assert await world.deliver(retry=0) == ({"status": "retry"}, 503)
    assert await world.deliver(retry=1) == ({"status": "retry"}, 503)
    assert await world.deliver(retry=2) == ({"status": "failed"}, 200)
    assert len(world.calls) == 3 and await world.store.get_pending_fold(U, SLUG) is None


async def test_the_delivery_cap_holds_through_the_real_worker_route(kit_db):
    """Quart title-cases `dict(request.headers)` (`X-Cloudtasks-Taskretrycount`); the cap must still read retry 2."""
    from quart import Quart

    from src.web.main_service_routes import create_main_service_blueprint

    world = await _world(kit_db)
    world.answers = [_failure("fold_invalid_output")]

    class _Worker:
        async def handle(self, payload, delivery=None, headers=None):
            return await world.task(payload, headers or {})

    async def _allow(_authorization):
        return True

    app = Quart(__name__)
    app.register_blueprint(create_main_service_blueprint(_Worker(), _allow, static_dir="."))
    state = (await world.project()).session
    payload = {"task_type": "project_fold", "user_id": U, "slug": SLUG, "trigger": "idle",
               "generation": state.generation, "seq": state.last_owner_seq or 0}
    response = await app.test_client().post("/worker", json=payload, headers={
        "X-CloudTasks-TaskName": "projects/p/tasks/t", "X-CloudTasks-TaskRetryCount": "2"})
    assert response.status_code == 200
    assert await response.get_json() == {"status": "failed"}


async def test_an_agent_that_cannot_be_built_answers_skipped(kit_db):
    world = await _world(kit_db)
    world.answers = [task_module.FoldAgentUnavailable("user gone")]
    assert await world.deliver() == ({"status": "skipped"}, 200)


async def test_a_slow_call_refused_by_its_checks_ends_failed_without_a_second_call(kit_db):
    world = await _world(kit_db)
    world.call_seconds = 500       # 1800 - 500 - 120 leaves less than one call's 1320 s: no budget matters after a call
    world.answers = [_fold(sections={}), _fold()]
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert len(world.calls) == 1 and await world.store.get_pending_fold(U, SLUG) is None


async def test_blocks_given_to_the_fold(kit_db):
    world = await _world(kit_db)
    world.ws.seed(U, REVIEW, LEARNING["review.md"] + "Q4 · Item four · Idea · alpha · 1 · 2026-11-02 · - · - · 0\n"
                  "Q9 · Item nine · Idea · beta · 1 · 2026-11-02 · - · - · 0\n")
    await world.turns(1)                            # "Owner message 3 about Q1": names no Q4, no Q9
    await world.store.append_turn(U, SLUG, ProjectTurnDraft(
        kind=TurnKind.MEMBER, created_at=T0, text="look at Q4", prompt_text="Member: look at Q4",
        author_user_id="u2", author_display_name="Member"), "member-1")
    world.answers = [_fold()]
    assert (await world.deliver("new", seq=4))[0]["status"] == "folded"
    call = world.calls[0]
    assert call["seqs"] == [1, 2, 3, 4] and call["account_id"] == "a1"
    assert call["live_state"] == GOAL_SKELETON["state.md"]
    blocks = call["blocks"]
    assert set(blocks) == {"fold_rules", "template", "session", "registry_lines", "views"}
    assert "next free id: MS1, RK1, WF1, PK1, LS1, N1, AG1, D1, OQ1, Q10, M1" in blocks["template"]
    assert "type: goal" in blocks["session"] and "turns: 1–4 (4)" in blocks["session"]
    assert "fold date: 2026-11-02" in blocks["session"] and "generation: 0" in blocks["session"]
    assert "Q4 · Item four" in blocks["registry_lines"] and "Q9" not in blocks["registry_lines"]
    assert 'nonce="n0nce0001"' in blocks["registry_lines"]
    assert "defects found now:" in blocks["views"] and "heading_missing" in blocks["views"]   # Recurring mistakes
    assert "Passport" not in blocks["views"]
    # The type's FOLD.md, then the attached module's (Learning), from the loaded packages (B3b shipped both texts)
    goal_rules = PACKAGES.type_package("goal").fold_text.strip()
    learning_rules = PACKAGES.module_package("learning").fold_text.strip()
    assert goal_rules and learning_rules
    assert blocks["fold_rules"] == f"{goal_rules}\n\n{learning_rules}"


async def test_session_start_is_the_first_folded_turns_day(kit_db):
    world = World(kit_db)
    await world.create()
    await world.turns(1, at=T0 - timedelta(days=1))
    await world.turns(1)
    world.answers = [_fold(log=["- 2026-11-01 [progress] began on the first day",
                                "- 2026-11-02 [decision] D1 the venue changed"])]
    assert (await world.deliver())[0]["status"] == "folded"
    assert "session start: 2026-11-01" in world.calls[0]["blocks"]["session"]
    assert "## Session 2026-11-01 – 2026-11-02 · turns 1–2" in world.live(LOG)
    assert "- 2026-11-01 [progress] began on the first day" in world.live(LOG)


def _levels(caplog, text: str) -> set:
    return {r.levelname for r in caplog.records if text in r.getMessage()}


@pytest.mark.parametrize("retry", [0, 2], ids=["not_final", "final"])
async def test_a_check_failure_logs_error_on_any_delivery(kit_db, caplog, retry):
    world = await _world(kit_db)
    world.answers = [_fold(status="won")]
    assert await world.deliver(retry=retry) == ({"status": "failed"}, 200)
    assert _levels(caplog, "the answer failed 1 checks (status_unknown)") == {"ERROR"}


@pytest.mark.parametrize("retry, level", [(0, "WARNING"), (2, "ERROR")], ids=["not_final", "final"])
async def test_a_raising_agent_call_logs_error_only_on_the_final_delivery(kit_db, caplog, retry, level):
    world = await _world(kit_db)

    async def boom(*args, **kwargs):
        raise RuntimeError("provider down")
    world.task._run_fold = boom
    await world.deliver(retry=retry)
    assert _levels(caplog, "the call raised") == {level}


async def test_a_template_that_does_not_compose_fails(kit_db):
    world = await _world(kit_db, modules=(("no-such-module", {}),))
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert world.calls == []


# ------------------------------------------------------------------------------------------------ writes

async def test_fold_writes_state_registries_notes_then_log_then_archive_then_cuts(kit_db):
    world = await _world(kit_db, project_type="area", modules=(("learning", {}),), turns=3)
    world.answers = [_fold(sections=AREA_SECTIONS,
                           items=[{"op": "add", "id": "T1", "text": "· Topic alpha · topics/topic-alpha.md"}],
                           appends={"topics/topic-alpha.md": ["Topic alpha starts here."]},
                           log=["- 2026-11-02 [note] Topic alpha opened"], keep=[3])]
    assert await world.deliver() == ({"status": "folded"}, 200)
    fold_id = world.fold_versions(STATE)[0].fire
    order = [STATE, REVIEW, NOTE, LOG]
    generations = [world.fold_versions(p, fold_id)[0].generation for p in order]
    assert generations == sorted(generations)
    archive = world.archive_paths()
    assert archive == [BASE + "archive/2026-11/0.md"]
    archived = world.ws.versions_of(U, archive[0])[0]
    assert archived.origin == FOLD_ORIGIN and archived.generation > generations[-1]
    text = world.live(archive[0])
    assert "## Turn 1 · 2026-11-02 09:01 UTC · owner" in text and "## Turn 3" not in text
    assert "Tool call: workspace({})" in text
    assert world.live(NOTE) == "### 2026-11-02 (fold)\nTopic alpha starts here.\n"
    project = await world.project()
    assert project.session.generation == 1 and project.session.kept_seqs == [3]
    assert project.session.active_from_seq == 4 and project.pending_fold_id is None
    assert [t.seq for t in await world.store.load_turns(U, SLUG, [1, 2, 3])] == [3]       # 1 and 2 deleted
    assert (await world.store.get_state_snapshot(U, SLUG)) == world.live(STATE)
    assert "T1 · Topic alpha · topics/topic-alpha.md" in world.live(STATE)


async def test_each_path_is_written_once_per_fold(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(LOG, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    assert (await world.deliver("ceiling"))[0]["status"] == "folded"
    for path in (STATE, REVIEW, LOG):
        assert len(world.fold_versions(path)) == 1, path
    assert world.fold_versions(MISTAKES) == []          # no edit: never written
    assert len(world.calls) == 1


async def test_the_output_is_stored_before_the_first_write(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(STATE, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    pending = await world.store.get_pending_fold(U, SLUG)
    assert pending is not None and pending.output == _fold() and pending.paths == {}
    assert pending.run_inputs[STATE] == world.versions(STATE)[0].generation and pending.run_inputs[REVIEW] > 0
    assert world.fold_versions(STATE) == []


async def test_a_redelivery_recomputes_from_the_input_versions_not_the_live_files(kit_db):
    world = World(kit_db)
    await world.create()
    world.ws.seed(U, STATE, GOAL_SKELETON["state.md"].replace("## Open questions\n", "## Open questions\nOQ1 which day\n"))
    await world.turns(2)
    world.answers = [_fold(items=[{"op": "add", "id": "D1", "text": D1_TEXT},
                                  {"op": "retire", "id": "OQ1"}])]
    world.before_put(REVIEW, _crash)                     # state.md landed: the live file already holds D1
    with pytest.raises(RuntimeError):
        await world.deliver()
    assert "D1 the venue changed" in world.live(STATE)
    assert await world.deliver("new") == ({"status": "folded"}, 200)
    assert len(world.calls) == 1 and len(world.fold_versions(STATE)) == 1
    assert world.live(STATE).count("D1 the venue changed") == 1
    assert "- 2026-11-02 [retired] OQ1 which day" in world.live(LOG)


async def test_own_write_found_in_history_after_a_foreign_append_is_not_repeated(kit_db, monkeypatch):
    world = await _world(kit_db)
    world.answers = [_fold()]
    real = world.store.record_fold_path

    async def lost_record(user_id, slug, fold_id, path, **fields):
        if path == REVIEW and fields.get("landed_generation"):
            raise RuntimeError("the instance died after the write")
        return await real(user_id, slug, fold_id, path, **fields)

    monkeypatch.setattr(world.store, "record_fold_path", lost_record)
    with pytest.raises(RuntimeError):
        await world.deliver()
    monkeypatch.setattr(world.store, "record_fold_path", real)
    foreign = world.live(REVIEW) + "Q2 · Item two · Idea two · beta · 1 · 2026-11-02 · - · - · 0\n"
    world.ws.seed(U, REVIEW, foreign)                     # the agent appended a record after the fold's write
    assert (await world.deliver("new"))[0]["status"] == "folded"
    assert len(world.fold_versions(REVIEW)) == 1 and world.live(REVIEW) == foreign


async def test_a_foreign_registry_edit_is_reapplied_by_id(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(REVIEW, lambda: world.ws.seed(
        U, REVIEW, LEARNING["review.md"] + "Q5 · Item five · Idea five · beta · 1 · 2026-11-02 · - · - · 0\n"))
    assert (await world.deliver())[0]["status"] == "folded"
    text = world.live(REVIEW)
    assert "Q1 · Item one · Idea one · alpha · 1 · 2026-11-02 · - · - · 0" in text and "Q5 · Item five" in text
    assert world.notices == []


async def test_archive_path_taken_by_another_origin_fails_without_a_cut(kit_db):
    world = await _world(kit_db)
    world.ws.seed(U, BASE + "archive/2026-11/0.md", "someone else's file", origin="chat")
    world.answers = [_fold()]
    assert await world.deliver() == ({"status": "failed"}, 200)
    project = await world.project()
    assert project.session.generation == 0 and project.pending_fold_id is not None


async def test_workspace_refusal_keeps_the_pending_fold_and_tells_the_owner(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.ws.fail_next["put"] = [WorkspaceRefused("the workspace is full", reason="caps")]
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_BLOCKED_WORKSPACE]
    assert world.notices[0][1] == {"slug": SLUG}
    assert (await world.project()).pending_fold_id is not None
    assert await world.deliver("new") == ({"status": "folded"}, 200)      # re-applied without a call
    assert len(world.calls) == 1


async def test_fold_warnings_reach_the_owner_once_after_the_cut(kit_db):
    world = World(kit_db)
    await world.create()
    world.ws.seed(U, STATE, GOAL_SKELETON["state.md"].replace("## Focus\n", "### Focus\n"))
    await world.turns(2)
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_WARNINGS]
    fields = world.notices[0][1]
    assert fields["slug"] == SLUG and int(fields["count"]) >= 1
    assert (f"- {UIMessage.PROJECT_FOLD_WARN_HEADING_REWRITTEN.value}: line='### Focus', heading=Focus"
            in fields["lines"].split("\n"))
    assert await world.deliver("new", generation=0) == ({"status": "stale"}, 200)
    assert len(world.notices) == 1


# ------------------------------------------------------------------------------------------------ U1: the baseline

async def test_the_cut_stores_the_registry_baseline_with_the_snapshot(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    baseline = await world.store.get_fold_baseline(U, SLUG)
    assert baseline == FoldBaseline(generation=1, texts={"review.md": world.live(REVIEW),
                                                         "mistakes.md": LEARNING["mistakes.md"]})
    assert "Q1 · Item one" in baseline.texts["review.md"]


def _q1(text: str) -> str:
    return next(line for line in text.split("\n") if line.startswith("Q1 "))


async def test_the_next_fold_reads_seen_only_from_the_baseline(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    assert _q1(world.live(REVIEW)).endswith("· 1 · 2026-11-02 · - · - · 0")
    # The agent records a review in the session; the next fold moves the box once.
    world.ws.seed(U, REVIEW, world.live(REVIEW).replace("· 1 · 2026-11-02 · - · - · 0",
                                                        "· 1 · 2026-11-02 · 2026-11-02 · pass · 0"))
    await world.turns(1)
    world.answers = [_quiet()]
    assert (await world.deliver())[0]["status"] == "folded"
    after_review = _q1(world.live(REVIEW))
    assert " · 2 · " in after_review
    # No review in between, and the old versions erased: the box stays.
    for entry in world.versions(REVIEW)[:-1]:
        world.ws.erase(REVIEW, entry.generation)
    await world.turns(1)
    world.answers = [_quiet()]
    assert (await world.deliver())[0]["status"] == "folded"
    assert _q1(world.live(REVIEW)) == after_review
    # A review recorded in between moves it once more.
    world.ws.seed(U, REVIEW, world.live(REVIEW).replace("2026-11-02 · pass", "2026-11-02 · partial"))
    await world.turns(1)
    world.answers = [_quiet()]
    assert (await world.deliver())[0]["status"] == "folded"
    assert _q1(world.live(REVIEW)) != after_review


async def test_a_fold_at_a_later_generation_without_a_baseline_fails_closed(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    docs = world.db.collection(f"{PROJECTS}/{REC}/state").docs
    docs["snapshot"] = {k: v for k, v in docs["snapshot"].items() if k != "baseline"}
    await world.turns(1)
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_BLOCKED_BASELINE]
    assert len(world.calls) == 1 and await world.store.get_pending_fold(U, SLUG) is None


async def test_a_registry_added_after_the_last_fold_is_folded_as_new(kit_db):
    world = await _world(kit_db, modules=())
    world.answers = [_fold(records=[])]
    assert (await world.deliver())[0]["status"] == "folded"
    assert (await world.store.get_fold_baseline(U, SLUG)).texts == {}
    records = world.db.collection(PROJECTS).docs
    records[REC] = {**records[REC], "modules": [{"name": "learning", "params": {}}]}
    world.ws.seed(U, REVIEW, LEARNING["review.md"] + "Q1 · Item one · Idea · alpha · 3 · 2026-12-01 · - · - · 0\n")
    world.ws.seed(U, MISTAKES, LEARNING["mistakes.md"])
    await world.turns(1)
    world.answers = [_quiet()]
    assert (await world.deliver())[0]["status"] == "folded"
    # New since the previous fold: it starts in box 1, due on the fold day, whatever the agent wrote.
    assert _q1(world.live(REVIEW)) == "Q1 · Item one · Idea · alpha · 1 · 2026-11-02 · - · - · 0"


async def test_state_and_registries_past_the_cut_cap_fail_before_anything_is_stored(kit_db, monkeypatch):
    world = await _world(kit_db)
    monkeypatch.setattr(task_module, "MAX_CUT_BYTES", 100)
    world.answers = [_fold()]
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_BLOCKED_SIZE]
    assert await world.store.get_pending_fold(U, SLUG) is None and world.fold_versions(STATE) == []


async def test_a_missing_baseline_is_told_once_per_generation_whatever_the_triggers(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    docs = world.db.collection(f"{PROJECTS}/{REC}/state").docs
    docs["snapshot"] = {k: v for k, v in docs["snapshot"].items() if k != "baseline"}
    await world.turns(1)
    assert await world.deliver() == ({"status": "failed"}, 200)
    await world.turns(1)
    assert await world.deliver("new") == ({"status": "failed"}, 200)
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_BLOCKED_BASELINE]


async def test_the_size_pre_check_is_told_once_per_generation_whatever_the_triggers(kit_db, monkeypatch):
    world = await _world(kit_db)
    monkeypatch.setattr(task_module, "MAX_CUT_BYTES", 100)
    world.answers = [_fold(), _fold()]
    assert await world.deliver() == ({"status": "failed"}, 200)
    await world.turns(1)
    assert await world.deliver("new") == ({"status": "failed"}, 200)
    assert len(world.calls) == 2 and world.notice_kinds() == [UIMessage.PROJECT_FOLD_BLOCKED_SIZE]


async def test_a_failed_blocked_notice_claim_sends_no_notice_and_the_fold_still_fails(kit_db, monkeypatch):
    world = await _world(kit_db)
    monkeypatch.setattr(task_module, "MAX_CUT_BYTES", 100)

    async def down(*args: Any) -> bool:
        raise RuntimeError("the store is down")

    monkeypatch.setattr(world.store, "claim_blocked_notice", down)
    world.answers = [_fold()]
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert world.notices == []


async def test_an_abandoned_fold_leaves_the_baseline_of_the_generation_unchanged(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    before = await world.store.get_fold_baseline(U, SLUG)
    await world.turns(1)
    world.answers = [_quiet(items=[{"op": "add", "id": "D2", "text": 'second decision · 2026-11-02 · "Owner message"'}],
                            log=["- 2026-11-02 [decision] D2 second decision"])]
    world.before_put(STATE, lambda: world.ws.seed(U, STATE, world.live(STATE).replace(
        f"D1 {D1_TEXT}", f"D1 {D1_TEXT}\nD2 an outside decision")))
    assert await world.deliver() == ({"status": "abandoned"}, 200)
    assert await world.store.get_fold_baseline(U, SLUG) == before


# ------------------------------------------------------------------------------------------------ U2: log.md last

async def test_log_is_written_after_every_other_path(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(LOG, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    assert world.fold_versions(STATE) and world.fold_versions(REVIEW) and world.fold_versions(LOG) == []
    assert (await world.deliver("new"))[0]["status"] == "folded"
    assert world.live(LOG).count("[decision] D1 the venue changed") == 1


async def test_a_quarantine_found_by_a_conflict_recompute_reaches_the_log_once(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(REVIEW, lambda: world.ws.seed(U, REVIEW, LEARNING["review.md"] + "a loose line\n"))
    world.before_put(LOG, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    pending = await world.store.get_pending_fold(U, SLUG)
    assert pending.paths[REVIEW].extra_log_lines == ["- 2026-11-02 [quarantined] review.md: a loose line"]
    assert (await world.deliver("new"))[0]["status"] == "folded"
    log = world.live(LOG)
    assert log.count("[quarantined] review.md: a loose line") == 1
    assert log.index("[decision] D1") < log.index("[quarantined]")
    assert "a loose line" not in world.live(REVIEW)


# ------------------------------------------------------------------------------------------------ U3: re-check fails

async def test_a_failed_recheck_with_nothing_landed_abandons_the_fold(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(STATE, lambda: world.ws.seed(U, STATE, GOAL_SKELETON["state.md"].replace(
        "## Decisions in force\n", "## Decisions in force\nD1 an outside decision\n")))
    assert await world.deliver() == ({"status": "abandoned"}, 200)
    project = await world.project()
    assert project.pending_fold_id is None and project.session.generation == 0
    assert all(world.fold_versions(p) == [] for p in (STATE, REVIEW, LOG))
    world.answers = [_fold(items=[])]
    assert (await world.deliver("new"))[0]["status"] == "folded"
    assert len(world.calls) == 2


async def test_a_failed_recheck_after_a_landed_path_keeps_the_outside_edit(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    outside = LEARNING["review.md"] + "Q1 · Outside item · Idea · gamma · 1 · 2026-11-02 · - · - · 0\n"
    world.before_put(REVIEW, lambda: world.ws.seed(U, REVIEW, outside))
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.live(REVIEW) == outside and world.fold_versions(REVIEW) == []
    assert world.fold_versions(STATE) and world.archive_paths()
    assert (await world.project()).session.generation == 1
    assert world.live(LOG).count("[decision] D1 the venue changed") == 1
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_WARNINGS]
    assert (f"- {UIMessage.PROJECT_FOLD_WARN_SKIP_OUTSIDE_CHECKS.value}: file=review.md, checks=record_add_exists"
            in world.notices[0][1]["lines"].split("\n"))


# ------------------------------------------------------------------------------------------------ U4: state.md

async def test_a_foreign_state_edit_is_reapplied_without_a_three_way_merge(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    foreign = GOAL_SKELETON["state.md"].replace("Purpose: -", "Purpose: the venue").replace(
        "## Open questions\n", "## Open questions\nOQ2 which room\n")
    world.before_put(STATE, lambda: world.ws.seed(U, STATE, foreign))
    assert (await world.deliver())[0]["status"] == "folded"
    state = world.live(STATE)
    assert "D1 the venue changed" in state and "Purpose: the venue" in state and "OQ2 which room" in state
    assert len(world.fold_versions(STATE)) == 1


# ------------------------------------------------------------------------------------------------ U5: input gone

async def test_a_missing_input_version_with_nothing_landed_abandons(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(STATE, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    read = (await world.store.get_pending_fold(U, SLUG)).run_inputs[STATE]
    world.ws.seed(U, STATE, GOAL_SKELETON["state.md"] + "\nan owner note\n")
    world.ws.erase(STATE, read)
    assert await world.deliver("new") == ({"status": "abandoned"}, 200)
    assert await world.store.get_pending_fold(U, SLUG) is None
    assert all(world.fold_versions(p) == [] for p in (STATE, REVIEW, LOG))


async def test_a_missing_input_version_after_a_landed_path_skips_and_warns(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(REVIEW, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    read = (await world.store.get_pending_fold(U, SLUG)).run_inputs[REVIEW]
    outside = LEARNING["review.md"] + "Q7 · Item seven · Idea · beta · 1 · 2026-11-02 · - · - · 0\n"
    world.ws.seed(U, REVIEW, outside)
    world.ws.erase(REVIEW, read)
    assert (await world.store.get_fold_baseline(U, SLUG)).texts == {}     # the first fold: no previous baseline
    assert (await world.deliver("new"))[0]["status"] == "folded"
    assert world.live(REVIEW) == outside and world.fold_versions(REVIEW) == []
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_WARNINGS]
    assert (f"- {UIMessage.PROJECT_FOLD_WARN_SKIP_GONE_CHANGED.value}: file=review.md"
            in world.notices[0][1]["lines"].split("\n"))
    # skipped, its input unreadable and no previous baseline: the live text, never left out (H1)
    assert (await world.store.get_fold_baseline(U, SLUG)).texts["review.md"] == outside


# ------------------------------------------------------------------------------------------------ U6: deleted

async def test_a_registry_deleted_mid_fold_is_skipped_not_recreated(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(REVIEW, lambda: world.ws.drop_live(REVIEW))
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.live(REVIEW) is None and world.fold_versions(REVIEW) == []
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_WARNINGS]
    assert (f"- {UIMessage.PROJECT_FOLD_WARN_SKIP_DELETED.value}: file=review.md"
            in world.notices[0][1]["lines"].split("\n"))
    assert "review.md" not in (await world.store.get_fold_baseline(U, SLUG)).texts


async def test_a_note_deleted_mid_fold_is_not_recreated(kit_db):
    world = World(kit_db, project_type="area", modules=())
    await world.create()
    world.ws.seed(U, NOTE, "Topic alpha notes.\n")
    await world.turns(2)
    world.answers = [_fold(sections=AREA_SECTIONS, records=[], items=[{"op": "add", "id": "T1", "text": "· Topic alpha · topics/topic-alpha.md"}],
                           appends={"topics/topic-alpha.md": ["More on topic alpha."]},
                           log=["- 2026-11-02 [note] Topic alpha extended"])]
    world.before_put(NOTE, lambda: world.ws.drop_live(NOTE))
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.live(NOTE) is None and world.fold_versions(NOTE) == []
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_WARNINGS]
    assert (f"- {UIMessage.PROJECT_FOLD_WARN_SKIP_DELETED.value}: file=topics/topic-alpha.md"
            in world.notices[0][1]["lines"].split("\n"))


async def test_log_deleted_mid_fold_is_not_recreated(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(LOG, lambda: world.ws.drop_live(LOG))
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.live(LOG) is None and world.fold_versions(LOG) == []
    assert "log.md was deleted during the fold" in world.notices[0][1]["lines"]


# ------------------------------------------------------------------------------------------------ AG: the archive

async def test_missing_leaving_turns_answer_503_without_archive_or_cut(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(STATE, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    del world.db.collection(f"{PROJECTS}/{REC}/turns").docs["000000001"]
    assert await world.deliver("new") == ({"status": "retry"}, 503)
    assert world.archive_paths() == [] and (await world.project()).session.generation == 0


# ------------------------------------------------------------------------------------------------ data safety of the skip
# paths: the baseline after a skip (H1), a failing base with an input gone (H2), no log line about a skipped file (H3),
# path records re-read before log.md (H4), and the owner told once when a fold cannot finish

Q_ROW = "Q{n} · Item {n} · Idea · beta · 1 · 2026-11-02 · - · - · 0\n"


async def _fold_once(world: World, answer: Dict[str, Any], **deliver: Any) -> None:
    world.answers = [answer]
    assert (await world.deliver(**deliver))[0]["status"] == "folded"


async def test_a_skipped_registry_keeps_the_previous_baseline_so_the_next_fold_steps_once(kit_db):
    world = await _world(kit_db)
    await _fold_once(world, _fold())
    world.ws.seed(U, REVIEW, world.live(REVIEW).replace("· 1 · 2026-11-02 · - · - · 0",
                                                        "· 1 · 2026-11-02 · 2026-11-02 · pass · 0"))
    await world.turns(1)
    # The fold adds Q2; someone writes a Q2 row first: the re-check fails after state.md landed, review.md is skipped.
    written = len(world.fold_versions(REVIEW))
    world.before_put(REVIEW, lambda: world.ws.seed(U, REVIEW, world.live(REVIEW) + Q_ROW.format(n=2)))
    await _fold_once(world, _quiet(records=[{"op": "add", "id": "Q2", "fields": {
        "item": "Item two", "key_idea": "Idea two", "topic": "beta"}}]))
    assert len(world.fold_versions(REVIEW)) == written, "review.md was skipped"
    assert " · 1 · " in _q1(world.live(REVIEW))           # this session's review is not applied yet
    await world.turns(1)
    await _fold_once(world, _quiet())
    stepped = _q1(world.live(REVIEW))
    assert " · 2 · " in stepped
    await world.turns(1)
    await _fold_once(world, _quiet())
    assert _q1(world.live(REVIEW)) == stepped              # once, never again


async def test_an_untouched_registry_whose_input_version_is_gone_keeps_its_baseline(kit_db):
    world = await _world(kit_db)
    await _fold_once(world, _fold())
    world.ws.seed(U, REVIEW, world.live(REVIEW).replace("· 1 · 2026-11-02 · - · - · 0",
                                                        "· 1 · 2026-11-02 · 2026-11-02 · pass · 0"))
    await world.turns(1)
    await _fold_once(world, _quiet())
    stepped = _q1(world.live(REVIEW))
    assert " · 2 · " in stepped, "the review moved the box"

    async def churn() -> None:         # the version the next fold read is expired; the live text is the same
        read = (await world.store.get_pending_fold(U, SLUG)).run_inputs[REVIEW]
        world.ws.seed(U, REVIEW, world.live(REVIEW))
        world.ws.erase(REVIEW, read)

    world.before_put(LOG, churn)
    await world.turns(1)
    await _fold_once(world, _quiet())
    assert "review.md" in (await world.store.get_fold_baseline(U, SLUG)).texts
    await world.turns(1)
    await _fold_once(world, _quiet())
    assert _q1(world.live(REVIEW)) == stepped              # no reset to box 1


async def test_a_failing_base_on_a_gone_input_after_a_landed_path_skips_that_file_and_writes_the_rest(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(REVIEW, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    read = (await world.store.get_pending_fold(U, SLUG)).run_inputs[REVIEW]
    outside = LEARNING["review.md"] + "Q1 · Outside item · Idea · gamma · 1 · 2026-11-02 · - · - · 0\n"
    world.ws.seed(U, REVIEW, outside)                      # the fold's add of Q1 no longer applies
    world.ws.erase(REVIEW, read)
    assert (await world.deliver("new"))[0]["status"] == "folded"
    assert world.live(REVIEW) == outside and world.fold_versions(REVIEW) == []
    assert world.live(LOG).count("[decision] D1 the venue changed") == 1 and world.archive_paths()
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_WARNINGS]
    assert (f"- {UIMessage.PROJECT_FOLD_WARN_SKIP_INPUT_GONE.value}: file=review.md"
            in world.notices[0][1]["lines"].split("\n"))


async def test_a_base_failing_after_a_landed_path_fails_and_tells_the_owner_once(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(REVIEW, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    records = world.db.collection(PROJECTS).docs
    records[REC] = {**records[REC], "template": "area"}   # the stored sections no longer fit the template
    assert await world.deliver("new") == ({"status": "failed"}, 200)
    assert await world.deliver("ceiling") == ({"status": "failed"}, 200)
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_STUCK]
    assert (await world.project()).pending_fold_id is not None and len(world.calls) == 1


async def test_no_log_line_names_a_registry_the_fold_skipped(kit_db):
    world = World(kit_db)
    await world.create()
    world.ws.seed(U, REVIEW, LEARNING["review.md"] + "a loose line\n")
    await world.turns(2)
    world.before_put(REVIEW, lambda: world.ws.seed(U, REVIEW, LEARNING["review.md"] + "a loose line\n"
                                                   "Q1 · Outside item · Idea · gamma · 1 · 2026-11-02 · - · - · 0\n"))
    await _fold_once(world, _fold())
    assert world.fold_versions(REVIEW) == [], "review.md was skipped"
    log = world.live(LOG)
    assert "[decision] D1 the venue changed" in log and "[quarantined] review.md" not in log


async def test_log_lines_recorded_by_a_concurrent_delivery_reach_the_log(kit_db):
    world = await _world(kit_db)
    line = "- 2026-11-02 [quarantined] mistakes.md: a stray line"

    async def other_delivery() -> None:
        fold_id = (await world.store.get_pending_fold(U, SLUG)).fold_id
        await world.store.record_fold_path(U, SLUG, fold_id, MISTAKES, extra_log_lines=[line])

    world.before_put(REVIEW, other_delivery)
    await _fold_once(world, _fold())
    assert world.live(LOG).count(line) == 1


async def test_missing_leaving_turns_fail_at_the_delivery_cap_and_tell_the_owner_once(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    world.before_put(STATE, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    del world.db.collection(f"{PROJECTS}/{REC}/turns").docs["000000001"]
    assert await world.deliver("new", retry=1) == ({"status": "retry"}, 503)
    assert await world.deliver("new", retry=2) == ({"status": "failed"}, 200)
    assert await world.deliver("ceiling", retry=2) == ({"status": "failed"}, 200)
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_STUCK]
    assert world.archive_paths() == [] and (await world.project()).session.generation == 0


# --- the owner texts and where the owner is told (decision project_owner_texts_by_draft.md) ---------------------------

class DraftWorld(World):
    """The world with the project text service wired and a recording draft post."""

    def __init__(self, kit_db, **kw: Any) -> None:
        super().__init__(kit_db, **kw)
        from src.adapters.firestore_project_draft_repository import FirestoreProjectDraftRepository
        from src.adapters.security.composite_adapter import CompositeAdapter
        from src.adapters.security.regex_adapter import RegexSecurityAdapter
        from src.services.project_text_service import ProjectTextService
        self.drafts = FirestoreProjectDraftRepository(self.db, SimpleNamespace(
            project_drafts_collection="eval_project_drafts"))
        self.texts = ProjectTextService(drafts=self.drafts, store=self.store, packages=PACKAGES,
                                        workspace_store=self.ws, workspace=WorkspaceService(self.ws),
                                        security=CompositeAdapter([RegexSecurityAdapter()]))
        self.task._texts = self.texts
        self.posted: List[tuple] = []
        self.post_ok = True

    async def post_project_draft(self, user_id: str, data: Dict[str, Any], *, channel_id: Optional[str]) -> bool:
        self.posted.append((data, channel_id))
        return self.post_ok


async def _draft_world(kit_db, bound: Optional[str] = "C0PROJ1") -> DraftWorld:
    world = DraftWorld(kit_db)
    await world.create()
    if bound:
        await world.store.set_bound_channel(U, SLUG, bound)
    await world.turns(2)
    return world


BRIEF_PROPOSAL = {"target": "brief", "text": "Purpose: ship topic alpha.\nDone when: Q1 is learned.",
                  "reason": "The owner set the purpose in turn 1."}
RULES_PROPOSAL = {"target": "rules", "text": "Answer in short lines.", "reason": "The owner asked for it in turn 2."}


async def test_the_owner_texts_a_fold_proposes_are_drafted_and_posted_to_the_project_channel_after_the_cut(kit_db):
    world = await _draft_world(kit_db)
    world.answers = [_fold(owner_drafts=[BRIEF_PROPOSAL, RULES_PROPOSAL])]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert (await world.project()).session.generation == 1
    assert [(d["kind"], d["text"], d["origin"], channel) for d, channel in world.posted] == [
        ("brief", BRIEF_PROPOSAL["text"], "fold", "C0PROJ1"), ("rules", RULES_PROPOSAL["text"], "fold", "C0PROJ1")]
    stored = world.db.collection("eval_project_drafts").docs
    assert sorted(d["kind"] for d in stored.values()) == ["brief", "rules"]
    assert all(d["fold_id"] for d in stored.values())
    assert "ship topic alpha" not in world.live(STATE)               # the fold never writes the Brief
    assert world.live(BASE + "rules.md") is None
    assert await world.deliver("new", generation=0, seq=2) == ({"status": "stale"}, 200)
    assert len(world.posted) == 2                                     # a later delivery posts nothing


async def test_a_proposal_its_checks_refuse_becomes_a_warning_line_and_the_fold_stands(kit_db):
    world = await _draft_world(kit_db)
    same = {"target": "brief", "text": section_text(GOAL_SKELETON["state.md"], "Brief"),
            "reason": "Nothing new."}
    world.answers = [_fold(owner_drafts=[same, RULES_PROPOSAL])]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert [d["kind"] for d, _ in world.posted] == ["rules"]
    assert world.notice_kinds() == [UIMessage.PROJECT_FOLD_WARNINGS]
    message, fields = world.notices[0]
    assert "project_fold_warn_draft_dropped" in fields["lines"]
    assert "the same as the current brief" in fields["lines"]
    assert "project_text_part_brief: heading=Brief" in fields["lines"]
    assert fields["channel_id_override"] == "C0PROJ1" and fields["platform_override"] == "slack"


async def test_a_proposal_not_stored_or_not_posted_is_logged_and_the_fold_stands(kit_db, caplog):
    world = await _draft_world(kit_db)
    world.post_ok = False

    async def broken_create(user_id, code, draft):
        raise RuntimeError("backend down")

    world.answers = [_fold(owner_drafts=[RULES_PROPOSAL])]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert "owner draft of rules not posted" in caplog.text
    world.drafts.create_draft = broken_create
    await world.turns(2)
    world.answers = [_quiet(owner_drafts=[RULES_PROPOSAL])]
    assert await world.deliver("new") == ({"status": "folded"}, 200)
    assert "owner draft of rules not stored" in caplog.text


async def test_without_the_text_service_a_proposal_is_dropped_and_logged(kit_db, caplog):
    world = await _draft_world(kit_db)
    world.task._texts = None
    world.answers = [_fold(owner_drafts=[RULES_PROPOSAL])]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert world.posted == [] and "owner draft(s) dropped" in caplog.text


async def test_a_fold_notice_goes_to_the_projects_channel_when_it_has_one(kit_db):
    world = await _draft_world(kit_db)
    world.answers = [_fold()]
    world.ws.fail_next["put"] = [WorkspaceRefused("the workspace is full", reason="caps")]
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert world.notices == [(UIMessage.PROJECT_FOLD_BLOCKED_WORKSPACE,
                              {"channel_id_override": "C0PROJ1", "platform_override": "slack", "slug": SLUG})]


# --- the fold sees the owner's rules.md (it proposes the whole new file in owner_drafts) -----------------------------

async def test_the_fold_request_carries_the_current_rules_and_a_rules_proposal_starts_from_them(kit_db):
    world = await _world(kit_db)
    world.ws.seed(U, f"projects/{SLUG}/rules.md", "Answer in short lines.\nCite the source of each step.\n")
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    rules = world.calls[0]["blocks"]["rules"]
    assert "Answer in short lines.\nCite the source of each step.\n" in rules
    assert 'nonce="n0nce0001"' in rules and f"workspace:projects/{SLUG}/rules.md" in rules
    assert world.live(f"projects/{SLUG}/rules.md") == "Answer in short lines.\nCite the source of each step.\n"


@pytest.mark.parametrize("seeded", [None, "  \n"])
async def test_without_rules_the_fold_request_has_no_rules_block(kit_db, seeded):
    world = await _world(kit_db)
    if seeded is not None:
        world.ws.seed(U, f"projects/{SLUG}/rules.md", seeded)
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    assert "rules" not in world.calls[0]["blocks"]


# --- a fresh model switch waits for the `new` fold: the cut applies it, a failed fold drops it ----------------------

SWITCH_TO = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO, thinking_effort="low")


async def test_a_fresh_switch_runs_the_fold_on_the_current_model_and_the_cut_applies_it(kit_db):
    world = await _world(kit_db)
    assert await world.store.set_pending_execution(U, SLUG, SWITCH_TO)
    world.answers = [_fold()]
    assert await world.deliver("new") == ({"status": "folded"}, 200)
    project = await world.project()
    assert (project.execution, project.pending_execution) == (SWITCH_TO, None)
    assert project.session.generation == 1 and len(world.calls) == 1


async def test_a_new_fold_that_fails_keeps_the_model_and_tells_the_projects_channel(kit_db):
    world = await _world(kit_db)
    await world.store.set_bound_channel(U, SLUG, "C0PROJ1")
    assert await world.store.set_pending_execution(U, SLUG, SWITCH_TO)
    world.answers = [_failure("fold_bad_input")]
    assert await world.deliver("new") == ({"status": "failed"}, 200)
    project = await world.project()
    assert project.execution.provider == "claude" and project.pending_execution is None
    assert world.notices == [(UIMessage.PROJECT_MODEL_NOT_SWITCHED,
                              {"channel_id_override": "C0PROJ1", "platform_override": "slack", "slug": SLUG,
                               "model": "openai · eco · low"})]


async def test_a_new_fold_that_will_be_delivered_again_or_is_not_new_leaves_the_switch_waiting(kit_db):
    world = await _world(kit_db)
    assert await world.store.set_pending_execution(U, SLUG, SWITCH_TO)
    world.answers = [RuntimeError("provider down"), _failure("fold_bad_input")]
    assert await world.deliver("new", retry=0) == ({"status": "retry"}, 503)
    assert await world.deliver("idle") == ({"status": "failed"}, 200)
    assert (await world.project()).pending_execution == SWITCH_TO and world.notices == []


async def test_a_fresh_switch_with_nothing_to_fold_applies_at_once(kit_db):
    world = await _world(kit_db, turns=0)
    assert await world.store.set_pending_execution(U, SLUG, SWITCH_TO)
    assert await world.deliver("new", seq=0) == ({"status": "empty"}, 200)
    project = await world.project()
    assert (project.execution, project.pending_execution) == (SWITCH_TO, None)
    assert world.calls == [] and world.notices == []


# ------------------------------------------------------------------------------------------------ knowledge kept
# A decision's quoted basis is checked against the folded owner turns, at the call and at a re-apply; a material's
# workspace ref against the live files of the project's folder.

def _decision(basis: str) -> Dict[str, Any]:
    return _fold(items=[{"op": "add", "id": "D1", "text": f"the venue changed · 2026-11-02 · {basis}"}])


async def test_a_decision_quoting_the_owners_turn_folds_and_one_quoting_no_owner_is_refused(kit_db, caplog):
    world = await _world(kit_db)
    world.answers = [_decision('"owner   MESSAGE 1"')]
    assert (await world.deliver())[0]["status"] == "folded"
    assert 'the venue changed · 2026-11-02 · "owner   MESSAGE 1"' in world.live(STATE)
    other = await _world(kit_db)
    other.answers = [_decision('"words of nobody here"'), _decision('"words of nobody here"')]
    assert await other.deliver() == ({"status": "failed"}, 200)
    assert len(other.calls) == 1 and await other.store.get_pending_fold(U, SLUG) is None
    assert _levels(caplog, "the answer failed 1 checks (decision_quote_not_owners)") == {"ERROR"}


async def test_a_reapplied_decision_is_checked_against_the_folded_owner_turns(kit_db):
    world = await _world(kit_db)
    world.answers = [_decision('"owner message 2"')]
    world.before_put(STATE, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    assert (await world.deliver("new"))[0]["status"] == "folded"
    assert '"owner message 2"' in world.live(STATE)


MATERIALS_MODULE = ("catalogue", {"kind": "materials", "fields": ["ref", "use"]})
MATERIALS = BASE + "materials.md"
MATERIAL_HEADING = "# MA<n> · name · aliases · ref · use · description · status · first_seen · last_updated · provenance\n"


def _material_row(path: str) -> str:
    return f"MA1 · Material one · - · workspace:{path} · Use one · - · active · 2026-11-02 · - · owner\n"


async def test_a_material_ref_to_a_file_of_the_project_folds(kit_db):
    world = await _world(kit_db, modules=(MATERIALS_MODULE,))
    world.ws.seed(U, BASE + "materials/one.md", "Text one.\n")
    world.ws.seed(U, MATERIALS, MATERIAL_HEADING + _material_row(BASE + "materials/one.md"))
    world.answers = [_quiet()]
    assert (await world.deliver())[0]["status"] == "folded"


async def test_a_material_ref_to_no_file_fails_its_check_and_the_fold_ends_failed(kit_db, caplog):
    world = await _world(kit_db, modules=(MATERIALS_MODULE,))
    world.ws.seed(U, MATERIALS, MATERIAL_HEADING + _material_row(BASE + "materials/gone.md"))
    world.answers = [_quiet(), _quiet()]
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert len(world.calls) == 1
    assert _levels(caplog, "the answer failed 1 checks (material_ref_missing)") == {"ERROR"}
    assert await world.store.get_pending_fold(U, SLUG) is None


async def test_a_material_removed_with_its_deleted_file_stays_removed_and_one_whose_file_lives_comes_back(kit_db):
    """The owner had a material deleted and its record removed: the next fold keeps it removed and warns no one. A
    record removed while its file still exists is put back, with the warning, as before."""
    world = await _world(kit_db, modules=(MATERIALS_MODULE,))
    world.ws.seed(U, BASE + "materials/one.md", "Text one.\n")
    world.ws.seed(U, BASE + "materials/two.md", "Text two.\n")
    two = _material_row(BASE + "materials/two.md").replace("MA1 · Material one", "MA2 · Material two")
    world.ws.seed(U, MATERIALS, MATERIAL_HEADING + _material_row(BASE + "materials/one.md") + two)
    world.answers = [_quiet()]
    assert (await world.deliver())[0]["status"] == "folded"

    world.ws.drop_live(BASE + "materials/one.md")              # deleted on the owner's request, row removed with it
    world.ws.seed(U, MATERIALS, MATERIAL_HEADING)               # MA2 removed while its file lives
    await world.turns(1, at=T0 + timedelta(minutes=30))
    world.answers = [_quiet()]
    assert (await world.deliver())[0]["status"] == "folded"
    assert world.live(MATERIALS) == MATERIAL_HEADING + two
    [(kind, fields)] = [(m, f) for m, f in world.notices if m is UIMessage.PROJECT_FOLD_WARNINGS]
    assert "MA2" in str(fields) and "MA1" not in str(fields)


async def test_without_a_ref_field_the_project_folder_is_not_listed(kit_db, monkeypatch):
    world = await _world(kit_db)
    listed: List[str] = []

    async def live_paths(user_id: str, folder: str) -> List[str]:
        listed.append(folder)
        return []
    monkeypatch.setattr(world.files, "live_paths", live_paths)
    world.answers = [_decision("accepted your proposal: move the venue")]
    assert (await world.deliver())[0]["status"] == "folded"
    assert listed == []


# --- the owner's close of a project: its last fold -------------------------------------------------------------------

def _closed(outcome: str = "reached"):
    from src.domain.project import ProjectArchive
    return ProjectArchive(outcome=outcome, archived_at=NOW)


async def test_a_closed_project_folds_on_no_trigger_but_its_close(kit_db):
    world = await _world(kit_db)
    await world.store.archive_project(U, SLUG, _closed())
    for trigger in ("idle", "ceiling", "new", "unbind"):
        assert await world.deliver(trigger) == ({"status": "archived"}, 200)
    assert world.calls == [] and await world.store.get_pending_fold(U, SLUG) is None


async def test_the_close_fold_is_told_the_outcome_writes_it_as_the_status_and_proposes_no_owner_text(kit_db):
    world = await _draft_world(kit_db)
    await world.store.archive_project(U, SLUG, _closed("dropped"))
    world.answers = [_fold(status="active", owner_drafts=[BRIEF_PROPOSAL, RULES_PROPOSAL])]
    assert await world.deliver("close") == ({"status": "folded"}, 200)
    assert world.calls[0]["blocks"]["session"].endswith("\nclosing: dropped")
    assert "\nstatus: dropped\n" in world.live(STATE)
    assert world.posted == [] and world.db.collection("eval_project_drafts").docs == {}
    project = await world.project()
    assert (project.session.generation, project.archived) == (1, _closed("dropped"))


async def test_a_fold_whose_call_spans_the_close_stores_nothing(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    call = world.task._run_fold

    async def closed_meanwhile(*args):
        answer = await call(*args)
        await world.store.archive_project(U, SLUG, _closed())
        return answer
    world.task._run_fold = closed_meanwhile
    assert await world.deliver() == ({"status": "stale"}, 200)
    project = await world.project()
    assert (project.pending_fold_id, project.session.generation) == (None, 0)
    assert world.fold_versions(STATE) == []


# --- the thread: where the conversation stopped, the next generation's note -------------------------------------------

THREAD = "The owner said the venue changed; the bot updated D1. Whether to tell the members is open."


async def test_the_cut_stores_the_folds_thread_for_the_next_generation_and_a_fold_without_one_clears_it(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold(thread=f" {THREAD} ")]
    assert (await world.deliver())[0]["status"] == "folded"
    project = await world.project()
    assert (project.session.generation, project.session.thread) == (1, THREAD)
    assert THREAD not in world.live(STATE) and THREAD not in world.live(LOG)

    await world.turns(1, at=T0 + timedelta(minutes=30))
    world.answers = [_quiet()]                                 # a fold of a token that writes no thread yet
    assert (await world.deliver())[0]["status"] == "folded"
    project = await world.project()
    assert (project.session.generation, project.session.thread) == (2, "")


async def test_the_next_fold_never_reads_the_note_as_the_owners_words(kit_db, caplog):
    """The note opens the next generation's history, but it is no turn: a decision quoting it is refused like a quote
    of nobody, and the folded turns are the owner's turns alone."""
    world = await _world(kit_db)
    world.answers = [_fold(thread=THREAD)]
    assert (await world.deliver())[0]["status"] == "folded"
    await world.turns(1, at=T0 + timedelta(minutes=30))
    quote = _quiet(items=[{"op": "add", "id": "D2",
                           "text": 'tell the members · 2026-11-02 · "Whether to tell the members is open"'}],
                   log=["- 2026-11-02 [decision] D2 tell the members"])
    world.answers = [quote, quote]
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert len(world.calls) == 2 and world.calls[1]["seqs"] == [3]
    assert _levels(caplog, "the answer failed 1 checks (decision_quote_not_owners)") == {"ERROR"}


async def test_a_fresh_start_fold_stores_no_thread(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold(thread=THREAD)]
    assert (await world.deliver("new"))[0]["status"] == "folded"
    project = await world.project()
    assert (project.session.generation, project.session.thread) == (1, "")


async def test_a_closing_fold_stores_no_thread(kit_db):
    world = await _world(kit_db)
    await world.store.archive_project(U, SLUG, _closed("dropped"))
    world.answers = [_fold(status="active", thread=THREAD)]
    assert await world.deliver("close") == ({"status": "folded"}, 200)
    project = await world.project()
    assert (project.session.generation, project.session.thread) == (1, "")


# --- the awaiting-answers list: the open entries in, the fold's outcomes settled by code ---------------------------------------------


def _ask_entries() -> List[Any]:
    from src.domain.project_awaiting_answers import AskDraft, AskEntry, Asked, entry_id

    drafts = [
        (1, AskDraft(asked=Asked.OWNER, question="Which roofing felt to order for the shed roof: bitumen or rubber",
                     why="the order waits on his pick", check_on=datetime(2026, 12, 10).date())),
        (2, AskDraft(asked=Asked.ASYNC_CALL, question="the shop-price lookup for 10 m² of roofing felt",
                     why="to compare it with the online price")),
        (3, AskDraft(asked=Asked.ASYNC_CALL, question="the research worker's comparison of roofing felt types",
                     why="to back the choice")),
    ]
    return [AskEntry(user_id=U, slug=SLUG, entry_id=entry_id(n), number=n, asked=d.asked, question=d.question,
                     why=d.why, since=datetime(2026, 11, 2).date(), check_on=d.check_on, created_at=T0)
            for n, d in drafts]


class _FakeAsks:
    """The two methods the fold task calls on the awaiting-answers list service."""

    def __init__(self, entries: List[Any], probe: Optional[Callable[[], Any]] = None) -> None:
        self.entries = entries
        self.probe = probe
        self.settled: List[Dict[str, Any]] = []
        self.fail_list = False
        self.fail_settle = 0
        self.seen_at_settle: List[Any] = []

    async def list_open(self, user_id: str, slug: str) -> List[Any]:
        if self.fail_list:
            raise RuntimeError("firestore unavailable")
        return list(self.entries)

    async def settle(self, user_id: str, slug: str, verdicts: Any, *, fold_id: str, close_rest: bool) -> None:
        if self.probe is not None:
            self.seen_at_settle.append(await self.probe())
        if self.fail_settle:
            self.fail_settle -= 1
            raise RuntimeError("firestore unavailable")
        self.settled.append({"user_id": user_id, "slug": slug, "verdicts": tuple(verdicts), "fold_id": fold_id,
                             "close_rest": close_rest})


ASK_OUTCOMES = [{"id": "A1", "outcome": "answered"},
                {"id": "A2", "outcome": "not-needed", "note": "the felt was bought in town instead"}]


async def _ask_world(kit_db, **kw: Any):
    world = await _world(kit_db, **kw)

    async def probe():
        project = await world.project()
        log = world.live(LOG) or ""
        return ("D1" in log, project.session.generation)

    asks = _FakeAsks(_ask_entries(), probe)
    world.task._awaiting_answers = asks
    return world, asks


async def test_the_open_ask_entries_reach_the_fold_as_one_wrapped_block_between_rules_and_registry_lines(kit_db):
    world, asks = await _ask_world(kit_db)
    world.answers = [_fold()]
    assert await world.deliver() == ({"status": "folded"}, 200)
    block = world.calls[0]["blocks"]["awaiting_answers"]
    assert block.startswith("<") and 'ref="workspace:projects/demo-project/awaiting-answers"' in block
    assert block.count(" · asked ") == 3 and "A1 · asked owner · since 2026-11-02 · check on 2026-12-10" in block
    assert "A3 · asked async-call" in block


async def test_the_fold_settles_once_after_log_md_landed_and_before_the_cut(kit_db):
    world, asks = await _ask_world(kit_db)
    world.answers = [_fold(awaiting_answers_outcomes=ASK_OUTCOMES)]
    assert await world.deliver() == ({"status": "folded"}, 200)
    fold_id = world.fold_versions(STATE)[0].fire
    assert asks.seen_at_settle == [(True, 0)]                  # the log line was there, the generation not yet cut
    [call] = asks.settled
    assert (call["user_id"], call["slug"], call["fold_id"], call["close_rest"]) == (U, SLUG, fold_id, False)
    assert [(v.entry_id, v.outcome.value, v.note) for v in call["verdicts"]] == [
        ("A1", "answered", None), ("A2", "not-needed", "the felt was bought in town instead")]
    assert (await world.project()).session.generation == 1


async def test_a_failing_settle_never_holds_the_cut_back(kit_db):
    """The list is not a project record: a settle error is a WARNING, the fold lands and cuts, and the entries stay
    open for the next fold."""
    world, asks = await _ask_world(kit_db)
    asks.fail_settle = 1
    world.answers = [_fold(awaiting_answers_outcomes=ASK_OUTCOMES)]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert (await world.project()).session.generation == 1 and len(world.calls) == 1
    assert asks.settled == [] and len(asks.seen_at_settle) == 1


async def test_outcomes_naming_an_entry_the_fold_was_not_shown_are_dropped(kit_db):
    world, asks = await _ask_world(kit_db)
    invented = [*ASK_OUTCOMES, {"id": "A9", "outcome": "answered"}]
    world.answers = [_fold(awaiting_answers_outcomes=invented)]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert [v.entry_id for v in asks.settled[0]["verdicts"]] == ["A1", "A2"]


async def test_a_redelivery_of_a_stored_fold_settles_with_the_stored_outcomes(kit_db):
    world, asks = await _ask_world(kit_db)
    world.answers = [_fold(awaiting_answers_outcomes=ASK_OUTCOMES)]
    world.before_put(STATE, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    assert asks.settled == []
    assert await world.deliver("new") == ({"status": "folded"}, 200)
    assert [v.entry_id for v in asks.settled[0]["verdicts"]] == ["A1", "A2"]


async def test_a_fold_with_no_outcomes_settles_nothing_and_a_closing_fold_closes_the_rest(kit_db):
    world, asks = await _ask_world(kit_db)
    world.answers = [_fold()]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert asks.settled == []
    await world.turns(2)
    await world.store.archive_project(U, SLUG, _closed("dropped"))
    world.answers = [_quiet(status="active", awaiting_answers_outcomes=[ASK_OUTCOMES[0]])]
    assert await world.deliver("close") == ({"status": "folded"}, 200)
    [call] = asks.settled
    assert call["close_rest"] is True and [v.entry_id for v in call["verdicts"]] == ["A1"]


async def test_a_closing_fold_with_no_outcomes_still_settles_so_the_rest_is_closed(kit_db):
    world, asks = await _ask_world(kit_db)
    await world.store.archive_project(U, SLUG, _closed("dropped"))
    world.answers = [_fold(status="active")]
    assert await world.deliver("close") == ({"status": "folded"}, 200)
    [call] = asks.settled
    assert call["close_rest"] is True and call["verdicts"] == ()


async def test_a_failing_list_open_folds_without_the_block_and_sweeps_nothing(kit_db, caplog):
    world, asks = await _ask_world(kit_db)
    asks.fail_list = True
    world.answers = [_fold(awaiting_answers_outcomes=ASK_OUTCOMES)]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert "awaiting_answers" not in world.calls[0]["blocks"]
    assert any(r.levelname == "WARNING" and "awaiting-answers list not read" in r.getMessage() for r in caplog.records)


async def test_an_empty_log_gives_no_block_and_without_the_service_the_fold_is_as_before(kit_db):
    world, asks = await _ask_world(kit_db)
    asks.entries = []
    world.answers = [_fold()]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert "awaiting_answers" not in world.calls[0]["blocks"]
    plain = await _world(kit_db)
    plain.answers = [_fold(awaiting_answers_outcomes=ASK_OUTCOMES)]
    assert await plain.deliver() == ({"status": "folded"}, 200)
    assert "awaiting_answers" not in plain.calls[0]["blocks"]


# ------------------------------------------------------------------------------------------------ the [mode] lines
def _mode(mode: str, generation: int, proposal: Optional[str] = None, at: datetime = T0) -> ProjectModeEntry:
    return ProjectModeEntry(mode=mode, since=at, generation=generation, proposal=proposal)


async def _set_mode(world: World, entry: ProjectModeEntry, current: Optional[str]) -> None:
    assert await world.store.append_mode(U, SLUG, entry, expected_current=current) is ModeChange.SET


async def test_a_mode_set_at_creation_is_logged_once_and_the_cut_stores_the_watermark(kit_db):
    world = await _world(kit_db)
    await _set_mode(world, _mode("goal-shaping", 0), None)
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    log = world.live(LOG)
    assert log.count("[mode]") == 1
    # A first mode is "the project's first mode", never "was none" (RFC D19 texts per value).
    assert "- 2026-11-02 [mode] goal-shaping (the project's first mode), confirmed by the owner's command" in log
    assert log.index("[decision] D1") < log.index("[mode]")
    assert (await world.project()).session.modes_logged == 1


async def test_a_press_in_a_later_generation_is_the_only_line_of_the_next_fold(kit_db):
    world = await _world(kit_db)
    await _set_mode(world, _mode("goal-shaping", 0), None)
    world.answers = [_quiet()]
    await world.deliver()
    await _set_mode(world, _mode("goal-dispatcher", 1, "K7"), "goal-shaping")
    await world.turns(2)
    world.answers = [_quiet()]
    assert (await world.deliver("new"))[0]["status"] == "folded"
    log = world.live(LOG)
    assert log.count("[mode]") == 2
    # The line names no draft code (the owner may be quoted it): the press is said in words.
    assert "- 2026-11-02 [mode] goal-dispatcher (was goal-shaping), confirmed by the owner's press of a proposal" in log
    assert "K7" not in log
    assert (await world.project()).session.modes_logged == 2


async def test_an_entry_appended_after_the_pending_fold_was_stored_is_the_next_folds(kit_db):
    world = await _world(kit_db)
    await _set_mode(world, _mode("goal-shaping", 0), None)
    world.answers = [_fold()]
    world.before_put(LOG, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    assert (await world.store.get_pending_fold(U, SLUG)).modes_through == 1
    await _set_mode(world, _mode("goal-dispatcher", 0, "K7"), "goal-shaping")
    assert (await world.deliver("new"))[0]["status"] == "folded"
    assert world.live(LOG).count("[mode]") == 1 and "goal-dispatcher" not in world.live(LOG)
    assert (await world.project()).session.modes_logged == 1
    await world.turns(2)
    world.answers = [_quiet()]
    assert (await world.deliver("new"))[0]["status"] == "folded"
    log = world.live(LOG)
    assert log.count("[mode]") == 2 and "goal-dispatcher (was goal-shaping)" in log


async def test_a_reapply_writes_the_mode_lines_once(kit_db):
    world = await _world(kit_db)
    await _set_mode(world, _mode("goal-shaping", 0), None)
    world.answers = [_fold()]
    world.before_put(LOG, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    assert (await world.deliver("new"))[0]["status"] == "folded"
    assert world.live(LOG).count("[mode]") == 1


# ------------------------------------------------------------------------------------------------ the family
# The invented Area "Home at 12 Oak Street" with S1 "Garden shed" and S2 "Kitchen garden" (goal children).

S1_PATH, S2_PATH = subproject_state_path(SLUG, "S1"), subproject_state_path(SLUG, "S2")
CLOSED_PATH = f"projects/{SLUG}/{CLOSED_SUBPROJECTS_FILE}"
SHED = "A dry garden shed, felt 10 m2, standing and locking by June"
GARDEN = "A kitchen garden: beds chosen, built and sown"
T1 = T0 + timedelta(hours=1)
SUMMARY = SubprojectSummary(done="Walls up with Robin", result="The shed is dry and locks", ending="Reached in June")
PARENT_SECTIONS = {"Focus": "The house and garden.", "Next step": "Order the felt.", "Handoff": "Nothing open."}


def _child(sid: str, title: str, purpose: str, mode: str) -> Subproject:
    return Subproject(id=sid, title=title, description=purpose, template="goal",
                      modes=[ProjectModeEntry(mode=mode, since=T1, generation=0, proposal="K7")],
                      created_at=T1, generation=0, proposal="K7")


def _open(*children: Subproject, proposal: str = "K7") -> StructureChange:
    events = tuple(StructureEvent(kind=StructureEventKind.OPENED, subproject=c.id, at=T1, proposal=proposal,
                                  value=c.mode, title=c.title, template=c.template) for c in children)
    return StructureChange(opens=children, closes={}, modes={}, names={}, events=events, proposal=proposal,
                           expected_digest=None)


def _close(sid: str, proposal: str = "K8") -> StructureChange:
    close = SubprojectClose(outcome="reached", summary=SUMMARY, closed_at=T1, generation=0, proposal=proposal)
    event = StructureEvent(kind=StructureEventKind.CLOSED, subproject=sid, at=T1, proposal=proposal, value="reached")
    return StructureChange(closes={sid: close}, modes={}, names={}, events=(event,), proposal=proposal,
                           expected_digest=None)


def _part(**over: Any) -> Dict[str, Any]:
    part: Dict[str, Any] = {"sections": {"Focus": "Felt on the roof.", "Progress": "Walls are up.",
                                         "Next step": "Hang the door."}, "items": [], "status": "active"}
    part.update(over)
    return part


def _family(**over: Any) -> Dict[str, Any]:
    fold = _fold(sections=dict(PARENT_SECTIONS), items=[], records=[],
                      log=["- 2026-11-02 [progress] The shed went on"],
                      subprojects={"S1": _part(), "S2": _part(sections={
                          "Focus": "Choose the beds.", "Progress": "Options A, B and C on the table.",
                          "Next step": "Settle the vote."})})
    fold.update(over)
    return fold


async def _oak_street(kit_db, *children: Subproject) -> World:
    world = World(kit_db, project_type="area", modules=())
    await world.create()
    if children:
        assert (await world.store.change_structure(U, SLUG, _open(*children))).value == "applied"
    await world.turns(2)
    return world


def _shed() -> Subproject:
    return _child("S1", "Garden shed", SHED, "goal-dispatcher")


def _kitchen_garden() -> Subproject:
    return _child("S2", "Kitchen garden", GARDEN, "goal-shaping")


async def _snapshots(world: World) -> Dict[str, str]:
    session = await world.store.load_session(U, SLUG)
    assert session is not None
    return dict(session.subproject_snapshots)


async def test_one_fold_writes_the_project_each_child_the_structure_lines_and_the_cut(kit_db):
    world = await _oak_street(kit_db, _shed(), _kitchen_garden())
    world.answers = [_family()]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert len(world.calls) == 1 and {"subprojects", "template", "fold_rules"} <= set(world.calls[0]["blocks"])
    assert "Felt on the roof." in world.live(S1_PATH) and "Settle the vote." in world.live(S2_PATH)
    assert "The house and garden." in world.live(STATE)
    log = world.live(LOG)
    opened = [line for line in log.splitlines() if "[subproject]" in line]
    assert len(opened) == 2 and opened[0].startswith("- 2026-11-02 [subproject] S1 opened: Garden shed")
    assert "S2 opened: Kitchen garden" in opened[1]
    snapshots = await _snapshots(world)
    assert set(snapshots) == {"S1", "S2"} and snapshots["S1"] == world.live(S1_PATH)
    project = await world.project()
    assert project.session.structure_logged == 2
    assert world.live(CLOSED_PATH) is None


async def test_a_closed_child_is_folded_as_closing_listed_dropped_from_the_cut_and_left_alone_next_time(kit_db):
    world = await _oak_street(kit_db, _shed(), _kitchen_garden())
    world.answers = [_family()]
    await world.deliver()
    assert (await world.store.change_structure(U, SLUG, _close("S2"))).value == "applied"
    await world.turns(2)
    world.answers = [_family(subprojects={"S1": _part(), "S2": _part(status="active")})]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert "reached" in world.live(S2_PATH).lower()
    closed = world.live(CLOSED_PATH)
    assert closed is not None and "## S2 · Kitchen garden" in closed and "closed 2026-11-02 as reached" in closed \
        and "Done: Walls up with Robin" in closed and f"Final state: {S2_PATH}" in closed
    assert set(await _snapshots(world)) == {"S1"}
    project = await world.project()
    assert project.subproject("S2").closed.folded is True and project.session.structure_logged == 3
    assert "S2 closed as reached" in world.live(LOG)
    # The next fold has no S2 part, and leaves its file and the list alone.
    versions = (len(world.versions(S2_PATH)), len(world.versions(CLOSED_PATH)))
    await world.turns(2)
    world.answers = [_family(subprojects={"S1": _part()})]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert "subprojects" in world.calls[-1]["blocks"] and "S2 ·" not in world.calls[-1]["blocks"]["subprojects"]
    assert (len(world.versions(S2_PATH)), len(world.versions(CLOSED_PATH))) == versions


async def test_a_child_opened_after_the_output_was_stored_is_not_in_the_reapply(kit_db):
    world = await _oak_street(kit_db, _shed())
    world.answers = [_family(subprojects={"S1": _part()})]
    world.before_put(STATE, _crash)
    with pytest.raises(RuntimeError):
        await world.deliver()
    pending = await world.store.get_pending_fold(U, SLUG)
    assert pending is not None and pending.subprojects_folded == {"S1": False} and pending.structure_through == 1
    assert (await world.store.change_structure(U, SLUG, _open(_kitchen_garden(), proposal="K9"))).value == "applied"
    assert await world.deliver("new") == ({"status": "folded"}, 200)
    assert len(world.calls) == 1
    assert world.live(S2_PATH) is None and set(await _snapshots(world)) == {"S1"}
    assert (await world.project()).session.structure_logged == 1      # the event of S2 is the next fold's


async def test_a_reapply_after_a_child_file_landed_writes_the_rest_once(kit_db):
    world = await _oak_street(kit_db, _shed(), _kitchen_garden())
    world.answers = [_family()]
    world.before_put(S2_PATH, _crash)               # state.md and S1.md landed
    with pytest.raises(RuntimeError):
        await world.deliver()
    assert world.live(S1_PATH) is not None and world.live(S2_PATH) is None
    assert await world.deliver("new") == ({"status": "folded"}, 200)
    assert len(world.calls) == 1
    for path in (STATE, S1_PATH, S2_PATH):
        assert len(world.fold_versions(path)) == 1
    log = world.live(LOG)
    assert log.count("S1 opened") == 1 and log.count("S2 opened") == 1


async def test_a_missing_child_part_fails_the_fold_and_writes_nothing(kit_db):
    world = await _oak_street(kit_db, _shed(), _kitchen_garden())
    world.answers = [_family(subprojects={"S1": _part()})]
    assert await world.deliver() == ({"status": "failed"}, 200)
    assert world.fold_versions(STATE) == [] and world.live(S1_PATH) is None
    assert await world.store.get_pending_fold(U, SLUG) is None


async def test_a_family_without_children_folds_as_before(kit_db):
    world = await _world(kit_db)
    world.answers = [_fold()]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert "subprojects" not in world.calls[0]["blocks"]
    assert not any(path.startswith(f"projects/{SLUG}/subprojects/") for (_, path) in world.ws.objects)
    assert await _snapshots(world) == {}
    assert (await world.project()).session.structure_logged == 0


# ------------------------------------------------------------------------------------- the fold makes the moves
# Owner decision 2026-12-07: the press writes the record only (an OPENED event with the Brief, a MOVED event per
# item); the next fold starts the new child's file and moves the items in code, before the model reads the files.

AREA_TEMPLATE = PACKAGES.compose(SLUG, "area")
CHILD_GOAL = PACKAGES.compose_child(SLUG, "goal")
SHED_BRIEF = "Purpose: a dry shed.\nDone when: the roof is on."


def _press(*moves: tuple, child: Optional[Subproject] = None, proposal: str = "K7") -> StructureChange:
    """A press as the structure service records it: the child it opens with its Brief, and one MOVED event per
    (item, target, source)."""
    events: List[StructureEvent] = []
    if child is not None:
        events.append(StructureEvent(kind=StructureEventKind.OPENED, subproject=child.id, at=T1, proposal=proposal,
                                     value=child.mode, title=child.title, template=child.template, brief=SHED_BRIEF))
    events += [StructureEvent(kind=StructureEventKind.MOVED, subproject=target, at=T1, proposal=proposal, item=item,
                              source=source) for item, target, source in moves]
    return StructureChange(opens=(child,) if child is not None else (), closes={}, modes={}, names={},
                           events=tuple(events), proposal=proposal, expected_digest=None)


async def _oak_street_with_topics(kit_db) -> World:
    world = await _oak_street(kit_db)
    topics = ["T3 · garden shed · topics/garden-shed.md", "T4 · gutters · topics/gutters.md"]
    world.ws.seed(U, STATE, insert_items(world.live(STATE), AREA_TEMPLATE, "Topics", topics))
    for note in ("garden-shed", "gutters"):
        world.ws.seed(U, f"{BASE}topics/{note}.md", f"# {note}\n")
    return world


def _topics(world: World) -> List[str]:
    return [i for i, _ in item_lines(world.live(STATE), AREA_TEMPLATE, "Topics")]


def _free_ids(block: str) -> str:
    return next(line for line in block.splitlines() if line.startswith("next free id: "))


async def test_the_next_fold_makes_the_moves_of_a_press_and_the_model_reads_them(kit_db):
    world = await _oak_street_with_topics(kit_db)
    assert (await world.store.change_structure(U, SLUG, _press(("T4", "S1", ""), child=_shed()))).value == "applied"
    assert world.live(S1_PATH) is None and _topics(world) == ["T3", "T4"]         # the press wrote no file
    world.answers = [_family(subprojects={"S1": _part()})]
    assert await world.deliver() == ({"status": "folded"}, 200)
    # The model read the files after the move: the project's state without T4, the part's file with it as N1, and
    # free ids past both (T4 is never handed out again, N1 is taken).
    call = world.calls[0]
    assert "T4 ·" not in call["live_state"] and "T3 · garden shed · topics/garden-shed.md" in call["live_state"]
    parts = call["blocks"]["subprojects"]
    assert "N1 · gutters · topics/gutters.md" in parts and "Purpose: a dry shed." in parts
    assert "T5" in _free_ids(call["blocks"]["template"]) and "N2" in _free_ids(parts)
    child = world.live(S1_PATH)
    assert item_lines(child, CHILD_GOAL, "Notes") == [("N1", "N1 · gutters · topics/gutters.md")]
    assert "## Brief\nPurpose: a dry shed.\nDone when: the roof is on." in child and "Felt on the roof." in child
    assert _topics(world) == ["T3"]
    log = world.live(LOG)
    assert "[subproject] S1 opened: Garden shed (goal, goal-dispatcher)" in log
    assert "[subproject] T4 moved from the project to S1 as N1, confirmed by the owner's press of a proposal" in log
    assert (await world.project()).session.structure_logged == 2


async def test_an_item_gone_before_the_fold_stays_and_the_log_says_why(kit_db):
    world = await _oak_street_with_topics(kit_db)
    assert (await world.store.change_structure(U, SLUG, _press(("T4", "S1", ""), child=_shed()))).value == "applied"
    # T4 is gone since the proposal.
    world.ws.seed(U, STATE, world.live(STATE).replace("T4 · gutters · topics/gutters.md\n", ""))
    world.answers = [_family(subprojects={"S1": _part()})]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert item_lines(world.live(S1_PATH), CHILD_GOAL, "Notes") == []
    assert ("[subproject] T4 stayed in the project, not moved to S1: it is no longer in the project; the move was "
            "confirmed by the owner's press of a proposal") in world.live(LOG)


async def test_a_crash_between_the_family_writes_and_a_reapply_give_the_same_files(kit_db):
    world = await _oak_street_with_topics(kit_db)
    assert (await world.store.change_structure(U, SLUG, _press(("T4", "S1", ""), child=_shed()))).value == "applied"
    world.answers = [_family(subprojects={"S1": _part()})]
    world.before_put(S1_PATH, _crash)        # state.md landed without T4; the part's file is not written yet
    with pytest.raises(RuntimeError):
        await world.deliver()
    landed = world.live(STATE)
    assert "T4 ·" not in landed and world.live(S1_PATH) is None
    assert await world.deliver("new") == ({"status": "folded"}, 200)
    assert len(world.calls) == 1                                   # the stored output, re-applied
    assert world.live(STATE) == landed and len(world.fold_versions(STATE)) == 1
    assert item_lines(world.live(S1_PATH), CHILD_GOAL, "Notes") == [("N1", "N1 · gutters · topics/gutters.md")]
    assert len(world.fold_versions(S1_PATH)) == 1
    assert world.live(LOG).count("T4 moved from the project to S1 as N1") == 1


async def test_a_press_during_the_fold_call_leaves_its_moves_to_the_next_fold(kit_db, monkeypatch):
    world = await _oak_street_with_topics(kit_db)
    assert (await world.store.change_structure(U, SLUG, _press(("T4", "S1", ""), child=_shed()))).value == "applied"
    call = world.task._run_fold

    async def pressing(*args: Any) -> AgentResponse:
        # The owner presses a second proposal while the model folds: the record takes it at once.
        outcome = await world.store.change_structure(U, SLUG, _press(("T3", "S1", ""), proposal="K9"))
        assert outcome.value == "applied"
        return await call(*args)

    monkeypatch.setattr(world.task, "_run_fold", pressing)
    world.answers = [_family(subprojects={"S1": _part()})]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert _topics(world) == ["T3"] and "T3 moved" not in world.live(LOG)     # past this fold's watermark
    assert (await world.project()).session.structure_logged == 2
    monkeypatch.setattr(world.task, "_run_fold", call)
    await world.turns(2)
    world.answers = [_family(subprojects={"S1": _part()})]
    assert await world.deliver() == ({"status": "folded"}, 200)
    assert _topics(world) == []
    assert item_lines(world.live(S1_PATH), CHILD_GOAL, "Notes") == [
        ("N1", "N1 · gutters · topics/gutters.md"), ("N2", "N2 · garden shed · topics/garden-shed.md")]
    assert "T3 moved from the project to S1 as N2" in world.live(LOG)
    assert (await world.project()).session.structure_logged == 3


async def test_a_move_is_logged_on_the_day_of_the_fold_that_made_it(kit_db):
    world = await _oak_street_with_topics(kit_db)
    assert (await world.store.change_structure(U, SLUG, _press(("T4", "S1", ""), child=_shed()))).value == "applied"
    world.now = NOW + timedelta(days=3)                 # the press on 2026-11-02, the fold on 2026-11-05
    world.answers = [_family(subprojects={"S1": _part()})]
    assert await world.deliver() == ({"status": "folded"}, 200)
    log = world.live(LOG)
    assert "- 2026-11-02 [subproject] S1 opened: Garden shed" in log
    assert "- 2026-11-05 [subproject] T4 moved from the project to S1 as N1" in log


async def test_the_retry_judge_judges_a_family_fold_whole(kit_db, monkeypatch):
    # The check the agent runs on every answer (PR #703) is the fold task's whole computation: on a family it carries
    # a child part's own violations, prefixed with the part, and the family's checks (a part missing).
    world = await _oak_street(kit_db, _shed(), _kitchen_garden())
    judged = {}
    call = world.task._run_fold

    async def capturing(user_id, account_id, slug, seqs, blocks, live_state, check=None):
        judged["check"] = check
        return await call(user_id, account_id, slug, seqs, blocks, live_state, check)

    monkeypatch.setattr(world.task, "_run_fold", capturing)
    world.answers = [_family()]
    assert await world.deliver() == ({"status": "folded"}, 200)
    check = judged["check"]
    assert check is not None and list(check(parse_fold_output(json.dumps(_family())))) == []
    broken = _family(subprojects={"S1": _part(status="no-such-status")})
    codes = {(v.check.value, v.detail.split(":")[0]) for v in check(parse_fold_output(json.dumps(broken)))}
    assert ("status_unknown", "subproject S1") in codes
    assert any(code == "subproject_part_missing" for code, _ in codes)


# ------------------------------------------------------------------------------------------------ what raised the cut
# The cut records the trigger of the fold that commits it (`ProjectSessionState.cut_by`): the lesson card tells the
# owner's own cut ($new, unbind) from a cut by the prompt's size, which never ends a lesson.

@pytest.mark.parametrize("trigger, restarted", [("new", True), ("unbind", True), ("ceiling", False)])
async def test_the_cut_records_the_trigger_that_cut(kit_db, trigger, restarted):
    from src.domain.project_fold_task_keys import FoldTrigger
    world = await _world(kit_db)
    world.answers = [_fold()]
    assert (await world.deliver(trigger))[0]["status"] == "folded"
    state = (await world.project()).session
    assert (state.generation, state.cut_by) == (1, FoldTrigger(trigger))
    assert state.restarted_since_owner_turn() is restarted


# ------------------------------------------------------------------------------- the hints that stay beside a turn

@pytest.mark.parametrize("stay, left", [(frozenset({"goal"}), set()), (frozenset({"learning"}), {"000000003"})])
async def test_a_fold_deletes_the_hints_of_its_turns_for_a_type_that_keeps_them_and_looks_for_no_others(
        kit_db, stay, left):
    world = await _world(kit_db)
    world.task = ProjectFoldTask(
        store=world.store, files=world.files, packages=PACKAGES, run_fold=world._run_fold, user_repo=world.users,
        notifications=world, agent_budget_s=1320, side=FoldSideServices(hints_stay=stay), clock=lambda: world.now,
        monotonic=lambda: world.mono, nonce=lambda: "n0nce0001")
    hints = world.db.collection(f"{PROJECTS}/{U}:{SLUG}/turn_hints")
    stored = await world.store.append_turn(U, SLUG, ProjectTurnDraft(
        kind=TurnKind.OWNER, created_at=T0 + timedelta(minutes=9), started_at=T0 + timedelta(minutes=9),
        text="One more question about Q1", answer="Answer 9", prompt_text="Answer 9"), "turn-9", hints="### hint one")
    assert stored.seq == 3
    world.answers = [_failure("fold_bad_input")]
    assert (await world.deliver())[0]["status"] == "failed"
    assert set(hints.docs) == {"000000003"}                      # a fold that failed deletes nothing
    world.answers = [_fold()]
    assert (await world.deliver())[0]["status"] == "folded"
    assert set(hints.docs) == left
