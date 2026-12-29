"""
ProjectFoldAgent — the model calls of a project session's fold (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.4, §5.5): the fold's own
answer, and the requests of its passes over the same cached session (decisions/project_fold_passes.md).

Public interface:
    AGENT_TYPE = "project_fold"
    ProjectFoldAgent(config, execution_context, prompt_builder, resolver, user_config, sessions, user_timezone,
                     check=None, monotonic=time.monotonic)
        .process(fold_message(...)) -> AgentResponse     # success: result is a `FoldCallResult`
        .process(pass_message(...)) -> AgentResponse     # success: result is the answer, a JSON object
    fold_message(user_id, account_id, slug, seqs, blocks=None, live_state=None) -> AgentMessage
    pass_message(user_id, account_id, slug, seqs, call) -> AgentMessage      # `call`: a `PassCall`
    create_project_fold_agent(...) -> ProjectFoldAgent

Why it is built this way. The idle fold is timed from the owner's last turn alone, shortly before the provider's cache of
it cools (`project_cache_schedule`), and runs on the kept frame's model, so the cache is read instead of written: the fold
is cheap only if its request is byte-identical to that frame's turn's up to the final message. So nothing is rebuilt: the agent
sends the stored request frame (`RequestFrame`, saved after each owner turn and each background turn that posted and may
be answered) — its system prompt with the project block and the generation's key, its tools, its response schema, model and thinking effort — and the
session's turns rendered exactly as Smart reads them (`generation_history`: the generation's note on where the
conversation stopped, then the turns; the history reader's rendering, then the
same timestamps, look-alike neutralising and tool-history hygiene Smart applies). Only one user message is added: the
`OUTPUT_FORMAT_PROJECT_FOLD` token with the blocks code builds (`render_fold_message`), keyed with the FRAME's
generation key — a cut may have rotated the record's key since, and the model trusts only the key its system prompt
names. The parsed output is scrubbed of that key and of the record's current one. The turn anchor goes first in that message when the frame's turn sent one (`RequestFrame.turn_anchor`; a turn the
playbook pilot runs sends none): OpenAI and Grok lift it into a developer item placed before the history, so an
anchor the turn did not send, or one missing that it did, makes the prefix differ there.

The provider is resolved like Smart's project turn: the project's setting as a pinned override, but with the short
cache lifetime (no talk follows a fold), through the "smart" strategy entry, so the provider wrapper is the one the
turn used. A frame whose provider
or model is not what that resolves to now (the setting or a pin changed) cannot hit the cache: the call is refused
(`FOLD_STALE_FRAME`); the fold task answers `stale_frame` and does not rebuild the frame: the next such turn saves a
fresh one, and a later trigger folds on it (§5.5). The response keeps
Smart's envelope: the fold object is JSON text inside `full_response`. The parsed object is scrubbed of the key.

One judge of an answer (decisions/project_fold_cached_retry.md). An answer is rejected when it calls a working tool,
is empty, does not parse as a fold object, or fails `check` — the fold task's own `apply_fold` over the inputs it read,
given at construction (None: the parse alone). A rejected answer is asked for again in the same request, up to
`MAX_PARSE_RETRIES` (2) times: the first request's messages unchanged (same list, same nonce), then the rejected
answer's fold text as a model message (left out for a tool call or an empty answer) and the correction
(`render_fold_correction`), both request-local, a pair per retry. So a retry reads the session from the cache the
first call read and pays about a tenth of it. Whether to retry is decided on the FIRST call's measured usage, never in
prompt text: no retry when it was re-served by the fallback provider (`rotation`), reported no usage or no input
(`no_usage`), or read less than `PROJECT_FOLD.retry_min_cached_share` of its input from cache (`cache_miss`: a retry
would re-pay the whole session, blind). Every retry also needs the agent's own budget (`timeout_ms`, from the start of
the fold, on the injected monotonic clock) to still hold one `CALL_TIMEOUT_S` (`no_time`). A refusal and an exhausted
retry both fail the call with `FOLD_INVALID_OUTPUT`; the detail names the reason, the first call's cached share, the
provider and model, and the last answer's faults by code (never their text); the fold task posts it as an ops alert.

Nothing the fold sends after the cached history is written to the provider's cache: the fold message is request-local
(`Message.request_local`), and so is every message a retry adds. After the fold the generation rotates and nothing
reads them again, so they go as plain input (1x, cheaper than any write); the request still reads the history at the
breakpoints the owner's turns wrote.

A request of a pass is the same prefix and one message of its own (`render_pass_message`): it is not told the fold's answer, so
the requests of a fold need nothing of each other and each reads the prefix the first call read or wrote. The loop is the
same, retries and their 80% rule included; the judge is the envelope and the pass's own `read`, the budget is the call's. No
other model serves it, neither another provider's nor a sibling the adapter would step to: that one has no cache of this
session and is not the one the project runs on. An instance runs one request, as it runs one fold.

It writes nothing (the fold task applies the result) and is never routed: no intent, no manifest entry, not registered
with the coordinator; `UserAgentFactory.build_project_fold_agent` builds one per fold, bound to the runtime so its
call is billed under its own agent id and recorded like any other.
"""
from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Dict, Generic, List, Mapping, Optional, Sequence, Tuple, TypeVar, Union

