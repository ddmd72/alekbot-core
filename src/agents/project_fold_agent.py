"""
ProjectFoldAgent — the one model call of a project session's fold (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.4, §5.5).

Public interface:
    AGENT_TYPE = "project_fold"
    ProjectFoldAgent(config, execution_context, prompt_builder, resolver, user_config, sessions, user_timezone)
        .process(fold_message(...)) -> AgentResponse     # success: result is a `FoldCallResult`
    fold_message(user_id, account_id, slug, seqs, blocks=None, live_state=None) -> AgentMessage
    create_project_fold_agent(...) -> ProjectFoldAgent

Why it is built this way. The fold runs after about an hour of quiet, with the model of the last owner turn, so the
provider's cache of that turn (Claude keeps it for an hour, §5.4) is read instead of written: the fold is cheap only
if its request is byte-identical to the last owner turn's up to the final message. So nothing is rebuilt: the agent
sends the stored request frame (`RequestFrame`, saved by the chat handler after each owner turn) — its system prompt
with the project block and the generation's key, its tools, its response schema, model and thinking effort — and the
session's turns rendered exactly as Smart reads them (`generation_history`: the generation's note on where the
conversation stopped, then the turns; the history reader's rendering, then the
same timestamps, look-alike neutralising and tool-history hygiene Smart applies). Only one user message is added: the
`OUTPUT_FORMAT_PROJECT_FOLD` token with the blocks code builds (`render_fold_message`), keyed with the FRAME's
generation key — a cut may have rotated the record's key since, and the model trusts only the key its system prompt
names. The parsed output is scrubbed of that key and of the record's current one. The turn anchor goes first in that message when the frame's turn sent one (`RequestFrame.turn_anchor`; a turn the
playbook pilot runs sends none): OpenAI and Grok lift it into a developer item placed before the history, so an
anchor the turn did not send, or one missing that it did, makes the prefix differ there.

The provider is resolved like Smart's project turn: the project's setting as a pinned override with the long cache
lifetime, through the "smart" strategy entry, so the provider wrapper is the one the turn used. A frame whose provider
or model is not what that resolves to now (the setting or a pin changed) cannot hit the cache: the call is refused
(`FOLD_STALE_FRAME`); the fold task answers `stale_frame` and does not rebuild the frame: the next owner turn saves a
fresh one, and a later trigger folds on it (§5.5). The response keeps
Smart's envelope: the fold object is JSON text inside `full_response`; a reply that calls a working tool instead of
answering, or whose fold object does not parse, fails the call (`MAX_PARSE_RETRIES`, 0: the heavy call is made once;
a second one would re-read the session and re-write the whole fold). The parsed object is scrubbed of the key.

Nothing the fold sends after the cached history is written to the provider's cache: the fold message is request-local
(`Message.request_local`). After the fold the generation rotates and nothing reads it again, so it goes as plain input
(1x, cheaper than any write); the request still reads the history at the breakpoints the owner's turns wrote.

It writes nothing (the fold task applies the result) and is never routed: no intent, no manifest entry, not registered
with the coordinator; `UserAgentFactory.build_project_fold_agent` builds one per fold, bound to the runtime so its
call is billed under its own agent id and recorded like any other.
"""
from __future__ import annotations

