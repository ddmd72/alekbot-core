"""
The one model call of a coaching programme's independent reader: a text code assembled, asked on the execution setting
its caller sends, answered by one JSON object that is read strictly. Shared by the plan checker
(`agents/coaching_plan_checker_agent.py`), the talk reader (`agents/coaching_talk_reader_agent.py`) and the call reader
(`agents/coaching_call_reader_agent.py`), which are each a `BaseAgent` of their own and hand their `_call_llm` to it.

Two public names on purpose: the call and the failure it raises.

Public interface:
    CoachingOneCall(resolver, user_config, log_name, prompt_unavailable, invalid_output, max_tokens, call_timeout_s,
                    max_parse_retries, read_answer, response_schema, prompt_builder=None, prompt_agent_type="", instruction="")
        .ask(call_llm, slug, setting, project_type, text) -> (answer, tokens)      OneCallFailure
        .instruction() -> str                                                      OneCallFailure
    OneCallFailure                           its text starts with the caller's error code
    project_billing_tag(message, kind)       the project's spend tag of the message, or None

In: the text, one user message; no history, tools, memory, biography or notes. The system part has one source, which the
caller names when it builds the call, and never a second one to fall back to: the caller's Firestore prompt
(`COGNITIVE_PROCESS_…` and `OUTPUT_FORMAT_…`), where a prompt that cannot be assembled whole fails the call, or a text of
the domain that ships with the code (`instruction`). Naming both, or neither, is refused. Out: one JSON object, read by `read_answer`.

**The model** is that of `setting`, which comes with each message: the project's own execution setting, read fresh by
the task, or `domain.project.BACKGROUND_EXECUTION` where the caller puts it in that one's place (the first try of a plan
check and of a call reading). It is resolved with the project's type by `project_execution_override`, the function Smart's project turn resolves it with, so
the two cannot drift; a setting with no thinking effort means the user's own default for Smart, as in the turn. No other
model serves the call, neither another provider's nor a sibling the adapter would step to
(`LLMRequest.no_model_fallback`): it would not be the one the setting names. The one step a call takes is the turn's own: a
type's model the provider does not know gives way to the setting's tier (`BaseAgent._call_llm`). An unavailable model
fails the call, and the task retries it.

**The cost** is the project's own (PROJECT_CHANNELS_RFC S6), of the caller's kind.

**Retries** (the output-format standard): an answer `read_answer` refuses (`ValueError`: not JSON, or not the shape) is
asked for again in the same request, up to `max_parse_retries` times, with the answer and what was wrong with it. An
answer cut at the output limit or stopped by the provider's filter fails at once. Every message is request-local:
nothing reads this input again, so none of it is written to the provider's cache.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Awaitable, Callable, List, Mapping, Optional, Tuple

from ..domain.agent import AgentMessage
from ..domain.llm import PROMPT_CACHE_BOUNDARY, FinishReason, LLMRequest, Message, MessagePart
from ..domain.project import ProjectExecutionSetting, is_valid_slug
from ..domain.project_spend import ProjectBillingTag, ProjectSpendKind
from ..ports.prompt_builder_port import PromptBuilderPort
from ..utils.logger import logger
from .task_execution_resolver import project_execution_override

if TYPE_CHECKING:
    from ..domain.config_resolution import EffectiveConfig
    from .task_execution_resolver import TaskExecutionResolver

# A token missing from Firestore assembles silently without its section, so both are checked.
_REQUIRED_SECTIONS = ("cognitive_process {", "output_format {")
_CORRECTION = ("Your previous answer could not be read: {error}. Answer again with only the JSON object the output "
               "format describes.")


class OneCallFailure(Exception):
    """A call with no answer to give: becomes the failed response's error (the caller's code first)."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")


def project_billing_tag(message: AgentMessage, kind: ProjectSpendKind) -> Optional[ProjectBillingTag]:
    """The call is its project's work of `kind`: the payload's slug, the context's user."""
    user_id, slug = message.context.get("user_id"), message.payload.get("slug")
    if not user_id or not is_valid_slug(slug):
        return None
    return ProjectBillingTag(user_id=str(user_id), slug=str(slug), kind=kind)


