"""The project fold delivered more than once (PROJECT_CHANNELS_RFC §5.5; P15): the real `WorkerHandler` and its claims
from the redelivery world, the real `ProjectFoldTask` with its `FirestoreProjectStore` on the world's `EvalDb`, the
in-memory workspace under the real `WorkspaceService`, and a scripted fold call that meets the other delivery at a
rendezvous right after the call (before either stores its output). The runner is the one `build_worker_tasks`
builds, with the world's users and notifier."""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any, List, Optional

from src.adapters.filesystem_project_template_loader import PROJECT_PACKAGES_ROOT, load_project_packages
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.composition.project_fold_setup import ProjectFold
from src.domain.agent import AgentResponse
from src.domain.llm import UsageMetadata
from src.domain.project import AttachedModule, Project, ProjectExecutionSetting, ProjectTurnDraft, TurnKind
from src.domain.project_fold import parse_fold_output
from src.domain.project_fold_request import FoldCallResult
from src.domain.project_fold_task_keys import FOLD_ORIGIN, FOLD_TASK, FoldTrigger
from src.domain.project_template import ProjectType
from src.domain.user import PerformanceTier
from src.services.project_fold_files import ProjectFoldFiles
from src.services.workspace_service import WorkspaceService
from tests.support.redelivery_world import USER, RedeliveryWorld, Rendezvous, deliver, require
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

SLUG = "demo-project"
BASE = f"projects/{SLUG}/"
STATE, LOG, REVIEW = BASE + "state.md", BASE + "log.md", BASE + "review.md"
T0 = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)
PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
FOLD = {"sections": {"Focus": "Topic alpha.", "Progress": "Progress one.", "Next step": "Step one.",
                     "Handoff": "Nothing in flight."},
        "status": "active", "items": [{"op": "add", "id": "D1", "text": 'the venue changed · 2026-11-02 · "Owner message"'}],
        "records": [{"op": "add", "id": "Q1", "fields": {"item": "Item one", "key_idea": "Idea one", "topic": "alpha"}}],
        "log": ["- 2026-11-02 [decision] D1 the venue changed"], "keep": [], "off_topic": []}


class FoldRig:
    """The fold task's own collaborators; `build(db)` is the world's `project_fold` builder."""

    def __init__(self, rendezvous: Rendezvous) -> None:
        self.rv = rendezvous
        self.workspace = InMemoryWorkspaceStore()
        self.calls = 0
        self.during_call: List[Any] = []
        self.store: Optional[FirestoreProjectStore] = None

    def build(self, db: Any) -> ProjectFold:
        self.store = FirestoreProjectStore(db, "eval_projects")
        return ProjectFold(store=self.store, files=ProjectFoldFiles(WorkspaceService(self.workspace), self.workspace),
                           packages=PACKAGES, run_fold=self._run_fold, agent_budget_s=1320)

    async def _run_fold(self, user_id, account_id, slug, seqs, blocks, live_state, check=None) -> AgentResponse:
        self.calls += 1
        for step in self.during_call:
            await step()
        result = FoldCallResult(fold=parse_fold_output(json.dumps(FOLD)), output=FOLD, frame_owner_seq=2,
                                frame_generation=0, usage=UsageMetadata(), calls=1)
        await self.rv.arrive()                      # both deliveries paid their call; neither has stored its output
        return AgentResponse.success(task_id="t", agent_id="project_fold_agent_u1", result=result)

    async def seed(self) -> None:
        assert self.store is not None
        skeleton = PACKAGES.types[ProjectType.GOAL].skeleton
        learning = PACKAGES.modules["learning"].skeleton
        await self.store.create_project(Project(
            user_id=USER, slug=SLUG, template="goal", created_at=T0, provenance_key="amber-falcon-river",
            execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE),
            modules=[AttachedModule(name="learning")]), state_snapshot=skeleton["state.md"])
        for path, text in ((STATE, skeleton["state.md"]), (LOG, skeleton["log.md"]), (REVIEW, learning["review.md"]),
                           (BASE + "mistakes.md", learning["mistakes.md"])):
            self.workspace.seed(USER, path, text, origin="project_create")
        for n in (1, 2):
            await self.owner_turn(n)

    async def owner_turn(self, n: int) -> None:
        assert self.store is not None
        await self.store.append_turn(USER, SLUG, ProjectTurnDraft(
            kind=TurnKind.OWNER, created_at=T0 + timedelta(minutes=n), started_at=T0 + timedelta(minutes=n),
            text=f"Owner message {n}", answer=f"Answer {n}", prompt_text=f"Answer {n}"), f"turn-{n}")

    def archive_paths(self) -> List[str]:
        return [p for (_, p) in self.workspace.objects if p.startswith(BASE + "archive/")]

    def fold_writes(self, path: str) -> int:
        return sum(1 for v in self.workspace.versions_of(USER, path) if v.origin == FOLD_ORIGIN)