from ..domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse
from ..domain.llm import PROMPT_CACHE_BOUNDARY, LLMRequest, LLMResponse, Message, MessagePart, UsageMetadata
from ..domain.project import ProjectSession, ProjectTurn, RequestFrame, generation_history, history_order, is_valid_slug
from ..domain.project_spend import ProjectBillingTag, ProjectSpendKind
from ..domain.project_fold import FoldOutput, parse_fold_output
from ..domain.project_fold_pass import PassCall
from ..domain.project_fold_request import (
    CODE_BLOCKS,
    FOLD_BAD_INPUT,
    FOLD_INVALID_OUTPUT,
    FOLD_NO_FRAME,
    FOLD_NO_PROJECT,
    FOLD_PROMPT_UNAVAILABLE,
    FOLD_STALE_FRAME,
    FOLD_TURNS_MISSING,
    FoldAnswerCheck,
    FoldAnswerFault,
    FoldCallResult,
    cached_input_share,
    render_fold_correction,
    render_fold_message,
    render_pass_correction,
    render_pass_message,
    render_state_body,
    render_turns_block,
    state_block_needed,
    violation_codes,
)
from ..domain.tool_history import sanitize_tool_history
from ..infrastructure.agent_config import PROJECT_FOLD
from ..infrastructure.task_execution_resolver import project_execution_override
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
# The terminal tool of Smart's request (`deliver_response`): the answer on Claude with tools and on Grok.
_ANSWER_TOOL = "deliver_response"
# The blueprint section the token renders into; a token missing from Firestore assembles silently without it.
_REQUIRED_SECTION = "output_format {"
# Why a rejected answer is not asked for again (the failure detail, the log and the ops alert name it).
NO_RETRY_ROTATION = "rotation"      # the first call was re-served by the fallback provider: its cache is not this one
NO_RETRY_NO_USAGE = "no_usage"      # the first call reported no usage or no input: the share cannot be measured
NO_RETRY_CACHE_MISS = "cache_miss"  # the first call read under the threshold from cache: a retry re-pays the session
NO_RETRY_NO_TIME = "no_time"        # the agent's budget no longer holds one call


