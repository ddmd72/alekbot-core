"""
Delegation Engine
=================

Reusable tool-calling loop for multi-turn LLM ↔ specialist delegation.

Owns loop mechanics, tool dispatch, and history management.
Does NOT own: LLM parameters (agent builds LLMRequest), response parsing
(agent post-processes DelegationResult), prompt assembly, or history loading.

Used by SmartResponseAgent, QuickResponseAgent, and bound channel agents.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, FrozenSet, List, Mapping, Optional, Set, Tuple, Union

from ..domain.agent import AgentErrorCode, AgentResponse, AgentStatus, DeliveryItem
from ..domain.email_open_texts import (
    LIVE_MAILBOX_NOT_CONNECTED_NOTE,
    LIVE_MAILBOX_UNAVAILABLE_NOTE,
    LIVE_NOTE_NOT_CONNECTED,
    LIVE_NOTE_UNAVAILABLE,
)
from ..domain.email_search_render import SECTION_MAIL
from ..domain.file_ref import FileRefKind
from ..domain.messaging import SmartResponse
from ..domain.untrusted_text import EXTERNAL_REMINDER, neutralize_system_tag, wrap_untrusted
from ..ports.llm_port import LLMRequest, LLMResponse, Message, ToolCall
from ..domain.llm import MessagePart, build_tool_turn
from ..domain.system_fingerprint import require_valid_key, scrub, wrap_system
from ..domain.turn_clock import (
    CURRENT_TURN_CLOCK,
    MEANWHILE_HEADER,
    WRAP_UP_NOTE,
    chat_since_lines,
    render_chat_since,
)
from ..utils.logger import logger
from ..utils.telemetry import start_span

from .agent_registry import ExecutionMode, FanoutSpec

if TYPE_CHECKING:
    from .agent_coordinator import AgentCoordinator


# ------------------------------------------------------------------ #
# Data structures                                                      #
# ------------------------------------------------------------------ #

@dataclass
class ToolResult:
    """Single tool call result collected during the loop."""
    name: str
    result_str: str
    structured_data: Any = None
    history_context: Optional[Dict[str, Any]] = None
    delivery_items: List[DeliveryItem] = field(default_factory=list)
    # One vision file, or several in order (the drive specialist opens several files in one commission,
    # DRIVE_SPECIALIST_RFC §6); build_tool_turn appends one file part per file after the tool_response.
    file_data: Optional[Union[Dict[str, Any], List[Dict[str, Any]]]] = None
    # A non-success outcome (rejection, exception, max retries, missing intent, a fan-out whose
    # primary section errored). Additive: existing callers don't read it, so their behaviour
    # is unchanged; LelikAgent reads it to skip posting a chat copy of a link found in an error string.
    failed: bool = False
    # Set when this call successfully dispatched an ASYNC intent (the coordinator returned only
    # an acknowledgement; the deliverable arrives later). Fed into DelegationResult.async_dispatches.
    async_intent: Optional[str] = None
    # The declared guidance field of this result (the project pilot's pointers on a delegated result), set by the
    # caller's `result_guidance` hook; `build_tool_turn` puts it beside `result`. None: no field.
    guidance: Optional[str] = None


DELEGATE_TOOL_NAME = "delegate_to_specialist"

# A tool the calling agent serves itself (e.g. Smart's use_skill) — never goes to the coordinator.
LocalToolHandler = Callable[[ToolCall], Awaitable[ToolResult]]
# The caller's hook on each tool result of a batch whose results go back to the model (the project pilot): the
# result's guidance field (None: none) and the notes for this run only, each appended as a text part of the user
# message that carries the batch's results (`_append_user_note`): a text part is never stored (it is not tool
# activity), so what a note carries rides only this run.
ResultGuidance = Callable[[ToolCall, ToolResult], Awaitable[Tuple[Optional[str], List[str]]]]


@dataclass
class DelegationResult:
    """Complete result from the delegation loop.

    `text` is the model's final text. On a terminal return it is any text the model wrote
    beside the terminal call; the agent uses it only when the terminal answer is empty.
    """
    text: str
    total_tokens: int
    terminal_tool_args: Optional[Dict[str, Any]] = None
    delivery_items: List[DeliveryItem] = field(default_factory=list)
    history_contexts: Optional[Dict[str, List[Any]]] = field(default=None)
    structured_data: Any = None
    messages: List[Message] = field(default_factory=list)
    failed: bool = False
    # Intents (after remap) of work dispatched successfully this run that the user will receive
    # later: ASYNC delegations, and SYNC ones that return a {"status": "started"} background
    # acknowledgement (deep_research, generate/edit_video). An empty final text after one of
    # them is not an empty answer: the result arrives separately.
    async_dispatches: List[str] = field(default_factory=list)
    # The input size of the run's LAST model call: uncached input plus both cache legs (`prompt_tokens` alone is the
    # uncached leg, src/adapters/CLAUDE.md "Usage legs"); None when that call reported no usage. A project turn's fold
    # ceiling reads it (PROJECT_CHANNELS_RFC §5.5).
    last_input_tokens: Optional[int] = None
    # The calls sent beside the returned answer (the terminal call's siblings, or the wrap-up's calls beside its answer)
    # and their results, as a model message and the tool results answering it, for the turn's record only (a project
    # turn's tool activity): never in `messages`, which hold what the model read, and empty when the answer came alone.
    # A repair round's calls are in `messages` already.
    terminal_round: List[Message] = field(default_factory=list)


def _input_tokens(usage: Any) -> Optional[int]:
    """Every input leg of one call's usage, or None without usage."""
    if usage is None:
        return None
    return int(usage.prompt_tokens) + int(usage.cache_read_tokens) + int(usage.cache_creation_tokens)


_CHILD_CANCELLED = "the specialist was cancelled"


def _gathered_failure(result: BaseException) -> str:
    """The error text of a gathered child (a tool call, a fan-out leg) that ended in `result`.

    A child's own `CancelledError` (a cancel or timeout inside the specialist, not of this turn) is a failure of that
    child like any exception: it must not crash the batch or wipe the siblings' answers. When the task running the
    gather is itself being cancelled (`cancelling()`: the turn was cancelled), the cancel propagates; so does any other
    `BaseException` (KeyboardInterrupt, SystemExit)."""
    if isinstance(result, asyncio.CancelledError):
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            logger.info("[DelegationEngine] Turn cancelled while its tool calls ran; propagating the cancel")
            raise result
        return _CHILD_CANCELLED
    if not isinstance(result, Exception):
        logger.error("[DelegationEngine] Tool call raised %s; propagating", type(result).__name__)
        raise result
    return str(result)


# ------------------------------------------------------------------ #
# Result formatting                                                    #
# ------------------------------------------------------------------ #

_FANOUT_LABELS: Dict[str, str] = {
    "search_web": "Web Search",
    "maps_query": "Maps",
}


def _fanout_name(intent: str) -> str:
    """Display name of a fan-out specialist."""
    return _FANOUT_LABELS.get(intent, intent)


def _fanout_label(intent: str, primary: bool = False) -> str:
    """Human-readable label for fan-out result sections."""
    name = _fanout_name(intent)
    return f"Primary specialist: {name}" if primary else f"Additional specialist: {name}"


def _format_result(intent: str, result: Any) -> str:
    """Format AgentResponse.result into a string for the LLM tool_response."""
    if intent == "search_emails":
        return _format_email_search_compact(result)
    if isinstance(result, SmartResponse):
        return result.text
    if isinstance(result, list):
        return "\n".join(str(item) for item in result)
    return str(result)


_BUDGET_ENDED_RESULT = "not finished: turn budget ended"
# A call sent beside the answer that had not answered when the turn's time ran out: it was started, so it may have been
# done; nothing says it was not.
_NOT_CONFIRMED_RESULT = ("Tool note: not confirmed: the turn's time ran out before this call answered, so it may or "
                         "may not have been done.")


def _reply_held_note(terminal_tool: str) -> str:
    """The terminal call's result in a repair round (terminal_tool_co_emitted_calls.md): the reply was held back because
    a call of the same round was refused, so the model fixes that and replies again. Claims nothing was sent."""
    return (f"Tool note: this reply was not sent to the user. A call you made in the same round was refused or failed, "
            "and the result of every call of that round is beside this one. What a result says was done or written is "
            "done: repeat none of it. Where a call answers item by item, send again only the items it marks refused, "
            "fixed as their reasons say, never the items it marks written. Then call "
            f"{terminal_tool} again with the reply, changed wherever it spoke of what was refused.")


