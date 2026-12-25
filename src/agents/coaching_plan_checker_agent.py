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

**The model** is the project's own execution setting (owner's decision of 2026-12-22: checking a plan is responsible and
rare, so it runs on the model and the thinking level the project runs on). `setting` comes with each message, read
fresh by the task, and is resolved with the project's type by `project_execution_override`, the function Smart's project
turn resolves it with, so the two cannot drift; a setting with no thinking effort means the user's own default for Smart, as in the turn. No
other model serves a check, neither another provider's nor a sibling the adapter would step to
(`LLMRequest.no_model_fallback`): it would not be the one the owner chose. The one step a check takes is the turn's
own: a type's model the provider does not know gives way to the setting's tier (`BaseAgent._call_llm`). An unavailable model fails the call, and the
task retries it.

**The cost** is the project's own (PROJECT_CHANNELS_RFC S6), of the kind `plan_check`.

**Retries** (the output-format standard): an answer `read_answer` refuses (`ValueError`: not JSON, or not the shape) is
asked for again in the same request, up to `MAX_PARSE_RETRIES` times, with the answer and what was wrong with it. An
answer cut at the output limit or stopped by the provider's filter fails at once. Every message is request-local:
nothing reads this input again, so none of it is written to the provider's cache.

`read_answer` and `response_schema` are given at construction because this package imports nothing of the coaching
kernel but the host hooks (RFC §7.1). Never routed: no intent, no manifest entry, not registered with the coordinator;
`UserAgentFactory.build_coaching_plan_checker_agent` builds one per check.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Optional, Tuple

from ..domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse
from ..domain.llm import PROMPT_CACHE_BOUNDARY, FinishReason, LLMRequest, Message, MessagePart
from ..domain.project import ProjectExecutionSetting, is_valid_slug
from ..domain.project_spend import ProjectBillingTag, ProjectSpendKind
from ..infrastructure.agent_config import COACHING_PLAN_CHECKER
from ..infrastructure.task_execution_resolver import project_execution_override
from ..ports.llm_port import AgentExecutionContext
from ..ports.prompt_builder_port import PromptBuilderPort
from ..utils.logger import logger
from .base_agent import BaseAgent

if TYPE_CHECKING:
    from ..domain.config_resolution import EffectiveConfig
    from ..infrastructure.task_execution_resolver import TaskExecutionResolver

AGENT_TYPE = "coaching_plan_checker"
CHECK_PROMPT_UNAVAILABLE = "CHECK_PROMPT_UNAVAILABLE"
CHECK_INVALID_OUTPUT = "CHECK_INVALID_OUTPUT"
# A token missing from Firestore assembles silently without its section, so the agent checks both.
_REQUIRED_SECTIONS = ("cognitive_process {", "output_format {")
_CORRECTION = ("Your previous answer could not be read: {error}. Answer again with only the JSON object the output "
               "format describes.")
ReadAnswer = Callable[[Any], Tuple[Any, ...]]


