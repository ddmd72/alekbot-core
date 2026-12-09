"""
ProjectKeepaliveAgent — the one request of a project cache keep-alive ping
(docs/04_solution_strategy/decisions/project_cache_keepalive.md; PROJECT_CHANNELS_RFC §5.3, §5.4).

Public interface:
    AGENT_TYPE = "project_keepalive"
    ProjectKeepaliveAgent(config, execution_context, resolver, user_config, sessions, user_timezone)
        .process(keepalive_message(...)) -> AgentResponse     # success: result is the call's `UsageMetadata`
    keepalive_message(user_id, account_id, slug, seq, generation) -> AgentMessage
    create_project_keepalive_agent(...) -> ProjectKeepaliveAgent

Why it is built this way. The ping must READ the cache entry the next owner turn will read, and write nothing new:
- The next turn's first call reads the history up to the previous owner message's own words (Claude: its
  previous-user breakpoint; OpenAI: the breakpoint on the previous user item). That position was written by the last
  owner turn itself (its breakpoint on its own words). So the ping re-sends the last owner turn's request up to that
  point: the stored request frame (`RequestFrame`, what Smart sent: the system prompt with the project block and the
  generation's key, the tools, the response schema, the model and the thinking effort; nothing is rebuilt, as for the
  fold) and the session's turns up to and including that owner message, rendered as Smart renders the history
  (`generation_history`: the generation's note on where the conversation stopped, then the turns; the same
  timestamps, look-alike neutralising and tool-history hygiene). The owner message is the
  last message, without its answer: with the answer the ping would write it into the cache, and the next turn never
  reads that entry. Like Smart's live message, it ends with the turn anchor as a turn-local part when the turn sent
  one (`RequestFrame.turn_anchor`; a turn the playbook pilot runs sends none: an anchor the turn did not send would
  change the prefix the ping reads), and the request is a project request (`LLMRequest.project_layout`), so the
  adapters lay the history out as Smart's (OpenAI lifts the anchor into the leading developer item, which every turn's
  prefix starts with, or on GPT-6.2+ into `instructions`; Claude keeps it after the own words, after the breakpoint).
  No turn note, no other turn-local part. A past turn that kept its native items is replayed natively to their model,
  as in Smart's request (`turns_to_history`, NATIVE_TURN_HISTORY_RFC §4.3).
- The thinking setting is the frame's: on Claude a change of thinking or effort invalidates the cached messages, and on
  OpenAI it is kept equal for the same reason. The request is `prefill_only`: Claude sends `max_tokens` 1, OpenAI its
  smallest output (16).
- The provider is resolved as Smart's project turn resolves it (the project's setting as a pinned override with the
  long cache lifetime, through the "smart" strategy entry), and a frame that resolution would not produce now (the
  setting, a pin, the frame's key or its generation changed) is refused with no call: its cache cannot be read. There
  is no cross-provider failover (another provider's cache is not this one), and the Claude adapter does not fall back
  to another model for it.

The answer is discarded: nothing is stored, delivered or consolidated. Never routed: no intent, no manifest entry;
`UserAgentFactory.build_project_keepalive_agent` builds one per ping, bound to the runtime, so the call is billed under
its own agent id and its `prompt_content` row and span carry `agent_type = project_keepalive`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, List, Mapping, Optional

from ..domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse
from ..domain.complexity_settings import ComplexitySettings
from ..domain.llm import USER_TURN_SYSTEM_ANCHOR, CacheLifetime, LLMRequest, Message, MessagePart, UsageMetadata
from ..domain.project import ProjectSession, RequestFrame, generation_history, history_order, is_valid_slug
from ..domain.project_spend import ProjectBillingTag, ProjectSpendKind
from ..domain.project_keepalive import (
    KEEPALIVE_NO_FRAME,
    KEEPALIVE_NO_PROJECT,
    KEEPALIVE_STALE_FRAME,
    KEEPALIVE_TURN_MISSING,
)
from ..domain.tool_history import sanitize_tool_history
from ..infrastructure.agent_config import PROJECT_KEEPALIVE
from ..infrastructure.task_execution_resolver import ExecutionOverride
from ..infrastructure.turn_fingerprint import neutralize_history
from ..ports.llm_port import AgentExecutionContext
from ..utils.logger import logger
from .base_agent import BaseAgent

if TYPE_CHECKING:
    from ..domain.config_resolution import EffectiveConfig
    from ..infrastructure.task_execution_resolver import TaskExecutionResolver
    from ..services.project_session_service import ProjectSessionService

AGENT_TYPE = "project_keepalive"
# The strategy entry the provider is resolved through: Smart's, so the wrapper and the cache are the turn's.
_PROVIDER_AGENT_TYPE = "smart"


class _PingRefused(Exception):
    """A ping that cannot read the cache: becomes the failed response's error (a `KEEPALIVE_*` code first)."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")