@dataclass(frozen=True)
class _HeldReply:
    """The reply held back for the repair round, its arguments scrubbed of the turn key: the turn's answer of last resort
    when the repair does not end in a new answer."""
    args: Dict[str, Any]
    text: str


def _note_temp_files(paths: List[str], results: List["ToolResult"]) -> None:
    """Remember the temp files tool results carry (a native open's `file_data["path"]`) so `execute` removes them."""
    for result in results:
        data = result.file_data
        for entry in (data if isinstance(data, list) else [data]):
            path = entry.get("path") if isinstance(entry, dict) else None
            if path:
                paths.append(path)


def _remove_temp_files(paths: List[str]) -> None:
    for path in paths:
        try:
            os.unlink(path)
        except FileNotFoundError:
            logger.debug("[DelegationEngine] temp file already gone: %s", path)
        except OSError as exc:
            logger.warning("[DelegationEngine] temp file not removed: %s (%s)", path, exc)


def _append_user_note(history: List[Message], text: str, *, project: bool = False,
                      third_party: bool = False) -> None:
    """Add a marker note without creating two user messages in a row.

    After a tool turn the history ends in a user message carrying tool results; the note
    becomes a text part of that message (plan delta D6). The last message is replaced,
    never mutated — it may be shared with the agent's base request.

    A note that joins a message laid out as a project turn (it already carries turn-local parts: the own words, then
    this turn's parts) is turn-local too, after the own words and outside the cached prefix (PROJECT_CHANNELS_RFC §5.3).
    In a project request (`project`, the request's `project_layout`) a note on a tool-results message is turn-local
    as well: a model with a per-turn developer channel sends it there, never in the stored items
    (NATIVE_TURN_HISTORY_RFC §4.1). `third_party` marks outside text (what arrived while a long turn ran), which stays
    a user item. Every other message (the main chat's) gets an unmarked part, as before.
    """
    if history and history[-1].role == "user":
        last = history[-1]
        turn_local = any(p.turn_local for p in last.parts) or (
            project and any(p.tool_response for p in last.parts))
        note = MessagePart(text=text, turn_local=turn_local, third_party=third_party and turn_local)
        history[-1] = last.model_copy(update={"parts": [*last.parts, note]})
        return
    history.append(Message(role="user", parts=[MessagePart(text=text)]))


def normalize_delegate_context(raw: Any) -> Dict[str, Any]:
    """The model may send `context` as free text; it becomes {"reasoning": text}.

    Always a new dict: the coordinator writes the resolved `file_content` into it, and the model's own
    `tool_call.args["context"]` (which `build_tool_turn` puts into history) must not carry the file text.
    """
    if isinstance(raw, str) and raw:
        return {"reasoning": raw}
    return dict(raw) if isinstance(raw, dict) else {}


_SPECIALIST_TIMEOUT_TEXT = (
    "Tool error: the specialist did not finish within its time limit, so its result is unknown: not empty, "
    "and for a change it was asked to make, not known either way. Do not tell the user that what they asked "
    "about is absent or that the change was not made; say it did not finish."
)


def fold_misplaced_args(
    args: Dict[str, Any], context_params: Dict[str, Any], declared: Any,
) -> Dict[str, Any]:
    """Move top-level delegate args the model put beside `intent`/`query` into `context`.

    A key the resolved intent declares in its `context_schemas` is a context key: it moves into the context unless
    the context already holds it (the model's own context copy wins). Any other extra key stays dropped, and the log
    names it (names only, never values). `declared` is whatever the coordinator reports; anything but a collection of
    key names counts as "nothing declared".
    """
    extras = [k for k in args if k not in ("intent", "query", "context")]
    if not extras:
        return context_params
    names = frozenset(declared) if isinstance(declared, (set, frozenset, list, tuple, dict)) else frozenset()
    folded = dict(context_params)
    dropped: List[str] = []
    for key in extras:
        if key in names:
            folded.setdefault(key, args[key])
        else:
            dropped.append(str(key))
    if dropped:
        logger.info("[DelegationEngine] delegate args outside context and undeclared by the intent dropped: %s", dropped)
    return folded


def _email_nonce() -> str:
    return secrets.token_hex(8)


_LIVE_NOTE_TEXTS = {
    LIVE_NOTE_NOT_CONNECTED: LIVE_MAILBOX_NOT_CONNECTED_NOTE,
    LIVE_NOTE_UNAVAILABLE: LIVE_MAILBOX_UNAVAILABLE_NOTE,
}


def _format_email_search_compact(result: Any, nonce: Callable[[], str] = _email_nonce) -> str:
    """Compact text representation of email search results for the LLM.

    Every line that carries the sender's text goes inside an `<external_content>` wrapper after its reminder
    (EXTERNAL_FILES_RFC §4.6, P14); the tool's own statements and hints stay outside. The result carries an `index`
    block (email index v2): its sections come in print
    order, a tool section printed as it is and each mail section (card lines, fold lines) in a wrapper of its own; the
    head that tells Smart to open a mail before quoting it is the tool's instruction, so it never sits inside one."""
    if not isinstance(result, str):
        return str(result)
    try:
        parsed = json.loads(result)
    except (ValueError, TypeError):
        return result
    if not isinstance(parsed, dict):
        return result
    index = parsed.get("index") if isinstance(parsed.get("index"), dict) else None
    fresh = parsed.get("fresh")
    by_key = parsed.get("by_key") or []
    notes = parsed.get("notes") or []
    if index is None and fresh is None and not by_key and not notes:
        return result

    # Sections in print order. Each list's sender/subject/snippet lines sit in its OWN wrapper (a fresh nonce per
    # block); every statement of the tool (intro, status, "none", truncation, notes, hints) stays outside.
    body: List[str] = []
    wrappers = 0
    header_lines_printed = 0
    ids_printed = 0
    index_has_attachments = False

    def wrapped(lines: List[str]) -> str:
        nonlocal wrappers
        wrappers += 1
        return wrap_untrusted("\n".join(lines), nonce=nonce(), store=FileRefKind.EMAIL, ref="", label="")

    def header_lines(items: List[Dict[str, Any]]) -> List[str]:
        out: List[str] = []
        for h in items:
            out.append(f"• [{h.get('email_id', '?')}] {h.get('from', '?')} | {h.get('date', '?')} | "
                       f"{h.get('subject', '')}")
            snippet = h.get("snippet") or ""
            if snippet:
                out.append(f"  → {snippet[:150]}")
        return out

    if index is not None:
        for kind, text in index.get("sections") or []:
            body.append(wrapped(text.split("\n")) if kind == SECTION_MAIL else text)
        ids_printed += len(index.get("shown_ids") or [])
        index_has_attachments = bool(index.get("has_attachments"))

    if fresh is not None:
        since, until, tz = fresh.get("since"), fresh.get("until"), fresh.get("tz", "UTC")
        fresh_emails = fresh.get("emails") or []
        listed = fresh.get("listed", len(fresh_emails))
        if listed == 0:
            body.append(f"No mail in the live mailbox since {since}." if since
                        else "The live mailbox listing returned no mail.")
        elif not fresh_emails:
            body.append(f"Recent mail from the live mailbox since {since}: all of it is already listed above." if since
                        else "Recent mail from the live mailbox: all of it is already listed above.")
        else:
            if since:
                window = f"since {since}" + (f" until {until}" if until else "")
                body.append(f"Recent mail from the live mailbox {window} ({tz}), newest first, headers only "
                            "(sender, subject, first line); promotions, spam and trash are not listed:")
            else:
                body.append("Recent mail from the live mailbox, newest first, headers only (sender, subject, first "
                            "line); promotions, spam and trash are not listed:")
            body.append(wrapped(header_lines(fresh_emails)))
            header_lines_printed += len(fresh_emails)
            ids_printed += len(fresh_emails)
        if fresh.get("truncated"):
            body.append("Only the newest 100 were fetched; older mail in this window is not listed.")

    for group in by_key:
        heading = f"Matches for \"{group.get('key', '')}\" (any date):"
        group_emails = group.get("emails") or []
        listed = group.get("listed", len(group_emails))
        if listed == 0:
            body.append(f"{heading} none.")
        elif not group_emails:
            body.append(f"{heading} all already listed above.")
        else:
            body.append(heading)
            body.append(wrapped(header_lines(group_emails)))
            header_lines_printed += len(group_emails)
            ids_printed += len(group_emails)
        if group.get("truncated"):
            body.append("(more exist than the 20 fetched)")

    parts: List[str] = []
    if wrappers:
        parts.append(EXTERNAL_REMINDER)
    parts.extend(body)
    for kind in notes:
        text = _LIVE_NOTE_TEXTS.get(kind)
        if text:
            parts.append(text)
    hints: List[str] = []
    if ids_printed:
        hints.append("To read email body: delegate get_email_details with context={\"email_id\": \"<id from above>\"}")
    if index_has_attachments:
        hints.append("To read attachment: delegate open_email_attachment with context={\"email_id\": \"<id>\"} (an "
                     "index line counts its files and does not name them: with one file it opens, with several the "
                     "answer lists them to choose from)")
    if header_lines_printed:
        hints.append("A header line has no body and no attachment names: read the email with get_email_details "
                     "before relying on it or opening its attachments.")
    if hints:
        parts.append("\n" + "\n".join(hints))
    return "\n".join(parts)


