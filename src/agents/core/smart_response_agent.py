"""
Smart Response Agent
====================

Handles complexity 6–10 requests with multi-turn specialist delegation.
Orchestrates specialists via AgentCoordinator — memory-first, others in parallel.
"""

from __future__ import annotations

import asyncio
import copy
import json
import secrets
import time
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple

from pydantic import ValidationError

from ..base_agent import BaseAgent
from ...infrastructure.agent_config import SMART
from ...infrastructure.agent_manifest import SMART_RESPONSE, VOICE_CALL_CHAIN, Intent
from ...infrastructure.delegation_engine import DelegationEngine, DelegationResult
from ...domain.agent import (
    AgentMessage,
    AgentResponse,
    AgentConfig,
    AgentIntent,
    RoutingMetadata,
)
from ...domain.external_task_entry import TaskEntry, task_entry
from ...domain.messaging import SmartResponse
from ...domain.notify_result import EMPTY_ANSWER_ERROR, TURN_CAP_ERROR, is_empty_turn
from ...domain.exceptions import TranscriptLockedError
from ...domain.llm import USER_TURN_SYSTEM_ANCHOR, CacheLifetime, NativeItems
from ...domain.turn_clock import CURRENT_TURN_CLOCK, RUNNING_JOBS_HEADER
from ...domain.turn_event import TurnEvent
from ...domain.untrusted_text import EXTERNAL_REMINDER, external_reminder_block, wrap_untrusted
from ...domain.native_format import NATIVE_FORMATS_KEY, to_plain
from ...domain.memory_fact import PROPOSE_MEMORY_FACTS_TOOL
from ...domain.workspace import WORKSPACE_TOOL, WorkspaceCall, WorkspaceReferences
from ...domain.local_time import local_date
from ...domain.answer_field import (ANSWER_OBJECT_KEYS, AnswerField, FieldAnswer, answer_field_schema, field_answers,
                                    render_answer_fields, values_from_answer)
from ...domain.coaching_hooks import ProjectRun, ProjectRunHooks, ProjectView, RecordWrite, RunEnd, RunStart
from ...domain.project_catalogue_texts import CATALOGUE_TOOL, LEARNING_TOOL
from ...infrastructure.workspace_tools import (WorkspaceSession, build_workspace_tool_declaration, make_workspace_handler,
                                             serialized)
from ...infrastructure.project_catalogue_tools import make_record_handler, record_tool_declarations
from ...domain.skill import (DRAFT_SKILL_TOOL, USE_SKILL_TOOL, Skill, render_catalog, render_course_catalog,
                             skill_bodies_in, visible_skill_names)
from ...domain.fact_lifecycle import is_directive
from ...infrastructure.hand_over_tool import HAND_OVER_SKILLS, build_hand_over_tool_declaration
from ...ports.long_turn_registry import LongTurnRegistry
from ...infrastructure.long_turn_tools import (
    CANCEL_LONG_TURN_TOOL,
    build_cancel_long_turn_tool_declaration,
    make_cancel_long_turn_handler,
    running_job_lines,
)
from ...ports.llm_port import (
    LLMResponse,
    Message,
    MessagePart,
    LLMRequest,
)
from ...ports.session_store import SessionStore
from ...ports.prompt_builder_port import PromptBuilderPort
from ...ports.llm_port import AgentExecutionContext
from ...infrastructure.task_execution_resolver import (ExecutionOverride, project_execution_override,
                                                      run_execution_override)
from ...domain.project import (
    HISTORY_SESSION_ID_KEY,
    HISTORY_WINDOW_FULL,
    HISTORY_WINDOW_KEY,
    ProjectExecutionSetting,
    RequestFrame,
    parse_project_session_id,
    text_digest,
)
from ...domain.project_inbox import (
    INBOX_SHOWN_METADATA_KEY, OWNER_TEXT_KEY, SHOW_MAX, InboxItem, InboxShown, items_from_context,
)
from ...domain.project_inbox_sending import is_background_run
from ...domain.project_inbox_texts import INBOX_HEADER, inbox_lines, inbox_note
from ...domain.project_proposal import ProjectPlace, ProjectPlaceKind
from ...domain.project_prompt import project_turn_note_header
from ...domain.playbook import PlaybookTrace, with_guidance_sentence
from ...domain.run_project import run_zone_scope
from ...domain.project_turn_keys import (
    HISTORY_MARK_METADATA_KEY, HISTORY_NEXT_SEQ_KEY, LAST_PROMPT_TOKENS_METADATA_KEY, NATIVE_ITEMS_METADATA_KEY,
    PROJECT_EXECUTION_KEY, PROJECT_TYPE_KEY, RECORD_DAY_KEY, REQUEST_FRAME_METADATA_KEY, RUN_EXECUTION_KEY, TALK_FOLLOWS_KEY,
    SPOKEN_TURN_KEY,
    USER_MESSAGE_AT_METADATA_KEY, TOOL_ACTIVITY_METADATA_KEY, TURN_HINTS_METADATA_KEY, TURN_NOTE_METADATA_KEY,
    TURN_SPOKEN_METADATA_KEY, record_day_of,
)
from ...domain.system_fingerprint import wrap_system
from ...domain.turn_hints import hints_given
from ...domain.turn_note import NOTE_DESCRIPTIONS, NOTE_KEYS, ReplyNote
from ...domain.turn_note_render import kept_note, note_stands_in, render_silent_note, render_turn_note
from ...domain.tool_history import sanitize_tool_history
from ...domain.project_tool_activity import guidance_fields, render_tool_activity
from ...infrastructure.turn_key import TurnKeySource, draw_turn_key
from ...infrastructure.turn_fingerprint import keyed_header, neutralize_history, scrub_reply, scrub_value
from ...utils.logger import logger
from ...utils.llm_response_parser import extract_note
from ...infrastructure.skill_tools import (
    build_draft_skill_tool_declaration,
    build_use_skill_tool_declaration,
    make_draft_skill_handler,
    make_use_skill_handler,
)
from ...infrastructure.memory_fact_tools import (
    build_propose_memory_facts_tool_declaration,
    make_propose_memory_facts_handler,
)
from ...infrastructure.owner_only_tools import owner_only_refusal
from ...infrastructure.project_text_tools import (
    PROPOSE_PROJECT_TEXT_TOOL,
    build_propose_project_text_declaration,
    make_propose_project_text_handler,
)
from ...domain.project_draft import DraftOrigin
from ...domain.project_awaiting_answers import AskEntry, entry_line
from ...domain.project_awaiting_answers_texts import AWAITING_ANSWERS_TOOL, awaiting_answers_part_text
from ...infrastructure.project_awaiting_answers_tools import build_awaiting_answers_declaration, make_awaiting_answers_handler

if TYPE_CHECKING:
    from ...services.history_summary_service import HistorySummaryService
    from ...services.project_prefix_service import ProjectPrefix
    from ...services.project_prompt_service import ProjectPromptService
    from ...services.project_text_service import ProjectTextService
    from ...services.project_awaiting_answers_service import ProjectAwaitingAnswersService
    from ...services.project_management_service import ProjectManagementService
    from ...services.memory_fact_service import MemoryFactService
    from ...services.skill_service import SkillService
    from ...services.workspace_service import WorkspaceService
    from ...infrastructure.playbook_pilot import PlaybookPilot
    from ...infrastructure.task_execution_resolver import TaskExecutionResolver
    from ...domain.config_resolution import EffectiveConfig
    from ...infrastructure.agent_coordinator import AgentCoordinator


# Smart's offer plus the one internal intent it adds itself, under its gate (EXTERNAL_TASK_QUEUE_RFC §5.3): an explicit
# allowlist may name an internal intent (decisions/allowlist_names_internal_intent.md).
_EXTERNAL_TASKS_OFFER = replace(SMART_RESPONSE, allowed_intents=frozenset({Intent.WORK_WITH_EXTERNAL_TASKS}))
# The projects specialist's internal intent, added the same way under its own gate (`_offer_projects`).
_PROJECTS_OFFER = replace(SMART_RESPONSE, allowed_intents=frozenset({Intent.MANAGE_PROJECT}))
# The prompt profiles: a project turn's leaves out what cannot apply in a project channel (Lelik's commissions and the
# memory-review markers reach the main chat only) and the closing rule the lead role contradicts, and reconciles the
# voice's brevity with explaining the method (PROTOCOL_PROJECT_LEAD). A missing profile fails the project turn: it is
# uploaded before the code that names it deploys.
_PROMPT_PROFILE = "smart"
_PROJECT_PROMPT_PROFILE = "smart_project"
# The project pilot's profile (alek-ops design project_pm_concept.md, "Pilot"): smart_project with PROTOCOL_PROJECT_LEAD
# replaced by PROTOCOL_PROJECT_STANDING_RULES; used only while Smart holds the pilot (PROJECT_PLAYBOOK_PILOT).
_PROJECT_PILOT_PROMPT_PROFILE = "smart_project_pilot"
# The profile of a project type with a room of its own (`ProjectRunHooks.own_room`, decisions/course_own_room.md), with
# the pilot or without it. Its output format carries the type's answer keys, so a prompt without that section or a key
# is refused: the assembly skips a token that is not uploaded, and caches what is left.
_OWN_ROOM_PROMPT_PROFILE = "smart_course"
_OWN_ROOM_REQUIRED_SECTION = "output_format {"


def _nonce() -> str:
    """A fresh nonce for one untrusted wrapper of an inbox item's text."""
    return secrets.token_hex(8)


def _with_note(note: str, activity: str) -> str:
    """The turn's tool activity with the inbox note at its head (the note alone when the turn called no tool)."""
    return f"{note}\n\n{activity}" if activity else note


@dataclass(frozen=True)
class _EffectiveExecution:
    """Per-call resolved execution parameters. Private to this module.

    Built once at the top of ``execute()`` and threaded through every
    downstream call site. Replaces the mutate-self-then-restore pattern
    that previously required ``_execute_lock`` to serialize concurrent
    runs.
    """
    ctx: AgentExecutionContext
    thinking_effort: Optional[str]
    # The override's cache lifetime (a project execution: `project_cache_lifetime`); a provider rotation rebuilds the context with it.
    cache_lifetime: CacheLifetime = CacheLifetime.STANDARD
    # A run rebuilt on another provider after a rotation: its turn stores no native items (NATIVE_TURN_HISTORY_RFC §4.2).
    rotated: bool = False
    # The run goes on a setting of its own in its project's place (`RUN_EXECUTION_KEY`): it never rotates, and neither
    # claims the generation's prefix nor leaves a request frame (decisions/course_call_review_on_openai.md).
    run_pinned: bool = False


