"""
CoachingPlanCheckerAgent — the one model call of a coaching programme's plan check
(docs/10_rfcs/COACHING_PLATFORM_RFC.md §5.3.6, §13 P15).

Public interface:
    AGENT_TYPE = "coaching_plan_checker"
    CoachingPlanCheckerAgent(config, execution_context, prompt_builder, resolver, user_config, read_answer,
                             response_schema)
        .process(check_message(...)) -> AgentResponse      # success: result is what `read_answer` returned
    check_message(user_id, account_id, slug, setting, text, project_type) -> AgentMessage
    create_coaching_plan_checker_agent(...) -> CoachingPlanCheckerAgent

In: the text code assembled for this check (the plan and what it is held against), one user message; no history, tools,
memory, biography or notes, so the check cannot lean on the coach's own reasoning. The system part is the agent's
Firestore prompt (`COGNITIVE_PROCESS_…` and `OUTPUT_FORMAT_COACHING_PLAN_CHECKER`); a prompt that cannot be assembled
whole fails the check, and no inline text exists. Out: one JSON object, read by `read_answer`.

**The call** is `CoachingOneCall`'s (`infrastructure/coaching_one_call.py`): the execution setting of the message (the
check task's: `BACKGROUND_EXECUTION` on a first delivery, the project's own on a redelivery; owner's decision of
2026-12-29, decisions/course_call_review_on_openai.md), no other model, the cost recorded as the project's `plan_check`,
an answer that cannot be read asked for again.

`read_answer` and `response_schema` are given at construction because this package imports nothing of the coaching
kernel but the host hooks (RFC §7.1). Never routed: no intent, no manifest entry, not registered with the coordinator;
`UserAgentFactory.build_coaching_plan_checker_agent` builds one per check.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict, Mapping, Optional, Tuple

from ..domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse
from ..domain.project import ProjectExecutionSetting
from ..domain.project_spend import ProjectBillingTag, ProjectSpendKind
from ..infrastructure.agent_config import COACHING_PLAN_CHECKER
from ..infrastructure.coaching_one_call import CoachingOneCall, OneCallFailure, project_billing_tag
from ..ports.llm_port import AgentExecutionContext
from ..ports.prompt_builder_port import PromptBuilderPort
from .base_agent import BaseAgent

if TYPE_CHECKING:
    from ..domain.config_resolution import EffectiveConfig
    from ..infrastructure.task_execution_resolver import TaskExecutionResolver

AGENT_TYPE = "coaching_plan_checker"
CHECK_PROMPT_UNAVAILABLE = "CHECK_PROMPT_UNAVAILABLE"
CHECK_INVALID_OUTPUT = "CHECK_INVALID_OUTPUT"
ReadAnswer = Callable[[Any], Tuple[Any, ...]]


class CoachingPlanCheckerAgent(BaseAgent):
    """The check's call; see the module docstring."""

    def __init__(self, config: AgentConfig, execution_context: AgentExecutionContext,
                 prompt_builder: PromptBuilderPort, resolver: "TaskExecutionResolver",
                 user_config: "EffectiveConfig",
                 read_answer: ReadAnswer, response_schema: Mapping[str, Any]) -> None:
        super().__init__(config)
        self._call = CoachingOneCall(
            prompt_builder=prompt_builder, resolver=resolver, user_config=user_config, prompt_agent_type=AGENT_TYPE,
            log_name="CoachingPlanChecker", prompt_unavailable=CHECK_PROMPT_UNAVAILABLE,
            invalid_output=CHECK_INVALID_OUTPUT,
            max_tokens=COACHING_PLAN_CHECKER.max_tokens, call_timeout_s=COACHING_PLAN_CHECKER.call_timeout_s,
            max_parse_retries=COACHING_PLAN_CHECKER.max_parse_retries, read_answer=read_answer,
            response_schema=response_schema)
        self._set_execution_context(execution_context)   # breaker accounting

    async def can_handle(self, message: AgentMessage) -> bool:
        return bool(message.payload.get("text")) and bool(message.context.get("user_id"))

    async def execute(self, message: AgentMessage) -> AgentResponse:
        """One check. A prompt or an answer that cannot be used returns a failure whose error starts with a
        `CHECK_*` code; a provider error propagates to `process()`."""
        slug = str(message.payload.get("slug"))
        self._on_agent_start(f"plan check {slug}")
        try:
            found, tokens = await self._call.ask(
                self._call_llm, slug, message.payload["setting"], message.payload["project_type"],
                str(message.payload["text"]))
        except OneCallFailure as e:
            self._on_agent_error(e)
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error=str(e))
        self._on_agent_success(len(found), tokens)
        return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result=found,
                                     metadata={"tokens": tokens})

    def _project_billing_tag(self, message: AgentMessage) -> Optional[ProjectBillingTag]:
        return project_billing_tag(message, ProjectSpendKind.PLAN_CHECK)

    async def _instruction(self) -> str:
        return await self._call.instruction()


def check_message(user_id: str, account_id: str, slug: str, setting: ProjectExecutionSetting,
                  text: str, project_type: Optional[str] = None) -> AgentMessage:
    """The message the check task sends: the project, the execution setting of this delivery, the type, the input. The
    queue retries the whole task, so the call makes no transient retry of its own."""
    return AgentMessage.create(
        sender="coaching_plan_check_task", recipient=f"{AGENT_TYPE}_agent_{user_id}", intent=AgentIntent.QUERY,
        payload={"slug": slug, "setting": setting, "project_type": project_type, "text": text},
        context={"user_id": user_id, "account_id": account_id, "suppress_transient_retry": True})


def create_coaching_plan_checker_agent(*, user_id: str, execution_context: AgentExecutionContext,
                                       prompt_builder: PromptBuilderPort, resolver: "TaskExecutionResolver",
                                       user_config: "EffectiveConfig", read_answer: ReadAnswer,
                                       response_schema: Dict[str, Any]) -> CoachingPlanCheckerAgent:
    """A checker for one user's check, billed under its own id."""
    config = AgentConfig(
        agent_id=f"{AGENT_TYPE}_agent_{user_id}", agent_type=AGENT_TYPE, llm_model=execution_context.model_name,
        timeout_ms=COACHING_PLAN_CHECKER.timeout_ms, capabilities=["coaching_plan_check"],
        metadata={"description": "The independent check of a coaching plan", "user_id": user_id})
    return CoachingPlanCheckerAgent(config=config, execution_context=execution_context, prompt_builder=prompt_builder,
                                    resolver=resolver, user_config=user_config, read_answer=read_answer,
                                    response_schema=response_schema)
