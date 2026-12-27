"""The `project_fold` worker task's parts (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5): the file helper and the fold
call; `build_worker_tasks` builds the runner from them. Composition builds the call because only it may import `agents/`: one `ProjectFoldAgent` per fold from the
user's cached context (`UserAgentFactory.build_project_fold_agent`), then `process(fold_message(...))`."""
from dataclasses import dataclass
from typing import Any, FrozenSet, Mapping, Optional, Sequence

from ..agents.project_fold_agent import fold_message
from ..domain.agent import AgentResponse
from ..domain.coaching_hooks import (FoldRecordsHook, FoldWritesHook, TalkLeavesHook, no_fold_records, no_fold_writes,
                                     no_talk_leaves)
from ..domain.project_fold_request import FoldAnswerCheck
from ..domain.project_packages import ProjectPackages
from ..infrastructure.agent_config import PROJECT_FOLD
from ..infrastructure.project_flags import fold_type_writes_enabled
from ..ports.project_store_port import ProjectStorePort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.coaching.talk_archive import ArchiveText
from ..services.project_fold_files import ProjectFoldFiles
from ..services.project_fold_task import FoldAgentUnavailable, FoldSideServices, RunFold
from ..services.project_awaiting_answers_service import ProjectAwaitingAnswersService
from ..services.project_text_service import ProjectTextService
from ..services.workspace_service import WorkspaceService
from .project_setup import Projects


def make_run_fold(factory: Any, projects: Projects) -> RunFold:
    """The fold call: build the user's fold agent with the task's checks (FoldAgentUnavailable when it cannot be
    built), then one `process` (one call, or more when a rejected answer is asked for again)."""

    async def run_fold(user_id: str, account_id: Optional[str], slug: str, seqs: Sequence[int],
                       blocks: Mapping[str, str], live_state: Optional[str],
                       check: Optional[FoldAnswerCheck] = None) -> AgentResponse:
        try:
            agent = await factory.build_project_fold_agent(user_id, projects.sessions, check=check)
        except Exception as e:
            raise FoldAgentUnavailable(f"{type(e).__name__}: {e}") from e
        response: AgentResponse = await agent.process(
            fold_message(user_id, account_id, slug, seqs, blocks=blocks, live_state=live_state))
        return response

    return run_fold


@dataclass(frozen=True)
class ProjectFold:
    """What the `project_fold` runner needs beyond the worker's shared services; `build_worker_tasks` builds the
    `ProjectFoldTask` from it with the user repository and the notification service."""
    store: ProjectStorePort
    files: ProjectFoldFiles
    packages: ProjectPackages
    run_fold: RunFold
    agent_budget_s: float
    side: FoldSideServices = FoldSideServices()   # the texts it drafts, the open entries it settles, the type's records it
                                                  # is given (hook 8) and may write to (hook 9), the hints it deletes,
                                                  # who may keep the folded turns (hook 10)


def build_project_fold(*, projects: Projects, workspace: WorkspaceService, workspace_store: WorkspaceStorePort,
                       factory: Any, texts: Optional[ProjectTextService] = None,
                       awaiting_answers: Optional[ProjectAwaitingAnswersService] = None,
                       records: FoldRecordsHook = no_fold_records,
                       handoff_anew: FrozenSet[str] = frozenset(),
                       writes: FoldWritesHook = no_fold_writes, writes_at_fold: FrozenSet[str] = frozenset(),
                       talk_leaves: TalkLeavesHook = no_talk_leaves) -> ProjectFold:
    """The fold runner's own parts over the graph's project store, the workspace and the agent factory."""
    return ProjectFold(store=projects.store, files=ProjectFoldFiles(workspace, workspace_store),
                       packages=projects.packages, run_fold=make_run_fold(factory, projects),
                       agent_budget_s=PROJECT_FOLD.timeout_ms / 1000, side=FoldSideServices(
                           texts=texts, awaiting_answers=awaiting_answers, records=records, handoff_anew=handoff_anew,
                           hints_stay=projects.sessions.hints_stay, writes=writes, writes_at_fold=writes_at_fold,
                           writes_on=fold_type_writes_enabled, talk_leaves=talk_leaves))


def archive_text(files: ProjectFoldFiles) -> ArchiveText:
    """An archive's text by its workspace path (None: there is none), for a talk that is read after its fold."""

    async def read(user_id: str, path: str) -> Optional[str]:
        found = await files.live(user_id, path)
        return found[0] if found is not None else None

    return read