class SmartResponseAgent(BaseAgent):
    """
    Handles complexity 6–10 requests (≈30% of traffic).

    Execution ordering:
    1) search_memory first (sequential) to build context
    2) other specialist calls in parallel (asyncio.gather)
    """

    _descriptor = SMART_RESPONSE
    # The specialists it runs (the drive specialist) finish inside its own timeout (DRIVE_SPECIALIST_RFC §5.6).
    SETS_RUN_DEADLINE = True

    MAX_DELEGATION_TURNS = SMART.max_delegation_turns
    MAX_AGENT_RETRIES = SMART.max_agent_retries
    RETRY_BACKOFF_SECONDS = SMART.retry_backoff_seconds
    MAX_TOKENS = SMART.max_tokens

    # Structured output envelope. Per provider: Gemini/OpenAI enforce it natively as JSON
    # schema; Claude uses output_config.format when there are no tools, and with tools a
    # string-argument `deliver_response` (the schema comes from the OUTPUT_FORMAT prompt
    # token); Grok uses `deliver_response` whose parameters ARE this schema.
    # See src/adapters/CLAUDE.md and CLAUDE.md "Agent Output Format Standards".
    # Fully describes the response envelope so Gemini's constrained decoding populates
    # every field. Gemini will NOT generate content for an under-specified field: an
    # `{"type": "object"}` with no `properties` comes back as `{}` and a bare
    # `{"type": "array"}` as `[]` — which is how widgets (rich_content.data) and source
    # links (link_list) were silently dropped, especially on Flash. Each object therefore
    # declares its properties and each array its item shape. Dict schemas are routed to
    # Gemini's `responseJsonSchema` (not the stricter `responseSchema`), so nesting that
    # would 400 the OpenAPI subset is accepted here — verified on gemini-flash-latest for
    # widget/table/file/text/search. Structure mirrors the OUTPUT_FORMAT_JSON token.
    _RESPONSE_SCHEMA = {
        "type": "object",
        "required": ["full_response", "response_summary", "rich_content", "link_list"],
        "properties": {
            "full_response":    {"type": "string", "description": "The full answer shown to the user, in the user's language."},
            "response_summary": {"type": "string", "maxLength": 600, "description": "The answer retold for conversation history in up to 60 words, in your own character: keep its facts, numbers and names, with your humour and emojis. Later turns see this answer only through this summary."},
            # Discriminated union (null | widget | table | file). Modelled as anyOf of CLOSED
            # variants — not one object with a flat bag of optional keys — because under Claude
            # strict tool use the flat bag compiles to a 2^N grammar ("Schema is too complex" 400,
            # each optional key ~doubles the grammar state space). Same OUTPUT shape as before
            # ({type, data, fallback}); downstream rendering is unchanged.
            "rich_content": {
                "description": "Optional attachment; null for a plain-text answer, else one of widget/table/file.",
                "anyOf": [
                    {"type": "null"},
                    {   # widget
                        "type": "object",
                        "required": ["type", "data", "fallback"],
                        "properties": {
                            "type":     {"type": "string", "enum": ["widget"]},
                            "data": {
                                "type": "object",
                                "required": ["html"],
                                "properties": {
                                    "html":     {"type": "string"},
                                    "alt_text": {"type": "string"},
                                },
                            },
                            "fallback": {"type": "string"},
                        },
                    },
                    {   # table
                        "type": "object",
                        "required": ["type", "data", "fallback"],
                        "properties": {
                            "type":     {"type": "string", "enum": ["table"]},
                            "data": {
                                "type": "object",
                                "required": ["headers", "rows"],
                                "properties": {
                                    "title":   {"type": "string"},
                                    "headers": {"type": "array", "items": {"type": "string"}},
                                    "rows": {
                                        "type": "array",
                                        "items": {
                                            "type": "object",
                                            "required": ["cells"],
                                            "properties": {
                                                "cells": {"type": "array", "items": {"type": "string"}},
                                            },
                                        },
                                    },
                                    "footer":  {"type": "string"},
                                },
                            },
                            "fallback": {"type": "string"},
                        },
                    },
                    {   # file
                        "type": "object",
                        "required": ["type", "data"],
                        "properties": {
                            "type":     {"type": "string", "enum": ["file"]},
                            "data": {
                                "type": "object",
                                "required": ["filename", "content"],
                                "properties": {
                                    "filename": {"type": "string"},
                                    "title":    {"type": "string"},
                                    "content":  {"type": "string"},
                                },
                            },
                        },
                    },
                ],
            },
            # required forces presence; no-source turns correctly yield [] (verified —
            # Gemini does not fabricate URLs to fill it).
            "link_list": {
                "type": "array",
                "description": "Sources cited as [N] in the answer; empty array if none.",
                "items": {
                    "type": "object",
                    "required": ["anchor", "title", "url"],
                    "properties": {
                        "anchor": {"type": "string"},
                        "title":  {"type": "string"},
                        "url":    {"type": "string"},
                    },
                },
            },
        },
    }
    # Project mode (history_window "full"): the whole session stays in view, so the summary is only a label. The
    # ordinary description's premise (later turns see the answer only through the summary) would be false there.
    _PROJECT_RESPONSE_SUMMARY_DESCRIPTION = (
        "The answer retold in up to 60 words, in your own character: keep its facts, numbers and names, with your "
        "humour and emojis. Later turns read your full answer from the history until the project's fold; this "
        "summary is only a short label of the answer, never its memory."
    )
    _PROJECT_RESPONSE_SCHEMA = {
        **_RESPONSE_SCHEMA,
        "properties": {
            **_RESPONSE_SCHEMA["properties"],
            "response_summary": {
                **_RESPONSE_SCHEMA["properties"]["response_summary"],
                "description": _PROJECT_RESPONSE_SUMMARY_DESCRIPTION,
            },
            # The turn note (every project run): three required strings, described by the domain's own text.
            **{key: {"type": "string", "minLength": 1, "description": NOTE_DESCRIPTIONS[key]} for key in NOTE_KEYS},
        },
        "required": [*_RESPONSE_SCHEMA["required"], *NOTE_KEYS],
    }
    TIMEOUT_MS = SMART.timeout_ms

    def __init__(
        self,
        config: AgentConfig,
        execution_context: AgentExecutionContext,
        session_store: SessionStore,
        prompt_builder: PromptBuilderPort,
        resolver: "TaskExecutionResolver",
        user_config: "EffectiveConfig",
        repository: Optional[Any] = None,
        embedding_service: Optional[Any] = None,
        coordinator: "AgentCoordinator" = None,  # type: ignore
        model_name: Optional[str] = None,
        history_recent_full_turns: int = 5,
        chat_history_window: Optional[int] = None,
        history_summary_service: Optional[HistorySummaryService] = None,
        user_timezone: str = "UTC",
        thinking_effort: Optional[str] = None,
        skill_service: Optional["SkillService"] = None,
        long_turn_registry: Optional[LongTurnRegistry] = None,
        memory_fact_service: Optional["MemoryFactService"] = None,
        workspace_service: Optional["WorkspaceService"] = None,
        turn_key_source: Optional[TurnKeySource] = None,
        external_tasks_enabled: bool = False,
        project_prompts: Optional["ProjectPromptService"] = None,
        project_texts: Optional["ProjectTextService"] = None,
        project_management: Optional["ProjectManagementService"] = None,
        playbook_pilot: Optional["PlaybookPilot"] = None,
        project_awaiting_answers: Optional["ProjectAwaitingAnswersService"] = None,
        project_run_hooks: ProjectRunHooks = ProjectRunHooks(),
    ):
        super().__init__(config)
        # Hooks 1 and 2 of the coaching seam (COACHING_PLATFORM_RFC §5.7): what a project's type adds to its run (the
        # summary part, the code-signal cards, the return gap, its tools' handlers) and its own tool declarations. The
        # no-op pair: a project run as without a type's part.
        self._project_run_hooks = project_run_hooks
        # The project's awaiting-answers list (the `awaiting_answers` tool and the run's "What you asked and are waiting on" part).
        self._project_awaiting_answers = project_awaiting_answers
        self.execution_context = execution_context
        self.llm = execution_context.provider
        self._set_execution_context(execution_context)
        self.session_store = session_store
        self.prompt_builder = prompt_builder
        self.resolver = resolver
        # The user's resolved configuration (EffectiveConfig), read once by the factory when it builds this snapshot:
        # the resolver takes Smart's per-complexity settings and the rotation's model pin from it.
        self.user_config = user_config
        # The user's resolved flag (USER, ACCOUNT, SYSTEM, built-in), read once by the factory when it builds this
        # snapshot; a change of the flag evicts the snapshot (setting_registry Effect.EVICT_AGENT_SNAPSHOT).
        self._external_tasks_enabled = external_tasks_enabled
        self.repository = repository
        self.embedding_service = embedding_service
        self.coordinator = coordinator
        self.model_name = model_name or execution_context.model_name
        self.history_recent_full_turns = history_recent_full_turns
        # The SYSTEM setting `chat_history_window`, read once by the factory when it builds this snapshot: the last N
        # session messages an ordinary turn sends; None = the whole session.
        self.chat_history_window = chat_history_window
        self.history_summary_service = history_summary_service
        self._user_timezone = user_timezone
        self._default_thinking_effort = thinking_effort
        self.skill_service = skill_service
        self.long_turn_registry = long_turn_registry
        self.memory_fact_service = memory_fact_service
        self.workspace_service = workspace_service
        # The project block, key and setting of a project channel's turn (PROJECT_CHANNELS_RFC §5.3); None: no projects.
        self._project_prompts = project_prompts
        # The drafts of a project's owner texts (`propose_project_text`, decision project_owner_texts_by_draft.md).
        self._project_texts = project_texts
        # Where the projects specialist is offered (`manage_project`, alek-ops design project_conversational_management.md).
        self._project_management = project_management
        # The project pilot's playbook engine (infrastructure/playbook_pilot.py), this user's copy; None: the pilot is
        # off (PROJECT_PLAYBOOK_PILOT) and every project turn runs as without it.
        self._playbook_pilot = playbook_pilot
        # Draws the key of each attempt (SYSTEM_TURN_FINGERPRINT_RFC §4.8); `_run` draws it, as a local.
        self._turn_key_source: TurnKeySource = turn_key_source or draw_turn_key

        # NOTE: ``self.llm``, ``self.model_name``, ``self.execution_context``,
        # and ``self._agent_execution_context`` (set by _set_execution_context
        # above) are READ-ONLY after construction. Per-call overrides flow
        # through ``_EffectiveExecution`` resolved by ``_resolve_effective``
        # — never written back to ``self.*``. This is what allows concurrent
        # ``execute()`` calls per user to run in parallel without a lock.
        # See docs/04_solution_strategy/decisions/per_call_execution_context.md.

        # Extract user_id from config metadata
        self.user_id = config.metadata.get("user_id")

        logger.info(
            f"🧠 SmartResponseAgent initialized (model={self.model_name}, user={self.user_id[:8] if self.user_id else 'NONE'})"
        )

    async def can_handle(self, message: AgentMessage) -> bool:
        """
        SmartResponseAgent handles complex QUERY intents.

        Returns True when:
        - intent is QUERY
        - classification says is_simple=False OR
        - classification missing (fallback to smart)
        """
        if message.intent != AgentIntent.QUERY:
            return False

        text = message.payload.get("text", "")
        has_attachments = bool(message.payload.get("attachments"))
        parts = message.context.get("current_message_parts", [])
        return bool(text) or has_attachments or bool(parts)

    async def execute(self, message: AgentMessage) -> AgentResponse:
        """Resolve effective execution parameters, then run the work.

        No lock, no mutation of ``self.*``. Concurrent ``execute()`` calls
        for the same user instance run in parallel; each carries its own
        ``_EffectiveExecution`` through every downstream call site.

        **Cross-provider execution retry (provider rotation).** A terminal
        ``TranscriptLockedError`` (transient provider outage mid locked-transcript,
        L1 same-provider retry exhausted) rotates the whole run to the next allowed
        provider at the SAME tier and re-runs from scratch. Exhausting the provider
        list yields the same failure as before → Quick fallback. This is an L2
        retry, not a degradation — see decisions/cross_provider_execution_retry.md.
        """
        try:
            eff = self._resolve_effective(message)
        except ValueError as e:   # an unreadable project execution setting: the turn fails, it does not change model
            self._on_agent_error(e)
            return AgentResponse.failure(
                task_id=message.task_id, agent_id=self.agent_id, error=f"Smart response failed: {e}")
        attempted: set[str] = set()
        while True:
            try:
                return await self._run(message, eff)
            except TranscriptLockedError as e:
                clock = CURRENT_TURN_CLOCK.get()
                if eff.run_pinned or (clock is not None and clock.marked):
                    # A long turn's budget is one clock; a rotation restarts the whole run on it. A run pinned to its
                    # own setting fails: its caller tries it again on the project's.
                    self._on_agent_error(e)
                    return AgentResponse.failure(
                        task_id=message.task_id,
                        agent_id=self.agent_id,
                        error=f"Smart response failed: {str(e)}",
                    )
                attempted.add(eff.ctx.provider_name)
                override = self.resolver.next_provider_override(
                    agent_type="smart",
                    config=self.user_config,
                    tier=eff.ctx.tier,
                    attempted=attempted,
                    thinking_effort=eff.thinking_effort,
                    cache_lifetime=eff.cache_lifetime,
                    apply_model_pin=not message.context.get(PROJECT_EXECUTION_KEY),
                    project=bool(message.context.get(PROJECT_EXECUTION_KEY)),
                )
                if override is None:
                    logger.warning(
                        "smart_provider_rotation_exhausted attempted=%s cause=%s",
                        sorted(attempted), str(e)[:200],
                        extra={
                            "event": "smart_provider_rotation_exhausted",
                            "attempted_providers": sorted(attempted),
                        },
                    )
                    self._on_agent_error(e)
                    return AgentResponse.failure(
                        task_id=message.task_id,
                        agent_id=self.agent_id,
                        error=f"Smart response failed: {str(e)}",
                    )
                logger.warning(
                    "smart_provider_rotation %s→%s attempted=%s",
                    eff.ctx.provider_name,
                    override.execution_context.provider_name,
                    sorted(attempted),
                    extra={
                        "event": "smart_provider_rotation",
                        "from_provider": eff.ctx.provider_name,
                        "to_provider": override.execution_context.provider_name,
                    },
                )
                eff = _EffectiveExecution(
                    ctx=override.execution_context,
                    thinking_effort=override.thinking_effort,
                    cache_lifetime=override.cache_lifetime,
                    rotated=True,
                )

    def _resolve_effective(self, message: AgentMessage) -> _EffectiveExecution:
        """Build per-call ``_EffectiveExecution`` from message + agent defaults.

        Priority chain:
          1. Explicit ``ExecutionOverride`` placed on
             ``message.context["execution_override"]`` by the caller.
          2. ``TaskExecutionResolver.resolve(...)`` based on
             ``message.context["task_complexity"]``.
          3. Agent defaults (``self.execution_context`` and
             ``self._default_thinking_effort``).

        Between 1 and 2 stand the pins: the run's own setting (``RUN_EXECUTION_KEY``) unless it equals the
        project's, else the project's (``PROJECT_EXECUTION_KEY``).

        ``thinking_effort`` resolution (the caller's context wins, per
        TASK_COMPLEXITY_EXECUTION_SETTINGS_RFC):
          ``message.context["thinking_effort"]`` → the override's
          ``thinking_effort`` (when set) → ``self._default_thinking_effort``.
        """
        explicit = message.context.get("execution_override")
        override: Optional[ExecutionOverride] = (
            explicit if isinstance(explicit, ExecutionOverride) else None
        )
        run_pinned = False
        if override is None:
            setting = self._project_setting(message.context.get(PROJECT_EXECUTION_KEY))
            own = self._project_setting(message.context.get(RUN_EXECUTION_KEY))
            talk_follows = message.context.get(TALK_FOLLOWS_KEY) is not False
            if own is not None and own != setting:
                # One equal to the project's is no pin: the run is the project's, on its stored prefix.
                override = run_execution_override(self.resolver.context_builder, self.user_config, own,
                                                  talk_follows=talk_follows)
                run_pinned = True
            elif setting is not None:
                override = self._project_override(setting, message.context.get(PROJECT_TYPE_KEY), talk_follows)
        pinned = override is not None and override.pinned
        if override is None:
            override = self.resolver.resolve(message.context, self.user_config)

        ctx_thinking = message.context.get("thinking_effort") or self._default_thinking_effort

        if override is None:
            return _EffectiveExecution(
                ctx=self.execution_context,
                thinking_effort=ctx_thinking,
            )

        if pinned:
            # A project's execution setting wins over the turn's context (PROJECT_CHANNELS_RFC §5.1).
            thinking = (override.thinking_effort if override.thinking_effort is not None
                        else self._default_thinking_effort)
        else:
            thinking = message.context.get("thinking_effort") or (
                override.thinking_effort if override.thinking_effort is not None else ctx_thinking
            )
        logger.info(
            f"⚡ [SmartResponseAgent] Complexity override applied: "
            f"model={override.execution_context.model_name}"
        )
        return _EffectiveExecution(
            ctx=override.execution_context,
            thinking_effort=thinking,
            cache_lifetime=override.cache_lifetime,
            run_pinned=run_pinned,
        )

    @staticmethod
    def _project_setting(stored: Any) -> Optional[ProjectExecutionSetting]:
        """The project's execution setting from the plain dict the chat handler stores in the turn's context; None (no
        pin) when there is none. A dict that does not read back fails the turn: the owner pinned a tier for this
        project, and running on another model would be a silent degraded flow."""
        if not stored:
            return None
        try:
            return ProjectExecutionSetting.model_validate(stored)
        except ValueError as e:
            logger.error("[SmartResponseAgent] project execution setting unreadable: %s", e)
            raise

    def _project_override(self, setting: ProjectExecutionSetting, project_type: Optional[str],
                          talk_follows: bool) -> ExecutionOverride:
        """The project's execution setting, applied to every turn (`project_execution_override`)."""
        return project_execution_override(self.resolver.context_builder, self.user_config, setting, project_type,
                                          talk_follows=talk_follows)

    @staticmethod
    def _request_frame(request: LLMRequest, eff: _EffectiveExecution, generation: int, *,
                       block_stamp: str = "", template_digest: str = "",
                       block_holds: Tuple[str, ...] = ()) -> RequestFrame:
        """The parts of a project turn's request the fold and the cache keep-alive must send unchanged for their prefix
        to match the cache: the provider and model that ran, the thinking effort, the system prompt, the tools and the
        response schema, with the generation and its key (the key the system prompt carries), and the provider's
        keep-alive interval for this model and lifetime. `owner_seq` is 0: the handler stamps the
        stored turn's seq. Copies, so a later change to the turn's objects never reaches the frame."""
        return RequestFrame(
            owner_seq=0, provider=eff.ctx.provider_name, model=request.model_name, thinking_effort=request.thinking,
            system_prompt=request.system_instruction or "", tools=copy.deepcopy(request.tools or []),
            response_schema=copy.deepcopy(request.response_schema), saved_at=datetime.now(timezone.utc),
            generation=generation, generation_key=request.turn_key or "", block_stamp=block_stamp,
            template_digest=template_digest, block_holds=block_holds,
            keepalive_s=eff.ctx.provider.cache_keepalive_s(request.model_name, eff.cache_lifetime))

    async def _project_context(self, history_session_id: Optional[str]):
        """The project of a `project:` history id (None for any other turn). A project turn with no project prompt
        service wired, or for a project that does not exist, fails: running it without its rules, snapshot and key would
        answer from the wrong prompt."""
        parsed = parse_project_session_id(history_session_id)
        if parsed is None:
            return None
        if self._project_prompts is None:
            raise RuntimeError("project turn without a project prompt service")
        project = await self._project_prompts.load(*parsed)
        if project is None:
            raise RuntimeError(f"project turn for a missing project {parsed[1]}")
        return project

    async def _run(
        self, message: AgentMessage, eff: _EffectiveExecution
    ) -> AgentResponse:
        """Execute the delegation loop using a fully-resolved per-call context.

        This method receives ``eff`` explicitly and never reads per-call
        configuration from ``self.*``. ``self.execution_context`` /
        ``self.llm`` / ``self.model_name`` are still used as defaults inside
        ``_resolve_effective``, but every consumer below reads from ``eff``.
        """
        text = message.payload.get("text", "")
        session_id = message.context.get("session_id")
        history_session_id = message.context.get(HISTORY_SESSION_ID_KEY)
        history_window = message.context.get(HISTORY_WINDOW_KEY)
        project_mode = bool(history_session_id) or history_window == HISTORY_WINDOW_FULL
        user_id = message.context.get("user_id")
        account_id = message.context.get("account_id")
        routing_metadata = RoutingMetadata.from_dict(message.context.get("routing", {}))
        self.config.metadata["user_tone"] = routing_metadata.user_tone

        self._on_agent_start(text)

        pilot = self._playbook_pilot
        pilot_trace: Optional[PlaybookTrace] = None
        # Hook 1's answer and the run's end, for its `finish` in the `finally` below: awaited once however the run
        # ends (the prompt build failing included), with what the engine ran when it returned.
        run_start: RunStart = RunStart()
        run_ended: List[Any] = []
        history_len = 0
        # The answer keys of the project's type (`ProjectRunHooks.answer_fields`), what its `finish` is told of each:
        # the names the request asks for (known once the prefix is), and the reply's values (None until it is given).
        answer_fields: Tuple[AnswerField, ...] = ()
        asked: Optional[FrozenSet[str]] = None
        reply_values: Optional[Dict[str, str]] = None
        try:
            project = await self._project_context(history_session_id)
            # A project's key is drawn once and stored on its record (PROJECT_CHANNELS_RFC §5.3): a key per turn would
            # change the system prompt every turn. Local only: never self.*, never message.context or engine context.
            turn_key = project.provenance_key if project else self._turn_key_source()
            # Router's memory search and the owner's reminders list are the main chat's: a project request carries
            # neither, whoever put them on the context (owner decision 2026-12-04; PROJECT_CHANNELS_RFC §5.1).
            enriched_context = None if project_mode else message.context.get("enriched_context")
            agent_notes = [] if project_mode else (message.context.get("agent_notes") or [])
            prompt_user_id = self.user_id or user_id
            # The run's workspace session: the workspace tool and the project's record tools share its lock, so the
            # calls of one response land in the order the model wrote them (a copy, then its catalogue record).
            workspace_session = WorkspaceSession()
            run_origin = self._run_origin(message) if self.workspace_service and prompt_user_id else ""
            # The project's record writes, bound to this run (decision project_catalogue_tool.md): a record tool's
            # handler writes through the session, with the run's origin and the day its records belong to (a tutor
            # call's review: the call's day). Only a project whose template has a registry writes records.
            record_binding: Optional[Callable[[RecordWrite], Any]] = None
            if project is not None and self.workspace_service and prompt_user_id and project.registries:
                record_binding = self._record_binding(
                    WorkspaceCall(user_id=prompt_user_id, origin=run_origin,
                                  fire_key=message.context.get("run_fire_key")),
                    project.slug, record_day_of(message.context.get(RECORD_DAY_KEY)), workspace_session)
            # The run's history is read before hook 1: a coaching step's anchor line names whether its skill's body
            # is in this generation (`skill_names`), and the turn's place is the seq the history read gives the
            # next turn (COACHING_PLATFORM_RFC §5.3.7). Neutralised before anything reads it.
            current_message_parts = message.context.get("current_message_parts", [])
            history_marks: Dict[str, int] = {}
            conversation_history = await self._load_conversation_context(
                session_store=self.session_store,
                session_id=history_session_id or session_id,
                current_message_parts=current_message_parts,
                context_window=self.chat_history_window,
                history_window=history_window,
                marks_out=history_marks if project_mode else None,
            )
            # The instant the live user message is stamped with: a project turn stores it, so the next turn's history
            # renders the same stamp and re-sends this message's bytes (PROJECT_CHANNELS_RFC §5.3).
            live_message_at = conversation_history[-1].created_at if conversation_history else None
            conversation_history, neutralised = neutralize_history(conversation_history)
            if neutralised:
                logger.warning("[SmartResponseAgent] neutralised %d system-tag look-alikes in history", neutralised)
            if not project_mode:
                # Inject behavioral anchor (information-gap + posture rules) into the
                # latest user message — in-memory only, never persisted to history.
                conversation_history = self._inject_user_turn_anchor(conversation_history)

            clean_history = self._sanitize_tool_history(conversation_history)
            history_len = len(clean_history)

            # Hooks 1 and 2 (COACHING_PLATFORM_RFC §5.7), outside the pilot: what the project's type adds to this run,
            # and its own tools, from its template alone (one tool list per generation).
            type_tools: Tuple[Dict[str, Any], ...] = ()
            # A room of its own comes from the project's type alone, never from who runs it or from the pilot: what
            # it changes below is in the generation's one prefix.
            own_room = project is not None and project.project_type in self._project_run_hooks.own_room
            loaded_now: Set[str] = set()        # the skills this execution loads, as `use_skill` loads them
            if project is not None:
                view = ProjectView(slug=project.slug, project_type=project.project_type,
                                   registries=tuple(project.registries))
                type_tools = tuple(self._project_run_hooks.project_tools(view))
                answer_fields = tuple(self._project_run_hooks.answer_fields.get(project.project_type, ()))
                run_start = await self._project_run_hooks.run_start(view, ProjectRun(
                    user_id=prompt_user_id or "", owner_present=bool(message.context.get("interactive_delivery")),
                    context=message.context, record=record_binding, zone=self._user_timezone or "UTC",
                    run_origin=run_origin, generation=project.generation, serial=serialized(workspace_session),
                    skill_names=tuple(sorted(visible_skill_names(clean_history))),
                    seq=history_marks.get(HISTORY_NEXT_SEQ_KEY, 0), skills_loaded=lambda: tuple(loaded_now),
                    hints_given=hints_given(clean_history), begins=project.begins))
            if pilot is not None and project is not None:
                # The project pilot's turn: its code events and their pointers (U8); the owner's turn also selects.
                pilot_trace = await pilot.begin(
                    user_id=prompt_user_id or "", slug=project.slug, project_type=project.project_type,
                    generation=project.generation, title=project.title, description=project.description,
                    mode=run_start.mode or project.mode,    # what is going on in the course goes before the stored stage
                    subprojects=project.subprojects,
                    run_origin=str(message.context.get("run_origin")
                                   or ("chat" if message.context.get("interactive_delivery") else "")),
                    owner_turn=bool(message.context.get("interactive_delivery")), context=message.context,
                    signals=run_start.cards, return_gap_days=run_start.return_gap_days, events=run_start.events,
                    keeps_hints=project.project_type in self._project_run_hooks.hints_stay,
                    # Where the course stands, for the ranker too; a run with no programme has no such state. Not
                    # `summary_beside`: what that adds is about the block of this request, which the ranker never sees.
                    learning_state=run_start.summary if run_start.programme is not None else (),
                    sitting_open=run_start.sitting_open)

            # Biographical and skills are two independent reads — fetch concurrently.
            # Each keeps its own failure handling: biographical warns and degrades to [],
            # _load_skills already degrades to [] internally. A project request notes a failed read: its prefix is
            # then the stored one, never a candidate built without the account's facts or skills (decisions/
            # project_prefix_frozen_per_generation.md).
            failed_reads: List[str] = []

            async def _load_biographical() -> list:
                if not (account_id and self.repository):
                    return []
                try:
                    return await self.repository.get_biographical_context_cached(
                        owner_id=account_id,
                        limit=100
                    )
                except Exception as e:
                    logger.warning(f"🧠 [SmartResponseAgent] Failed to load biographical: {e}")
                    failed_reads.append("facts")
                    return []

            # The turn's place is read once, here: the projects board needs it before the prompt, the projects
            # specialist's offer reuses it below (`_offer_projects`).
            pre_turn: List[Any] = [
                _load_biographical(), self._load_skills(
                    prompt_user_id, failed_out=failed_reads,
                    project_type=(project.project_type or None) if project else None),
                self._place_and_board(message, project is not None, prompt_user_id),
                self._open_asks(prompt_user_id, None if own_room else project),
            ]
            if pilot is not None and pilot_trace is not None:
                # The ranking of the run's start pieces (D18; none: no call) or, without it, the owner turn's selector,
                # both beside the other pre-turn reads (build plan D7).
                if pilot.ranked:
                    pre_turn.append(pilot.rank_run_start(
                        pilot_trace, self._live_message_text(message, text), message.context, account_id=account_id))
                elif pilot_trace.owner_turn:
                    pre_turn.append(pilot.select(pilot_trace, text, account_id=account_id))
            cached_biographical, skills, (chat_place, open_projects), asks_open, *_ = await asyncio.gather(*pre_turn)

            biographical_facts = self.prompt_builder.merge_enriched_context_with_biographical(
                enriched_context=enriched_context,
                cached_biographical=cached_biographical
            )

            if enriched_context and enriched_context.get("facts"):
                logger.info(
                    "🧠 [SmartResponseAgent] Merged context: %s biographical + %s semantic = %s total",
                    len(cached_biographical),
                    len(enriched_context.get("facts", [])),
                    len(biographical_facts)
                )

            if own_room:
                # What is known of the owner's life is searched there when it is needed; their standing orders hold.
                biographical_facts = [f for f in biographical_facts if isinstance(f, dict) and is_directive(f)]

            email_for_triage = message.context.get("email_for_triage")
            extra_static_blocks = None
            email_block: Optional[str] = None
            if email_for_triage:
                email_block = (
                    "email_for_triage {\n"
                    + EXTERNAL_REMINDER
                    + "\n"
                    + wrap_untrusted(
                        json.dumps(email_for_triage, ensure_ascii=False, indent=2),
                        nonce=secrets.token_hex(8), store="email", ref="email_for_triage",
                        label="daily email review",
                    )
                    + "\n}"
                )
                if not project_mode:
                    # The main chat keeps it in the system prompt, as before. A project request sends it as a
                    # turn-local part after the own words (below): the system prompt is the generation's prefix (§5.3).
                    extra_static_blocks = [email_block]
            prompt_extra: Dict[str, Any] = {}
            if open_projects:
                # After the cache marker, next to the reminders (PROJECT_INBOX_RFC §4.9): never in a project request.
                prompt_extra["open_projects"] = open_projects
            if project:
                extra_static_blocks = [*(extra_static_blocks or []), project.block]
                if answer_fields and not own_room:      # there the profile's output format carries them
                    # From the type alone, so the same on every run of the generation (decisions/
                    # project_type_answer_key.md). None declared: the prompt is as without the seam, byte for byte.
                    extra_static_blocks.append(render_answer_fields(answer_fields))
                turn_parts: List[str] = []
                prompt_extra["turn_parts_out"] = turn_parts
                template_parts: List[str] = []    # the tokens' text the prompt was built from (the prefix key)
                prompt_extra["template_out"] = template_parts

            # The one rule that explains a wrapped block to the model (a member's message in the history, an outside
            # bot's): the neutral tag's reminder as a static block, once, unless the email block carries it already.
            # A project's request sends its stored prefix whole (§5.3), which cannot follow one turn's history: its
            # prefix always carries the reminder (`PREFIX_VERSION`), a member's message may arrive at any turn.
            reminder = ([EXTERNAL_REMINDER] if project_mode
                        else external_reminder_block(conversation_history, carried=email_block is not None))
            if reminder:
                extra_static_blocks = [*(extra_static_blocks or []), *reminder]   # the one insertion

            system_prompt = await self.prompt_builder.build_for_agent(
                agent_type=_OWN_ROOM_PROMPT_PROFILE if own_room else (
                            (_PROJECT_PILOT_PROMPT_PROFILE if pilot_trace is not None else _PROJECT_PROMPT_PROFILE)
                            if project else _PROMPT_PROFILE),
                user_id=prompt_user_id,
                account_id=account_id,
                routing_metadata=routing_metadata,
                capabilities=eff.ctx.capabilities,
                biographical_facts=biographical_facts,
                kb_preamble=True,
                agent_notes=agent_notes,
                extra_static_blocks=extra_static_blocks,
                skills_catalog=render_course_catalog(skills, HAND_OVER_SKILLS) if own_room else render_catalog(skills),
                session_key=turn_key,
                **prompt_extra,
            )
            if own_room:
                self._check_own_room_prompt(system_prompt, answer_fields, prompt_user_id, account_id)

            clock = CURRENT_TURN_CLOCK.get()
            if clock is not None:
                clock.snapshot_at = time.time()

            def end_last_user_message(text: str, third_party: bool = False) -> None:
                # This turn's parts end the last user message, in memory only. In project mode they are marked
                # turn-local and follow the owner's own words, which stay exactly as the next turn re-sends them from
                # storage (§5.3): the adapters keep the own words as the cacheable prefix. Outside text (the inbox, an
                # email) is marked so: a model with a per-turn developer channel keeps it a user item
                # (NATIVE_TURN_HISTORY_RFC §4.1).
                last = clean_history[-1]
                part = MessagePart(text=text, turn_local=project_mode, third_party=third_party and project_mode)
                clean_history[-1] = last.model_copy(update={"parts": [*last.parts, part]})

            # Whether this turn sent the anchor: the stored frame records it (`RequestFrame.turn_anchor`), so the
            # keep-alive and the fold send it exactly when the turn did.
            turn_anchor = False
            if project_mode and clean_history and clean_history[-1].role == "user" and pilot_trace is None:
                # The same anchor the main chat prepends, as this turn's first part after the owner's words. The
                # project pilot sends none: its standing rules replace it (project_pm_concept.md, "What the pilot
                # holds").
                end_last_user_message(USER_TURN_SYSTEM_ANCHOR)
                turn_anchor = True

            # The external task queue (EXTERNAL_TASK_QUEUE_RFC §5.3, E2, D11): offered as the task specialist's intent on
            # the owner's own chat turn, on the owner's request in a voice call (`ask_alek`, `send_to_chat`) or while one
            # of the owner's reminders runs (`task_entry`), of a flagged user only, and only to the Smart that entry
            # reaches first (`_entry_chain_holds`): a Smart reached through any other delegation is not the owner's own
            # turn. The specialist repeats the gate in code and checks the flag fresh.
            # A project's requests share one cached prefix per generation, its tool list included, whoever runs them
            # (PROJECT_CHANNELS_RFC §5.3): in project mode no gate on the run type changes the tools. The internal
            # intents are offered on every run of the user they are available to, and their specialists repeat the
            # entry gate in code and refuse any other run; owner-only local tools are declared and refused at
            # execution when the owner is not in the run (`owner_only_refusal`).
            project_tools = project is not None
            owner_present = bool(message.context.get("interactive_delivery"))
            offer_external_tasks = bool(
                prompt_user_id and self._external_tasks_enabled
                and (project_tools or self._entry_chain_holds(message)))
            offer_projects = self._offer_projects(message, project_tools, prompt_user_id, chat_place)
            offered, turned_off = await self._offered_intents(offer_external_tasks, prompt_user_id, offer_projects)
            tools = ([build_hand_over_tool_declaration([i["name"] for i in offered])] if own_room
                     else self._get_tool_declarations(offer_external_tasks, offered, turned_off))
            if pilot_trace is not None and not own_room:
                # The guidance field of a delegated result is declared once, on the delegate tool (U6).
                tools = [with_guidance_sentence(tools[0]), *tools[1:]]
            local_tools = None
            if skills:
                tools.append(build_use_skill_tool_declaration())
                # Built per execution attempt: provider rotation re-enters _run with a fresh transcript.
                local_tools = {
                    USE_SKILL_TOOL: make_use_skill_handler(skills, visible_skill_names(clean_history), loaded_now),
                }
                if self.skill_service and (owner_present or project_tools) and not own_room:
                    tools.append(build_draft_skill_tool_declaration())
                    local_tools[DRAFT_SKILL_TOOL] = make_draft_skill_handler(
                        lambda s, ch: self.skill_service.draft(prompt_user_id, s, ch)
                    ) if owner_present else owner_only_refusal(DRAFT_SKILL_TOOL)

            # Interactive turns only: the owner confirms with `$memory save`, so a run with no
            # owner in the chat (reminder, daily review, voice errand, /worker) gets no tool.
            # Not offered in project mode: a project holds no life facts (PROJECT_CHANNELS_RFC §5.3).
            if (self.memory_fact_service and prompt_user_id and message.context.get("interactive_delivery")
                    and not project_mode):
                tools.append(build_propose_memory_facts_tool_declaration())
                local_tools = dict(local_tools or {})
                local_tools[PROPOSE_MEMORY_FACTS_TOOL] = make_propose_memory_facts_handler(
                    lambda d: self.memory_fact_service.propose(
                        prompt_user_id, message.context.get("session_id"), d,
                    )
                )

            # A project's owner texts (decision project_owner_texts_by_draft.md): drafted only on the owner's own
            # interactive turn in the project's channel (a member's message never runs Smart; a reminder run is not
            # interactive), for this turn's project only; the owner's save is the one write. Declared on every run of
            # the project (one tool list per generation), refused at execution when the owner is not in the run.
            if project is not None and self._project_texts is not None and prompt_user_id:
                texts, owner, slug = self._project_texts, prompt_user_id, project.slug
                tools.append(build_propose_project_text_declaration(texts.brief_heading(project.project_type)))
                local_tools = dict(local_tools or {})
                local_tools[PROPOSE_PROJECT_TEXT_TOOL] = make_propose_project_text_handler(
                    lambda target, text, reason: texts.draft(owner, slug, target, text, reason,
                                                            origin=DraftOrigin.MODEL),
                ) if owner_present else owner_only_refusal(PROPOSE_PROJECT_TEXT_TOOL)

            # The awaiting-answers list's record tool: declared on every run of the project (one tool list per generation, §5.3),
            # whoever runs it; a run without the owner may record too (a reminder run that asks him something).
            # A room of its own has neither the tool nor the part: its records say what is open.
            if project is not None and self._project_awaiting_answers is not None and prompt_user_id and not own_room:
                log, owner, slug = self._project_awaiting_answers, prompt_user_id, project.slug
                tools.append(build_awaiting_answers_declaration())
                local_tools = dict(local_tools or {})
                local_tools[AWAITING_ANSWERS_TOOL] = make_awaiting_answers_handler(
                    lambda args: log.record(owner, slug, args, self._user_timezone))

            # The project's record tools (decision project_catalogue_tool.md): `catalogue` and `learning` write the
            # registries code builds the lines of, through the run's record binding. Declared on every run of a project
            # whose template has such a registry (one tool list per generation, §5.3), whoever runs it: provenance
            # comes from the run's origin.
            if record_binding is not None and self.workspace_service is not None:
                for declaration in record_tool_declarations(project.registries):
                    tools.append(declaration)
                    local_tools = dict(local_tools or {})
                    local_tools[declaration["name"]] = record_binding(self.workspace_service.catalogue_record)
            # The type's own tools (hook 2), right after: "from the type and template only" (COACHING_PLATFORM_RFC
            # §5.7 row 2), so the host declares every one of them on every run of the project and filters none; each
            # is answered by the handler hook 1 bound to this run, and one it gave no handler by the engine as an
            # unknown tool.
            if project is not None:
                for declaration in type_tools:
                    tools.append(declaration)
                    handler = run_start.handlers.get(declaration["name"])
                    if handler is not None:
                        local_tools = dict(local_tools or {})
                        local_tools[declaration["name"]] = handler

            # Every path, interactive or not (D2, D5): background writes are labelled with their origin, not
            # forbidden. Outside `if skills:` — a skills-store failure must not take the workspace away (§7.1).
            if self.workspace_service and prompt_user_id:
                tools.append(build_workspace_tool_declaration(playbook=own_room or pilot_trace is not None))
                local_tools = dict(local_tools or {})
                local_tools[WORKSPACE_TOOL] = make_workspace_handler(
                    self.workspace_service,
                    prompt_user_id,
                    run_origin,
                    message.context.get("run_fire_key"),
                    WorkspaceReferences(
                        skills=tuple((s.name, s.body) for s in skills),
                        notes=tuple(n for n in agent_notes if isinstance(n, dict)),
                    ),
                    playbook=pilot_trace is not None,
                    playbook_tree=(pilot.served_playbook(pilot_trace)
                                   if pilot is not None and pilot_trace is not None else None),
                    session=workspace_session,
                )

            note_pointers = pilot.note_pointer_block(pilot_trace) if pilot and pilot_trace is not None else ""
            if project and (turn_parts or project.has_skill or note_pointers):
                # The per-turn parts end the last user message, keyed: the system prompt and the history before
                # stay the same between turns (PROJECT_CHANNELS_RFC §5.3). In memory only, never stored. The project
                # pilot's selected pointers ride it (U5).
                # Under the pilot the block's procedure is a type text alone: no module text is ever composed in.
                header = project_turn_note_header(project.slug, has_skill=project.has_skill,
                                                  type_text_only=pilot is not None, pointers=note_pointers)
                end_last_user_message(keyed_header(header, turn_parts, turn_key))
            if project is not None and clean_history and clean_history[-1].role == "user":
                # The bot's own notes, on its latest reply and on a run since then that ended with none: hints from
                # then, turn-local, never stored. A type that keeps each reply's note in the talk has the latest one there
                # already, beside its reply: it is not shown twice.
                shown_note = project.turn_note
                if shown_note is not None and note_stands_in(clean_history, shown_note):
                    shown_note = None
                for own_note, render in ((shown_note, render_turn_note), (project.silent_note, render_silent_note)):
                    if own_note is not None:
                        note_header, note_lines = render(own_note, self._user_timezone)
                        end_last_user_message(keyed_header(note_header, note_lines, turn_key))
            # The summary's parts: said again once the prefix is known, beside the block it holds (below).
            summary_slot: Optional[Tuple[int, int]] = None
            if run_start.summary and clean_history and clean_history[-1].role == "user":
                # The type's summary part (hook 1; Learning: how the owner's words arrived): code's text in the system's
                # voice, keyed, turn-local and never stored.
                for line in run_start.summary:
                    end_last_user_message(wrap_system(line, turn_key))
                summary_slot = (len(clean_history) - 1, len(clean_history[-1].parts) - len(run_start.summary))

            # The project's inbox (PROJECT_INBOX_RFC §4.6): what other places handed to it, held for this owner turn by
            # the handler. Shown after the owner's own words as one more turn-local part, never stored; this turn's
            # record of them goes into the stored tool activity below. Smart cuts the list at the cap.
            inbox_shown: List[InboxItem] = []
            if project is not None and clean_history and clean_history[-1].role == "user":
                held_items = items_from_context(message.context)
                inbox_shown = held_items[:SHOW_MAX]
                if inbox_shown:
                    end_last_user_message(keyed_header(
                        INBOX_HEADER, inbox_lines(inbox_shown, len(held_items) - len(inbox_shown), _nonce), turn_key),
                        third_party=True)

            # The awaiting-answers list's part, on every project run, even with nothing open: the title, the record-first sentence and
            # the open entries. Turn-local, never stored; it sits after the turn note and the inbox, before the running
            # jobs, and the placed playbook cards (their own turn-local part, added last) follow all of them.
            # A failed read (None) says so and does not invite recording again. The instruction to record is kept only
            # when the tool is declared in this run: a generation whose stored prefix predates the tool has none until
            # its next fold, so the part is rendered with the instruction here and re-rendered below once the prefix is
            # known (`render_asks`).
            asks_slot: Optional[Tuple[int, int]] = None

            def render_asks(can_record: bool) -> str:
                return keyed_header(
                    awaiting_answers_part_text(bool(asks_open), can_record=can_record, readable=asks_open is not None),
                    [f"- {entry_line(e)}" for e in (asks_open or [])], turn_key)

            if (project is not None and self._project_awaiting_answers is not None and not own_room and clean_history
                    and clean_history[-1].role == "user"):
                end_last_user_message(render_asks(True))
                asks_slot = (len(clean_history) - 1, len(clean_history[-1].parts) - 1)

            running = await self._load_running_jobs(prompt_user_id, message)
            if running:
                end_last_user_message(keyed_header(
                    RUNNING_JOBS_HEADER, running_job_lines(running, time.time()), turn_key))
            # The note is turn-local; the tool is part of the prefix, so in project mode it is declared whether or not
            # a job runs now (with none, a call finds no job and says so).
            if running or (project_tools and self.long_turn_registry and prompt_user_id):
                tools.append(build_cancel_long_turn_tool_declaration())
                local_tools = dict(local_tools or {})
                local_tools[CANCEL_LONG_TURN_TOOL] = make_cancel_long_turn_handler(
                    self.long_turn_registry, prompt_user_id, running)

            if email_block and project_mode and clean_history and clean_history[-1].role == "user":
                # The daily email review in a workroom: the emails are this run's input, after the own words (§5.3).
                end_last_user_message(email_block, third_party=True)

            clean_history = self._with_turn_event(
                clean_history, message, turn_key, turn_local=project_mode,
                pointers=pilot.event_pointer_block(pilot_trace) if pilot and pilot_trace is not None else "")

            response_schema = self._response_schema_for(project_full=project is not None, answer_fields=answer_fields)
            prefix: Optional["ProjectPrefix"] = None
            # A run on a setting of its own claims nothing: the store keeps one prefix per project, another key
            # would replace it, and the project's next run would pay for a cold one. It sends what it assembled.
            if project is not None and project.prefixes is not None and not eff.run_pinned:
                # One prefix per generation, whoever runs the request (§5.3; decisions/
                # project_prefix_frozen_per_generation.md): what was just assembled is only the candidate; the request
                # sends the generation's stored prefix when its key matches, else this one, stored first-writer-wins.
                candidate = self._request_frame(
                    LLMRequest(model_name=eff.ctx.model_name, system_instruction=system_prompt, messages=[],
                               tools=tools, response_schema=response_schema, thinking=eff.thinking_effort,
                               turn_key=turn_key),
                    eff, project.generation, block_stamp=project.stamp,
                    template_digest=text_digest("".join(template_parts)), block_holds=project.block_holds)
                prefix = await project.prefixes.prefix_for(prompt_user_id, project.slug, candidate,
                                                           degraded=bool(failed_reads) or project.incomplete)
                system_prompt, tools, response_schema = prefix.system_prompt, prefix.tool_list(), prefix.schema()
                local_tools = self._prefix_local_tools(tools, local_tools, skills, clean_history)
            if project is not None:
                # The type's keys this request asks for, its prefix decides: a stored prefix sent in place of a poorer
                # candidate (a failed account read) may predate a key, and its answer then owes none.
                asked = frozenset(response_schema.get("required") or ()) - ANSWER_OBJECT_KEYS if response_schema \
                    else frozenset()
            # The record tools this request declares, its generation's prefix decides: the workspace refuses a text write
            # to a registry one of them writes; a prefix that predates them leaves those writes to the workspace.
            workspace_session.record_tools = frozenset(
                {t.get("name") for t in tools} & {CATALOGUE_TOOL, LEARNING_TOOL, *(d.get("name") for d in type_tools)})

            if asks_slot is not None and AWAITING_ANSWERS_TOOL not in {t.get("name") for t in tools}:
                message_at, part_at = asks_slot
                holder = clean_history[message_at]
                parts = list(holder.parts)
                parts[part_at] = parts[part_at].model_copy(update={"text": render_asks(False)})
                clean_history[message_at] = holder.model_copy(update={"parts": parts})

            if summary_slot is not None and project is not None:
                # The block this request sends is the prefix's, and may be behind the type's records: the summary says
                # what is newer than it holds. After the asks part's own place was used, which this may move.
                beside = run_start.summary_beside(prefix.frame.block_holds if prefix is not None else project.block_holds)
                message_at, part_at = summary_slot
                holder = clean_history[message_at]
                parts = list(holder.parts)
                parts[part_at:part_at + len(run_start.summary)] = [
                    MessagePart(text=wrap_system(line, turn_key), turn_local=project_mode) for line in beside]
                clean_history[message_at] = holder.model_copy(update={"parts": parts})

            pilot_hooks: Dict[str, Any] = {}
            if pilot is not None and pilot_trace is not None and project is not None:
                # The pilot's pointed bodies ride this run as its last turn-local part, never stored (the stored tool
                # activity below holds only real tool calls); a recurring moment is placed again in its run.
                workspace_handler = (local_tools or {}).get(WORKSPACE_TOOL)
                pointed = [*pilot_trace.note_pointers, *pilot_trace.event_pointers]
                if clean_history and clean_history[-1].role == "user":
                    placement = await pilot.place(workspace_handler, pointed, pilot_trace)
                    if placement.text:
                        end_last_user_message(wrap_system(placement.text, turn_key))
                elif pointed:
                    # Like every other turn-local part, the body needs the user's message last. Nothing is placed (and
                    # so nothing recorded as placed), so a later in-run placement of the same entry is not suppressed.
                    logger.warning("[SmartResponseAgent] pilot bodies not attached: the history does not end with a "
                                   "user message project=%s pointed=%d", project.slug, len(pointed))
                trace, guided = pilot_trace, pilot

                async def result_guidance(tc: Any, tr: Any) -> Any:
                    guidance, notes = await guided.result_guidance(trace, workspace_handler, tc, tr,
                                                                   account_id=account_id)
                    return guidance, [wrap_system(n, turn_key) for n in notes]
                pilot_hooks["result_guidance"] = result_guidance

            engine = DelegationEngine(self.coordinator)
            base_request = LLMRequest(
                model_name=eff.ctx.model_name,
                system_instruction=system_prompt,
                messages=clean_history,
                tools=tools,
                response_schema=response_schema,
                thinking=eff.thinking_effort,
                max_tokens=self.MAX_TOKENS,
                turn_key=turn_key,
                project_layout=project_mode,
            )
            # Every response of this run, in order: the last one is the answer's call, and one served by a fallback
            # means another model answered a call (no native record, NATIVE_TURN_HISTORY_RFC §4.2).
            responses: List[LLMResponse] = []

            # Closure: every LLM call inside the engine routes through the
            # per-call provider in eff.ctx, with eff.ctx as the fallback ctx.
            # No mutation of self.llm / self._agent_execution_context.
            async def call_llm_for_engine(req: "LLMRequest", turn: int = 0) -> "LLMResponse":
                clock = CURRENT_TURN_CLOCK.get()
                if clock is not None and req.timeout is None:
                    req = req.model_copy(update={"timeout": clock.call_timeout()})
                response = await self._call_llm(
                    req,
                    turn,
                    llm_override=eff.ctx.provider,
                    fallback_ctx_override=eff.ctx,
                )
                responses.append(response)
                return response

            engine_context = {
                **message.context,
                NATIVE_FORMATS_KEY: to_plain(eff.ctx.provider.native_formats(eff.ctx.model_name)),
            }

            # The owner's zone for the tools' readers that date by the client's day (`client/` pages).
            with run_zone_scope(self._user_timezone):
                delegation_result = await engine.execute(
                    call_llm=call_llm_for_engine,
                    base_request=base_request,
                    context=engine_context,
                    max_turns=clock.max_loop_turns if clock is not None else self.MAX_DELEGATION_TURNS,
                    terminal_tool="deliver_response",
                    intent_fanout=dict(self._descriptor.intent_fanout),
                    calling_agent_id=self.agent_id,
                    max_retries=self.MAX_AGENT_RETRIES,
                    retry_backoff=self.RETRY_BACKOFF_SECONDS,
                    local_tools=local_tools,
                    use_turn_clock=True,
                    turn_key=turn_key,
                    offered_intents=frozenset(item["name"] for item in offered),
                    # A refused call sent beside the reply holds the reply back once (a record the reply speaks of).
                    repair_refused_siblings=True,
                    **pilot_hooks,
                )
            run_ended.append(delegation_result)

            if delegation_result.failed:
                return AgentResponse.failure(
                    task_id=message.task_id,
                    agent_id=self.agent_id,
                    error=TURN_CAP_ERROR,
                )

            silence_allowed = bool(message.context.get("silence_allowed"))
            answer: Dict[str, Any] = {}
            smart_response, history_summary, reply_note = self._build_smart_response(
                delegation_result, silence_allowed=silence_allowed, answer_out=answer,
                silent_keys=frozenset(NOTE_KEYS) | asked if asked is not None else frozenset())
            smart_response, history_summary, scrubbed = scrub_reply(smart_response, history_summary, turn_key)
            reply_note, note_scrubbed = self._scrubbed_note(reply_note, turn_key)
            scrubbed += note_scrubbed
            field_values: Dict[str, str] = {}
            for name, value in values_from_answer(answer, answer_fields).items():
                field_values[name], count = scrub_value(value, turn_key)
                scrubbed += count
            if scrubbed:
                logger.warning("[SmartResponseAgent] scrubbed %d key/tag spellings from the reply", scrubbed)
            if (not smart_response.text.strip() and delegation_result.async_dispatches):
                logger.info("empty_text_after_async agent=%s intents=%s",
                            self.agent_id, delegation_result.async_dispatches)
            provider, model = self._answered_by(eff, responses)
            if is_empty_turn(smart_response.text, smart_response.structured_data, delegation_result.delivery_items,
                             delegation_result.async_dispatches):
                # A turn that may end with no reply (a reminder) ends empty on purpose: INFO, not an error. The
                # returned failure is the same, the reminder task reads it.
                if silence_allowed:
                    logger.info(
                        "silent_end agent=%s model=%s terminal=%s",
                        self.agent_id, model, delegation_result.terminal_tool_args is not None,
                        extra={"event": "silent_end", "agent_id": self.agent_id},
                    )
                else:
                    logger.error(
                        "empty_answer agent=%s model=%s terminal=%s",
                        self.agent_id, model, delegation_result.terminal_tool_args is not None,
                        extra={"event": "empty_answer", "agent_id": self.agent_id,
                               "via_terminal_tool": delegation_result.terminal_tool_args is not None},
                    )
                ended = AgentResponse.failure(
                    task_id=message.task_id, agent_id=self.agent_id, error=EMPTY_ANSWER_ERROR,
                )
                if silence_allowed and project is not None and reply_note is not None:
                    ended.metadata[TURN_NOTE_METADATA_KEY] = reply_note      # why it stayed silent, for the next run
                return ended
            if project is not None and reply_note is None:
                logger.info(
                    "[SmartResponseAgent] turn_note missed project=%s origin=%s provider=%s model=%s",
                    project.slug, self._run_origin(message), provider, model)
            total_tokens = delegation_result.total_tokens
            delivery_items = delegation_result.delivery_items

            # Post-processing: fire-and-forget history summary generation.
            # Launched as background task — does NOT block user response delivery.
            # conversation_handler awaits the task after sending to Slack.
            summary_task = None
            if not history_summary and smart_response.text:
                summary_task = asyncio.create_task(
                    self._generate_history_summary(smart_response.text)
                )

            self._on_agent_success(len(smart_response.text), total_tokens, output_text=smart_response.text)

            metadata = {
                "model": model,
                "tokens": total_tokens,
                "response_length": len(smart_response.text),
            }
            if project is not None and reply_note is not None:
                metadata[TURN_NOTE_METADATA_KEY] = reply_note
            if project_mode:
                # This turn's tool calls and results as text, for the project session's stored turn (§5.2), the calls
                # sent beside the reply included (they are not in `messages`, which the native items are built from).
                this_turn = delegation_result.messages[len(clean_history):]
                metadata["tool_activity"] = render_tool_activity([*this_turn, *delegation_result.terminal_round])
                native = await self._native_items(eff, this_turn, responses)
                if native is not None:
                    metadata[NATIVE_ITEMS_METADATA_KEY] = native
                # What the talk keeps beside the turn, for a type that keeps it: the reply's note, then every hint this
                # request carried.
                beside: List[str] = []
                if (reply_note is not None and project is not None
                        and project.project_type in self._project_run_hooks.hints_stay):
                    beside.append(kept_note(reply_note))
                if pilot is not None and pilot_trace is not None:
                    beside.append(pilot.turn_hints(pilot_trace, guidance_fields(this_turn)))
                if any(beside):
                    metadata[TURN_HINTS_METADATA_KEY] = "\n\n".join(text for text in beside if text)
                if (project is not None and project.project_type in self._project_run_hooks.writes_at_fold
                        and str(message.context.get(OWNER_TEXT_KEY) or "").strip()):
                    metadata[TURN_SPOKEN_METADATA_KEY] = bool(message.context.get(SPOKEN_TURN_KEY))
                # The prompt size of the turn's last model call, every input leg: the fold's ceiling (§5.5).
                metadata[LAST_PROMPT_TOKENS_METADATA_KEY] = delegation_result.last_input_tokens
                # The stamp of the live user message, for the stored owner turn (§5.3).
                metadata[USER_MESSAGE_AT_METADATA_KEY] = live_message_at
                if history_marks.get(HISTORY_NEXT_SEQ_KEY):
                    # The next seq this request's history was read at: the stored owner turn is placed by it (§5.3).
                    metadata[HISTORY_MARK_METADATA_KEY] = history_marks[HISTORY_NEXT_SEQ_KEY]
            if project and inbox_shown:
                # The record of the inbox items this turn showed heads the stored model message, so later turns and the
                # fold see them without the stored bytes up to the owner's words changing (PROJECT_INBOX_RFC §4.6); the
                # handler takes the ids once the turn is stored.
                note = inbox_note(inbox_shown, _nonce)
                if TOOL_ACTIVITY_METADATA_KEY in metadata:
                    metadata[TOOL_ACTIVITY_METADATA_KEY] = _with_note(note, metadata[TOOL_ACTIVITY_METADATA_KEY])
                metadata[INBOX_SHOWN_METADATA_KEY] = InboxShown(
                    item_ids=tuple(item.item_id for item in inbox_shown), generation=project.generation, note=note)
            if project and not eff.run_pinned:
                # The request this turn sent, for the fold and the keep-alive to resend (§5.5); whoever stores the turn
                # keeps it. The prefix is the generation's; the anchor and the cache's interval are this turn's own
                # (the run that built the prefix may have been one no talk follows).
                frame = (prefix.frame if prefix is not None
                         else self._request_frame(base_request, eff, project.generation, block_stamp=project.stamp,
                                                   block_holds=project.block_holds))
                metadata[REQUEST_FRAME_METADATA_KEY] = frame.model_copy(update={
                    "turn_anchor": turn_anchor,
                    "keepalive_s": eff.ctx.provider.cache_keepalive_s(frame.model, eff.cache_lifetime)})
            if history_summary:
                metadata["response_summary"] = history_summary
            if summary_task:
                metadata["response_summary_task"] = summary_task
            if delegation_result.history_contexts:
                metadata.update(delegation_result.history_contexts)
                logger.info(
                    "💾 [SmartResponseAgent] history_contexts set: %s",
                    {k: len(v) for k, v in delegation_result.history_contexts.items()}
                )
            if pilot is not None and pilot_trace is not None:
                await pilot.commit(pilot_trace, smart_response.text)

            if not is_empty_turn(smart_response.text, smart_response.structured_data, delivery_items, ()):
                # The reply is given: from here a key it lacks is missing. A run that only dispatched work gave none.
                reply_values = field_values
            return AgentResponse.success(
                task_id=message.task_id,
                agent_id=self.agent_id,
                result=smart_response,
                confidence=1.0,
                metadata=metadata,
                delivery_items=delivery_items,
            )

        except TranscriptLockedError:
            # Terminal provider-transient lock — let execute() rotate to the next
            # allowed provider (cross-provider execution retry). Not swallowed here.
            raise
        except Exception as e:
            self._on_agent_error(e)
            return AgentResponse.failure(
                task_id=message.task_id,
                agent_id=self.agent_id,
                error=f"Smart response failed: {str(e)}"
            )
        finally:
            if pilot is not None and pilot_trace is not None:
                pilot.end(pilot_trace)   # a turn that did not commit reaches the trace sink uncommitted
            await self._finish_run(run_start, run_ended, history_len,
                                   field_answers(answer_fields, asked, reply_values))

    @staticmethod
    def _answered_by(eff: _EffectiveExecution, responses: List[LLMResponse]) -> Tuple[Optional[str], Optional[str]]:
        """The provider and the model that gave this turn's answer, its last call's: the fallback's after a failover,
        the tier's model where the provider did not know the one the run named, else the run's own."""
        last = responses[-1] if responses else None
        if last is not None and last.served_by_fallback:
            return eff.ctx.fallback_provider_name, eff.ctx.fallback_model_name
        return eff.ctx.provider_name, (last.served_by_tier_model if last is not None else None) or eff.ctx.model_name

    @staticmethod
    async def _native_items(eff: _EffectiveExecution, this_turn: List[Message],
                            responses: List[LLMResponse]) -> Optional[NativeItems]:
        """This turn's native items for the stored owner turn (NATIVE_TURN_HISTORY_RFC §4.2), when one model served the
        whole run: none after a rotation or a call a fallback or the tier's model answered. The adapter decides whether
        its model keeps them (`LLMPort.native_items`); a failure to build them leaves the turn text, never fails it."""
        if eff.rotated or not responses or any(r.served_by_fallback or r.served_by_tier_model for r in responses):
            return None
        final = Message(role="model", parts=[MessagePart(text=responses[-1].text or "")],
                        raw_content=responses[-1].raw_content)
        try:
            items = await eff.ctx.provider.native_items([*this_turn, final], eff.ctx.model_name)
        except Exception:
            logger.warning("[SmartResponseAgent] native items not built; the turn is stored as text", exc_info=True)
            return None
        if items is None:
            return None
        return NativeItems(provider=eff.ctx.provider_name or "", model=eff.ctx.model_name, items=items)

    @staticmethod
    def _prefix_local_tools(tools: List[Dict[str, Any]], local_tools: Optional[Dict[str, Any]], skills: list,
                            history: List[Message]) -> Optional[Dict[str, Any]]:
        """This run's local handlers for the tools the generation's prefix declares (§5.3). The prefix may have been
        built when the account looked otherwise (a skill since deleted, a skills-store failure now): `use_skill` then
        gets its handler over the skills read now (an unknown name is answered as such); a handler for a tool the prefix
        does not declare is dropped, since the model never sees that tool. Any other declared tool without a handler is
        answered by the engine as an unknown tool."""
        declared = {tool.get("name") for tool in tools}
        handlers = dict(local_tools or {})
        if USE_SKILL_TOOL in declared and USE_SKILL_TOOL not in handlers:
            handlers[USE_SKILL_TOOL] = make_use_skill_handler(skills, visible_skill_names(history))
        kept = {name: handler for name, handler in handlers.items() if name in declared}
        return kept or None

    def _entry_chain_holds(self, message: AgentMessage) -> bool:
        """True when the run has a task entry and this Smart is the one that entry reaches first: no call chain on a
        chat turn or a reminder's run (nothing delegated to this Smart), exactly `VOICE_CALL_CHAIN` on a voice request
        (Lelik, then the Alek gateway)."""
        from ...infrastructure.agent_coordinator import AgentCoordinator
        entry = task_entry(message.context)
        if entry is None:
            return False
        chain = list(message.context.get(AgentCoordinator.CALL_CHAIN_KEY) or [])
        return chain == (list(VOICE_CALL_CHAIN) if entry is TaskEntry.VOICE else [])

    @staticmethod
    def _live_message_text(message: AgentMessage, text: str) -> str:
        """The run's live current message: the payload text when there is one (the owner's turn), else the text of
        the last current message part that has any (a background run's framed alert)."""
        if text.strip():
            return text
        for part in reversed(message.context.get("current_message_parts") or []):
            part_text = part.get("text") if isinstance(part, dict) else getattr(part, "text", None)
            if isinstance(part_text, str) and part_text.strip():
                return part_text
        return ""

    @staticmethod
    def _with_turn_event(history: List[Message], message: AgentMessage, turn_key: str, *,
                         turn_local: bool = False, pointers: str = "") -> List[Message]:
        """The event a code-started run reports (`TurnEvent`, set only by `notify`): one more part at the end of the
        last user message, its header keyed with this attempt's key and its lines outside the key. Turn-local: it
        is added to the request in memory and never stored; in project mode (`turn_local`) the part is marked so, after
        the own words and outside the cached prefix (§5.3). No event, or no user message last: `history` as is.

        `pointers` (the project pilot's code-event pointers, U5) go on lines after the event's header, inside the key;
        with no event they are a keyed part of their own."""
        event = TurnEvent.from_context(message.context)
        if not history or history[-1].role != "user" or (event is None and not pointers):
            return history
        last = history[-1]
        if event is None:
            text = keyed_header(pointers, [], turn_key)
        else:
            header = f"{event.header}\n{pointers}" if pointers else event.header
            text = keyed_header(header, list(event.lines), turn_key)
        # An event that holds outside text (`TurnEvent.outside`) stays a user item where turn-local parts would not.
        part = MessagePart(text=text, turn_local=turn_local,
                           third_party=event is not None and event.outside and turn_local)
        return [*history[:-1], last.model_copy(update={"parts": [*last.parts, part]})]

    def _offer_projects(self, message: AgentMessage, project_turn: bool, user_id: Optional[str],
                        chat_place: Optional[ProjectPlace]) -> bool:
        """Whether this turn offers the projects specialist: the owner's own interactive turn on Slack (the proposal's
        button lives there), reached by nothing (no call chain), in a place where projects are managed: his project's
        channel (a project turn), or by `ProjectManagementService.place` (`chat_place`, read once by `_chat_place`) an
        unbound channel that passes every BIND check or his primary chat. For the project inbox (PROJECT_INBOX_RFC
        §4.4): the owner's request in a voice call (this Smart is the one the call reaches, `_entry_chain_holds`), a run
        `notify` started (no call chain), and his primary chat on any platform. A failed place read offers nothing. The
        specialist repeats the gate in code.

        A project turn offers it on every run, whatever started it: the tool list is part of the generation's one
        cached prefix (PROJECT_CHANNELS_RFC §5.3); the specialist serves a project's `notify` runs (its reminder, its
        tutor review) as place `BACKGROUND`, listing and sending to another project's inbox."""
        from ...infrastructure.agent_coordinator import AgentCoordinator
        context = message.context
        if self._project_management is None or not user_id:
            return False
        if project_turn:
            return True
        entry = task_entry(context)
        if entry is TaskEntry.VOICE:
            return self._entry_chain_holds(message)
        if is_background_run(context):
            return not context.get(AgentCoordinator.CALL_CHAIN_KEY)
        if entry is not TaskEntry.CHAT or context.get(AgentCoordinator.CALL_CHAIN_KEY):
            return False
        platform = str(context.get("origin_platform") or "")
        return chat_place is not None and (platform == "slack" or chat_place.kind is ProjectPlaceKind.PRIMARY)

    async def _chat_place(self, message: AgentMessage, project_turn: bool,
                          user_id: Optional[str]) -> Optional[ProjectPlace]:
        """Where the owner's own interactive chat turn is (`ProjectManagementService.place`), read only for such a turn
        reached by nothing (no call chain) outside a project: a project turn is its place, and a call or a `notify` run
        is decided without one (`_offer_projects`). None for any other run and when the read fails (logged)."""
        from ...infrastructure.agent_coordinator import AgentCoordinator
        context = message.context
        if (self._project_management is None or not user_id or project_turn
                or task_entry(context) is not TaskEntry.CHAT or context.get(AgentCoordinator.CALL_CHAIN_KEY)):
            return None
        metadata = context.get("metadata") or {}
        try:
            return await self._project_management.place(
                user_id, str(context.get("origin_platform") or ""), str(context.get("origin_channel_id") or ""),
                str(metadata.get("channel_type") or "") if isinstance(metadata, dict) else "")
        except Exception as e:
            logger.warning("[SmartResponseAgent] project place not read; projects not offered: %s", type(e).__name__)
            return None

    async def _place_and_board(self, message: AgentMessage, project_turn: bool,
                               user_id: Optional[str]) -> Tuple[Optional[ProjectPlace], Optional[str]]:
        """The turn's place (`_chat_place`) and the `open_projects` block (PROJECT_INBOX_RFC §4.9, A7) for this request.

        The board is read where the owner may hand something to a project and nobody else reads the answer: his own
        turn in his primary chat (any platform), and his request relayed from a call (this Smart is the one the call
        reaches, `_entry_chain_holds`). Never in a project turn (its prompt is the generation's cached prefix), a channel
        bound to nothing, another project's channel or a `notify` run. Only where the projects specialist is offered
        (`_offer_projects`) and `manage_project` is available to the user (not turned off on his profile): the board
        exists to be acted on through that specialist. One read of the projects per such request; a failed read leaves
        the block out (logged) and the turn goes on."""
        place = await self._chat_place(message, project_turn, user_id)
        if (self._project_management is None or self.coordinator is None or not user_id
                or not self._offer_projects(message, project_turn, user_id, place)):
            return place, None
        # Offered, the specialist is also in a project turn, a `notify` run and a channel bound to nothing on Slack;
        # the board only where nobody else reads the answer: the primary chat, or a call (offered only through
        # `_entry_chain_holds`).
        on_call = task_entry(message.context) is TaskEntry.VOICE
        if project_turn or not (on_call or (place is not None and place.kind is ProjectPlaceKind.PRIMARY)):
            return place, None
        try:
            if not await self.coordinator.is_intent_available(Intent.MANAGE_PROJECT, user_id):
                return place, None
            return place, await self._project_management.open_projects_board(user_id)
        except Exception as e:
            logger.warning("[SmartResponseAgent] open projects board not read; no board this turn: %s", type(e).__name__)
            return place, None

    def _build_smart_response(
        self, result: DelegationResult, *, silence_allowed: bool = False, answer_out: Optional[Dict[str, Any]] = None,
        silent_keys: FrozenSet[str] = frozenset(),
    ) -> tuple[SmartResponse, Optional[str], Optional[ReplyNote]]:
        """Convert DelegationResult into SmartResponse + optional history_summary + the reply's turn note.

        Extraction itself (terminal_tool_args vs schema-enforced text) lives in
        extract_structured_response — shared helper. What stays local to
        Smart is the structured_data fallback below, specific to Smart's own
        delivery-item side channel. `answer_out` receives the answer object's keys, and `silent_keys` are
        those that alone make an empty reply (`extract_note`).
        """
        (user_text, summary, rich, link_list), note = extract_note(
            result.terminal_tool_args, result.text, silence_allowed=silence_allowed, answer_out=answer_out,
            silent_keys=silent_keys,
        )
        final_rich = rich if rich else result.structured_data
        return SmartResponse(text=user_text or "", structured_data=final_rich, link_list=link_list), summary, note

    @staticmethod
    def _scrubbed_note(note: Optional[ReplyNote], turn_key: str) -> Tuple[Optional[ReplyNote], int]:
        """The note with the turn's key and tag spellings scrubbed from each part, and the count; None when a part is
        blank after the scrub (no note)."""
        if note is None:
            return None, 0
        parts: Dict[str, str] = {}
        total = 0
        for key in NOTE_KEYS:
            parts[key], count = scrub_value(getattr(note, key), turn_key)
            total += count
        try:
            return ReplyNote(**parts), total
        except ValidationError:
            return None, total

    @classmethod
    def _response_schema_for(cls, project_full: bool = False, answer_fields: Sequence[AnswerField] = ()) -> dict:
        """The response schema: the project variant (its `response_summary` is a label) when the whole session is in
        view, with the keys of the project's type after the turn note's; with none it is the constant itself."""
        if not project_full:
            return cls._RESPONSE_SCHEMA
        base = cls._PROJECT_RESPONSE_SCHEMA
        if not answer_fields:
            return base
        return {**base, "properties": {**base["properties"], **{f.name: answer_field_schema(f) for f in answer_fields}},
                "required": [*base["required"], *(f.name for f in answer_fields)]}

    def _record_binding(self, call: WorkspaceCall, slug: str, record_day: Optional[date],
                        session: WorkspaceSession) -> Callable[[RecordWrite], Any]:
        """This run's binding of a record write (`ProjectRun.record`): a write with the run's call, the project's slug
        and the day its records belong to (`record_day`, else the owner's day at the write), made a tool handler over
        the run's workspace session (`make_record_handler`)."""
        zone = self._user_timezone

        def bind(write: RecordWrite) -> Any:
            async def write_record(name: str, args: Any) -> Any:
                return await write(call, slug, name, args, record_day or local_date(time.time(), zone))
            return make_record_handler(write_record, session)
        return bind

    def _check_own_room_prompt(self, prompt: str, fields: Sequence[AnswerField], user_id: Optional[str],
                               account_id: Optional[str]) -> None:
        """Raises, and so fails the turn, when the assembled prompt of a room of its own has no output format or one
        that does not name every key of the type's answer. The assembly's cached template is dropped, so the next turn
        reads the tokens again."""
        missing = [m for m in (_OWN_ROOM_REQUIRED_SECTION, *(f"{f.name}:" for f in fields)) if m not in prompt]
        if not missing:
            return
        self.prompt_builder.invalidate_agent_prompt(_OWN_ROOM_PROMPT_PROFILE, account_id=account_id, user_id=user_id)
        raise RuntimeError(f"prompt {_OWN_ROOM_PROMPT_PROFILE} lacks {', '.join(missing)}: its output format token is "
                           "not uploaded, or is an older one")

    async def _open_asks(self, user_id: Optional[str], project: Any) -> Optional[List[AskEntry]]:
        """The project's open awaiting-answers entries; [] without a project or the service; None when the read fails."""
        if project is None or self._project_awaiting_answers is None or not user_id:
            return []
        try:
            return await self._project_awaiting_answers.list_open(user_id, project.slug)
        except Exception as e:
            logger.warning("[SmartResponseAgent] awaiting-answers list unreadable; part says so: %s: %s",
                           type(e).__name__, e)
            return None

    async def _load_running_jobs(self, user_id: Optional[str], message: AgentMessage) -> list:
        """The user's other long turns still running. A registry failure means none."""
        if not self.long_turn_registry or not user_id:
            return []
        own = (message.context.get("metadata") or {}).get("turn_id")
        try:
            running = await self.long_turn_registry.list_running(user_id)
        except Exception as e:
            logger.warning("⏳ [SmartResponseAgent] running jobs unavailable: %s", e)
            return []
        return [r for r in running if r.turn_id != own]

    @staticmethod
    def _run_origin(message: AgentMessage) -> str:
        """Who started this run, stamped on every workspace write (AGENT_WORKSPACE_RFC §9)."""
        origin = message.context.get("run_origin")
        if origin:
            return str(origin)
        if message.context.get("interactive_delivery"):
            return "chat"  # set only by ConversationHandler
        logger.warning("🗂️ [SmartResponseAgent] run_origin missing; workspace writes are labelled background:unknown")
        return "background:unknown"

    async def _load_skills(
        self, user_id: Optional[str], failed_out: Optional[List[str]] = None, project_type: Optional[str] = None,
    ) -> List[Skill]:
        """The user's skills for this request. Optional procedures: a store failure means no skills (and `skills` is
        appended to `failed_out`, when given)."""
        if not self.skill_service or not user_id:
            return []
        try:
            return await self.skill_service.list_skills(user_id, project_type=project_type)
        except Exception as e:
            logger.warning("🧩 [SmartResponseAgent] Skills unavailable this request: %s", e)
            if failed_out is not None:
                failed_out.append("skills")
            return []

    async def _load_conversation_context(
        self,
        session_store: SessionStore,
        session_id: str,
        current_message_parts: List[MessagePart],
        context_window: Optional[int],
        history_window: Optional[str] = None,
        marks_out: Optional[Dict[str, int]] = None,
    ) -> List[Message]:
        """Load and prepare conversation context. An ordinary turn sends the last `context_window` session messages
        (None: the whole session) with the history tier applied. A full history window (project mode) sends the whole
        history: no cut by count, no history tier. `marks_out` (project mode) receives the project history's next seq
        (`HISTORY_NEXT_SEQ_KEY`) when the session carries one."""
        # Load session and extract history
        session = await session_store.load_session(session_id)
        stored = list(session.history) if session and session.history else []
        session_marks = getattr(session, "metadata", None)
        if marks_out is not None and isinstance(session_marks, dict) and session_marks.get(HISTORY_NEXT_SEQ_KEY):
            marks_out[HISTORY_NEXT_SEQ_KEY] = int(session_marks[HISTORY_NEXT_SEQ_KEY])
        if history_window == HISTORY_WINDOW_FULL:
            history = stored
        else:
            raw_history = stored if context_window is None else stored[-context_window:]
            # Apply tiered loading: recent turns use full_text, older turns use summary
            history = self._apply_history_tier(raw_history, self.history_recent_full_turns)

        # Add current message (adapter will handle file upload in _convert_messages)
        current_msg = Message(role="user", parts=current_message_parts)
        history.append(current_msg)

        return self._inject_timestamps(history)

    async def _generate_history_summary(self, response_text: str) -> Optional[str]:
        """
        Post-processing step: generate a compact history summary via HistorySummaryService.

        Delegates to HistorySummaryService (Gemini, BALANCED tier).
        Returns None if service is not configured or call fails — caller uses full text.
        """
        if not self.history_summary_service:
            return None
        return await self.history_summary_service.summarize_model_response(response_text)

    async def _offered_intents(
        self, offer_external_tasks: bool, user_id: Optional[str], offer_projects: bool = False,
    ) -> Tuple[List[Dict[str, Any]], bool]:
        """The intents the delegate tool offers this user: Smart's own offer without the intents turned off on the
        user's profile, plus the external task specialist's internal intent when `offer_external_tasks` (Smart's gate
        held) and that intent is available to the user too, and the projects specialist's when `offer_projects`, under
        the same rule. Also whether the profile removed an intent of Smart's own offer
        (the declaration then says so; the internal offers are other gates and do not count). A courtesy only:
        `handle_delegation` is the enforcement."""
        if not self.coordinator:
            return [], False
        intents = await self.coordinator.available_intents_for(self._descriptor, user_id)
        turned_off = len(intents) < len(self.coordinator.get_available_intents_for(self._descriptor))
        if offer_external_tasks and await self.coordinator.is_intent_available(Intent.WORK_WITH_EXTERNAL_TASKS, user_id):
            intents = [*intents, *self.coordinator.get_available_intents_for(_EXTERNAL_TASKS_OFFER)]
        if offer_projects and await self.coordinator.is_intent_available(Intent.MANAGE_PROJECT, user_id):
            intents = [*intents, *self.coordinator.get_available_intents_for(_PROJECTS_OFFER)]
        return intents, turned_off

    def _get_tool_declarations(
        self,
        offer_external_tasks: bool = False,
        available_intents: Optional[List[Dict[str, Any]]] = None,
        turned_off: bool = False,
    ) -> List[Dict[str, Any]]:
        """Build tool declarations for LLM API. `available_intents` is `_offered_intents` of the turn; omitted, every
        intent of the registry is offered (no user: the eval script). `turned_off`: the user's profile removed an intent
        (`_offered_intents`)."""
        if not self.coordinator:
            return [self._build_delegate_tool_declaration([])]
        if available_intents is None:
            available_intents = self.coordinator.get_available_intents_for(self._descriptor)
            if offer_external_tasks:
                available_intents = [
                    *available_intents, *self.coordinator.get_available_intents_for(_EXTERNAL_TASKS_OFFER)]
        return [self._build_delegate_tool_declaration(available_intents, turned_off)]

    def _summarize_history(self, history: List[Message]) -> str:
        """Summarize message history for debugging."""
        summary: List[str] = []
        for msg in history:
            parts: List[str] = []
            for part in msg.parts:
                if part.text:
                    parts.append("text")
                elif part.tool_call:
                    parts.append(f"tool_call:{part.tool_call.name}")
                elif part.tool_response:
                    parts.append(f"tool_response:{part.tool_response.get('name')}")
                elif part.file_data:
                    parts.append("file")
            summary.append(f"{msg.role}({','.join(parts)})")
        return " -> ".join(summary)

    def _validate_history(self, history: List[Message]) -> None:
        """Validate history consistency before sending to LLM."""
        if not history:
            return

        last_msg = history[-1]
        last_has_call = any(part.tool_call for part in last_msg.parts)
        last_has_response = any(part.tool_response for part in last_msg.parts)
        if last_has_call and not last_has_response:
            raise ValueError("HISTORY_VIOLATION: tool_call without immediate tool_response")

        if len(history) >= 2:
            prev_msg = history[-2]
            if prev_msg.role == last_msg.role:
                raise ValueError(
                    "HISTORY_VIOLATION: consecutive turns with same role "
                    f"({last_msg.role}) detected"
                )

    @staticmethod
    async def _finish_run(run_start: RunStart, ended: List[Any], history_len: int,
                          answers: Mapping[str, FieldAnswer]) -> None:
        """Hook 1's `finish` (COACHING_PLATFORM_RFC §5.7), once, when the run ends: the skills the run loaded (its own
        `use_skill` results; none when the run raised) and what came of the type's answer keys. A failure there is
        logged and changes nothing."""
        loaded: Tuple[str, ...] = ()
        if ended:
            result = ended[0]
            loaded = skill_bodies_in(render_tool_activity([*result.messages[history_len:], *result.terminal_round]))
        try:
            await run_start.finish(RunEnd(skills_loaded=loaded, answers=answers))
        except Exception as e:
            logger.error("[SmartResponseAgent] run finish failed: %s: %s", type(e).__name__, e, exc_info=True)

    def _sanitize_tool_history(self, history: List[Message]) -> List[Message]:
        """Sanitize history to remove invalid tool interactions (shared with the project fold, which must send the
        same history bytes)."""
        return sanitize_tool_history(history)