class _FoldFailure(Exception):
    """A fold call that cannot be made or whose answers were invalid: becomes the failed response's error."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")


class _Unreadable(ValueError):
    """An answer that is no fold object: its fault, a code for logs and alerts, and the fold text as the model wrote it
    (None for a tool call or an empty answer)."""

    def __init__(self, fault: FoldAnswerFault, code: str, problem: str, answer: Optional[str]) -> None:
        super().__init__(problem)
        self.fault, self.code, self.problem, self.answer = fault, code, problem, answer


@dataclass(frozen=True)
class _Rejected:
    """One answer that cannot be applied: what the correction reports and what the failure detail summarises."""
    fault: FoldAnswerFault
    problems: Tuple[str, ...]       # one line each, for the model (they may quote the answer and the files)
    summary: str                    # codes with counts, for logs and the alert (never the problems' text)
    answer: Optional[str]           # the fold text as the model wrote it; None when there was none


_Read = TypeVar("_Read")


@dataclass(frozen=True)
class _Asked(Generic[_Read]):
    """What the loop asks and by what it takes an answer: the request, the call's execution, the judge, the text of a
    correction, and until when, on the agent's clock, a call may still be made (None: no limit)."""
    slug: str
    request: LLMRequest
    ctx: AgentExecutionContext
    judge: Callable[[LLMResponse], Union[_Read, _Rejected]]
    correction: Callable[[_Rejected], str]
    until: Optional[float]


def _nonce() -> str:
    return secrets.token_hex(8)