class _CheckFailure(Exception):
    """A check with no answer to give: becomes the failed response's error (a `CHECK_*` code first)."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")


class CoachingPlanCheckerAgent(BaseAgent):
    """The check's call; see the module docstring."""

    MAX_TOKENS = COACHING_PLAN_CHECKER.max_tokens
    CALL_TIMEOUT_S = COACHING_PLAN_CHECKER.call_timeout_s
    MAX_PARSE_RETRIES = COACHING_PLAN_CHECKER.max_parse_retries

    def __init__(self, config: AgentConfig, execution_context: AgentExecutionContext,
                 prompt_builder: PromptBuilderPort, resolver: "TaskExecutionResolver", user_config: "EffectiveConfig",
                 read_answer: ReadAnswer, response_schema: Mapping[str, Any]) -> None:
        super().__init__(config)
        self._prompt_builder = prompt_builder
        self._resolver = resolver
        self._user_config = user_config
        self._read_answer = read_answer
        self._response_schema = dict(response_schema)
        self._set_execution_context(execution_context)   # breaker accounting

    async def can_handle(self, message: AgentMessage) -> bool:
        return bool(message.payload.get("text")) and bool(message.context.get("user_id"))

    async def execute(self, message: AgentMessage) -> AgentResponse:
        """One check. A prompt or an answer that cannot be used returns a failure whose error starts with a `CHECK_*`
        code; a provider error propagates to `process()`."""
        slug = str(message.payload.get("slug"))
        self._on_agent_start(f"plan check {slug}")
        try:
            found, tokens = await self._check(
                slug, message.payload["setting"], message.payload["project_type"], str(message.payload["text"]))
        except _CheckFailure as e:
            self._on_agent_error(e)
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error=str(e))
        self._on_agent_success(len(found), tokens)
        return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result=found,
                                     metadata={"tokens": tokens})

    def _project_billing_tag(self, message: AgentMessage) -> Optional[ProjectBillingTag]:
        """The check is its project's work of kind `plan_check`: the payload's slug, the context's user."""
        user_id, slug = message.context.get("user_id"), message.payload.get("slug")
        if not user_id or not is_valid_slug(slug):
            return None
        return ProjectBillingTag(user_id=str(user_id), slug=str(slug), kind=ProjectSpendKind.PLAN_CHECK)

    # -- implementation -------------------------------------------------------------------------------------------

    async def _check(self, slug: str, setting: ProjectExecutionSetting, project_type: Optional[str],
                     text: str) -> Tuple[Tuple[Any, ...], int]:
        override = project_execution_override(self._resolver.context_builder, self._user_config, setting,
                                              project_type, talk_follows=False)
        ctx = override.execution_context
        thinking = (override.thinking_effort if override.thinking_effort is not None
                    else self._user_config.agent_thinking("smart"))
        no_failover = ctx.model_copy(update={"fallback_provider": None, "fallback_model_name": None,
                                             "fallback_provider_name": None})
        messages: List[Message] = [Message(role="user", parts=[MessagePart(text=text)], request_local=True)]
        instruction = await self._instruction()
        tokens, error = 0, ""
        for attempt in range(1, self.MAX_PARSE_RETRIES + 2):
            request = LLMRequest(
                model_name=ctx.model_name, system_instruction=instruction, messages=list(messages), thinking=thinking,
                max_tokens=self.MAX_TOKENS, timeout=self.CALL_TIMEOUT_S, response_mime_type="application/json",
                response_schema=self._response_schema, no_model_fallback=True)
            response = await self._call_llm(request, attempt, llm_override=ctx.provider,
                                            fallback_ctx_override=no_failover)
            tokens += response.usage_metadata.total_tokens if response.usage_metadata else 0
            if response.finish_reason in (FinishReason.MAX_TOKENS, FinishReason.SAFETY):
                raise _CheckFailure(CHECK_INVALID_OUTPUT, f"the answer stopped early ({response.finish_reason.value})")
            raw = response.text or ""
            try:
                return self._parse_response(raw), tokens
            except ValueError as e:     # its text names a field or a position, never the plan's words
                error = str(e)
            logger.warning("[CoachingPlanChecker] %s: answer %d not read: %s", slug, attempt, error)
            if raw.strip():
                messages.append(Message(role="model", parts=[MessagePart(text=raw)], request_local=True))
            messages.append(Message(role="user", parts=[MessagePart(text=_CORRECTION.format(error=error))],
                                    request_local=True))
        logger.error("[CoachingPlanChecker] %s: no readable answer in %d calls", slug, self.MAX_PARSE_RETRIES + 1)
        raise _CheckFailure(CHECK_INVALID_OUTPUT, f"no readable answer in {self.MAX_PARSE_RETRIES + 1} calls: {error}")

    def _parse_response(self, raw: str) -> Tuple[Any, ...]:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ValueError(f"not a JSON object ({e.msg} at position {e.pos})") from e
        return self._read_answer(data)

    async def _instruction(self) -> str:
        try:
            prompt = await self._prompt_builder.build_for_agent(
                agent_type=AGENT_TYPE, user_id=None, account_id=None, include_biographical=False,
                include_directives=False, include_location=False, kb_preamble=False)
        except Exception as e:
            logger.error("[CoachingPlanChecker] prompt assembly failed: %s: %s", type(e).__name__, e)
            raise _CheckFailure(CHECK_PROMPT_UNAVAILABLE, "prompt assembly failed") from e
        instruction = (prompt or "").split(PROMPT_CACHE_BOUNDARY, 1)[0].strip()
        missing = [s.rstrip(" {") for s in _REQUIRED_SECTIONS if s not in instruction]
        if missing:
            logger.error("[CoachingPlanChecker] prompt sections missing: %s", ", ".join(missing))
            # The assembly cached this template: drop that one entry, so it is assembled afresh once uploaded.
            self._prompt_builder.invalidate_agent_prompt(AGENT_TYPE)
            raise _CheckFailure(CHECK_PROMPT_UNAVAILABLE, f"no section {', '.join(missing)}")
        return instruction


def check_message(user_id: str, account_id: str, slug: str, setting: ProjectExecutionSetting,
                  text: str, project_type: Optional[str] = None) -> AgentMessage:
    """The message the check task sends: the project, its execution setting and type as read now, and the checker's input. The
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