class ProjectKeepaliveAgent(BaseAgent):
    """The ping's call; see the module docstring."""

    MAX_TOKENS = PROJECT_KEEPALIVE.max_tokens
    CALL_TIMEOUT_S = PROJECT_KEEPALIVE.call_timeout_s

    def __init__(self, config: AgentConfig, execution_context: AgentExecutionContext,
                 resolver: "TaskExecutionResolver", user_config: "EffectiveConfig",
                 sessions: "ProjectSessionService", user_timezone: str = "UTC") -> None:
        super().__init__(config)
        self._resolver = resolver
        self._user_config = user_config
        self._sessions = sessions
        self._user_timezone = user_timezone or "UTC"   # the stamps Smart puts on the history's user messages
        self._set_execution_context(execution_context)   # breaker accounting

    async def can_handle(self, message: AgentMessage) -> bool:
        return bool(message.payload.get("slug")) and bool(message.context.get("user_id"))

    def _project_billing_tag(self, message: AgentMessage) -> Optional[ProjectBillingTag]:
        """The keep-alive ping is its project's work of kind `keepalive`: the payload's slug, the context's user."""
        user_id, slug = message.context.get("user_id"), message.payload.get("slug")
        if not user_id or not is_valid_slug(slug):
            return None
        return ProjectBillingTag(user_id=str(user_id), slug=str(slug), kind=ProjectSpendKind.KEEPALIVE)

    async def execute(self, message: AgentMessage) -> AgentResponse:
        """One ping. A refusal returns a failure whose error starts with a `KEEPALIVE_*` code; a provider error
        propagates to `process()`."""
        user_id = str(message.context.get("user_id"))
        slug = str(message.payload.get("slug"))
        self._on_agent_start(f"keepalive {slug}")
        try:
            usage = await self._ping(user_id, slug, message.payload)
        except _PingRefused as e:
            self._on_agent_error(e)
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error=str(e))
        self._on_agent_success(0, usage.total_tokens)
        return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result=usage,
                                     metadata={"tokens": usage.total_tokens})

    # -- implementation -------------------------------------------------------------------------------------------

    async def _ping(self, user_id: str, slug: str, payload: Mapping[str, Any]) -> UsageMetadata:
        seq, generation = int(payload["seq"]), int(payload["generation"])
        frame = await self._sessions.get_request_frame(user_id, slug)
        if frame is None or frame.owner_seq != seq or frame.generation != generation:
            raise _PingRefused(KEEPALIVE_NO_FRAME, f"project {slug} keeps no frame of turn {seq} (gen {generation})")
        session = await self._sessions.load_session(user_id, slug)
        if session is None:
            raise _PingRefused(KEEPALIVE_NO_PROJECT, f"project {slug} not found")
        ctx = self._execution(session, frame)
        request = LLMRequest(
            model_name=frame.model, system_instruction=frame.system_prompt,
            messages=self._messages(session, seq, frame.model, frame.turn_anchor),
            tools=frame.tools, response_schema=frame.response_schema, thinking=frame.thinking_effort,
            max_tokens=self.MAX_TOKENS, timeout=self.CALL_TIMEOUT_S, turn_key=frame.generation_key, prefill_only=True,
            project_layout=True)
        # No cross-provider failover: another provider holds no cache of this session.
        no_failover = ctx.model_copy(update={"fallback_provider": None, "fallback_model_name": None,
                                             "fallback_provider_name": None})
        response = await self._call_llm(request, 1, llm_override=ctx.provider, fallback_ctx_override=no_failover)
        return response.usage_metadata or UsageMetadata()

    def _execution(self, session: ProjectSession, frame: RequestFrame) -> AgentExecutionContext:
        """The project's setting as Smart's project turn resolves it; a frame that resolution would not have produced
        cannot be read from the cache, nor can a frame without its key."""
        setting = session.project.execution
        ctx = self._resolver.context_builder.resolve_for_task(
            _PROVIDER_AGENT_TYPE, self._user_config,
            ComplexitySettings(tier=setting.tier, provider_override=setting.provider),
            cache_lifetime=CacheLifetime.LONG, apply_model_pin=False, project=True)
        resolved = ExecutionOverride.for_context(ctx, setting.thinking_effort, pinned=True).execution_context
        if not frame.generation_key:
            raise _PingRefused(KEEPALIVE_STALE_FRAME, "the frame carries no generation key")
        if (resolved.provider_name, resolved.model_name) != (frame.provider, frame.model):
            raise _PingRefused(KEEPALIVE_STALE_FRAME, f"frame {frame.provider}/{frame.model}, project now "
                                                      f"{resolved.provider_name}/{resolved.model_name}")
        return resolved

    def _messages(self, session: ProjectSession, seq: int, model: str = "", turn_anchor: bool = True) -> List[Message]:
        """The session's turns up to and including owner turn `seq`, as Smart renders the history, ending with that
        turn's own words (its answer left out) and, when the turn sent it (`turn_anchor`, from the frame), the anchor
        as a turn-local part. "Up to" is in history order (`history_order`): an owner turn stored after a turn written
        while it ran comes before that turn.

        A turn that kept its native items for `model` (the frame's) keeps its model message after the own words: the
        adapter sends a prefill-only request's natively replayed last message only through the turn's last tool output,
        the input of the turn's last call, so the ping keeps warm the entry the next turn reads
        (NATIVE_TURN_HISTORY_RFC §7, keep-alive fix). Without native items the ping ends at the own words, as before."""
        ordered = history_order(session.turns)
        at = next((i for i, t in enumerate(ordered) if t.seq == seq), None)
        if at is None:
            raise _PingRefused(KEEPALIVE_TURN_MISSING, f"turn {seq} is not in the session")
        turns = ordered[:at + 1]
        history = generation_history(session.project.session.thread, turns)   # the note first, as Smart sends it
        native = history[-1].native if history[-1].role == "model" else None
        tail = history[-1:] if native is not None and model and native.model == model else []
        if history[-1].role == "model":
            history = history[:-1]
        history, neutralised = neutralize_history(self._inject_timestamps(history))
        if neutralised:
            logger.warning("[ProjectKeepalive] neutralised %d system-tag look-alikes in history", neutralised)
        history = sanitize_tool_history(history)
        if not turn_anchor:
            return [*history, *tail]
        last = history[-1]
        anchor = MessagePart(text=USER_TURN_SYSTEM_ANCHOR, turn_local=True)
        return [*history[:-1], last.model_copy(update={"parts": [*last.parts, anchor]}), *tail]