class ProjectFoldAgent(BaseAgent):
    """The fold call; see the module docstring."""

    MAX_TOKENS = PROJECT_FOLD.max_tokens
    CALL_TIMEOUT_S = PROJECT_FOLD.call_timeout_s
    MAX_PARSE_RETRIES = PROJECT_FOLD.max_parse_retries
    RETRY_MIN_CACHED_SHARE = PROJECT_FOLD.retry_min_cached_share

    def __init__(self, config: AgentConfig, execution_context: AgentExecutionContext,
                 prompt_builder: PromptBuilderPort, resolver: "TaskExecutionResolver", user_config: "EffectiveConfig",
                 sessions: "ProjectSessionService", user_timezone: str = "UTC",
                 check: Optional[FoldAnswerCheck] = None, monotonic: Callable[[], float] = time.monotonic) -> None:
        super().__init__(config)
        self._prompt_builder = prompt_builder
        self._resolver = resolver
        self._user_config = user_config
        self._sessions = sessions
        self._user_timezone = user_timezone or "UTC"   # the same stamps Smart puts on the history's user messages
        self._check = check              # the fold task's checks over the inputs it read; None: the parse alone
        self._monotonic = monotonic      # the retry's time rule
        self._set_execution_context(execution_context)   # breaker accounting and failover

    async def can_handle(self, message: AgentMessage) -> bool:
        return bool(message.payload.get("slug")) and bool(message.context.get("user_id"))

    def _project_billing_tag(self, message: AgentMessage) -> Optional[ProjectBillingTag]:
        """The fold is its project's work of kind `fold`, a pass of the kind its call names: the payload's slug, the context's
        user."""
        user_id, slug = message.context.get("user_id"), message.payload.get("slug")
        if not user_id or not is_valid_slug(slug):
            return None
        call = message.payload.get("call")
        return ProjectBillingTag(user_id=str(user_id), slug=str(slug),
                                 kind=call.spend if isinstance(call, PassCall) else ProjectSpendKind.FOLD)

    async def execute(self, message: AgentMessage) -> AgentResponse:
        """One fold call. A refusal or invalid answers return a failure whose error starts with a `FOLD_*` code; a
        provider error propagates to `process()` (its transient retry and breaker)."""
        user_id = str(message.context.get("user_id"))
        slug = str(message.payload.get("slug"))
        call = message.payload.get("call")
        if isinstance(call, PassCall):
            return await self._pass(message, user_id, slug, call)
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

    async def _pass(self, message: AgentMessage, user_id: str, slug: str, call: PassCall) -> AgentResponse:
        """One request of a pass (module docstring)."""
        self._on_agent_start(f"fold pass {slug}")
        started = self._monotonic()
        try:
            seqs = _read_seqs(message.payload)
            session, frame, ctx = await self._session(user_id, slug)
            key, keys = frame.generation_key, _scrub_keys(frame, session)
            ctx = ctx.model_copy(update={"fallback_provider": None, "fallback_model_name": None,
                                         "fallback_provider_name": None})
            messages = self._messages(session, self._turns(session, seqs), render_pass_message(call.text, key), frame)

            def judge(response: LLMResponse) -> Union[Dict[str, Any], _Rejected]:
                text: Optional[str] = None
                try:
                    data, text = _read_envelope(response, keys)
                    call.read(data)
                except _Unreadable as e:
                    return _Rejected(e.fault, (e.problem,), e.code, e.answer)
                except ValueError as e:
                    return _Rejected(FoldAnswerFault.UNREADABLE, (str(e),), "shape_error", text)
                return data

            answer, usage, calls = await self._ask(_Asked(
                slug, self._request(frame, messages).model_copy(update={"no_model_fallback": True}), ctx, judge,
                lambda rejected: render_pass_correction("; ".join(rejected.problems), key, _nonce()),
                started + call.budget_s))
        except _FoldFailure as e:
            self._on_agent_error(e)
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error=str(e))
        self._on_agent_success(len(json.dumps(answer, ensure_ascii=False)), usage.total_tokens)
        return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result=answer,
                                     metadata={"tokens": usage.total_tokens, "calls": calls})

    async def _fold(self, user_id: str, slug: str, payload: Mapping[str, Any]) -> FoldCallResult:
        started = self._monotonic()
        seqs, blocks, live_state = _read_input(payload)
        session, frame, ctx = await self._session(user_id, slug)
        instruction = await self._instruction()
        key, keys = frame.generation_key, _scrub_keys(frame, session)
        turns = self._turns(session, seqs)
        messages = self._messages(session, turns, self._fold_text(session, turns, blocks, live_state, frame, instruction), frame)
        (fold, output), usage, calls = await self._ask(_Asked(
            slug, self._request(frame, messages), ctx, lambda response: self._judge(response, keys),
            lambda rejected: render_fold_correction(rejected.fault, rejected.problems, key, _nonce()),
            started + self.config.timeout_ms / 1000 if self.config.timeout_ms is not None else None))
        return FoldCallResult(fold=fold, output=output, frame_owner_seq=frame.owner_seq,
                              frame_generation=frame.generation, usage=usage, calls=calls)

    async def _session(self, user_id: str, slug: str) -> Tuple[ProjectSession, RequestFrame, AgentExecutionContext]:
        """What the prefix is made of: the session, the stored request frame, and the execution that reads its cache."""
        frame = await self._sessions.get_request_frame(user_id, slug)
        if frame is None:
            raise _FoldFailure(FOLD_NO_FRAME, f"project {slug} has no stored request frame")
        session = await self._sessions.load_session(user_id, slug)
        if session is None:
            raise _FoldFailure(FOLD_NO_PROJECT, f"project {slug} not found")
        return session, frame, self._execution(session, frame)

    def _request(self, frame: RequestFrame, messages: List[Message]) -> LLMRequest:
        return LLMRequest(
            model_name=frame.model, system_instruction=frame.system_prompt, messages=messages, tools=frame.tools,
            response_schema=frame.response_schema, thinking=frame.thinking_effort, max_tokens=self.MAX_TOKENS,
            timeout=self.CALL_TIMEOUT_S, turn_key=frame.generation_key, project_layout=True)

    async def _ask(self, asked: _Asked[_Read]) -> Tuple[_Read, UsageMetadata, int]:
        """The answer the judge takes, the usage of every call made and their number; `_FoldFailure` when none is taken."""
        slug, request, ctx = asked.slug, asked.request, asked.ctx
        usage = UsageMetadata()
        call = f"{ctx.provider_name}/{ctx.model_name}"
        share: Optional[float] = None
        calls = self.MAX_PARSE_RETRIES + 1
        for attempt in range(1, calls + 1):
            response = await self._call_llm(request, attempt, llm_override=ctx.provider, fallback_ctx_override=ctx)
            usage = _add(usage, response.usage_metadata)
            rejected = asked.judge(response)
            if not isinstance(rejected, _Rejected):
                return rejected, usage, attempt
            if attempt == 1:
                share = cached_input_share(response.usage_metadata)
                if response.served_by_fallback:
                    call = f"{call} (served by fallback {response.served_by_fallback})"
            if attempt == calls:
                logger.warning("[ProjectFold] %s: attempt %d rejected (%s); retries exhausted, cached share %s",
                               slug, attempt, rejected.summary, _percent(share))
                raise _FoldFailure(FOLD_INVALID_OUTPUT, (
                    f"retries exhausted ({attempt} calls); the first call read {_percent(share)} of its input from "
                    f"cache on {call}; the last answer failed: {rejected.summary}"))
            reason = self._no_retry(response, share) if attempt == 1 else None
            if reason is None and not self._time_for_a_call(asked.until):
                reason = NO_RETRY_NO_TIME
            if reason is not None:
                logger.warning("[ProjectFold] %s: attempt %d rejected (%s); no retry: %s, cached share %s",
                               slug, attempt, rejected.summary, reason, _percent(share))
                raise _FoldFailure(FOLD_INVALID_OUTPUT, (
                    f"no retry ({reason}); the first call read {_percent(share)} of its input from cache on {call}; "
                    f"the answer failed: {rejected.summary}"))
            logger.warning("[ProjectFold] %s: attempt %d rejected (%s); asking again, cached share %s",
                           slug, attempt, rejected.summary, _percent(share))
            # The same request grows by the rejected answer and its correction: everything before stays byte-identical.
            request = request.model_copy(update={"messages": [*request.messages, *self._correction(rejected, asked.correction(rejected))]})
        raise AssertionError("unreachable: the last attempt returns or raises")

    def _judge(self, response: LLMResponse, scrub_keys: Sequence[str]
               ) -> Union[Tuple[FoldOutput, Dict[str, Any]], _Rejected]:
        """The one judge of an answer: the parse, then the fold task's checks. Returns the fold and its object, or
        why it was rejected."""
        try:
            fold, output, text = _parse(response, scrub_keys)
        except _Unreadable as e:
            return _Rejected(e.fault, (e.problem,), e.code, e.answer)
        violations = list(self._check(fold)) if self._check is not None else []
        if violations:
            return _Rejected(FoldAnswerFault.CHECKS, tuple(f"{v.check.value}: {v.detail}" for v in violations),
                             violation_codes(violations), text)
        return fold, output

    def _no_retry(self, first: LLMResponse, share: Optional[float]) -> Optional[str]:
        """Why the first call's answer may not be asked for again, from its measured usage; None: it may."""
        if first.served_by_fallback:
            return NO_RETRY_ROTATION
        if share is None:
            return NO_RETRY_NO_USAGE
        if share < self.RETRY_MIN_CACHED_SHARE:
            return NO_RETRY_CACHE_MISS
        return None

    def _time_for_a_call(self, until: Optional[float]) -> bool:
        """The budget, counted from the start of the fold or of the pass's request, still holds one call."""
        return until is None or until - self._monotonic() >= self.CALL_TIMEOUT_S

    @staticmethod
    def _correction(rejected: _Rejected, text: str) -> List[Message]:
        """The pair a retry appends: the rejected fold text as the model's message (none when there was no text),
        then the correction `text`, keyed like the fold message. Both request-local: no later request re-sends them."""
        added: List[Message] = []
        if rejected.answer is not None:
            added.append(Message(role="model", parts=[MessagePart(text=rejected.answer)], request_local=True))
        added.append(Message(role="user", parts=[MessagePart(text=text)], request_local=True))
        return added

    def _execution(self, session: ProjectSession, frame: RequestFrame) -> AgentExecutionContext:
        """The project's setting as Smart's project turn resolves it (a pinned override); a
        frame that resolution would not have produced cannot read the cache, nor can a frame without its key. No talk follows a fold (the next
        turn starts another generation), so what it must write goes to the short cache."""
        setting = session.project.execution
        override = project_execution_override(self._resolver.context_builder, self._user_config, setting,
                                              session.project.template, talk_follows=False)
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

    @staticmethod
    def _turns(session: ProjectSession, seqs: Sequence[int]) -> List[ProjectTurn]:
        """The folded turns in the history's order (an owner turn before the turns stored while it ran): the turns block
        numbers them in the order the model reads them above it, so `keep` and `off_topic` name the turn the model saw."""
        wanted = set(seqs)
        turns = history_order([t for t in session.turns if t.seq in wanted])
        missing = sorted(wanted - {t.seq for t in turns})
        if missing:
            raise _FoldFailure(FOLD_TURNS_MISSING, f"turns {missing} are not in the session")
        return turns

    @staticmethod
    def _fold_text(session: ProjectSession, turns: Sequence[ProjectTurn], blocks: Dict[str, str], live_state: Optional[str],
                   frame: RequestFrame, instruction: str) -> str:
        """The text of the fold's one message."""
        state = session.project.session
        all_blocks: Dict[str, str] = {**blocks, "turns": render_turns_block(turns, state.kept_seqs)}
        if state_block_needed(live_state, session.state_snapshot, frame.generation, state.generation):
            all_blocks["state"] = render_state_body(live_state or "", session.project.slug, _nonce())
        return render_fold_message(instruction, all_blocks, frame.generation_key)

    def _messages(self, session: ProjectSession, turns: Sequence[ProjectTurn], text: str, frame: RequestFrame) -> List[Message]:
        """The folded turns as Smart renders the history, then the one final message with `text`."""
        # The generation's note opens the history as on every Smart request of it (the cached prefix); it is no turn,
        # so the turns block numbers the turns only and the owner's words are read from the turns alone.
        history = self._inject_timestamps(generation_history(session.project.session.thread, turns))
        history, neutralised = neutralize_history(history)
        if neutralised:
            logger.warning("[ProjectFold] neutralised %d system-tag look-alikes in history", neutralised)
        # The anchor exactly when the frame's turn sent it (a turn the playbook pilot runs sends none).
        messages = [*history, Message(role="user", parts=[MessagePart(text=text)])]
        messages = sanitize_tool_history(self._inject_user_turn_anchor(messages) if frame.turn_anchor else messages)
        # The last message is this request's own: never written to the cache (module docstring).
        return [*messages[:-1], messages[-1].model_copy(update={"request_local": True})]