import json
import secrets
from typing import TYPE_CHECKING, Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse
from ..domain.complexity_settings import ComplexitySettings
from ..domain.llm import PROMPT_CACHE_BOUNDARY, CacheLifetime, LLMRequest, LLMResponse, Message, MessagePart, UsageMetadata
from ..domain.project import ProjectSession, RequestFrame, generation_history, history_order, is_valid_slug
from ..domain.project_spend import ProjectBillingTag, ProjectSpendKind
from ..domain.project_fold import FoldOutput, parse_fold_output
from ..domain.project_fold_request import (
    CODE_BLOCKS,
    FOLD_BAD_INPUT,
    FOLD_INVALID_OUTPUT,
    FOLD_NO_FRAME,
    FOLD_NO_PROJECT,
    FOLD_PROMPT_UNAVAILABLE,
    FOLD_STALE_FRAME,
    FOLD_TURNS_MISSING,
    FoldCallResult,
    render_fold_message,
    render_state_body,
    render_turns_block,
    state_block_needed,
)
from ..domain.tool_history import sanitize_tool_history
from ..infrastructure.agent_config import PROJECT_FOLD
from ..infrastructure.task_execution_resolver import ExecutionOverride
from ..infrastructure.turn_fingerprint import neutralize_history, scrub_value
from ..ports.llm_port import AgentExecutionContext
from ..ports.prompt_builder_port import PromptBuilderPort
from ..utils.llm_response_parser import extract_structured_response
from ..utils.logger import logger
from .base_agent import BaseAgent

if TYPE_CHECKING:
    from ..domain.config_resolution import EffectiveConfig
    from ..infrastructure.task_execution_resolver import TaskExecutionResolver
    from ..services.project_session_service import ProjectSessionService

AGENT_TYPE = "project_fold"
# The strategy entry the provider is resolved through: Smart's, so the wrapper (cacheable, multi-turn breakpoints) and
# the cache are the ones the owner turn used (§5.5).
_PROVIDER_AGENT_TYPE = "smart"
# The terminal tool of Smart's request (`deliver_response`): the answer on Claude with tools and on Grok.
_ANSWER_TOOL = "deliver_response"
# The blueprint section the token renders into; a token missing from Firestore assembles silently without it.
_REQUIRED_SECTION = "output_format {"