class CoachingOneCall:
    """One call, one JSON answer; see the module docstring."""

    def __init__(self, *, resolver: "TaskExecutionResolver", user_config: "EffectiveConfig", log_name: str,
                 prompt_unavailable: str, invalid_output: str, max_tokens: int, call_timeout_s: int, max_parse_retries: int,
                 read_answer: Callable[[Any], Any], response_schema: Mapping[str, Any],
                 prompt_builder: Optional[PromptBuilderPort] = None, prompt_agent_type: str = "",
                 instruction: str = "") -> None:
        if bool(instruction.strip()) is (prompt_builder is not None and bool(prompt_agent_type)):
            raise ValueError("the call's instruction is a Firestore prompt or a given text, and one of them")
        self._given = instruction.strip()
        self._prompt_builder = prompt_builder
        self._resolver = resolver
        self._user_config = user_config
        self._prompt_agent_type = prompt_agent_type        # the profile the prompt is assembled for
        self._log_name = log_name                          # the tag of the log lines
        self._prompt_unavailable = prompt_unavailable      # error codes a failure starts with
        self._invalid_output = invalid_output
        self._max_tokens = max_tokens
        self._call_timeout_s = call_timeout_s
        self._max_parse_retries = max_parse_retries
        self._read_answer = read_answer
        self._response_schema = dict(response_schema)

    async def ask(self, call_llm: Callable[..., Awaitable[Any]], slug: str, setting: ProjectExecutionSetting,
                  project_type: Optional[str], text: str) -> Tuple[Any, int]:
        """The answer as `read_answer` returned it, and the tokens spent. A provider error propagates."""
        override = project_execution_override(self._resolver.context_builder, self._user_config, setting,
                                              project_type, talk_follows=False)
        ctx = override.execution_context
        thinking = (override.thinking_effort if override.thinking_effort is not None
                    else self._user_config.agent_thinking("smart"))
        no_failover = ctx.model_copy(update={"fallback_provider": None, "fallback_model_name": None,
                                             "fallback_provider_name": None})
        messages: List[Message] = [Message(role="user", parts=[MessagePart(text=text)], request_local=True)]
        instruction = await self.instruction()
        tokens, error = 0, ""
        for attempt in range(1, self._max_parse_retries + 2):
            request = LLMRequest(
                model_name=ctx.model_name, system_instruction=instruction, messages=list(messages), thinking=thinking,
                max_tokens=self._max_tokens, timeout=self._call_timeout_s, response_mime_type="application/json",
                response_schema=self._response_schema, no_model_fallback=True)
            response = await call_llm(request, attempt, llm_override=ctx.provider, fallback_ctx_override=no_failover)
            tokens += response.usage_metadata.total_tokens if response.usage_metadata else 0
            if response.finish_reason in (FinishReason.MAX_TOKENS, FinishReason.SAFETY):
                raise OneCallFailure(self._invalid_output,
                                     f"the answer stopped early ({response.finish_reason.value})")
            raw = response.text or ""
            try:
                return self._parse_response(raw), tokens
            except ValueError as e:     # its text names a field or a position, never the input's words
                error = str(e)
            logger.warning("[%s] %s: answer %d not read: %s", self._log_name, slug, attempt, error)
            if raw.strip():
                messages.append(Message(role="model", parts=[MessagePart(text=raw)], request_local=True))
            messages.append(Message(role="user", parts=[MessagePart(text=_CORRECTION.format(error=error))],
                                    request_local=True))
        logger.error("[%s] %s: no readable answer in %d calls", self._log_name, slug, self._max_parse_retries + 1)
        raise OneCallFailure(self._invalid_output,
                             f"no readable answer in {self._max_parse_retries + 1} calls: {error}")

    async def instruction(self) -> str:
        """The system part: the text given, or the prompt assembled whole from Firestore, or a failure."""
        if self._given or self._prompt_builder is None:
            return self._given
        try:
            prompt = await self._prompt_builder.build_for_agent(
                agent_type=self._prompt_agent_type, user_id=None, account_id=None, include_biographical=False,
                include_directives=False, include_location=False, kb_preamble=False)
        except Exception as e:
            logger.error("[%s] prompt assembly failed: %s: %s", self._log_name, type(e).__name__, e)
            raise OneCallFailure(self._prompt_unavailable, "prompt assembly failed") from e
        instruction = (prompt or "").split(PROMPT_CACHE_BOUNDARY, 1)[0].strip()
        missing = [s.rstrip(" {") for s in _REQUIRED_SECTIONS if s not in instruction]
        if missing:
            logger.error("[%s] prompt sections missing: %s", self._log_name, ", ".join(missing))
            # The assembly cached this template: drop that one entry, so it is assembled afresh once uploaded.
            self._prompt_builder.invalidate_agent_prompt(self._prompt_agent_type)
            raise OneCallFailure(self._prompt_unavailable, f"no section {', '.join(missing)}")
        return instruction

    def _parse_response(self, raw: str) -> Any:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ValueError(f"not a JSON object ({e.msg} at position {e.pos})") from e
        return self._read_answer(data)
