"""The `project_fold` worker task's parts (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5): the file helper and the fold
call; `build_worker_tasks` builds the runner from them. Composition builds the call because only it may import `agents/`: one `ProjectFoldAgent` per fold from the
user's cached context (`UserAgentFactory.build_project_fold_agent`), then `process(fold_message(...))`."""
from dataclasses import dataclass
from typing import Any, Callable, FrozenSet, Mapping, Optional, Sequence

from ..agents.project_fold_agent import fold_message, pass_message
from ..domain.agent import AgentResponse, AgentStatus
from ..domain.coaching_hooks import (AfterCutHook, FoldRecordsHook, FoldWritesHook, no_after_cut, no_fold_records,
                                     no_fold_writes)
from ..domain.project_fold_pass import FoldPass, PassCall
from ..domain.project_fold_request import FoldAnswerCheck
from ..domain.project_packages import ProjectPackages
from ..domain.project_template import TemplateError
from ..infrastructure.agent_config import PROJECT_FOLD
from ..infrastructure.project_flags import fold_type_writes_enabled
from ..ports.project_store_port import ProjectStorePort
from ..ports.prompt_content_store import PromptContentStore
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.coaching.talk_archive import ArchiveText
from ..services.project_fold_files import ProjectFoldFiles
from ..services.project_fold_passes import AskPass, ProjectFoldPasses
from ..services.project_fold_task import FoldAgentUnavailable, FoldSideServices, RunFold
from ..services.project_awaiting_answers_service import ProjectAwaitingAnswersService
from ..services.project_text_service import ProjectTextService
from ..services.workspace_service import WorkspaceService
from .coaching_checker_setup import flush_prompt_log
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


def make_ask_pass(factory: Any, projects: Projects, prompt_log: Optional[PromptContentStore] = None) -> AskPass:
    """One request of a pass: an agent of its own, since the requests of a pass run side by side. A response that failed raises
    with its error. The prompt log is flushed either way: the task answers `/worker` soon after, and Cloud Run throttles the CPU then."""

    async def ask(user_id: str, account_id: Optional[str], slug: str, seqs: Sequence[int], call: PassCall) -> Mapping[str, Any]:
        agent = await factory.build_project_fold_agent(user_id, projects.sessions)
        try:
            response: AgentResponse = await agent.process(pass_message(user_id, account_id, slug, seqs, call))
        finally:
            await flush_prompt_log(prompt_log, "ProjectFoldPass")
        if response.status is not AgentStatus.SUCCESS:
            raise RuntimeError(str(response.error))
        answer: Mapping[str, Any] = response.result
        return answer

    return ask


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
                                                  # its passes, and who is told of the cut (hook 10)


def build_project_fold(*, projects: Projects, workspace: WorkspaceService, workspace_store: WorkspaceStorePort,
                       factory: Any, texts: Optional[ProjectTextService] = None,
                       awaiting_answers: Optional[ProjectAwaitingAnswersService] = None,
                       records: FoldRecordsHook = no_fold_records,
                       handoff_anew: FrozenSet[str] = frozenset(),
                       writes: FoldWritesHook = no_fold_writes, writes_at_fold: FrozenSet[str] = frozenset(),
                       passes: Optional[Callable[[ArchiveText], Sequence[FoldPass]]] = None,
                       after_cut: AfterCutHook = no_after_cut,
                       prompt_log: Optional[PromptContentStore] = None) -> ProjectFold:
    """The fold runner's own parts over the graph's project store, the workspace and the agent factory. `passes`: all that
    a folded session can be read for, over the archives of the folds before; which of them a project has is its type's policy.
    TemplateError (startup refused) for a policy that names another."""
    files = ProjectFoldFiles(workspace, workspace_store)
    also = tuple(passes(archive_text(files))) if passes is not None else ()
    _check_policies(projects.packages, [one.name for one in also])
    return ProjectFold(store=projects.store, files=files,
                       packages=projects.packages, run_fold=make_run_fold(factory, projects),
                       agent_budget_s=PROJECT_FOLD.timeout_ms / 1000, side=FoldSideServices(
                           texts=texts, awaiting_answers=awaiting_answers, records=records, handoff_anew=handoff_anew,
                           hints_stay=projects.sessions.hints_stay, writes=writes, writes_at_fold=writes_at_fold,
                           writes_on=fold_type_writes_enabled, after_cut=after_cut,
                           passes=ProjectFoldPasses(projects.store, also, make_ask_pass(factory, projects, prompt_log),
                                                    PROJECT_FOLD.call_timeout_s, projects.packages.policy)
                           if also else None))


def _check_policies(packages: ProjectPackages, had: Sequence[str]) -> None:
    for project_type in packages.types:
        for name in packages.policy(project_type).gardener.passes:
            if name not in had:
                raise TemplateError(f"types/{project_type.value}: policy.gardener.passes: the fold has no pass {name!r}; "
                                    f"it has: {', '.join(had) or 'none'}")


def archive_text(files: ProjectFoldFiles) -> ArchiveText:
    """An archive's text by its workspace path (None: there is none), for the day's words an earlier fold took out of the session."""

    async def read(user_id: str, path: str) -> Optional[str]:
        found = await files.live(user_id, path)
        return found[0] if found is not None else None

    return read