def keepalive_message(user_id: str, account_id: str, slug: str, seq: int, generation: int) -> AgentMessage:
    """The message the keep-alive task sends: the project, the owner turn whose cache entry it reads, its generation."""
    return AgentMessage.create(
        sender="project_keepalive_task", recipient=f"{AGENT_TYPE}_agent_{user_id}", intent=AgentIntent.QUERY,
        payload={"slug": slug, "seq": seq, "generation": generation},
        context={"user_id": user_id, "account_id": account_id})


def create_project_keepalive_agent(*, user_id: str, execution_context: AgentExecutionContext,
                                   resolver: "TaskExecutionResolver", user_config: "EffectiveConfig",
                                   sessions: "ProjectSessionService",
                                   user_timezone: str = "UTC") -> ProjectKeepaliveAgent:
    """A keep-alive agent for one user, billed under its own id."""
    config = AgentConfig(
        agent_id=f"{AGENT_TYPE}_agent_{user_id}", agent_type=AGENT_TYPE, llm_model=execution_context.model_name,
        timeout_ms=PROJECT_KEEPALIVE.timeout_ms, capabilities=["project_keepalive"],
        metadata={"description": "The cache keep-alive of a project session", "user_id": user_id})
    return ProjectKeepaliveAgent(config=config, execution_context=execution_context, resolver=resolver,
                                 user_config=user_config, sessions=sessions, user_timezone=user_timezone)