class _FoldFailure(Exception):
    """A fold call that cannot be made or whose answers were invalid: becomes the failed response's error."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")


def _nonce() -> str:
    return secrets.token_hex(8)


class ProjectFoldAgent(BaseAgent):
    """The fold call; see the module docstring."""

    MAX_TOKENS = PROJECT_FOLD.max_tokens
    CALL_TIMEOUT_S = PROJECT_FOLD.call_timeout_s
    MAX_PARSE_RETRIES = PROJECT_FOLD.max_parse_retries

    def __init__(self, config: AgentConfig, execution_context: AgentExecutionContext,
                 prompt_builder: PromptBuilderPort, resolver: "TaskExecutionResolver", user_config: "EffectiveConfig",
                 sessions: "ProjectSessionService", user_timezone: str = "UTC") -> None:
        super().__init__(config)
        self._prompt_builder = prompt_builder
        self._resolver = resolver
        self._user_config = user_config
        self._sessions = sessions
        self._user_timezone = user_timezone or "UTC"   # the same stamps Smart puts on the history's user messages
        self._set_execution_context(execution_context)   # breaker accounting and failover

    async def can_handle(self, message: AgentMessage) -> bool:
        return bool(message.payload.get("slug")) and bool(message.context.get("user_id"))

    def _project_billing_tag(self, message: AgentMessage) -> Optional[ProjectBillingTag]:
        """The fold is its project's work of kind `fold`: the payload's slug, the context's user."""
        user_id, slug = message.context.get("user_id"), message.payload.get("slug")
        if not user_id or not is_valid_slug(slug):
            return None
        return ProjectBillingTag(user_id=str(user_id), slug=str(slug), kind=ProjectSpendKind.FOLD)

    async def execute(self, message: AgentMessage) -> AgentResponse:
        """One fold call. A refusal or invalid answers return a failure whose error starts with a `FOLD_*` code; a
        provider error propagates to `process()` (its transient retry and breaker)."""
        user_id = str(message.context.get("user_id"))
        slug = str(message.payload.get("slug"))
        self._on_agent_start(f"fold {slug}")
        try:
            result = await self._fold(user_id, slug, message.payload)
        except _FoldFailure as e:
            self._on_agent_error(e)
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error=str(e))
        self._on_agent_success(len(json.dumps(result.output, ensure_ascii=False)), result.usage.total_tokens)
        return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result=result,
                                     metadata={"tokens": result.usage.total_tokens, "calls": result.calls})

    # -- implementation -------------------------------------------------------------------------------------------

    async def _fold(self, user_id: str, slug: str, payload: Mapping[str, Any]) -> FoldCallResult:
        seqs, blocks, live_state = _read_input(payload)
        frame = await self._sessions.get_request_frame(user_id, slug)
        if frame is None:
            raise _FoldFailure(FOLD_NO_FRAME, f"project {slug} has no stored request frame")
        session = await self._sessions.load_session(user_id, slug)
        if session is None:
            raise _FoldFailure(FOLD_NO_PROJECT, f"project {slug} not found")
        ctx = self._execution(session, frame)
        instruction = await self._instruction()
        key = frame.generation_key
        messages = self._messages(session, seqs, blocks, live_state, frame, instruction, key)
        request = LLMRequest(
            model_name=frame.model, system_instruction=frame.system_prompt, messages=messages, tools=frame.tools,
            response_schema=frame.response_schema, thinking=frame.thinking_effort, max_tokens=self.MAX_TOKENS,
            timeout=self.CALL_TIMEOUT_S, turn_key=key, project_layout=True)
        # The output is scrubbed of the frame's key and, when a cut rotated it since, of the record's current key too.
        scrub_keys = tuple(dict.fromkeys(k for k in (key, session.project.current_key) if k))
        usage = UsageMetadata()
        for attempt in range(self.MAX_PARSE_RETRIES + 1):
            response = await self._call_llm(request, attempt + 1, llm_override=ctx.provider, fallback_ctx_override=ctx)
            usage = _add(usage, response.usage_metadata)
            try:
                fold, output = _parse(response, scrub_keys)
            except ValueError as e:
                logger.warning("[ProjectFold] %s: invalid answer (attempt %d): %s", slug, attempt + 1, e)
                continue
            return FoldCallResult(fold=fold, output=output, frame_owner_seq=frame.owner_seq,
                                  frame_generation=frame.generation, usage=usage, calls=attempt + 1)
        raise _FoldFailure(FOLD_INVALID_OUTPUT, f"no valid fold object in {self.MAX_PARSE_RETRIES + 1} answers")

    def _execution(self, session: ProjectSession, frame: RequestFrame) -> AgentExecutionContext:
        """The project's setting as Smart's project turn resolves it (a pinned override, the long cache lifetime); a
        frame that resolution would not have produced cannot read the cache, nor can a frame without its key."""
        setting = session.project.execution
        ctx = self._resolver.context_builder.resolve_for_task(
            _PROVIDER_AGENT_TYPE, self._user_config,
            ComplexitySettings(tier=setting.tier, provider_override=setting.provider),
            cache_lifetime=CacheLifetime.LONG, apply_model_pin=False, project=True)
        override = ExecutionOverride.for_context(ctx, setting.thinking_effort, pinned=True)
        resolved = override.execution_context
        if not frame.generation_key:
            raise _FoldFailure(FOLD_STALE_FRAME, "the frame carries no generation key")
        if (resolved.provider_name, resolved.model_name) != (frame.provider, frame.model):
            raise _FoldFailure(FOLD_STALE_FRAME, f"frame {frame.provider}/{frame.model}, project now "
                                                 f"{resolved.provider_name}/{resolved.model_name}")
        return resolved

    async def _instruction(self) -> str:
        """The `OUTPUT_FORMAT_PROJECT_FOLD` text from the Firestore prompt (the static part, before the cache
        boundary). No inline text exists: an assembly that fails or lacks the token's section fails the fold."""
        try:
            prompt = await self._prompt_builder.build_for_agent(
                agent_type=AGENT_TYPE, user_id=None, account_id=None, include_biographical=False,
                include_directives=False, include_location=False, kb_preamble=False)
        except Exception as e:
            logger.error("[ProjectFold] prompt assembly failed: %s: %s", type(e).__name__, e)
            raise _FoldFailure(FOLD_PROMPT_UNAVAILABLE, "prompt assembly failed") from e
        instruction = (prompt or "").split(PROMPT_CACHE_BOUNDARY, 1)[0].strip()
        if _REQUIRED_SECTION not in instruction:
            logger.error("[ProjectFold] token missing: OUTPUT_FORMAT_PROJECT_FOLD (no %s section)",
                         _REQUIRED_SECTION.rstrip(" {"))
            # The assembly cached this template: drop that one entry, so it is assembled afresh once uploaded.
            self._prompt_builder.invalidate_agent_prompt(AGENT_TYPE)
            raise _FoldFailure(FOLD_PROMPT_UNAVAILABLE, "the output format token is missing")
        return instruction

    def _messages(self, session: ProjectSession, seqs: Sequence[int], blocks: Dict[str, str],
                  live_state: Optional[str], frame: RequestFrame, instruction: str, key: str) -> List[Message]:
        """The folded turns as Smart renders the history, then the one final message."""
        wanted = set(seqs)
        # In the history's order (an owner turn before the turns stored while it ran): the turns block below numbers
        # them in the order the model reads them above it, so `keep` and `off_topic` name the turn the model saw.
        turns = history_order([t for t in session.turns if t.seq in wanted])
        missing = sorted(wanted - {t.seq for t in turns})
        if missing:
            raise _FoldFailure(FOLD_TURNS_MISSING, f"turns {missing} are not in the session")
        # The generation's note opens the history as on every Smart request of it (the cached prefix); it is no turn,
        # so the turns block below numbers the turns only and the owner's words are read from the turns alone.
        history = self._inject_timestamps(generation_history(session.project.session.thread, turns))
        history, neutralised = neutralize_history(history)
        if neutralised:
            logger.warning("[ProjectFold] neutralised %d system-tag look-alikes in history", neutralised)
        state = session.project.session
        all_blocks: Dict[str, str] = {**blocks, "turns": render_turns_block(turns, state.kept_seqs)}
        if state_block_needed(live_state, session.state_snapshot, frame.generation, state.generation):
            all_blocks["state"] = render_state_body(live_state or "", session.project.slug, _nonce())
        final = Message(role="user", parts=[MessagePart(text=render_fold_message(instruction, all_blocks, key))])
        # The anchor exactly when the frame's turn sent it (a turn the playbook pilot runs sends none).
        messages = [*history, final]
        messages = sanitize_tool_history(self._inject_user_turn_anchor(messages) if frame.turn_anchor else messages)
        # The fold message is this request's own: never written to the cache (module docstring).
        return [*messages[:-1], messages[-1].model_copy(update={"request_local": True})]