def create_smart_response_agent(
    execution_context: AgentExecutionContext,
    session_store: SessionStore,
    prompt_builder: PromptBuilderPort,
    resolver: "TaskExecutionResolver",
    user_config: "EffectiveConfig",
    repository: Optional[Any] = None,
    embedding_service: Optional[Any] = None,
    coordinator: "AgentCoordinator" = None,  # type: ignore
    user_id: Optional[str] = None,
    model_name: Optional[str] = None,
    history_recent_full_turns: int = 5,
    chat_history_window: Optional[int] = None,
    history_summary_service: Optional[HistorySummaryService] = None,
    user_timezone: str = "UTC",
    thinking_effort: Optional[str] = None,
    skill_service: Optional["SkillService"] = None,
    long_turn_registry: Optional[LongTurnRegistry] = None,
    memory_fact_service: Optional["MemoryFactService"] = None,
    workspace_service: Optional["WorkspaceService"] = None,
    external_tasks_enabled: bool = False,
    project_prompts: Optional["ProjectPromptService"] = None,
    project_texts: Optional["ProjectTextService"] = None,
    project_management: Optional["ProjectManagementService"] = None,
    playbook_pilot: Optional["PlaybookPilot"] = None,
    project_awaiting_answers: Optional["ProjectAwaitingAnswersService"] = None,
    project_run_hooks: ProjectRunHooks = ProjectRunHooks(),
) -> SmartResponseAgent:
    """Factory function to create SmartResponseAgent."""
    agent_id = f"smart_response_agent_{user_id}" if user_id else "smart_response_agent"

    config = AgentConfig(
        agent_id=agent_id,
        agent_type="smart_response",
        llm_model=model_name or execution_context.model_name,
        timeout_ms=SmartResponseAgent.TIMEOUT_MS,
        capabilities=["complex_reasoning", "agent_delegation", "tool_use"],
        metadata={
            "description": "Complex LLM responses with agent delegation",
            "user_id": user_id
        }
    )

    return SmartResponseAgent(
        config=config,
        execution_context=execution_context,
        session_store=session_store,
        prompt_builder=prompt_builder,
        resolver=resolver,
        user_config=user_config,
        repository=repository,
        embedding_service=embedding_service,
        coordinator=coordinator,
        model_name=model_name,
        history_recent_full_turns=history_recent_full_turns,
        chat_history_window=chat_history_window,
        history_summary_service=history_summary_service,
        user_timezone=user_timezone,
        thinking_effort=thinking_effort,
        skill_service=skill_service,
        long_turn_registry=long_turn_registry,
        memory_fact_service=memory_fact_service,
        workspace_service=workspace_service,
        external_tasks_enabled=external_tasks_enabled,
        project_prompts=project_prompts,
        project_texts=project_texts,
        project_management=project_management,
        playbook_pilot=playbook_pilot,
        project_awaiting_answers=project_awaiting_answers,
        project_run_hooks=project_run_hooks,
    )