# ------------------------------------------------------------------ #
# Engine                                                               #
# ------------------------------------------------------------------ #

def _scrub_args(value: Any, key: str) -> Tuple[Any, int]:
    """Remove the turn key from a tool-call argument tree; returns (new value, removals)."""
    if isinstance(value, str):
        return scrub(value, key)
    if isinstance(value, dict):
        out: Dict[Any, Any] = {}
        total = 0
        for k, v in value.items():
            if isinstance(k, str):
                k, n = scrub(k, key)
                total += n
            new_v, n = _scrub_args(v, key)
            total += n
            out.setdefault(k, new_v)
        return out, total
    if isinstance(value, (list, tuple)):
        items = [_scrub_args(v, key) for v in value]
        return type(value)(i[0] for i in items), sum(i[1] for i in items)
    return value, 0


def _scrub_tool_calls(
    response: LLMResponse, key: str, terminal_tool: Optional[str],
    calling_agent_id: str, turn: int,
) -> LLMResponse:
    """Scrub the key from every non-terminal tool call's name and args (terminal = the reply)."""
    total = 0
    calls = []
    for tc in response.tool_calls:
        if tc.name == terminal_tool:
            calls.append(tc)
            continue
        new_args, n = _scrub_args(tc.args, key)
        new_name, n_name = scrub(tc.name, key)
        n += n_name
        total += n
        calls.append(tc.model_copy(update={"args": new_args, "name": new_name}) if n else tc)
    if total:
        logger.warning(
            "🔑 [DelegationEngine] turn-key scrub: %s removal(s) in tool-call arguments (caller=%s, turn=%s)",
            total, calling_agent_id, turn,
        )
    return response.model_copy(update={"tool_calls": calls})