def _read_input(payload: Mapping[str, Any]) -> Tuple[List[int], Dict[str, str], Optional[str]]:
    seqs = payload.get("seqs")
    if not isinstance(seqs, (list, tuple)) or not seqs or not all(isinstance(s, int) for s in seqs):
        raise _FoldFailure(FOLD_BAD_INPUT, "seqs must be a non-empty list of turn numbers")
    blocks = payload.get("blocks") or {}
    if not isinstance(blocks, dict) or not all(isinstance(v, str) for v in blocks.values()):
        raise _FoldFailure(FOLD_BAD_INPUT, "blocks must map block names to text")
    given = sorted(CODE_BLOCKS & set(blocks))
    if given:
        raise _FoldFailure(FOLD_BAD_INPUT, f"blocks {given} are built by the agent")
    live_state = payload.get("live_state")
    if live_state is not None and not isinstance(live_state, str):
        raise _FoldFailure(FOLD_BAD_INPUT, "live_state must be text")
    return list(seqs), dict(blocks), live_state


def _parse(response: LLMResponse, keys: Sequence[str]) -> Tuple[FoldOutput, Dict[str, Any]]:
    """The fold object of one answer, scrubbed of every key in `keys`; ValueError when the answer is a working-tool call or the
    object does not parse. `extract_structured_response` turns `\\n` escapes inside `full_response` into real line
    breaks, which leaves them raw inside the fold object's strings: `strict=False` reads them back as the line breaks
    they were written for."""
    calls = response.tool_calls or []
    answer = next((c for c in calls if c.name == _ANSWER_TOOL), None)
    if calls and answer is None:
        raise ValueError(f"a tool call instead of an answer: {sorted({c.name for c in calls})}")
    text, _summary, _rich, _links = extract_structured_response(answer.args if answer else None, response.text or "")
    if not text or not text.strip():
        raise ValueError("an empty answer")
    try:
        data = json.loads(text, strict=False)
    except json.JSONDecodeError as e:
        raise ValueError(f"full_response is not JSON: {e}") from e
    scrubbed, removed = data, 0
    for key in keys:
        scrubbed, count = scrub_value(scrubbed, key)
        removed += count
    if removed:
        logger.warning("[ProjectFold] scrubbed %d key/tag spellings from the fold output", removed)
    if not isinstance(scrubbed, dict):
        raise ValueError("the fold output is not an object")
    return parse_fold_output(json.dumps(scrubbed, ensure_ascii=False)), scrubbed