async def _gathered(world: RedeliveryWorld, rv: Rendezvous, *deliveries: tuple) -> List[Any]:
    async def one(payload: dict, name: str) -> Any:
        try:
            return await deliver(world.handler, payload, name)
        except Exception as exc:
            return exc
        finally:
            rv.done()

    return list(await asyncio.gather(*(one(p, n) for p, n in deliveries)))


def _payload(trigger: FoldTrigger, seq: int = 2) -> dict:
    return {"task_type": FOLD_TASK, "user_id": USER, "slug": SLUG, "generation": 0, "trigger": trigger.value, "seq": seq}


async def test_an_idle_and_a_ceiling_fold_together_cut_the_session_once():
    rv = Rendezvous()
    rig = FoldRig(rv)
    world = RedeliveryWorld(project_fold=rig.build)
    await rig.seed()

    answers = await _gathered(world, rv, (_payload(FoldTrigger.IDLE), "fold-idle"),
                              (_payload(FoldTrigger.CEILING), "fold-ceiling"))

    require(rv.met and not rv.stalled, "both deliveries were past their call before either stored its output")
    require(not any(isinstance(a, BaseException) for a in answers), f"no delivery raised: {answers}")
    # The later output yields to the stored one; that delivery re-applies it and stops at the first path the other
    # delivery recorded or at the cut (`done`), or finds the generation gone (`stale`).
    statuses = [a[0]["status"] for a in answers]
    assert statuses.count("folded") == 1 and len(statuses) == 2 and set(statuses) <= {"folded", "done", "stale"} and rig.calls == 2
    assert {p: rig.fold_writes(p) for p in (STATE, REVIEW, LOG)} == {STATE: 1, REVIEW: 1, LOG: 1}
    assert rig.workspace.live_text(USER, LOG).count("[decision] D1 the venue changed") == 1
    project = await rig.store.get_project(USER, SLUG)
    assert project.session.generation == 1 and project.pending_fold_id is None
    assert len(rig.archive_paths()) == 1 and rig.archive_paths()[0].endswith("/0.md")


async def test_a_ceiling_fold_delivered_twice_folds_once():
    rv = Rendezvous()
    rig = FoldRig(rv)
    world = RedeliveryWorld(project_fold=rig.build)
    await rig.seed()

    answers = await _gathered(world, rv, (_payload(FoldTrigger.CEILING), "fold-1"),
                              (_payload(FoldTrigger.CEILING), "fold-2"))

    require(rv.met and not rv.stalled, "both deliveries were past their call before either stored its output")
    require(not any(isinstance(a, BaseException) for a in answers), f"no delivery raised: {answers}")
    statuses = [a[0]["status"] for a in answers]
    assert statuses.count("folded") == 1 and len(statuses) == 2 and set(statuses) <= {"folded", "done", "stale"}
    assert {p: rig.fold_writes(p) for p in (STATE, REVIEW, LOG)} == {STATE: 1, REVIEW: 1, LOG: 1}
    assert (await rig.store.get_project(USER, SLUG)).session.generation == 1


async def test_an_owner_turn_stored_during_the_fold_stays_in_the_next_generation():
    rv = Rendezvous(parties=1)
    rig = FoldRig(rv)
    world = RedeliveryWorld(project_fold=rig.build)
    await rig.seed()
    rig.during_call.append(lambda: rig.owner_turn(3))

    [answer] = await _gathered(world, rv, (_payload(FoldTrigger.CEILING), "fold-1"))

    require(not isinstance(answer, BaseException), f"the delivery did not raise: {answer}")
    assert answer[0]["status"] == "folded"
    project = await rig.store.get_project(USER, SLUG)
    assert project.session.generation == 1 and project.session.active_from_seq == 3
    assert project.session.current_seqs() == [3]
    assert [t.seq for t in await rig.store.load_turns(USER, SLUG, [1, 2, 3])] == [3]
    [path] = rig.archive_paths()           # the runner keeps production's clock: the month folder is today's
    archive = rig.workspace.live_text(USER, path) or ""
    assert "Owner message 2" in archive and "Owner message 3" not in archive