def _scrub_keys(frame: RequestFrame, session: ProjectSession) -> Tuple[str, ...]:
    """An answer is scrubbed of the frame's key and, when a cut rotated it since, of the record's current key too."""
    return tuple(dict.fromkeys(k for k in (frame.generation_key, session.project.current_key) if k))


def _read_seqs(payload: Mapping[str, Any]) -> List[int]:
    seqs = payload.get("seqs")
    if not isinstance(seqs, (list, tuple)) or not seqs or not all(isinstance(s, int) for s in seqs):
        raise _FoldFailure(FOLD_BAD_INPUT, "seqs must be a non-empty list of turn numbers")
    return list(seqs)


def _read_input(payload: Mapping[str, Any]) -> Tuple[List[int], Dict[str, str], Optional[str]]:
    seqs = _read_seqs(payload)
    blocks = payload.get("blocks") or {}
    if not isinstance(blocks, dict) or not all(isinstance(v, str) for v in blocks.values()):
        raise _FoldFailure(FOLD_BAD_INPUT, "blocks must map block names to text")
    given = sorted(CODE_BLOCKS & set(blocks))
    if given:
        raise _FoldFailure(FOLD_BAD_INPUT, f"blocks {given} are built by the agent")
    live_state = payload.get("live_state")
    if live_state is not None and not isinstance(live_state, str):
        raise _FoldFailure(FOLD_BAD_INPUT, "live_state must be text")
    return seqs, dict(blocks), live_state


