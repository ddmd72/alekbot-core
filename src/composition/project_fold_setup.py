"""The `project_fold` worker task (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5): the runner with its file helper and the
fold call. Composition builds the call because only it may import `agents/`: one `ProjectFoldAgent` per fold from the
user's cached context (`UserAgentFactory.build_project_fold_agent`), then `process(fold_message(...))`."""
from typing import Any, Mapping, Optional, Sequence

from ..agents.project_fold_agent import fold_message
from ..domain.agent import AgentResponse
from ..domain.worker_task import WorkerTask
from ..infrastructure.agent_config import PROJECT_FOLD
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.project_fold_files import ProjectFoldFiles
from ..services.project_fold_task import FoldAgentUnavailable, ProjectFoldTask, RunFold
from ..services.user_notification_service import UserNotificationService
from ..services.workspace_service import WorkspaceService
from .project_setup import Projects


def make_run_fold(factory: Any, projects: Projects) -> RunFold:
    """The fold call: build the user's fold agent (FoldAgentUnavailable when it cannot be built), then one
    `process`."""

    async def run_fold(user_id: str, account_id: Optional[str], slug: str, seqs: Sequence[int],
                       blocks: Mapping[str, str], live_state: Optional[str]) -> AgentResponse:
        try:
            agent = await factory.build_project_fold_agent(user_id, projects.sessions)
        except Exception as e:
            raise FoldAgentUnavailable(f"{type(e).__name__}: {e}") from e
        response: AgentResponse = await agent.process(
            fold_message(user_id, account_id, slug, seqs, blocks=blocks, live_state=live_state))
        return response

    return run_fold


def build_project_fold_task(*, projects: Projects, workspace: WorkspaceService, workspace_store: WorkspaceStorePort,
                            factory: Any, user_repo: UserRepository,
                            notifications: UserNotificationService) -> WorkerTask:
    """The fold runner over the graph's project store, the workspace and the agent factory."""
    return ProjectFoldTask(
        store=projects.store, files=ProjectFoldFiles(workspace, workspace_store), packages=projects.packages,
        run_fold=make_run_fold(factory, projects), user_repo=user_repo, notifications=notifications,
        agent_budget_s=PROJECT_FOLD.timeout_ms / 1000)
