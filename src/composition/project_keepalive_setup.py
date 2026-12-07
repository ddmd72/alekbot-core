"""The `project_keepalive` worker task's parts (docs/04_solution_strategy/decisions/project_cache_keepalive.md): the
ping call, the scheduler and the long-turn registry; `build_worker_tasks` builds the runner from them with the user
repository. Composition builds the call because only it may import `agents/`: one `ProjectKeepaliveAgent` per ping from
the user's cached context (`UserAgentFactory.build_project_keepalive_agent`), then `process(keepalive_message(...))`."""
from dataclasses import dataclass
from typing import Any, Optional

from ..agents.project_keepalive_agent import keepalive_message
from ..domain.agent import AgentResponse
from ..ports.long_turn_registry import LongTurnRegistry
from ..ports.project_store_port import ProjectStorePort
from ..services.project_keepalive_scheduler import ProjectKeepaliveScheduler
from ..services.project_keepalive_task import RunPing
from .project_setup import Projects


def make_run_ping(factory: Any, projects: Projects) -> RunPing:
    """The ping call: build the user's keep-alive agent, then one `process`. A build failure (the user turned inactive
    between the task's check and the build) raises; the tawaiting-answers lists it as a failed ping."""

    async def run_ping(user_id: str, account_id: str, slug: str, seq: int, generation: int) -> AgentResponse:
        agent = await factory.build_project_keepalive_agent(user_id, projects.sessions)
        response: AgentResponse = await agent.process(keepalive_message(user_id, account_id, slug, seq, generation))
        return response

    return run_ping


@dataclass(frozen=True)
class ProjectKeepalive:
    """What the `project_keepalive` runner needs beyond the worker's user repository."""
    store: ProjectStorePort
    long_turns: LongTurnRegistry
    scheduler: ProjectKeepaliveScheduler
    run_ping: RunPing


def build_project_keepalive(*, projects: Projects, factory: Any) -> Optional[ProjectKeepalive]:
    """The runner's parts over the graph's project store, its keep-alive scheduler and the factory's long-turn
    registry; None without either (no task queue, or no registry): the task then answers 501."""
    long_turns: Optional[LongTurnRegistry] = getattr(factory, "long_turn_registry", None)
    if projects.keepalive_scheduler is None or long_turns is None:
        return None
    return ProjectKeepalive(store=projects.store, long_turns=long_turns, scheduler=projects.keepalive_scheduler,
                            run_ping=make_run_ping(factory, projects))
