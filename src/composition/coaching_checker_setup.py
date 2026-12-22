"""The plan checker's calls (COACHING_PLATFORM_RFC §5.3.6): what the `coaching_plan_check` runner needs from outside the
kernel, built here because only composition may import both `agents/` and the kernel (RFC §7.1). One
`CoachingPlanCheckerAgent` per check from the user's cached context (`UserAgentFactory.build_coaching_plan_checker_agent`),
given the kernel's reader of an answer and its schema, then `process(check_message(...))`; and the text a plan was made
by, the body of the step's skill as the user's runs see it."""
from typing import Any, Optional, Tuple

from ..agents.coaching_plan_checker_agent import check_message
from ..domain.agent import AgentResponse, AgentStatus
from ..domain.coaching.check_run import CheckFinding
from ..domain.coaching.checker_answer import RESPONSE_SCHEMA, read_checker_answer
from ..domain.project import ProjectExecutionSetting
from ..services.coaching.plan_check_task import CheckerUnavailable, PlanChecker, ReadText, RunChecker
from ..services.skill_file_resolver import SkillFileResolver


def build_plan_checker(factory: Any, skills: Optional[SkillFileResolver]) -> PlanChecker:
    """The runner's calls over the graph's agent factory and its skill reader (None: no text can be read)."""
    return PlanChecker(run_checker=make_run_checker(factory), read_text=make_read_text(skills))


def make_run_checker(factory: Any) -> RunChecker:
    """The checker's call: a failed response raises `CheckerUnavailable` with its error; a build failure raises."""

    async def run_checker(user_id: str, account_id: str, slug: str, setting: ProjectExecutionSetting,
                          text: str) -> Tuple[CheckFinding, ...]:
        agent = await factory.build_coaching_plan_checker_agent(user_id, read_checker_answer, dict(RESPONSE_SCHEMA))
        response: AgentResponse = await agent.process(check_message(user_id, account_id, slug, setting, text))
        if response.status is not AgentStatus.SUCCESS:
            raise CheckerUnavailable(str(response.error))
        found: Tuple[CheckFinding, ...] = response.result
        return found

    return run_checker


def make_read_text(skills: Optional[SkillFileResolver]) -> ReadText:
    async def read_text(user_id: str, skill: str) -> str:
        found = await skills.read_skill(user_id, skill) if skills is not None else None
        if found is None:
            raise LookupError(f"no skill {skill}")
        return found[0].body

    return read_text