def _add(total: UsageMetadata, usage: Optional[UsageMetadata]) -> UsageMetadata:
    if usage is None:
        return total
    return UsageMetadata(
        prompt_tokens=total.prompt_tokens + usage.prompt_tokens,
        completion_tokens=total.completion_tokens + usage.completion_tokens,
        total_tokens=total.total_tokens + usage.total_tokens,
        cache_read_tokens=total.cache_read_tokens + usage.cache_read_tokens,
        cache_creation_tokens=total.cache_creation_tokens + usage.cache_creation_tokens,
    )


def fold_message(user_id: str, account_id: Optional[str], slug: str, seqs: Sequence[int],
                 blocks: Optional[Mapping[str, str]] = None, live_state: Optional[str] = None) -> AgentMessage:
    """The message the fold task sends: the folded turns' seqs, the blocks it rendered (any of `FOLD_BLOCK_ORDER`
    but `turns` and `state`, which the agent builds; a block holding data the owner or the agent wrote must already be
    in the untrusted wrapper), and the live `state.md` text it read (None: not read, no `state` block)."""
    return AgentMessage.create(
        sender="project_fold_task", recipient=f"{AGENT_TYPE}_agent_{user_id}", intent=AgentIntent.QUERY,
        payload={"slug": slug, "seqs": list(seqs), "blocks": dict(blocks or {}), "live_state": live_state},
        context={"user_id": user_id, "account_id": account_id})


def create_project_fold_agent(*, user_id: str, execution_context: AgentExecutionContext,
                              prompt_builder: PromptBuilderPort, resolver: "TaskExecutionResolver",
                              user_config: "EffectiveConfig", sessions: "ProjectSessionService",
                              user_timezone: str = "UTC") -> ProjectFoldAgent:
    """A fold agent for one user, billed under its own id."""
    config = AgentConfig(
        agent_id=f"{AGENT_TYPE}_agent_{user_id}", agent_type=AGENT_TYPE, llm_model=execution_context.model_name,
        timeout_ms=PROJECT_FOLD.timeout_ms, capabilities=["project_fold"],
        metadata={"description": "The fold of a project session", "user_id": user_id})
    return ProjectFoldAgent(config=config, execution_context=execution_context, prompt_builder=prompt_builder,
                            resolver=resolver, user_config=user_config, sessions=sessions, user_timezone=user_timezone)