class DelegationEngine:
    """Reusable multi-turn tool-calling loop.

    The engine controls iteration, tool dispatch, and history management.
    The agent controls LLM parameters (via base_request) and result parsing
    (via post-processing DelegationResult).
    """

    def __init__(self, coordinator: AgentCoordinator) -> None:
        self._coordinator = coordinator
        self._mode_cache: Dict[str, Any] = {}

    async def execute(
        self,
        call_llm: Callable[[LLMRequest, int], Awaitable[LLMResponse]],
        base_request: LLMRequest,
        context: Dict[str, Any],
        max_turns: int,
        terminal_tool: Optional[str] = None,
        intent_remap: Optional[Dict[str, str]] = None,
        intent_fanout: Optional[Dict[str, FanoutSpec]] = None,
        calling_agent_id: str = "delegation_engine",
        max_retries: int = 1,
        retry_backoff: float = 1.0,
        local_tools: Optional[Mapping[str, LocalToolHandler]] = None,
        use_turn_clock: bool = False,
        allow_delegation: bool = True,
        turn_key: Optional[str] = None,
        offered_intents: FrozenSet[str] = frozenset(),
        result_guidance: Optional[ResultGuidance] = None,
        repair_refused_siblings: bool = False,
    ) -> DelegationResult:
        """Run the delegation loop, wrapped in a ``delegation.loop`` tracing span.

        ``result_guidance``: the caller's hook on each tool result fed back to the model (the project pilot's
        guidance field and its placed bodies as notes); None (every caller but the pilot's Smart) changes nothing.

        ``repair_refused_siblings``: when a call co-emitted with the terminal call is refused or fails, hold the reply
        back once per run and give the model one more round with every result of that round
        (terminal_tool_co_emitted_calls.md, "The repair round"). Smart passes True; every other caller keeps the
        terminal answer as it came.

        ``offered_intents``: the intent names the caller's delegate tool offers; an intent name the model calls as a
        top-level tool is told to go through ``delegate_to_specialist`` only when it is in this set (no set, no hint).

        Thin instrumentation wrapper — the validated loop body lives untouched in
        ``_execute_loop`` so the span context is active across every turn. Each
        turn's ``llm.call`` and each specialist ``delegation`` span nest under it.
        """
        with start_span("delegation.loop", {
            "delegation.agent_id": calling_agent_id,
            "delegation.max_turns": max_turns,
            "delegation.terminal_tool": terminal_tool or "none",
        }):
            temp_files: List[str] = []
            try:
                return await self._execute_loop(
                    call_llm=call_llm,
                    base_request=base_request,
                    context=context,
                    max_turns=max_turns,
                    terminal_tool=terminal_tool,
                    intent_remap=intent_remap,
                    intent_fanout=intent_fanout,
                    calling_agent_id=calling_agent_id,
                    max_retries=max_retries,
                    retry_backoff=retry_backoff,
                    local_tools=local_tools,
                    use_turn_clock=use_turn_clock,
                    allow_delegation=allow_delegation,
                    turn_key=turn_key,
                    temp_files=temp_files,
                    offered_intents=offered_intents,
                    result_guidance=result_guidance,
                    repair_refused_siblings=repair_refused_siblings,
                )
            finally:
                _remove_temp_files(temp_files)

    async def _execute_loop(
        self,
        call_llm: Callable[[LLMRequest, int], Awaitable[LLMResponse]],
        base_request: LLMRequest,
        context: Dict[str, Any],
        max_turns: int,
        terminal_tool: Optional[str] = None,
        intent_remap: Optional[Dict[str, str]] = None,
        intent_fanout: Optional[Dict[str, FanoutSpec]] = None,
        calling_agent_id: str = "delegation_engine",
        max_retries: int = 1,
        retry_backoff: float = 1.0,
        local_tools: Optional[Mapping[str, LocalToolHandler]] = None,
        use_turn_clock: bool = False,
        allow_delegation: bool = True,
        turn_key: Optional[str] = None,
        temp_files: Optional[List[str]] = None,
        offered_intents: FrozenSet[str] = frozenset(),
        result_guidance: Optional[ResultGuidance] = None,
        repair_refused_siblings: bool = False,
    ) -> DelegationResult:
        """Run the delegation loop.

        Args:
            call_llm: Agent's _call_llm method (handles billing + debug).
            base_request: LLMRequest built by the agent. Engine updates only
                          ``messages`` each turn — schema, thinking
                          etc. stay as the agent configured them.
            context: Message context dict (from message.context). Passed through
                     to coordinator on each delegation call.
            max_turns: Maximum delegation iterations.
            terminal_tool: Optional tool name that signals loop termination
                           (e.g. "deliver_response" for Smart).
            intent_remap: Optional dispatch-time intent substitution.
            intent_fanout: Optional dispatch-time 1:N expansion.
                           e.g. {"search_web": FanoutSpec(intents=["maps_query"],
                           hint="...")} dispatches both in parallel and merges
                           results into one tool response with the hint.
            calling_agent_id: For coordinator logging.
            max_retries: Retries per individual tool dispatch.
            retry_backoff: Seconds between retries.
            local_tools: Optional name → handler map for tools the calling agent
                         serves itself (e.g. Smart's use_skill). A call whose
                         name is in this map goes straight to its handler and
                         never reaches the coordinator.
            use_turn_clock: Opt-in to the shared ``CURRENT_TURN_CLOCK`` (wrap-up
                            turn, step tracking). The ContextVar is ambient and
                            would otherwise leak into a specialist's own nested
                            DelegationEngine (e.g. DomainResearcherAgent run
                            SYNC from Smart) — that engine would wrap up early
                            on the orchestrator's reserve and stomp its
                            ``clock.step``. Only the orchestrator that owns the
                            clock (SmartResponseAgent) passes True.
            allow_delegation: False for an agent with local tools only (the drive
                              specialist, DRIVE_SPECIALIST_RFC §5.4): delegate_to_specialist
                              is not declared, so a stray call gets the unknown-tool answer
                              and never reaches the coordinator.
            turn_key: The orchestrator's key for this attempt (SYSTEM_TURN_FINGERPRINT_RFC §4.8),
                      held for the whole run: the keyed notes, the argument scrub and the
                      tool-result hygiene use it. None (every specialist) = none of
                      them. Never forwarded to dispatch, the coordinator or context.
        """
        if turn_key is not None:
            require_valid_key(turn_key)
        spent_files: List[str] = temp_files if temp_files is not None else []
        history = list(base_request.messages)
        total_tokens = 0
        accumulated_contexts: Dict[str, List[Any]] = {}
        all_delivery_items: List[DeliveryItem] = []
        all_async: List[str] = []
        accumulated_structured: Any = None
        last_input: Optional[int] = None
        remap = intent_remap or {}
        fanout = intent_fanout or {}
        local = dict(local_tools or {})
        clock = CURRENT_TURN_CLOCK.get() if use_turn_clock else None
        # Set when a tool batch ran out of budget: the next call is the wrap-up even if
        # the clock's integer rounding still leaves it a hair outside the reserve.
        budget_out = False
        # The reply held back for the run's one repair round (repair_refused_siblings). Once set it is the turn's answer
        # of last resort: every way the repair fails to end in a new answer (a raise, the turn cap, a wrap-up or a reply
        # with no answer) returns it, so the caller never rotates or falls back over writes already done
        # (terminal_tool_co_emitted_calls.md, "The held reply").
        held: Optional[_HeldReply] = None

        def held_result(reply: _HeldReply, reason: str) -> DelegationResult:
            logger.warning(
                "held_reply_returned reason=%s caller=%s", reason, calling_agent_id,
                extra={"event": "held_reply_returned", "reason": reason, "calling_agent_id": calling_agent_id},
            )
            return DelegationResult(
                text=reply.text, total_tokens=total_tokens, terminal_tool_args=dict(reply.args),
                delivery_items=all_delivery_items, history_contexts=accumulated_contexts or None,
                structured_data=accumulated_structured, messages=history, async_dispatches=list(all_async),
                last_input_tokens=last_input,
            )

        try:
            for turn in range(max_turns):
                if clock is not None and clock.marked:
                    await self._append_chat_since(clock, history, turn_key, project=base_request.project_layout)
                wrap_up = clock is not None and (
                    budget_out or clock.in_reserve() or turn == max_turns - 1
                )
                if wrap_up:
                    _append_user_note(history, wrap_system(WRAP_UP_NOTE, turn_key) if turn_key else WRAP_UP_NOTE,
                                      project=base_request.project_layout)
                # Build request with current history
                request = base_request.model_copy(update={"messages": history})
                if wrap_up:
                    request = request.model_copy(update={"timeout": clock.wrap_up_timeout()})
                if clock is not None:
                    clock.step = "thinking"

                logger.info(
                    "🔄 [DelegationEngine] Turn %s/%s (history=%s msgs, caller=%s)",
                    turn + 1, max_turns, len(history), calling_agent_id,
                )

                response: LLMResponse = await call_llm(request, turn + 1)
                if turn_key and response.tool_calls:
                    response = _scrub_tool_calls(
                        response, turn_key, terminal_tool, calling_agent_id, turn + 1,
                    )

                # TEMP tool-id tracing (2026-06-29 tool_use_id orphan hunt): does the LIVE
                # response carry tool-call ids? Pinpoints whether id loss is at parse-time
                # (SDK/adapter) vs downstream history handling.
                if response.tool_calls:
                    logger.info(
                        "🔎 [DelegationEngine] turn %s live response: raw_content=%s tool_calls=%s",
                        turn + 1, response.raw_content is not None,
                        [(tc.name, tc.thought_signature) for tc in response.tool_calls],
                    )

                if response.usage_metadata:
                    total_tokens += response.usage_metadata.total_tokens
                last_input = _input_tokens(response.usage_metadata)

                if wrap_up:
                    # The calls sent with the wrap-up's answer (a terminal call's siblings, or every call beside a text
                    # answer) are dispatched as the terminal branch dispatches its siblings, so the records sent with the
                    # final reply are not lost; there is no budget left for a repair round, so a refusal is only recorded.
                    beside = self._beside_wrap_up_answer(response, terminal_tool)
                    wrap_round: List[Message] = []
                    if beside:
                        beside_results, _cut = await self._execute_tool_calls_bounded(
                            tool_calls=beside,
                            timeout=clock.wrap_up_timeout() if clock is not None else None,
                            context=context,
                            intent_remap=remap,
                            intent_fanout=fanout,
                            calling_agent_id=calling_agent_id,
                            max_retries=max_retries,
                            retry_backoff=retry_backoff,
                            local_tools=local,
                            terminal_tool=terminal_tool,
                            allow_delegation=allow_delegation,
                            offered_intents=offered_intents,
                        )
                        _note_temp_files(spent_files, beside_results)
                        # Nobody reads these results: a local tool must not leave a body in history never followed.
                        beside_results = [
                            replace(r, history_context=None) if r.name in local else r for r in beside_results
                        ]
                        all_async.extend(r.async_intent for r in beside_results if r.async_intent)
                        accumulated_structured = self._accumulate_tool_metadata(
                            beside_results, accumulated_contexts, all_delivery_items, accumulated_structured,
                        )
                        wrap_round = build_tool_turn(
                            response.model_copy(update={"tool_calls": beside, "raw_content": None}),
                            self._turn_entries(beside, beside_results, turn_key, calling_agent_id, turn + 1))
                    wrapped = self._wrap_up_result(response, terminal_tool, total_tokens,
                                                   all_delivery_items, accumulated_contexts,
                                                   accumulated_structured, history,
                                                   async_dispatches=all_async, last_input_tokens=last_input,
                                                   terminal_round=wrap_round)
                    if wrapped.failed and held is not None:
                        return held_result(held, "wrap_up_no_answer")
                    return wrapped

                # --- Terminal tool check ---
                if terminal_tool and response.tool_calls:
                    terminal_call = next(
                        (tc for tc in response.tool_calls if tc.name == terminal_tool),
                        None,
                    )
                    if terminal_call:
                        logger.info(
                            "🔄 [DelegationEngine] Turn %s — terminal tool '%s' received",
                            turn + 1, terminal_tool,
                        )
                        # The model may commit to work in the SAME turn it delivers its
                        # answer, and that is a legitimate shape rather than a malformed
                        # turn: GrokAdapter synthesizes the terminal tool as a REAL
                        # function (constrained JSON and function calling compete on xAI
                        # — see grok_adapter.py), so "dispatch the page generation AND
                        # say one line in chat" arrives as two tool calls in one batch.
                        # Returning here without dispatching them dropped the work
                        # silently — the 2026-08-17 briefing composed a full newspaper,
                        # called create_html_page next to deliver_response, and no page
                        # was ever enqueued.
                        #
                        # Their results are not fed back when every one of them went through: the model has already
                        # written its answer. We still dispatch them, because the model COMMITTED to them — an async
                        # generation hop must reach its queue, and a delete_file or a document save must actually happen.
                        # A refused or failed one holds the reply back once when the caller asks for it
                        # (repair_refused_siblings): the round goes into history as a normal tool turn, the terminal call
                        # answered by a note that the reply was not sent, and the model replies again having read every
                        # result. Filtering by name (not identity) also drops a duplicate terminal call instead of
                        # dispatching it as an empty-intent delegation.
                        siblings = [
                            tc for tc in response.tool_calls if tc.name != terminal_tool
                        ]
                        sibling_round: List[Message] = []
                        if siblings:
                            self._warn_sync_siblings(
                                siblings, remap, terminal_tool, turn + 1, calling_agent_id,
                            )
                            logger.info(
                                "🔄 [DelegationEngine] Turn %s — dispatching %s co-emitted "
                                "call(s) before returning: %s",
                                turn + 1, len(siblings), [tc.name for tc in siblings],
                            )
                            # Bounded like an ordinary batch: past the budget the reply goes out anyway, and the calls
                            # still running are recorded as not confirmed (they may have been done), never as not done.
                            sibling_results, cut = await self._execute_tool_calls_bounded(
                                tool_calls=siblings,
                                timeout=clock.call_timeout() if clock is not None else None,
                                context=context,
                                intent_remap=remap,
                                intent_fanout=fanout,
                                calling_agent_id=calling_agent_id,
                                max_retries=max_retries,
                                retry_backoff=retry_backoff,
                                local_tools=local,
                                terminal_tool=terminal_tool,
                                allow_delegation=allow_delegation,
                                offered_intents=offered_intents,
                            )
                            _note_temp_files(spent_files, sibling_results)
                            repair = (repair_refused_siblings and held is None and not cut
                                      and any(r.failed for r in sibling_results))
                            if not repair:
                                # Nobody reads these results: a local tool (use_skill) must not leave a body in history
                                # that was never followed.
                                sibling_results = [
                                    replace(r, history_context=None) if r.name in local else r
                                    for r in sibling_results
                                ]
                            all_async.extend(r.async_intent for r in sibling_results if r.async_intent)
                            accumulated_structured = self._accumulate_tool_metadata(
                                sibling_results,
                                accumulated_contexts,
                                all_delivery_items,
                                accumulated_structured,
                            )
                            entries = self._turn_entries(siblings, sibling_results, turn_key, calling_agent_id, turn + 1)
                            if repair:
                                # The held reply enters history and the turn's record as the final reply would leave
                                # the turn: with the turn key scrubbed from its arguments (`_scrub_tool_calls` skips the
                                # terminal call, whose args Smart scrubs only when it returns as the answer).
                                response = self._scrub_terminal_calls(response, terminal_tool, turn_key)
                                held_call = next(tc for tc in response.tool_calls if tc.name == terminal_tool)
                                held = _HeldReply(args=dict(held_call.args or {}), text=response.text or "")
                                logger.warning(
                                    "terminal_repair_round turn=%s terminal=%s refused=%s caller=%s",
                                    turn + 1, terminal_tool,
                                    [r.name for r in sibling_results if r.failed], calling_agent_id,
                                    extra={"event": "terminal_repair_round", "calling_agent_id": calling_agent_id},
                                )
                                answered = iter(entries)
                                history.extend(build_tool_turn(response, [
                                    (tc, _reply_held_note(terminal_tool)) if tc.name == terminal_tool
                                    else next(answered)
                                    for tc in response.tool_calls
                                ]))
                                continue
                            sibling_round = build_tool_turn(
                                response.model_copy(update={"tool_calls": siblings, "raw_content": None}), entries)
                        return DelegationResult(
                            text=response.text or "",
                            total_tokens=total_tokens,
                            terminal_tool_args=terminal_call.args or {},
                            delivery_items=all_delivery_items,
                            history_contexts=accumulated_contexts or None,
                            structured_data=accumulated_structured,
                            messages=history,
                            async_dispatches=list(all_async),
                            last_input_tokens=last_input,
                            terminal_round=sibling_round,
                        )

                # --- No tool calls → final text response ---
                if not response.tool_calls:
                    if held is not None and not (response.text or "").strip():
                        return held_result(held, "empty_answer")
                    logger.info(
                        "🔄 [DelegationEngine] Turn %s — no tool calls, returning text (%s chars)",
                        turn + 1, len(response.text or ""),
                    )
                    return DelegationResult(
                        text=response.text or "",
                        total_tokens=total_tokens,
                        delivery_items=all_delivery_items,
                        history_contexts=accumulated_contexts or None,
                        structured_data=accumulated_structured,
                        messages=history,
                        async_dispatches=list(all_async),
                        last_input_tokens=last_input,
                    )

                # --- Execute tool calls (one parallel batch) ---
                logger.info(
                    "🔄 [DelegationEngine] Turn %s — dispatching %s tool call(s)",
                    turn + 1, len(response.tool_calls),
                )
                if clock is not None:
                    clock.step = "tool: " + ", ".join(sorted({tc.name for tc in response.tool_calls}))
                batch = self._execute_tool_calls(
                    tool_calls=response.tool_calls,
                    context=context,
                    intent_remap=remap,
                    intent_fanout=fanout,
                    calling_agent_id=calling_agent_id,
                    max_retries=max_retries,
                    retry_backoff=retry_backoff,
                    local_tools=local,
                    terminal_tool=terminal_tool,
                    allow_delegation=allow_delegation,
                    offered_intents=offered_intents,
                )
                if clock is None:
                    tool_results = await batch
                else:
                    # A batch started just before the reserve must not eat the wrap-up's time.
                    try:
                        tool_results = await asyncio.wait_for(batch, timeout=clock.call_timeout())
                    except asyncio.TimeoutError:
                        logger.warning(
                            "⏳ [DelegationEngine] Turn %s — tool batch %s cut at the turn budget; "
                            "wrap-up next",
                            turn + 1, [tc.name for tc in response.tool_calls],
                        )
                        tool_results = [
                            ToolResult(name=tc.name, result_str=_BUDGET_ENDED_RESULT, failed=True)
                            for tc in response.tool_calls
                        ]
                        budget_out = True

                _note_temp_files(spent_files, tool_results)
                # --- Accumulate metadata ---
                all_async.extend(r.async_intent for r in tool_results if r.async_intent)
                accumulated_structured = self._accumulate_tool_metadata(
                    tool_results,
                    accumulated_contexts,
                    all_delivery_items,
                    accumulated_structured,
                )

                # --- Append model message + tool responses to history ---
                # Guard: tool_calls and tool_results must be 1:1. zip() would silently
                # truncate on a skew, leaving a tool_use with no tool_result (or vice
                # versa) — exactly the shape Anthropic rejects with a 400 on the next
                # turn. Surface it loudly instead of corrupting history silently.
                if len(tool_results) != len(response.tool_calls):
                    logger.error(
                        "❌ [DelegationEngine] Turn %s — tool_call/tool_result count "
                        "mismatch: %s calls vs %s results (caller=%s). History tool "
                        "turn will be skewed; downstream Claude request may 400.",
                        turn + 1, len(response.tool_calls), len(tool_results),
                        calling_agent_id,
                    )
                notes: List[str] = []
                if result_guidance is not None:
                    # One hook per result, all at once, results in call order: three specialist results of one batch
                    # would otherwise rank one after the other before the next model call. This gather is over hooks,
                    # not tool calls, so `_gathered_failure` does not apply; a hook's exception propagates.
                    pairs = list(zip(response.tool_calls, tool_results))
                    if clock is None:
                        hooked = await asyncio.gather(*(result_guidance(tc, tr) for tc, tr in pairs))
                    else:
                        # The ranking inside the hooks runs under the turn's clock like the tools do. Past it, only the
                        # hooks still running are cancelled: a finished hook has already pointed its chains and placed
                        # its bodies, so its guidance is kept; the cut ones' results go back unguided.
                        hook_tasks = [asyncio.ensure_future(result_guidance(tc, tr)) for tc, tr in pairs]
                        try:
                            await asyncio.wait(hook_tasks, timeout=clock.call_timeout())
                        except asyncio.CancelledError:
                            for t in hook_tasks:
                                t.cancel()
                            raise
                        pending = [t for t in hook_tasks if not t.done()]
                        for t in pending:
                            t.cancel()
                        if pending:
                            await asyncio.gather(*pending, return_exceptions=True)
                            logger.warning("⏳ [DelegationEngine] Turn %s — result guidance cut at the turn budget; "
                                           "%s of %s results go back unguided", turn + 1, len(pending), len(hook_tasks))
                        # A finished hook's exception propagates, as under gather.
                        hooked = [(None, []) if t in pending else t.result() for t in hook_tasks]
                    guided = []
                    for tr, (guidance, extra) in zip(tool_results, hooked):
                        guided.append(replace(tr, guidance=guidance) if guidance else tr)
                        notes.extend(extra)
                    tool_results = guided
                turn_entries = self._turn_entries(response.tool_calls, tool_results, turn_key, calling_agent_id, turn + 1)
                history.extend(build_tool_turn(response, turn_entries))
                for note in notes:
                    _append_user_note(history, note, project=base_request.project_layout)

            # Max turns exhausted
            if held is not None:
                return held_result(held, "turn_cap")
            logger.warning(
                "⚠️ [DelegationEngine] Max turns (%s) exhausted for %s",
                max_turns, calling_agent_id,
            )
            return DelegationResult(
                text="",
                total_tokens=total_tokens,
                delivery_items=all_delivery_items,
                history_contexts=accumulated_contexts or None,
                structured_data=accumulated_structured,
                messages=history,
                failed=True,
                async_dispatches=list(all_async),
                last_input_tokens=last_input,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if held is None:
                raise
            # A repair round that raised (a provider error, a transcript lock that would make the caller rotate and
            # run the turn again over writes already done) ends the turn with the held reply.
            logger.warning("[DelegationEngine] repair round raised %s: %s", type(exc).__name__, exc, exc_info=True)
            return held_result(held, "error")

    @staticmethod
    def _scrub_terminal_calls(response: LLMResponse, terminal_tool: Optional[str],
                              turn_key: Optional[str]) -> LLMResponse:
        """`response` with the turn key scrubbed from every terminal call's arguments (the other calls are scrubbed on
        arrival). `raw_content` is the provider's own record of what its model wrote and is replayed as it came within
        the turn; what the turn stores is rendered from the calls."""
        if not turn_key:
            return response
        calls = []
        for tc in response.tool_calls:
            if tc.name == terminal_tool:
                args, _ = _scrub_args(tc.args or {}, turn_key)
                tc = tc.model_copy(update={"args": args})
            calls.append(tc)
        return response.model_copy(update={"tool_calls": calls})

    @staticmethod
    def _turn_entries(tool_calls: List[ToolCall], tool_results: List[ToolResult], turn_key: Optional[str],
                      calling_agent_id: str, turn: int) -> List[Tuple[Any, ...]]:
        """`build_tool_turn`'s entries for a round's calls and results, in call order: with a turn key, a system tag in a
        result is neutralised first (the tool-result hygiene)."""
        hygiene_hits = 0
        entries: List[Tuple[Any, ...]] = []
        for tc, tr in zip(tool_calls, tool_results):
            text = tr.result_str
            if turn_key:
                text, n = neutralize_system_tag(text)
                hygiene_hits += n
            entries.append((tc, text, tr.file_data, tr.guidance) if tr.guidance else (tc, text, tr.file_data))
        if hygiene_hits:
            logger.warning(
                "🔑 [DelegationEngine] system-tag neutralised in tool results: "
                "%s occurrence(s) (caller=%s, turn=%s)",
                hygiene_hits, calling_agent_id, turn,
            )
        return entries

    @staticmethod
    async def _append_chat_since(
        clock, history: List[Message], turn_key: Optional[str] = None, project: bool = False,
    ) -> None:
        """RFC §5.5: what was said in this session since the run's snapshot."""
        if clock.fetch_since is None:
            return
        since = max(clock.snapshot_at, clock.seen_until)
        try:
            fresh = await clock.fetch_since(since)
        except Exception as e:  # a missed note must not end a long turn
            logger.warning("⚠️ [DelegationEngine] chat-since fetch failed: %s", e)
            return
        fresh = [m for m in fresh if m.created_at > since and m.created_at not in clock.own_created_ats]
        if not fresh:
            return
        clock.seen_until = max(m.created_at for m in fresh)
        if turn_key:
            lines = [neutralize_system_tag(line)[0] for line in chat_since_lines(fresh)]
            note = wrap_system(MEANWHILE_HEADER, turn_key)
            if lines:
                note += "\n" + "\n".join(lines)
            _append_user_note(history, note, project=project, third_party=True)
        else:
            _append_user_note(history, render_chat_since(fresh), project=project, third_party=True)

    def _execution_mode(self, intent: str):
        """Registry mode of an intent, looked up once per engine (static data)."""
        cache = self._mode_cache
        if intent not in cache:
            try:
                cache[intent] = self._coordinator.get_execution_mode(intent)
            except Exception as exc:  # a lookup must never turn a successful call into an error
                logger.warning("⚠️ [DelegationEngine] execution-mode lookup failed for %s: %s", intent, exc)
                cache[intent] = None
        return cache[intent]

    def _warn_sync_siblings(self, siblings, remap, terminal_tool, turn, calling_agent_id) -> None:
        """Log (never act) when a SYNC delegation is co-emitted with the terminal tool.

        The terminal answer is already written, so a SYNC sibling's result is never read.
        Dispatch is unchanged (terminal_tool_co_emitted_calls.md); this is a log only.
        """
        try:
            sync_intents = []
            for tc in siblings:
                if tc.name != DELEGATE_TOOL_NAME:
                    continue
                intent = (tc.args or {}).get("intent")
                if not intent:
                    continue
                mode = self._execution_mode(remap.get(intent, intent))
                if isinstance(mode, ExecutionMode) and mode == ExecutionMode.SYNC:
                    sync_intents.append(remap.get(intent, intent))
        except Exception as exc:  # a log-only lookup must never break the turn
            logger.warning(
                "⚠️ [DelegationEngine] terminal_sync_sibling lookup failed: %s", exc,
            )
            return
        if sync_intents:
            logger.warning(
                "terminal_sync_sibling turn=%s terminal=%s intents=%s caller=%s",
                turn, terminal_tool, sync_intents, calling_agent_id,
                extra={
                    "event": "terminal_sync_sibling",
                    "intents": sync_intents,
                    "calling_agent_id": calling_agent_id,
                },
            )

    @staticmethod
    def _beside_wrap_up_answer(response: LLMResponse, terminal_tool: Optional[str]) -> List[ToolCall]:
        """The calls the wrap-up dispatches beside its answer: a terminal call's siblings (filtered by name, so a
        duplicate terminal call is dropped), or every call beside a text answer; none when it gave no answer."""
        calls = list(response.tool_calls or [])
        if terminal_tool and any(tc.name == terminal_tool for tc in calls):
            return [tc for tc in calls if tc.name != terminal_tool]
        if response.text and response.text.strip():
            return calls
        return []

    @staticmethod
    def _wrap_up_result(response, terminal_tool, total_tokens, delivery_items,
                        contexts, structured, history,
                        async_dispatches=None, last_input_tokens=None,
                        terminal_round: Optional[List[Message]] = None) -> DelegationResult:
        """The budget's last call: take the answer it gave (plan delta D3). The calls sent beside the answer were
        dispatched by the loop (`_beside_wrap_up_answer`), their results unread and kept in `terminal_round`; there is
        no further round.

        A terminal call wins; otherwise any text is the answer, even when the model also
        asked for tools. Only a call with neither is a failure, and its calls are not dispatched.
        """
        calls = list(response.tool_calls or [])
        kept = list(terminal_round or [])
        terminal_call = next(
            (tc for tc in calls if tc.name == terminal_tool), None,
        ) if terminal_tool else None
        if terminal_call is not None:
            beside = [tc.name for tc in calls if tc is not terminal_call]
            if beside:
                logger.warning(
                    "⚠️ [DelegationEngine] wrap-up: %s co-emitted with %s dispatched, results unread",
                    beside, terminal_tool,
                )
            return DelegationResult(text=response.text or "", total_tokens=total_tokens,
                                    terminal_tool_args=terminal_call.args or {},
                                    delivery_items=delivery_items,
                                    history_contexts=contexts or None,
                                    structured_data=structured, messages=history,
                                    async_dispatches=list(async_dispatches or []),
                                    last_input_tokens=last_input_tokens, terminal_round=kept)
        if response.text and response.text.strip():
            if calls:
                logger.warning(
                    "⚠️ [DelegationEngine] wrap-up: answering with its text; tool calls %s "
                    "dispatched, results unread", [tc.name for tc in calls],
                )
            return DelegationResult(text=response.text, total_tokens=total_tokens,
                                    delivery_items=delivery_items,
                                    history_contexts=contexts or None,
                                    structured_data=structured, messages=history,
                                    async_dispatches=list(async_dispatches or []),
                                    last_input_tokens=last_input_tokens, terminal_round=kept)
        logger.warning(
            "⚠️ [DelegationEngine] wrap-up call gave no answer (no text, no %s); "
            "tool calls not dispatched: %s", terminal_tool, [tc.name for tc in calls],
        )
        return DelegationResult(text="", total_tokens=total_tokens,
                                delivery_items=delivery_items,
                                history_contexts=contexts or None,
                                structured_data=structured, messages=history, failed=True,
                                async_dispatches=list(async_dispatches or []),
                                last_input_tokens=last_input_tokens)

    # ------------------------------------------------------------------ #
    # Metadata accumulation                                               #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _accumulate_tool_metadata(
        tool_results: List[ToolResult],
        contexts: Dict[str, List[Any]],
        delivery_items: List[DeliveryItem],
        structured: Any,
    ) -> Any:
        """Fold tool-result metadata into the loop's accumulators.

        ``contexts`` and ``delivery_items`` are mutated in place; ``structured``
        is returned instead, because first-write-wins on a scalar cannot be
        expressed by mutation.

        Shared by the normal turn path and the terminal-tool path deliberately:
        a co-emitted call's delivery_items and history_context must land in the
        result exactly like any other turn's, and two copies of this fold would
        drift the moment one gains a field.
        """
        for tr in tool_results:
            if tr.structured_data and structured is None:
                structured = tr.structured_data
            if tr.history_context:
                for key, value in tr.history_context.items():
                    contexts.setdefault(key, []).append(value)
            delivery_items.extend(tr.delivery_items)
        return structured

    # ------------------------------------------------------------------ #
    # Tool execution — uniform parallel                                   #
    # ------------------------------------------------------------------ #

    async def _execute_tool_calls_bounded(
        self, tool_calls: List[ToolCall], timeout: Optional[float], **kwargs: Any,
    ) -> Tuple[List[ToolResult], bool]:
        """The calls sent beside an answer, dispatched as one parallel batch (`_execute_tool_calls`) and bounded by
        `timeout` (None: unbounded). A call still running at the bound is cancelled and answered as not confirmed (it
        was started, so it may have been done); a call that finished keeps its result. Returns the results in call
        order and whether the bound cut any call."""
        if timeout is None or not tool_calls:
            return await self._execute_tool_calls(tool_calls=tool_calls, **kwargs), False
        legs = [asyncio.ensure_future(self._execute_tool_calls(tool_calls=[tc], **kwargs)) for tc in tool_calls]
        try:
            await asyncio.wait(legs, timeout=timeout)
        except asyncio.CancelledError:
            for leg in legs:
                leg.cancel()
            raise
        pending = [leg for leg in legs if not leg.done()]
        for leg in pending:
            leg.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
            logger.warning(
                "⏳ [DelegationEngine] calls beside the answer cut at the turn budget: %s",
                [tc.name for tc, leg in zip(tool_calls, legs) if leg in pending],
            )
        results = [
            ToolResult(name=tc.name, result_str=_NOT_CONFIRMED_RESULT, failed=True) if leg in pending
            else leg.result()[0]
            for tc, leg in zip(tool_calls, legs)
        ]
        return results, bool(pending)

    async def _execute_tool_calls(
        self,
        tool_calls: List[ToolCall],
        context: Dict[str, Any],
        intent_remap: Dict[str, str],
        intent_fanout: Dict[str, FanoutSpec],
        calling_agent_id: str,
        max_retries: int,
        retry_backoff: float,
        local_tools: Optional[Mapping[str, LocalToolHandler]] = None,
        terminal_tool: Optional[str] = None,
        allow_delegation: bool = True,
        offered_intents: FrozenSet[str] = frozenset(),
    ) -> List[ToolResult]:
        """Dispatch all tool calls in one parallel batch via asyncio.gather.

        Per-turn ordering does not affect downstream LLM behavior — the LLM
        commits tool-call parameters atomically per turn, and no specialist
        agent consumes intra-turn cross-tool results.
        """
        if not tool_calls:
            return []

        local_tools = local_tools or {}
        logger.info(
            "⚡ [DelegationEngine] Parallel execution: %s call(s)",
            len(tool_calls),
        )
        declared = {*([DELEGATE_TOOL_NAME] if allow_delegation else []), *local_tools,
                    *([terminal_tool] if terminal_tool else [])}
        tasks = [
            self._dispatch_local(tc, local_tools[tc.name]) if tc.name in local_tools
            else self._unknown_tool(tc, declared, offered_intents) if tc.name not in declared
            else self.dispatch(
                tc, context, intent_remap, intent_fanout, calling_agent_id,
                max_retries, retry_backoff,
            )
            for tc in tool_calls
        ]
        parallel_results = await asyncio.gather(*tasks, return_exceptions=True)

        results: List[ToolResult] = []
        for tc, result in zip(tool_calls, parallel_results):
            if isinstance(result, BaseException):
                error = _gathered_failure(result)
                logger.error("❌ [DelegationEngine] Tool call failed: %s", error)
                results.append(ToolResult(
                    name=tc.name,
                    result_str=f"AGENT ERROR: {error}",
                    failed=True,
                ))
            else:
                results.append(result)
        return results

    @staticmethod
    async def _unknown_tool(tool_call: ToolCall, declared: Set[str], offered_intents: FrozenSet[str]) -> ToolResult:
        """The model called a name this engine never declared (model drift): say so, name the real tools. A name that
        is an intent the caller's own delegate tool offers also gets the call that reaches it; an intent that exists
        but was not offered to this caller gets no hint (the hint must never widen the offer)."""
        names = sorted(declared)
        logger.warning(
            "⚠️ [DelegationEngine] unknown tool '%s' (declared: %s)", tool_call.name, names,
        )
        note = f"Tool error: unknown tool '{tool_call.name}'. Declared tools: {', '.join(names)}."
        if DELEGATE_TOOL_NAME in declared and tool_call.name in offered_intents:
            note += (
                f" '{tool_call.name}' is a specialist intent, not a tool: call {DELEGATE_TOOL_NAME} "
                f"with intent '{tool_call.name}' and your request in query."
            )
        return ToolResult(name=tool_call.name, result_str=note, failed=True)

    async def _dispatch_local(self, tool_call: ToolCall, handler: LocalToolHandler) -> ToolResult:
        # tool_arg_name: what Logfire needs to tell use_skill("flight-status") from a near-miss.
        with start_span("delegation.local_tool", {
            "delegation.tool_name": tool_call.name,
            "delegation.tool_arg_name": str((tool_call.args or {}).get("name", "")),
        }):
            return await handler(tool_call)

    # ------------------------------------------------------------------ #
    # Single tool dispatch                                                #
    # ------------------------------------------------------------------ #

    async def dispatch(
        self,
        tool_call: ToolCall,
        context: Dict[str, Any],
        intent_remap: Dict[str, str],
        intent_fanout: Dict[str, FanoutSpec],
        calling_agent_id: str,
        max_retries: int = 1,
        retry_backoff: float = 1.0,
    ) -> ToolResult:
        """Dispatch one delegate_to_specialist call: remap, fan-out, mode, coordinator.

        Public for callers without a loop (LelikAgent).
        """
        args = tool_call.args or {}
        intent = args.get("intent", "")
        query = args.get("query", "")
        context_params = normalize_delegate_context(args.get("context", {}))

        if not intent:
            return ToolResult(
                name=tool_call.name,
                result_str=f"Tool error: delegate_to_specialist called without 'intent'. args={args}",
                failed=True,
            )

        # Apply intent remap
        original_intent = intent
        intent = intent_remap.get(intent, intent)
        if intent != original_intent:
            logger.debug(
                "[DelegationEngine] Intent remap: %s → %s", original_intent, intent,
            )

        if any(k not in ("intent", "query", "context") for k in args):
            context_params = fold_misplaced_args(
                args, context_params, self._coordinator.declared_context_keys(intent),
            )

        delegation_context: Dict[str, Any] = {
            **context,
            "params": context_params,
        }

        # Fan-out: dispatch primary + secondary intents in parallel
        fanout_spec = intent_fanout.get(intent)
        if fanout_spec and fanout_spec.intents:
            return await self._dispatch_with_fanout(
                tool_call, intent, fanout_spec, query,
                delegation_context, calling_agent_id, max_retries,
            )

        return await self._dispatch_to_coordinator(
            tool_call, intent, query, delegation_context,
            calling_agent_id, max_retries,
        )

    async def _dispatch_to_coordinator(
        self,
        tool_call: ToolCall,
        intent: str,
        query: str,
        delegation_context: Dict[str, Any],
        calling_agent_id: str,
        max_retries: int,
    ) -> ToolResult:
        """Dispatch a single intent to the coordinator and return a ToolResult."""
        for attempt in range(max_retries + 1):
            response = await self._coordinator.handle_delegation(
                intent=intent,
                query=query,
                context=delegation_context,
                calling_agent_id=calling_agent_id,
            )

            if response.status == AgentStatus.SUCCESS:
                result_str = _format_result(intent, response.result)
                logger.info(
                    "✅ [DelegationEngine] delegation result: intent=%s, %s chars",
                    intent, len(result_str),
                )
                file_data = response.metadata.get("file_data") if response.metadata else None
                mode = self._execution_mode(intent)
                # ASYNC intents, and SYNC ones that only acknowledge a background job
                # ({"status": "started"}: deep_research, generate/edit_video), deliver later.
                started = isinstance(response.result, dict) and response.result.get("status") == "started"
                deferred = (isinstance(mode, ExecutionMode) and mode == ExecutionMode.ASYNC) or started
                return ToolResult(
                    name=tool_call.name,
                    async_intent=intent if deferred else None,
                    result_str=result_str,
                    structured_data=response.metadata.get("structured_data") if response.metadata else None,
                    history_context=response.history_context,
                    delivery_items=response.delivery_items,
                    file_data=file_data,
                )

            # Failed — return immediately so LLM can self-correct
            logger.warning(
                "⚠️ [DelegationEngine] Delegation intent='%s' rejected: %s",
                intent, response.error,
            )
            if response.error_code is AgentErrorCode.INTENT_UNAVAILABLE:
                return self._intent_unavailable_result(tool_call, response)
            if response.status == AgentStatus.TIMEOUT:
                return self._timeout_result(tool_call)
            return ToolResult(
                name=tool_call.name,
                result_str=(
                    f"Tool note: Specialist agent rejected the request. "
                    f"Error: {response.error} "
                    f"Correct your input and try again."
                ),
                failed=True,
            )

        return ToolResult(
            name=tool_call.name,
            result_str="AGENT ERROR: Max retries exceeded",
            failed=True,
        )

    @staticmethod
    def _intent_unavailable_result(tool_call: ToolCall, response: AgentResponse) -> ToolResult:
        """A refusal the model cannot fix by retrying: no 'correct your input' line."""
        return ToolResult(name=tool_call.name, result_str=f"Tool error: {response.error}", failed=True)

    @staticmethod
    def _timeout_result(tool_call: ToolCall) -> ToolResult:
        """A specialist that ran out of time has no answer yet: not a rejection, so no 'correct your input' line."""
        return ToolResult(name=tool_call.name, result_str=_SPECIALIST_TIMEOUT_TEXT, failed=True)

    # ------------------------------------------------------------------ #
    # Fan-out dispatch                                                     #
    # ------------------------------------------------------------------ #

    async def _dispatch_with_fanout(
        self,
        tool_call: ToolCall,
        primary_intent: str,
        spec: FanoutSpec,
        query: str,
        delegation_context: Dict[str, Any],
        calling_agent_id: str,
        max_retries: int,
    ) -> ToolResult:
        """Dispatch primary + secondary intents in parallel, merge results."""

        async def _delegate(intent: str):
            return await self._coordinator.handle_delegation(
                intent=intent,
                query=query,
                context=delegation_context,
                calling_agent_id=calling_agent_id,
            )

        user_id = delegation_context.get("user_id", "")
        if not await self._coordinator.is_intent_available(primary_intent, user_id):
            return self._intent_unavailable_result(tool_call, AgentResponse.intent_unavailable(
                primary_intent, task_id="delegation", agent_id="coordinator",
            ))

        # The hint says every listed specialist answered: a turned-off secondary is dropped before it, not after.
        secondaries = [i for i in spec.intents if await self._coordinator.is_intent_available(i, user_id)]
        if not secondaries:
            return await self._dispatch_to_coordinator(
                tool_call, primary_intent, query, delegation_context, calling_agent_id, max_retries,
            )
        logger.info("⚡ [DelegationEngine] Fan-out: %s + %s", primary_intent, secondaries)

        all_intents = [primary_intent, *secondaries]
        results = await asyncio.gather(
            *[_delegate(i) for i in all_intents],
            return_exceptions=True,
        )

        return self._merge_fanout_results(tool_call, all_intents, results, spec.hint)

    def _merge_fanout_results(
        self,
        tool_call: ToolCall,
        intents: List[str],
        responses: List[Any],
        hint: str = "",
    ) -> ToolResult:
        """Merge parallel fan-out responses into a single ToolResult.

        First intent is primary (errors surfaced to LLM).
        Subsequent intents are secondary (failures silently skipped).
        """
        preamble = "Tool note: This query was automatically dispatched to multiple specialists in parallel."
        sections: List[str] = []
        primary_timed_out = False
        silent_secondaries: List[str] = []

        all_delivery_items: List[DeliveryItem] = []
        merged_history_context: Dict[str, Any] = {}
        structured_data = None
        primary_failed = False

        for idx, (intent, response) in enumerate(zip(intents, responses)):
            is_primary = idx == 0
            label = _fanout_label(intent, primary=is_primary)

            if isinstance(response, BaseException):
                error = _gathered_failure(response)
                logger.warning(
                    "[DelegationEngine] Fan-out '%s' failed: %s", intent, error,
                )
                if is_primary:
                    sections.append(f"[{label}]\nAGENT ERROR: {error}")
                    primary_failed = True
                else:
                    silent_secondaries.append(_fanout_name(intent))
                continue

            if response.status != AgentStatus.SUCCESS:
                logger.warning(
                    "[DelegationEngine] Fan-out '%s' rejected: %s",
                    intent, response.error,
                )
                if is_primary:
                    if response.status == AgentStatus.TIMEOUT:
                        sections.append(f"[{label}]\n{_SPECIALIST_TIMEOUT_TEXT}")
                        primary_timed_out = True
                    else:
                        sections.append(
                            f"[{label}]\nTool note: Specialist rejected: {response.error}"
                        )
                    primary_failed = True
                else:
                    silent_secondaries.append(_fanout_name(intent))
                continue

            result_text = _format_result(intent, response.result)
            if result_text:
                sections.append(f"[{label}]\n{result_text}")
            elif not is_primary:
                silent_secondaries.append(_fanout_name(intent))
            all_delivery_items.extend(response.delivery_items)
            if response.history_context:
                merged_history_context.update(response.history_context)
            if is_primary and response.metadata:
                structured_data = response.metadata.get("structured_data")

        # The hint reconciles the answers ("Two specialists answered"): it is sent only when every dispatched
        # specialist produced a section. With the primary's answer unknown it would contradict the timeout line
        # beside it; with a secondary silent it would claim an answer that is not there, so a note says so instead.
        if hint and not primary_timed_out and not silent_secondaries:
            preamble += f"\n{hint}"
        for name in silent_secondaries:
            preamble += (
                f"\nTool note: the additional specialist ({name}) did not answer this time; "
                f"that says nothing about what was asked."
            )
        combined_text = "\n\n".join([preamble, *sections])
        logger.info(
            "✅ [DelegationEngine] Fan-out merged: %s sections, %s chars",
            len(sections) + 1, len(combined_text),
        )

        return ToolResult(
            name=tool_call.name,
            result_str=combined_text,
            structured_data=structured_data,
            history_context=merged_history_context or None,
            delivery_items=all_delivery_items,
            failed=primary_failed,
        )
