"""The plan checker's calls (COACHING_PLATFORM_RFC §5.3.6): what the `coaching_plan_check` runner needs from outside the
kernel, built here because only composition may import both `agents/` and the kernel (RFC §7.1). One
`CoachingPlanCheckerAgent` per check from the user's cached context (`UserAgentFactory.build_coaching_plan_checker_agent`),
given the kernel's reader of an answer and its schema, then `process(check_message(...))`; and the text a plan was made
by, the body of the step's skill as the user's runs see it. The prompt log is flushed before a check's result goes back:
the task answers `/worker` soon after, and Cloud Run throttles the CPU then (repo trap)."""
from typing import Any, Optional, Tuple

from ..agents.coaching_plan_checker_agent import check_message
from ..domain.agent import AgentResponse, AgentStatus
from ..domain.coaching.check_run import CheckFinding
from ..domain.coaching.checker_answer import RESPONSE_SCHEMA, read_checker_answer
from ..domain.project import ProjectExecutionSetting
from ..ports.prompt_content_store import PromptContentStore
from ..services.coaching.plan_check_task import CheckerUnavailable, PlanChecker, ReadText, RunChecker
from ..services.skill_file_resolver import SkillFileResolver
from ..utils.logger import logger


def build_plan_checker(factory: Any, skills: Optional[SkillFileResolver],
                       prompt_log: Optional[PromptContentStore] = None) -> PlanChecker:
    """The runner's calls over the graph's agent factory, its skill reader (None: no text can be read) and its prompt
    log (None: nothing is logged, nothing to flush)."""
    return PlanChecker(run_checker=make_run_checker(factory, prompt_log), read_text=make_read_text(skills))


def make_run_checker(factory: Any, prompt_log: Optional[PromptContentStore] = None) -> RunChecker:
    """The checker's call: a failed response raises `CheckerUnavailable` with its error; a build failure raises."""

    async def run_checker(user_id: str, account_id: str, slug: str, setting: ProjectExecutionSetting,
                          text: str, project_type: str = "") -> Tuple[CheckFinding, ...]:
        agent = await factory.build_coaching_plan_checker_agent(user_id, read_checker_answer, dict(RESPONSE_SCHEMA))
        try:
            response: AgentResponse = await agent.process(check_message(
                user_id, account_id, slug, setting, text, project_type))
        finally:
            await _flush(prompt_log)
        if response.status is not AgentStatus.SUCCESS:
            raise CheckerUnavailable(str(response.error))
        found: Tuple[CheckFinding, ...] = response.result
        return found

    return run_checker


async def _flush(prompt_log: Optional[PromptContentStore]) -> None:
    """A log that cannot be written never costs the check its result."""
    if prompt_log is None:
        return
    try:
        await prompt_log.flush()
    except Exception:
        logger.warning("[CoachingPlanCheck] prompt content flush failed", exc_info=True)


def make_read_text(skills: Optional[SkillFileResolver]) -> ReadText:
    async def read_text(user_id: str, skill: str) -> str:
        found = await skills.read_skill(user_id, skill) if skills is not None else None
        if found is None:
            raise LookupError(f"no skill {skill}")
        return found[0].body

    return read_text