def _parse(response: LLMResponse, keys: Sequence[str]) -> Tuple[FoldOutput, Dict[str, Any], str]:
    """The fold object of one answer and the fold text (`_read_envelope`); `_Unreadable` also when the object does not parse."""
    data, text = _read_envelope(response, keys)
    try:
        return parse_fold_output(json.dumps(data, ensure_ascii=False)), data, text
    except ValueError as e:
        raise _Unreadable(FoldAnswerFault.UNREADABLE, "shape_error", str(e), text) from e


def _read_envelope(response: LLMResponse, keys: Sequence[str]) -> Tuple[Dict[str, Any], str]:
    """The JSON object of one answer, scrubbed of every key in `keys`, and the text taken out of full_response;
    `_Unreadable` when the answer is a working-tool call, or full_response holds no text, a JSON value instead of text, or no
    JSON object.
    `extract_structured_response` turns `\\n` escapes inside `full_response` into real line breaks, which leaves them
    raw inside the fold object's strings: `strict=False` reads them back as the line breaks they were written for."""
    calls = response.tool_calls or []
    answer = next((c for c in calls if c.name == _ANSWER_TOOL), None)
    if calls and answer is None:
        names = sorted({c.name for c in calls})
        raise _Unreadable(FoldAnswerFault.TOOL_CALL, "tool_call", f"tools called: {', '.join(names)}", None)
    text, _summary, _rich, _links = extract_structured_response(answer.args if answer else None, response.text or "")
    if text is not None and not isinstance(text, str):
        # The envelope carried a JSON value in full_response (the parser hands it back as it is): a shape fault of the
        # answer, shown back as code read it; never an error of the call, which would be a redelivery's whole session.
        kind = "object" if isinstance(text, dict) else "list" if isinstance(text, list) else "value"
        raise _Unreadable(FoldAnswerFault.UNREADABLE, "not_text",
                          f"full_response held a JSON {kind}, not text: the fold object goes in it as JSON text",
                          json.dumps(text, ensure_ascii=False, default=str))
    if not text or not text.strip():
        raise _Unreadable(FoldAnswerFault.EMPTY, "no_fold_text", "no fold text in full_response", None)
    try:
        data = json.loads(text, strict=False)
    except json.JSONDecodeError as e:
        raise _Unreadable(FoldAnswerFault.UNREADABLE, "not_json", f"the fold text is not JSON: {e}", text) from e
    scrubbed, removed = data, 0
    for key in keys:
        scrubbed, count = scrub_value(scrubbed, key)
        removed += count
    if removed:
        logger.warning("[ProjectFold] scrubbed %d key/tag spellings from the fold output", removed)
    if not isinstance(scrubbed, dict):
        raise _Unreadable(FoldAnswerFault.UNREADABLE, "not_an_object", "the fold text is not a JSON object", text)
    return scrubbed, text


