"""The plan checker's calls (COACHING_PLATFORM_RFC §5.3.6): what the `coaching_plan_check` runner needs from outside the
kernel, built here because only composition may import both `agents/` and the kernel (RFC §7.1). One
`CoachingPlanCheckerAgent` per check from the user's cached context (`UserAgentFactory.build_coaching_plan_checker_agent`),
given the kernel's reader of an answer and its schema, then `process(check_message(...))`; and the text a plan was made
by, the body of the step's skill as the user's runs see it. The prompt log is flushed before a check's result goes back:
the task answers `/worker` soon after, and Cloud Run throttles the CPU then (repo trap).

The talk reader's call is built here the same way (`make_run_talk_reader`): one `CoachingTalkReaderAgent` per call,
`process(talk_message(...))`, the log flushed before the answer or the failure goes back. So is the call reader's
(`build_call_reader`): one `CoachingCallReaderAgent` per call, given Learning's instruction for it, its schema and its reader
of an answer, which has to know how many answers the talk has. The bricks of a call are read by the same agent
(`build_call_bricks_reader`), with an instruction of their own and the talk reader's shape of an answer. Both run on what the
type's policy answers for the reading of a call (`policy_of`; `in_a_hurry` is the first try), the project's own setting unless
it names another."""
from functools import partial
from typing import Any, Awaitable, Callable, Dict, Mapping, Optional, Sequence, Tuple

from ..agents.coaching_call_reader_agent import CallReading, call_message
from ..agents.coaching_plan_checker_agent import check_message
from ..agents.coaching_talk_reader_agent import RESPONSE_SCHEMA as BRICKS_SCHEMA
from ..agents.coaching_talk_reader_agent import read_talk_answer, talk_message
from ..domain.agent import AgentResponse, AgentStatus
from ..domain.coaching.check_run import CheckFinding
from ..domain.coaching.checker_answer import RESPONSE_SCHEMA, read_checker_answer
from ..domain.coaching.extension.fold import TalkRequest
from ..domain.coaching_types.learning.call_brick_texts import call_brick_instruction
from ..domain.coaching_types.learning.call_marks import Mark, read_marks
from ..domain.coaching_types.learning.call_reading_texts import RESPONSE_SCHEMA as CALL_READING_SCHEMA
from ..domain.coaching_types.learning.call_reading_texts import call_reading_instruction
from ..domain.exceptions import TalkReaderUnavailable
from ..domain.project import Project, ProjectExecutionSetting
from ..domain.project_policy import BackgroundWork, PolicyOf, default_policy
from ..ports.prompt_content_store import PromptContentStore
from ..services.coaching.plan_check_task import CheckerUnavailable, PlanChecker, ReadText, RunChecker
from ..services.coaching.talk_read_task import AskModel
from ..services.coaching_types.learning.call_bricks import AskBricks
from ..services.coaching_types.learning.call_read_task import AskMarks
from ..services.coaching_types.learning.fold_writes import READER_BRICKS, READER_LANGUAGE, READER_NOTE
from ..services.skill_file_resolver import SkillFileResolver
from ..utils.logger import logger

# (user_id, account_id, slug, setting, language, bricks, talk, project_type) -> {"bricks": [...]}
RunTalkReader = Callable[..., Awaitable[Dict[str, Any]]]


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


def make_run_talk_reader(factory: Any, prompt_log: Optional[PromptContentStore] = None) -> RunTalkReader:
    """The reader's call: a failed response raises `TalkReaderUnavailable` with its error; a build failure raises."""

    async def run_talk_reader(user_id: str, account_id: str, slug: str, setting: ProjectExecutionSetting,
                              language: str, bricks: Sequence[str], talk: str,
                              project_type: str = "", note: str = "") -> Dict[str, Any]:
        agent = await factory.build_coaching_talk_reader_agent(user_id)
        try:
            response: AgentResponse = await agent.process(talk_message(
                user_id, account_id, slug, setting, language, bricks, talk, project_type, note))
        finally:
            await _flush(prompt_log, "CoachingTalkRead")
        if response.status is not AgentStatus.SUCCESS:
            raise TalkReaderUnavailable(str(response.error))
        answer: Dict[str, Any] = response.result
        return answer

    return run_talk_reader


def build_talk_reader(factory: Any, prompt_log: Optional[PromptContentStore] = None) -> AskModel:
    """The reading task's way to that call: the request's text is the talk, and what the type gave beside it is named as the
    reader names it."""
    run = make_run_talk_reader(factory, prompt_log)

    async def ask(user_id: str, account_id: str, project: Project, request: TalkRequest) -> Mapping[str, Any]:
        return await run(user_id, account_id, project.slug, project.execution, request.given[READER_LANGUAGE],
                         request.given[READER_BRICKS], request.text, project.template, request.given.get(READER_NOTE, ""))

    return ask


def build_call_reader(factory: Any, prompt_log: Optional[PromptContentStore] = None,
                      policy_of: PolicyOf = default_policy) -> AskMarks:
    """The reading of one call with the voice partner (`_call_read`)."""

    async def ask(account_id: str, project: Project, talk: str, language: str, count: int,
                  in_a_hurry: bool) -> Tuple[Mark, ...]:
        marks: Tuple[Mark, ...] = await _call_read(factory, prompt_log, policy_of, account_id, project, talk, CallReading(
            call_reading_instruction(language), partial(read_marks, count=count), CALL_READING_SCHEMA, in_a_hurry))
        return marks

    return ask


def build_call_bricks_reader(factory: Any, prompt_log: Optional[PromptContentStore] = None,
                             policy_of: PolicyOf = default_policy) -> AskBricks:
    """One request of a call of the intake for its bricks (`_call_read`)."""

    async def ask(account_id: str, project: Project, text: str, language: str, in_a_hurry: bool) -> Mapping[str, Any]:
        answer: Mapping[str, Any] = await _call_read(factory, prompt_log, policy_of, account_id, project, text, CallReading(
            call_brick_instruction(language), read_talk_answer, BRICKS_SCHEMA, in_a_hurry))
        return answer

    return ask


async def _call_read(factory: Any, prompt_log: Optional[PromptContentStore], policy_of: PolicyOf, account_id: str,
                     project: Project, text: str, reading: CallReading) -> Any:
    """What the reading's own reader of an answer returned: a failed response raises `TalkReaderUnavailable` with its error; a
    build failure raises."""
    setting = policy_of(project.template).execution(BackgroundWork.CALL_READING, reading.in_a_hurry, project.execution)
    agent = await factory.build_coaching_call_reader_agent(project.user_id, reading)
    try:
        response: AgentResponse = await agent.process(call_message(
            project.user_id, account_id, project.slug, setting, text, project.template))
    finally:
        await _flush(prompt_log, "CoachingCallRead")
    if response.status is not AgentStatus.SUCCESS:
        raise TalkReaderUnavailable(str(response.error))
    return response.result


async def _flush(prompt_log: Optional[PromptContentStore], tag: str = "CoachingPlanCheck") -> None:
    """A log that cannot be written never costs the call its result."""
    if prompt_log is None:
        return
    try:
        await prompt_log.flush()
    except Exception:
        logger.warning("[%s] prompt content flush failed", tag, exc_info=True)


def make_read_text(skills: Optional[SkillFileResolver]) -> ReadText:
    async def read_text(user_id: str, skill: str) -> str:
        found = await skills.read_skill(user_id, skill) if skills is not None else None
        if found is None:
            raise LookupError(f"no skill {skill}")
        return found[0].body

    return read_text