def _percent(share: Optional[float]) -> str:
    return "no measured share" if share is None else f"{share * 100:.0f}%"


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


def pass_message(user_id: str, account_id: Optional[str], slug: str, seqs: Sequence[int], call: PassCall) -> AgentMessage:
    """The message the fold task sends for one request of a pass; `seqs`: all the folded turns, as the fold's own call had."""
    return AgentMessage.create(
        sender="project_fold_task", recipient=f"{AGENT_TYPE}_agent_{user_id}", intent=AgentIntent.QUERY,
        payload={"slug": slug, "seqs": list(seqs), "call": call}, context={"user_id": user_id, "account_id": account_id})


def create_project_fold_agent(*, user_id: str, execution_context: AgentExecutionContext,
                              prompt_builder: PromptBuilderPort, resolver: "TaskExecutionResolver",
                              user_config: "EffectiveConfig", sessions: "ProjectSessionService",
                              user_timezone: str = "UTC", check: Optional[FoldAnswerCheck] = None,
                              monotonic: Callable[[], float] = time.monotonic) -> ProjectFoldAgent:
    """A fold agent for one user, billed under its own id; `check` is the fold task's checks over the inputs it read
    (None: the parse alone)."""
    config = AgentConfig(
        agent_id=f"{AGENT_TYPE}_agent_{user_id}", agent_type=AGENT_TYPE, llm_model=execution_context.model_name,
        timeout_ms=PROJECT_FOLD.timeout_ms, capabilities=["project_fold"],
        metadata={"description": "The fold of a project session", "user_id": user_id})
    return ProjectFoldAgent(config=config, execution_context=execution_context, prompt_builder=prompt_builder,
                            resolver=resolver, user_config=user_config, sessions=sessions, user_timezone=user_timezone,
                            check=check, monotonic=monotonic)
