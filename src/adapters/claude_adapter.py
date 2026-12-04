import asyncio
import copy
import hashlib
import json
import os
import time
import anthropic
from anthropic import types, AsyncAnthropic
from typing import List, Any, Optional, Dict, Set, Tuple
from ..ports.llm_port import (
    LLMPort,
    LLMResponse,
    ToolCall,
    Message,
    MessagePart,
    UsageMetadata,
    ProviderCapabilities,
    LLMRequest,
    PROMPT_CACHE_BOUNDARY,
)
from ..domain.llm import CacheLifetime, FinishReason, USER_TURN_SYSTEM_ANCHOR, build_persona_anchor, own_words_end
from ..domain.project_cache_schedule import PING_LEAD_S
from ..domain.system_fingerprint import wrap_system
from ..domain.user import PerformanceTier
from ..domain.drive_image_mime import MAX_VISION_IMAGE_BYTES, VISION_MIME_TYPES
from ..domain.document_limits import native_ceiling
from ..domain.native_format import NativeFormat
from ..domain.native_session import NativeSession
from ..domain.exceptions import (
    LLMAccountError,
    LLMClientError,
    LLMNetworkError,
    LLMRateLimitError,
    LLMRefusalError,
    LLMServerError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from ..utils.logger import logger


def _cache_write_1h_tokens(usage: Any) -> int:
    """Tokens of `usage` written with the 1-hour cache lifetime (usage.cache_creation.ephemeral_1h_input_tokens).

    0 when the split is absent: the ledger then prices the whole write at the 5-minute rate."""
    split = getattr(usage, "cache_creation", None)
    value = getattr(split, "ephemeral_1h_input_tokens", 0)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _is_account_error(e: Any) -> bool:
    """Whether a 4xx is about the account, not the request (LLMAccountError). Anthropic sends an exhausted credit
    balance as HTTP 400 ``invalid_request_error`` — the status and type of a request refused for its content — so
    the message decides; ``billing_error`` is the account by type. Read from the SDK's ``.type`` and error body."""
    if getattr(e, "type", None) == "billing_error":
        return True
    body = getattr(e, "body", None)
    error = body.get("error") if isinstance(body, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    return "credit balance" in (message if isinstance(message, str) else str(e)).lower()


def _nullable_to_union(schema: Any) -> Any:
    """Recursively translate the OpenAPI/Gemini ``"nullable": True`` marker into a
    JSON-Schema 2020-12 nullable ``type`` union (e.g. ``"object"`` -> ``["object", "null"]``).

    Shapes the ``output_config.format`` schema for Claude (it once shaped the removed ``respond``
    tool's ``input_schema``; the history below is why the translation is not a plain drop). Anthropic
    JSON Schema is 2020-12, which has no ``nullable`` keyword — so the marker
    must be *translated*, not merely dropped. Dropping it (the older drop-only
    behaviour) left ``rich_content`` declared as a **required, non-null object** while the
    OUTPUT_FORMAT prompt token instructs "null by default" — a contradiction that pushed the
    model off the tool-schema path and made it dump its internal ``<parameter>`` tool-call
    serialization into the first string field (leak observed at ~43% on claude-sonnet-5 vs
    0/93 on sonnet-4.6). Keeping the field ``required`` but its ``type`` a ``[..., "null"]``
    union lets the model return ``null`` for text-only answers without fighting the schema.

    Injects nothing else (no ``additionalProperties`` / ``required``), so the mutually-
    exclusive ``rich_content.data`` variant keys stay optional.
    """
    if isinstance(schema, dict):
        out = {k: _nullable_to_union(v) for k, v in schema.items() if k != "nullable"}
        if schema.get("nullable") is True:
            t = out.get("type")
            if isinstance(t, str) and t != "null":
                out["type"] = [t, "null"]
            elif isinstance(t, list) and "null" not in t:
                out["type"] = [*t, "null"]
            # No concrete ``type`` to attach null to → the marker is simply dropped.
        return out
    if isinstance(schema, list):
        return [_nullable_to_union(i) for i in schema]
    return schema


# JSON-Schema keywords the strict grammar compiler rejects (numeric/string/array
# constraints). Anthropic strict tool use supports only a subset — see
# platform.claude.com/docs/en/build-with-claude/structured-outputs#json-schema-limitations.
_STRICT_UNSUPPORTED_KEYS = frozenset({
    "minLength", "maxLength", "minimum", "maximum", "exclusiveMinimum",
    "exclusiveMaximum", "multipleOf", "pattern", "maxItems", "uniqueItems",
})


def _make_strict(schema: Any) -> Any:
    """Shape a JSON Schema for Anthropic **strict tool use** (``strict: true``).

    Strict tool use constrains the model's tool ``input`` via grammar-constrained sampling,
    so a call physically CANNOT deviate from the schema — this is the enforcement the
    non-strict ``respond`` tool lacked, which let Sonnet 5 leak its ``<parameter>`` tool-call
    serialization into the first field. Two transforms make our schema strict-legal:

    1. Add ``additionalProperties: false`` to every object node — **required** by strict.
       Optional properties are fine (strict does NOT require every property in ``required`` —
       verified against the docs' ``get_weather``/``search_flights`` examples), so the
       mutually-exclusive ``rich_content.data`` variant keys stay optional.
    2. Drop the unsupported constraint keywords (``maxLength`` etc.) that would 400 the
       grammar compile.

    Run AFTER ``_nullable_to_union`` — the ``["<type>", "null"]`` union it produces is a
    supported strict construct (counts toward the 16-union-parameter limit).
    """
    if isinstance(schema, dict):
        out = {k: _make_strict(v) for k, v in schema.items() if k not in _STRICT_UNSUPPORTED_KEYS}
        t = out.get("type")
        is_object = "properties" in out or t == "object" or (isinstance(t, list) and "object" in t)
        if is_object and "additionalProperties" not in out:
            out["additionalProperties"] = False
        return out
    if isinstance(schema, list):
        return [_make_strict(i) for i in schema]
    return schema


def _drop_document_citations(claude_messages: List[Dict[str, Any]]) -> None:
    """Remove `citations` from every document block we built, including one nested in a tool_result: Anthropic
    rejects citations next to output_config.format with a 400. raw_content blocks (SDK objects) are left alone."""
    for msg in claude_messages:
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            nested = block.get("content") if block.get("type") == "tool_result" else None
            for doc in [block, *(nested if isinstance(nested, list) else [])]:
                if isinstance(doc, dict) and doc.get("type") == "document":
                    doc.pop("citations", None)


# The synthesized terminal tool for a Claude request with a response_schema AND client tools
# (docs/04_solution_strategy/decisions/claude_deliver_response_string_tool.md). Anthropic wire shape
# (post-_convert_tools). The answer schema is NOT in the parameters: one string, so there is no field
# structure to leak into. No `strict`, no `cache_control`. Wording from the 2026-10-23 probes; changing a
# word changes the cached tools prefix, so treat it as frozen.
_DELIVER_RESPONSE_TOOL: Dict[str, Any] = {
    "name": "deliver_response",
    "description": (
        "Deliver your reply to the owner. This is how you finish: call it when no further "
        "specialist work is needed. Call it alone, without other tools."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "response": {
                "type": "string",
                "description": (
                    "Your whole reply: the JSON object described in the response format, "
                    "serialized as a string."
                ),
            },
        },
        "required": ["response"],
    },
}


# What Claude reads natively (EXTERNAL_FILES_RFC §4.3). Images: 3.75 MiB raw, because the 5 MB per-image limit applies
# to the base64 (MAX_VISION_IMAGE_BYTES). PDF: 20 MiB; pages per
# https://platform.claude.com/docs/en/build-with-claude/pdf-support ("Maximum pages per request: 600 (100 when the
# request's context window is under 1M tokens)"). Sonnet, Opus and Fable run 1M windows (600); Haiku's window is not
# stated there, so it takes the safe 100. A measured spike (U0-e) will replace these.
_NATIVE_PDF_BYTES = native_ceiling("pdf")
_CLAUDE_NATIVE_FORMATS = tuple(
    NativeFormat(m, MAX_VISION_IMAGE_BYTES, 1) for m in VISION_MIME_TYPES
) + (NativeFormat("application/pdf", _NATIVE_PDF_BYTES, 600),)
_CLAUDE_HAIKU_NATIVE_FORMATS = _CLAUDE_NATIVE_FORMATS[:-1] + (
    NativeFormat("application/pdf", _NATIVE_PDF_BYTES, 100),
)

# The project cache keep-alive (decisions/project_cache_keepalive.md): one hour, the `long` lifetime's TTL, less
# `PING_LEAD_S` (five minutes) for the task's queue delay and the read's own time ("a cache read refreshes the entry's
# timer", measured from the request's start). The lead is the domain's: the fold's schedule reads the lifetime back
# from this interval (`project_cache_schedule.cache_ttl_s`).
_LONG_TTL_KEEPALIVE_S = 60 * 60 - PING_LEAD_S
# The output ceiling of a prefill-only request (the keep-alive's ping): the answer is discarded.
_PREFILL_ONLY_MAX_TOKENS = 1

# The native codec (NATIVE_PROJECT_HISTORY_RFC §3.3). The version changes whenever what the codec builds changes for
# the same inputs (the head's shape, the item encoding): a session opened by another version is another build.
CLAUDE_NATIVE_CODEC = "claude.messages/1"
# Every breakpoint of a native request: one TTL, one hour (a project session lives longer than five minutes between
# turns). Placed by `_generate_native` at send; never stored.
_NATIVE_BREAKPOINT = {"type": "ephemeral", "ttl": "1h"}


class ClaudeAdapter(LLMPort):
    """
    Adapter for Anthropic Claude API.
    Implements the LLMPort port with prompt caching support.
    """

    # ========================================================================
    # NEW Provider Refactor Session 7: Tier-to-model mapping
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Decouple agent performance tier from concrete model names
    # ========================================================================
    MODEL_TIERS = {
        PerformanceTier.ECO:         "claude-haiku-5-5",
        PerformanceTier.BALANCED:    "claude-sonnet-5-5",
        PerformanceTier.PERFORMANCE: "claude-opus-5-5",
        PerformanceTier.ULTRA:       "claude-fable-5-2",
        PerformanceTier.TIER1:       "claude-haiku-5-5",
        PerformanceTier.TIER2:       "claude-haiku-5-5",
        PerformanceTier.TIER3:       "claude-haiku-5-5",
    }

    # Tiers served by the small model; CLAUDE_SMALL_MODEL repoints all of them at once
    # (e.g. back to claude-haiku-4-5-20251001) without a redeploy. See __init__.
    _SMALL_MODEL_TIERS = (
        PerformanceTier.ECO,
        PerformanceTier.TIER1, PerformanceTier.TIER2, PerformanceTier.TIER3,
    )

    # Models that take adaptive thinking + output_config.effort (Sonnet 4.6+, Opus 4.6+, Haiku 5.5+).
    # Haiku 4.5 does not — effort is silently skipped for it. `claude-haiku-5` is a prefix that
    # excludes `claude-haiku-4-5-…`. Haiku 5.5 400s on `thinking.type=enabled` and `between_tools`.
    # Upgraded 2026-05-30: ULTRA → opus-4-8 (same price as 4-7, better benchmarks).
    # See decisions/claude_ultra_tier_to_opus_4_8_plus_dr_gate_unification.md.
    # Name of the synthesized terminal tool. Must match the `terminal_tool` value the agents pass to
    # DelegationEngine — adapters cannot import agents, so the string is duplicated deliberately
    # (same as GrokAdapter.TERMINAL_TOOL_NAME).
    DELIVER_RESPONSE_TOOL_NAME = "deliver_response"

    # Fable thinks always (adaptive, cannot be turned off) and takes `output_config.effort`; without
    # `claude-fable` here the caller's effort was silently dropped for it.
    _THINKING_MODELS = ("claude-sonnet", "claude-opus", "claude-haiku-5", "claude-fable")

    @classmethod
    def takes_adaptive_thinking(cls, model_name: str) -> bool:
        """The one gate for adaptive thinking + `output_config.effort`.

        Also used by the deep-research runner (injected by composition), so the two never keep separate copies.
        """
        return any(m in model_name for m in cls._THINKING_MODELS)

    # Models that support dynamic filtering web search (web_search_20260209 / web_fetch_20260209).
    # Haiku 4.5 only supports the legacy web_search_20250305 (no dynamic filtering, no code_execution).
    _DYNAMIC_SEARCH_MODELS = ("claude-sonnet", "claude-opus")

    # No sampling parameter (temperature / top_p / top_k) is ever sent: Sonnet 5+, Opus 4.7+,
    # Fable and Haiku 5.5 return HTTP 400 on a non-default one, and the API default (1.0) is what
    # adaptive thinking requires on the older models. See decisions/temperature_removed.md.

    # Models whose effort scale stops at `high` (`xhigh` arrived with Opus 4.7). Reached only via
    # the Sonnet 5 → 4.6 fallback today; an `xhigh` request is clamped to `high` instead of a 400.
    _NO_XHIGH_MODELS = ("claude-sonnet-4-6", "claude-opus-4-6")

    # Models that reject forced tool use (`tool_choice` any/tool → 400). For these a forced
    # request degrades to `auto`, the provider's documented replacement.
    _NO_FORCED_TOOL_MODELS = ("claude-sonnet-5-5", "claude-opus-5-5",
                              "claude-fable-5-1", "claude-fable-5-2")

    # Same-provider model fallback: a brand-new model that flakes on a transient/capacity
    # error (529/503/5xx) retries once on the next model down (Opus 5.5 → Sonnet 5.5, Sonnet → previous Sonnet) before the request propagates
    # to the cross-provider (AgentExecutionContext) failover — keeping quality on Claude
    # during a Sonnet 5 capacity blip. NOT applied to 4xx (a 400 is a real incompatibility we
    # must surface, not mask). The instant rollback kill-switch is the CLAUDE_PERFORMANCE_MODEL
    # env var (see __init__).
    _MODEL_FALLBACK = {
        "claude-opus-5-5": "claude-sonnet-5-5",
        "claude-sonnet-5-5": "claude-sonnet-5",
        "claude-sonnet-5": "claude-sonnet-4-6",
    }

    # The lowest thinking setting to send when the caller requests NO thinking effort, for
    # models that think by default when `thinking` is omitted. Keeps the caller's "no thinking"
    # intent (e.g. ConsolidationAgent with thinking_effort=None) without a surprise token cost.
    # LONGEST prefix wins: Sonnet 5.5 rejects `disabled` with a 400 — its floor is
    # `between_tools` (no up-front thinking; valid at effort high or below, i.e. the default).
    # Absent on purpose: Opus 5.5 / Fable — thinking cannot be turned off; omitted, they run
    # adaptive at their default effort.
    _THINKING_OFF = {
        "claude-sonnet-5-5": {"type": "between_tools"},
        "claude-sonnet-5": {"type": "disabled"},
    }

    # ========================================================================
    # NEW Provider Refactor Session 7: Provider capability declaration
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Feature gating and runtime validation
    # ========================================================================
    CAPABILITIES = ProviderCapabilities(
        native_tools=False,
        context_caching=True,
        vision=True,
        max_context_window=1000000,  # model-dependent: sonnet-4-6 1M (verified via API + empirical 224K req, no beta header); haiku-4-5/opus 200K. Declarative only — not consumed for truncation.
        native_grounding=True,  # web_search_20250305 built-in tool
        schema_reaches_model_with_tools=False,  # `deliver_response(response: string)` carries the answer
        native_codec=CLAUDE_NATIVE_CODEC,
    )

    def __init__(self, api_key: str, performance_model: Optional[str] = None):
        # read=120s: timeout between individual SSE chunks during streaming.
        # Anthropic stalls mid-stream on long responses (e.g. DocGenerator max_tokens=64k)
        # without ever raising — get_final_message() waits indefinitely by default (600s).
        # connect/write/pool kept tight; read kept at 120s so a stalled stream fails fast.
        self.client = AsyncAnthropic(
            api_key=api_key,
            timeout=anthropic.Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0),
        )
        # PERFORMANCE-tier model is env-overridable (CLAUDE_PERFORMANCE_MODEL) so a Sonnet 5.5
        # rollout can be rolled back to Sonnet 5 instantly, without a redeploy. Other tiers
        # keep the class-level defaults. Explicit constructor arg wins over the env var.
        override = performance_model or os.getenv("CLAUDE_PERFORMANCE_MODEL")
        if override:
            self.MODEL_TIERS = {**self.MODEL_TIERS, PerformanceTier.PERFORMANCE: override}
        # Same lever for the small-model tiers (Haiku 5.5 rollout → Haiku 4.5).
        small_override = os.getenv("CLAUDE_SMALL_MODEL")
        if small_override:
            self.MODEL_TIERS = {
                **self.MODEL_TIERS, **{t: small_override for t in self._SMALL_MODEL_TIERS},
            }

    async def generate_content(self, request: LLMRequest) -> LLMResponse:
        if request.native_session is not None:
            return await self._generate_native(request, request.native_session)
        model_name = request.model_name
        system_instruction = request.system_instruction
        messages = request.messages
        tools = request.tools
        response_schema = request.response_schema
        cache_config = request.cache_config
        automatic_function_calling = request.automatic_function_calling
        force_tool_use = request.force_tool_use
        use_grounding = request.use_grounding
        max_tokens = request.max_tokens if request.max_tokens else 16_000
        if request.prefill_only:
            # The cache keep-alive: one output token on the ordinary streamed path, the smallest a streamed request
            # takes (`max_tokens` 0 is refused with `stream`). Probed live 2026-12-03 on Opus 5.5 with adaptive thinking:
            # accepted, and the prefix was read whole. The thinking setting stays the request's: it is rendered into
            # the cached prefix.
            max_tokens = _PREFILL_ONLY_MAX_TOKENS

        # ====================================================================
        # MODIFIED Provider Refactor Session 22.1: Fix tool validation
        # Plan: docs/architecture/provider_refactor/SESSION_22_1_REPORT.md
        # Issue: Claude DOES support manual tool orchestration (tools in request/response)
        #        but does NOT support automatic function calling (native tools)
        # Fix: Only block automatic_function_calling, not all tool usage
        # ====================================================================
        if automatic_function_calling and automatic_function_calling.mode:
            raise ValueError(
                "Claude does not support automatic function calling (native tools). "
                "Use manual tool orchestration or switch to Gemini."
            )
        
        # Claude uses 'system' parameter for system instructions.
        # When cache is enabled and the prompt contains a CACHE_BOUNDARY marker, split into two
        # blocks: static prefix (cached) and dynamic suffix (sent fresh every request).
        # If no boundary present, cache the entire instruction (legacy / consolidation path).
        # Guard: never apply cache_control to empty text — Anthropic returns 400.
        # One cache_control marker for every breakpoint of this request. A `long` lifetime (project executions,
        # PROJECT_CHANNELS_RFC 5.4) puts `ttl: "1h"` on ALL of them: one lifetime per request by decision
        # (prompt_cache_lifetime_class.md). Any other request sends today's marker unchanged.
        cache_marker: Dict[str, Any] = {"type": "ephemeral"}
        if cache_config and cache_config.enabled and cache_config.lifetime == CacheLifetime.LONG:
            cache_marker = {"type": "ephemeral", "ttl": "1h"}
        if cache_config and cache_config.enabled and system_instruction:
            system_parts = self._system_blocks(system_instruction)
            system_parts[0]["cache_control"] = dict(cache_marker)
        else:
            # Empty or None system_instruction → no system parts.
            # Claude API rejects empty text content blocks (400 invalid_request_error).
            system_parts = [{"type": "text", "text": system_instruction}] if system_instruction else []

        messages = self._add_persona_anchor(messages, system_instruction, request.turn_key)

        # Convert messages to Anthropic format
        cache_last_message = bool(
            cache_config and cache_config.enabled and cache_config.cache_last_message
        )
        claude_messages = await self._convert_messages(
            messages, cache_last_message=cache_last_message, cache_marker=cache_marker,
        )

        # Convert tools to Anthropic format
        claude_tools = self._convert_tools(tools) if tools else []
        # Inject built-in web search when requested; must prepend (not via _convert_tools —
        # built-in tools use {type, name} format, not {name, description, input_schema})
        # Dynamic filtering (20260209) requires Sonnet/Opus — Haiku falls back to legacy tools.
        # New tool versions are GA — no web-search-2025-03-05 beta header needed.
        # code_execution_20250825 is auto-injected by the API when 20260209 tools are active.
        _use_dynamic_search = use_grounding and any(m in (model_name or "") for m in self._DYNAMIC_SEARCH_MODELS)
        if use_grounding:
            if _use_dynamic_search:
                claude_tools = [
                    {"type": "web_search_20260209", "name": "web_search"},
                    {"type": "web_fetch_20260209",  "name": "web_fetch"},
                ] + claude_tools
            else:
                # Haiku fallback: legacy tools, no dynamic filtering
                claude_tools = [
                    {"type": "web_search_20250305", "name": "web_search"},
                    {"type": "web_fetch_20250910",  "name": "web_fetch"},
                ] + claude_tools

        # Structured output on Claude has two paths:
        #  - schema WITHOUT client tools: NATIVE. response_schema is forwarded via
        #    output_config.format below (mirrors Gemini's response_json_schema). The July `respond`
        #    tool that carried the schema as parameters was removed 2026-07-02: on Sonnet 5 the model
        #    leaked its <parameter> tool-call serialization into the fields. Story:
        #    decisions/claude_schema_respond_tool.md.
        #  - schema WITH client tools (and no grounding): no output_config.format. A synthesized
        #    `deliver_response(response: string)` is appended last and the answer comes back as that
        #    string, unparsed (the shared parser handles it downstream). Grammar + thinking + tools
        #    made Sonnet 5.5 loop on filler tool calls; the string tool removes the trigger. Story:
        #    decisions/claude_deliver_response_string_tool.md.
        # `tool_choice` stays `auto` on both: Sonnet/Opus 5.5 and Fable reject forced tool use.
        # Computed after the grounding block, but it requires grounding off, so claude_tools here holds
        # only the client tools (same list the spec's "right after _convert_tools" trigger sees).
        deliver_path = (
            isinstance(response_schema, dict) and bool(claude_tools) and not use_grounding
        )
        if deliver_path:
            n_client_tools = len(claude_tools)
            if any(t.get("name") == self.DELIVER_RESPONSE_TOOL_NAME for t in claude_tools):
                logger.warning(
                    "[ClaudeAdapter] event=claude_deliver_path a client tool is already named "
                    "'%s' — not appending the synthesized one (model=%s)",
                    self.DELIVER_RESPONSE_TOOL_NAME, model_name,
                )
            else:
                claude_tools = claude_tools + [copy.deepcopy(_DELIVER_RESPONSE_TOOL)]
            logger.info(
                "[ClaudeAdapter] event=claude_deliver_path model=%s client_tools=%s",
                model_name, n_client_tools,
            )

        # Regular request
        # Claude API rejects tool_choice=null — must be omitted entirely when not forcing a tool
        thinking_effort = request.thinking
        # web-search-2025-03-05 is needed only for legacy web_search_20250305 (Haiku fallback).
        # New 20260209 tools are GA — no extra beta header required.
        beta_headers = ["prompt-caching-2024-07-31"]
        if use_grounding and not _use_dynamic_search:
            beta_headers.append("web-search-2025-03-05")

        create_kwargs: dict = dict(
            model=model_name,
            extra_headers={"anthropic-beta": ",".join(beta_headers)},
            max_tokens=max_tokens,
            system=system_parts,
            messages=claude_messages,
            tools=claude_tools if claude_tools else [],
        )
        create_kwargs.update(self._model_dependent_params(
            model_name, thinking_effort or None,
            force_tool_use=bool(force_tool_use and claude_tools),
        ))

        # Native structured output on Claude (schema WITHOUT client tools) — mirrors Gemini's
        # response_json_schema. Forward response_schema via output_config.format so the model emits
        # schema-valid JSON as TEXT. No schema-bearing tool → no tool-call format → the <parameter>
        # leak cannot occur. The schema goes through the same grammar compiler as strict tool use, so
        # shape it via _make_strict (additionalProperties:false, drop unsupported keywords); the anyOf
        # rich_content keeps the grammar small enough to compile ("Schema is too complex" was the
        # flat-bag shape). Skipped on the deliver path: there the answer is the string argument of
        # `deliver_response` and no grammar is sent (so PDF citations are kept too).
        if response_schema and isinstance(response_schema, dict) and not deliver_path:
            _oc = create_kwargs.get("output_config") or {}
            _oc["format"] = {
                "type": "json_schema",
                "schema": _make_strict(_nullable_to_union(response_schema)),
            }
            create_kwargs["output_config"] = _oc
            # Citations and output_config.format are mutually exclusive (HTTP 400): a PDF read for
            # structured output (the drive reader, USER_DRIVE_INDEXING_RFC §24.2) goes without them.
            _drop_document_citations(claude_messages)

        # Always stream: Anthropic SDK requires streaming for requests >10 min
        # (multi-turn tool loops like consolidation regularly exceed this threshold).
        # Grounding path uses a pause_turn loop — code_execution_20250825 (auto-injected by
        # the API when web_search_20260209/web_fetch_20260209 are active) may pause mid-turn.
        # Container ID is captured from message_delta events and passed on each continuation
        # so the API can reuse the same execution sandbox (fetch optimisation).
        if os.getenv("ANTHROPIC_LOG"):
            # Debug capture (raw wire): the exact tools — including the synthesized
            # `deliver_response` on the deliver path — and tool_choice as they enter the Anthropic request. Gated by
            # ANTHROPIC_LOG so it is inert unless the debug env is set. Must never raise.
            try:
                logger.info(
                    "🧪 [RAW-REQ] model=%s tool_choice=%s tools=%s",
                    model_name, create_kwargs.get("tool_choice"),
                    json.dumps(create_kwargs.get("tools"), ensure_ascii=False, default=str),
                )
            except Exception:  # noqa: BLE001 — debug logging must never break the request
                logger.info("🧪 [RAW-REQ] tools=<unserializable> tool_choice=%s",
                            create_kwargs.get("tool_choice"))

        if _use_dynamic_search:
            llm_response = await self._grounded_stream_loop(create_kwargs)
        else:
            request_timeout = request.timeout

            try:
                response = await self._stream_once(create_kwargs, request_timeout)
            except (LLMServerError, LLMUnavailableError) as e:
                # Same-provider model fallback: a transient/capacity error on a brand-new
                # model (Sonnet 5) retries once on the next model down (Opus 5.5 → Sonnet 5.5, Sonnet → previous Sonnet) before the request
                # propagates to the cross-provider failover. 4xx client errors are NOT caught
                # here — real incompatibilities surface instead of being masked.
                fallback_model = self._MODEL_FALLBACK.get(model_name)
                if fallback_model is None or request.prefill_only:
                    # A keep-alive on another model would write a cache nobody reads (caches are per model).
                    raise
                logger.warning(
                    "[ClaudeAdapter] transient error on %s (%s) — retrying once on %s",
                    model_name, e, fallback_model,
                )
                create_kwargs["model"] = fallback_model
                # Thinking, sampling and tool_choice are model-dependent — recompute them for
                # the fallback (Sonnet 5 rejects 5.5's `between_tools`). output_config keeps
                # whatever the primary built: format on the native path, none on the deliver path.
                for key in ("thinking", "tool_choice"):
                    create_kwargs.pop(key, None)
                fallback_params = self._model_dependent_params(
                    fallback_model, thinking_effort or None,
                    force_tool_use=bool(force_tool_use and claude_tools),
                )
                # Merge, not replace: keep the primary's output_config (format on the native
                # path, none on the deliver path), take the fallback's (possibly clamped) effort.
                output_config = {k: v for k, v in (create_kwargs.get("output_config") or {}).items()
                                 if k != "effort"}
                output_config.update(fallback_params.pop("output_config", {}))
                if output_config:
                    create_kwargs["output_config"] = output_config
                else:
                    create_kwargs.pop("output_config", None)
                create_kwargs.update(fallback_params)
                response = await self._stream_once(create_kwargs, request_timeout)
            llm_response = self._parse_response(response, deliver_path=deliver_path)

        return llm_response

    async def _stream_once(self, kwargs: dict, request_timeout: Optional[int]) -> Any:
        """Run one streamed request, mapping SDK errors to typed LLMError."""
        async def _do_stream() -> Any:
            async with self.client.messages.stream(**kwargs) as stream:
                return await stream.get_final_message()
        try:
            if request_timeout:
                return await asyncio.wait_for(_do_stream(), timeout=request_timeout)
            return await _do_stream()
        except asyncio.TimeoutError as e:
            # Wall-clock budget from request.timeout exhausted.
            raise LLMTimeoutError(f"request timeout after {request_timeout}s") from e
        except anthropic.APITimeoutError as e:
            # SDK-level timeout (default httpx read=120s when request.timeout is None).
            raise LLMTimeoutError(str(e)) from e
        except anthropic.RateLimitError as e:
            raise LLMRateLimitError(str(e), http_status=429) from e
        except anthropic.APIConnectionError as e:
            raise LLMNetworkError(str(e)) from e
        except anthropic.APIStatusError as e:
            status = getattr(e, "status_code", None)
            # overloaded_error (HTTP 529) frequently arrives mid-stream as an SSE
            # error event — the connection already returned 200, so the SDK builds
            # an APIStatusError with status_code unset. Detect it by type (mirrors
            # ClaudeDeepResearchRunnerAgent._call_with_overload_retry) so it still
            # classifies as a transient server error and triggers provider failover
            # via FAILOVER_TRIGGER_TYPES, instead of bubbling raw and degrading
            # Smart → Quick.
            if status == 529 or "overloaded_error" in str(e):
                raise LLMServerError(str(e), http_status=529) from e
            if status == 503:
                raise LLMUnavailableError(str(e), http_status=503) from e
            if isinstance(status, int) and 500 <= status < 600:
                raise LLMServerError(str(e), http_status=status) from e
            # Grammar compilation timeout: a 400 by HTTP status, but a
            # transient SERVER-side fault — Anthropic's constrained-decoding
            # grammar compiler timed out building the response_schema, not a
            # malformed request. Classify as a failover trigger (like the
            # overloaded_error case above) so Smart is served by another
            # provider instead of failing terminally. A chronic recurrence
            # accumulates provider failures and trips the breaker, which
            # alerts — so we recover transients silently and escalate only
            # the persistent case, rather than masking it.
            if status == 400 and "Grammar compilation timed out" in str(e):
                raise LLMServerError(str(e), http_status=status) from e
            # 4xx (non-429) → deterministic client error. Not a failover trigger;
            # surfaces immediately + alerts. An account-level one (credit balance,
            # billing) is LLMAccountError: the same status as a refusal of the
            # request, but not about the request (drive indexer: an outage).
            if isinstance(status, int) and 400 <= status < 500:
                if _is_account_error(e):
                    raise LLMAccountError(str(e), http_status=status) from e
                raise LLMClientError(str(e), http_status=status) from e
            raise

    def _model_dependent_params(
        self,
        model_name: str,
        effort: Optional[str],
        force_tool_use: bool,
    ) -> dict:
        """Request fields whose valid values depend on the model: thinking,
        output_config.effort and tool_choice. Called for the primary model and again for a
        same-provider fallback model, so each request carries values its model accepts."""
        params: dict = {}
        thinking_param: Optional[dict] = None
        if effort == "xhigh" and model_name.startswith(self._NO_XHIGH_MODELS):
            effort = "high"
        if effort and self.takes_adaptive_thinking(model_name):
            thinking_param = {"type": "adaptive"}
            params["output_config"] = {"effort": effort}
            logger.info(
                f"[ClaudeAdapter] Adaptive thinking enabled, effort={effort}, model={model_name}"
            )
        elif not effort:
            thinking_param = self._thinking_off_param(model_name)
            if thinking_param:
                logger.info(
                    f"[ClaudeAdapter] Thinking {thinking_param['type']} "
                    f"(no effort requested), model={model_name}"
                )
        if thinking_param:
            params["thinking"] = thinking_param
        if force_tool_use:
            # Forced tool use is incompatible with thinking, and rejected outright by the
            # 5.5 / Fable 5.x generation — `auto` is the documented fallback for both.
            forced_ok = not thinking_param and not any(
                m in model_name for m in self._NO_FORCED_TOOL_MODELS
            )
            params["tool_choice"] = {"type": "any" if forced_ok else "auto"}
        return params

    @staticmethod
    def _raise_on_refusal(response: Any) -> None:
        """A safety-classifier decline arrives as HTTP 200 with stop_reason="refusal" and an
        empty or partial body (Sonnet 5.5 / Opus 5.5 / Fable). Surface it as the content-policy
        LLMClientError the exception taxonomy already defines — deterministic, no failover,
        alerted — instead of passing an empty answer on as a success."""
        if getattr(response, "stop_reason", None) != "refusal":
            return
        details = getattr(response, "stop_details", None)
        category = getattr(details, "category", None)
        explanation = getattr(details, "explanation", None)
        logger.error("[ClaudeAdapter] model %s declined: category=%s explanation=%s",
                     getattr(response, "model", "?"), category, explanation)
        raise LLMRefusalError(f"refusal (category={category}): {explanation or 'no explanation'}")

    def _thinking_off_param(self, model_name: str) -> Optional[dict]:
        """Lowest thinking setting for a model that thinks by default (longest prefix wins)."""
        matches = [(len(p), v) for p, v in self._THINKING_OFF.items() if model_name.startswith(p)]
        return dict(max(matches, key=lambda m: m[0])[1]) if matches else None

    async def _grounded_stream_loop(self, create_kwargs: dict) -> LLMResponse:
        """
        Streaming loop for use_grounding=True calls.

        Handles pause_turn continuations required when code_execution_20250825 (auto-injected
        by the API alongside web_search_20260209/web_fetch_20260209) is still running
        server-side. Container ID is captured from message_delta stream events and forwarded
        on each continuation so the API reuses the same execution sandbox.

        Pattern mirrors ClaudeDeepResearchRunnerAgent._call_with_overload_retry /
        _research_loop, scoped to the grounding use-case.
        """
        _MAX_PAUSE_TURNS = 20

        call_kwargs = dict(create_kwargs)
        original_messages: list = call_kwargs.pop("messages")
        messages: list = list(original_messages)
        accumulated_content: list = []
        container_id: Optional[str] = None
        pause_count = 0
        total_input = 0
        total_output = 0
        total_cache_read = 0
        total_cache_creation = 0
        total_cache_creation_1h = 0

        while True:
            kwargs = {**call_kwargs, "messages": messages}
            if container_id:
                kwargs["container"] = container_id

            try:
                new_container: Optional[str] = None
                async with self.client.messages.stream(**kwargs) as stream:
                    async for event in stream:
                        if new_container is None and getattr(event, "type", None) == "message_delta":
                            delta = getattr(event, "delta", None)
                            delta_container = getattr(delta, "container", None) if delta else None
                            if delta_container is not None:
                                cid = getattr(delta_container, "id", None)
                                if cid:
                                    new_container = cid
                    response = await stream.get_final_message()
            except anthropic.RateLimitError as e:
                raise LLMRateLimitError(str(e), http_status=429) from e
            except anthropic.APIStatusError as e:
                status = getattr(e, "status_code", None)
                # Same mid-stream overloaded_error / 5xx classification as the
                # non-grounded path above — keep the two branches symmetric so a
                # transient server error in the grounding loop also fails over.
                if status == 529 or "overloaded_error" in str(e):
                    raise LLMServerError(str(e), http_status=529) from e
                if status == 503:
                    raise LLMUnavailableError(str(e), http_status=503) from e
                if isinstance(status, int) and 500 <= status < 600:
                    raise LLMServerError(str(e), http_status=status) from e
                if isinstance(status, int) and 400 <= status < 500:
                    if _is_account_error(e):
                        raise LLMAccountError(str(e), http_status=status) from e
                    raise LLMClientError(str(e), http_status=status) from e
                raise

            container_id = new_container or container_id

            if hasattr(response, "usage") and response.usage:
                total_input += response.usage.input_tokens or 0
                total_output += response.usage.output_tokens or 0
                total_cache_read += getattr(response.usage, "cache_read_input_tokens", 0)
                total_cache_creation += getattr(response.usage, "cache_creation_input_tokens", 0)
                total_cache_creation_1h += _cache_write_1h_tokens(response.usage)

            self._raise_on_refusal(response)
            accumulated_content.extend(response.content)

            if response.stop_reason == "end_turn":
                break

            if response.stop_reason == "pause_turn":
                pause_count += 1
                if pause_count >= _MAX_PAUSE_TURNS:
                    logger.warning(
                        "[ClaudeAdapter] grounded loop: exceeded %d pause_turns — returning partial",
                        _MAX_PAUSE_TURNS,
                    )
                    break
                messages = list(original_messages) + [
                    {"role": "assistant", "content": accumulated_content}
                ]
                logger.debug(
                    "[ClaudeAdapter] grounded loop: pause_turn #%d container=%s",
                    pause_count, container_id,
                )
                continue

            # max_tokens or unexpected — return whatever we have
            logger.warning(
                "[ClaudeAdapter] grounded loop: unexpected stop_reason=%s", response.stop_reason
            )
            break

        text = ""
        tool_calls = []
        for block in accumulated_content:
            block_type = getattr(block, "type", None)
            if block_type == "text":
                text += block.text
            elif block_type == "tool_use":
                tool_calls.append(ToolCall(
                    name=block.name,
                    args=block.input,
                    thought_signature=block.id,
                ))

        # TEMP tool-id tracing (2026-06-29): grounded path nulls raw_content — confirm the
        # tool_use ids survive the pause_turn accumulation here.
        if tool_calls:
            _blocks = [(getattr(b, "name", None), getattr(b, "id", None))
                       for b in accumulated_content if getattr(b, "type", None) == "tool_use"]
            logger.info("🔎 [_grounded_stream_loop] tool_use blocks (name,id)=%s", _blocks)

        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            raw_content=None,
            usage_metadata=UsageMetadata(
                prompt_tokens=total_input,
                completion_tokens=total_output,
                total_tokens=total_input + total_output,
                cache_read_tokens=total_cache_read,
                cache_creation_tokens=total_cache_creation,
                cache_creation_1h_tokens=total_cache_creation_1h,
            ),
        )

    # ====================================================================
    # Native sessions (NATIVE_PROJECT_HISTORY_RFC §3.1-§3.3)
    # ====================================================================

    def open_native_session(self, request: LLMRequest) -> NativeSession:
        """The head of a native session: the request's system blocks, tools (with the synthesized `deliver_response`
        on the deliver path), thinking, effort, tool choice and output format, exactly as `generate_content` builds
        them for an ordinary request, without any cache marker. Grounding is refused: its pause-turn loop and server
        tools have no place in a stored session."""
        if request.use_grounding:
            raise ValueError("a native Claude session takes no grounding")
        if request.automatic_function_calling and request.automatic_function_calling.mode:
            raise ValueError("Claude does not support automatic function calling (native tools)")
        model_name = request.model_name
        tools = self._convert_tools(request.tools) if request.tools else []
        deliver_path = isinstance(request.response_schema, dict) and bool(tools)
        if deliver_path and not any(t.get("name") == self.DELIVER_RESPONSE_TOOL_NAME for t in tools):
            tools = tools + [copy.deepcopy(_DELIVER_RESPONSE_TOOL)]
        params: Dict[str, Any] = {
            "model": model_name,
            "system": self._system_blocks(request.system_instruction) if request.system_instruction else [],
            "tools": tools,
        }
        params.update(self._model_dependent_params(
            model_name, request.thinking or None, force_tool_use=bool(request.force_tool_use and tools),
        ))
        if isinstance(request.response_schema, dict) and not deliver_path:
            output_config = params.get("output_config") or {}
            output_config["format"] = {
                "type": "json_schema",
                "schema": _make_strict(_nullable_to_union(request.response_schema)),
            }
            params["output_config"] = output_config
        digest_source = {
            "codec": CLAUDE_NATIVE_CODEC,
            "tools": tools,
            "format": (params.get("output_config") or {}).get("format"),
        }
        return NativeSession(
            codec=CLAUDE_NATIVE_CODEC,
            head={"params": params, "deliver_path": deliver_path},
            build_digest=hashlib.sha256(
                json.dumps(digest_source, sort_keys=True, ensure_ascii=False).encode("utf-8")
            ).hexdigest(),
        )

    async def _generate_native(self, request: LLMRequest, session: NativeSession) -> LLMResponse:
        """A native request: the head and the stored items as stored, then `request.messages` encoded once.

        Breakpoints are placed here, on copies: the head's first system block and the last block of the last two user
        messages (a request-local message is skipped: nothing re-sends it), every one `_NATIVE_BREAKPOINT`. No
        same-provider model fallback: another model cannot continue the session. The answer's `native_items` are the
        encoded new messages (no markers) and the assistant message of the whole output, every block kept."""
        if session.codec != CLAUDE_NATIVE_CODEC:
            raise ValueError(f"ClaudeAdapter cannot send a {session.codec} session")
        params = copy.deepcopy(session.head["params"])
        if request.model_name != params["model"]:
            raise ValueError(
                f"a native session runs on its head's model {params['model']}, not {request.model_name}"
            )
        has_format = "format" in (params.get("output_config") or {})
        new_items = await self._encode_native(request.messages, drop_citations=has_format)
        local = {len(session.items) + i for i, m in enumerate(request.messages) if m.request_local}
        messages = self._native_breakpoints([*session.items, *new_items], skip=local)
        system = params.pop("system")
        if system:
            system = [{**system[0], "cache_control": dict(_NATIVE_BREAKPOINT)}, *system[1:]]
        max_tokens = request.max_tokens if request.max_tokens else 16_000
        if request.prefill_only:
            max_tokens = _PREFILL_ONLY_MAX_TOKENS
        create_kwargs: Dict[str, Any] = dict(
            extra_headers={"anthropic-beta": "prompt-caching-2024-07-31"},
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            **params,
        )
        self._diagnose_tool_pairing(messages)
        logger.info(
            "[ClaudeAdapter] event=native_request model=%s stored_items=%s new_items=%s",
            params["model"], len(session.items), len(new_items),
        )
        response = await self._stream_once(create_kwargs, request.timeout)
        llm_response = self._parse_response(response, deliver_path=bool(session.head.get("deliver_path")))
        output = {"role": "assistant", "content": [b.model_dump(mode="json", exclude_none=True) for b in response.content]}
        return llm_response.model_copy(update={"native_items": [*new_items, output]})

    async def _encode_native(self, messages: List[Message], drop_citations: bool) -> List[Dict[str, Any]]:
        """This call's new domain messages as Claude messages, one each, with no marker: text, tool results (by the
        provider's own `tool_use_id`, never searched or minted) and files (a file after a tool result nests in it, as
        on the ordinary path). Only user messages: a model output enters a session only as the provider returned it."""
        encoded: List[Dict[str, Any]] = []
        for msg in messages:
            if msg.role != "user":
                raise ValueError(f"a native request's new messages are user messages, not {msg.role}")
            blocks: List[Dict[str, Any]] = []
            last_tool_result: Optional[Dict[str, Any]] = None
            for part_idx, part in enumerate(msg.parts):
                if part.text:
                    blocks.append({"type": "text", "text": part.text})
                    last_tool_result = None
                elif part.tool_call:
                    raise ValueError("a native request's new messages carry no tool call")
                elif part.tool_response:
                    tool_use_id = part.tool_response.get("tool_use_id")
                    if not tool_use_id:
                        raise ValueError(f"tool result '{part.tool_response.get('name')}' has no tool_use_id")
                    last_tool_result = {
                        "type": "tool_result",
                        "tool_use_id": tool_use_id,
                        "content": str(part.tool_response["response"]),
                    }
                    blocks.append(last_tool_result)
                elif part.file_data:
                    block = await self._build_file_content_block(part.file_data, part_idx)
                    if block is None:
                        continue
                    if last_tool_result is not None:
                        self._nest_file_block(last_tool_result, block)
                    else:
                        blocks.append(block)
            if not blocks:
                raise ValueError("a native request's new message has no content")
            encoded.append({"role": "user", "content": blocks})
        if drop_citations:
            _drop_document_citations(encoded)
        return encoded

    @staticmethod
    def _native_breakpoints(messages: List[Dict[str, Any]], skip: Set[int]) -> List[Dict[str, Any]]:
        """`messages` with `_NATIVE_BREAKPOINT` on the last block of the last two user messages not in `skip` (the
        rolling pair: the previous request's last user message is this one's second-to-last, so the pair always lands
        on bytes the previous request wrote). The marked messages and blocks are copies; the stored dicts are never
        touched."""
        marked = list(messages)
        users = [i for i, m in enumerate(marked) if m.get("role") == "user" and i not in skip]
        for i in users[-2:]:
            content = marked[i].get("content")
            if not isinstance(content, list) or not content:
                continue
            last = {**content[-1], "cache_control": dict(_NATIVE_BREAKPOINT)}
            marked[i] = {**marked[i], "content": [*content[:-1], last]}
        return marked

    @staticmethod
    def _system_blocks(system_instruction: str) -> List[Dict[str, Any]]:
        """The system prompt as Claude text blocks, without markers: split at `PROMPT_CACHE_BOUNDARY` into the static
        block (first) and the dynamic one (omitted when empty); unsplit when the prompt has no boundary."""
        if PROMPT_CACHE_BOUNDARY not in system_instruction:
            return [{"type": "text", "text": system_instruction}]
        static_part, dynamic_part = system_instruction.split(PROMPT_CACHE_BOUNDARY, 1)
        blocks = [{"type": "text", "text": static_part.strip()}]
        dynamic_text = dynamic_part.strip()
        if dynamic_text:
            blocks.append({"type": "text", "text": dynamic_text})
        return blocks

    @staticmethod
    def _nest_file_block(tool_result: Dict[str, Any], block: Dict[str, Any]) -> None:
        """Put a file block into the tool_result it belongs to. Anthropic requires the tool_result blocks that answer
        a parallel tool_use turn to be contiguous at the start of the user message, so a file returned by a tool goes
        inside its tool_result's content (a list of text/image blocks) instead of beside it."""
        existing = tool_result["content"]
        if isinstance(existing, str):
            existing = [{"type": "text", "text": existing}] if existing else []
            tool_result["content"] = existing
        existing.append(block)

    def supports_caching(self) -> bool:
        return True

    # ====================================================================
    # NEW Provider Refactor Session 7: Provider capabilities accessor
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Expose provider feature support for routing/feature gating
    # ====================================================================
    def native_formats(self, model_name: str) -> Tuple[NativeFormat, ...]:
        """Images and PDF for every Claude model; Haiku's PDF page cap is the smaller one (see the constants)."""
        if model_name.startswith("claude-haiku"):
            return _CLAUDE_HAIKU_NATIVE_FORMATS
        if model_name.startswith("claude-"):
            return _CLAUDE_NATIVE_FORMATS
        return ()

    def cache_keepalive_s(self, model_name: str, lifetime: CacheLifetime) -> Optional[int]:
        """The `long` lifetime puts `ttl: "1h"` on every breakpoint and a read refreshes it: a keep-alive 55 minutes
        after the last request. The standard five-minute entries get none (a ping every few minutes costs more than
        the rewrite it saves)."""
        if lifetime == CacheLifetime.LONG and model_name.startswith("claude-"):
            return _LONG_TTL_KEEPALIVE_S
        return None

    def get_capabilities(self) -> ProviderCapabilities:
        """
        Return Claude provider capabilities.

        Claude supports:
        - Prompt caching
        - Vision (multimodal)

        Claude does NOT support:
        - Native tools
        """
        return self.CAPABILITIES

    # ====================================================================
    # NEW Provider Refactor Session 7: Tier-based model resolution
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Map performance tiers to Claude models
    # ====================================================================
    def get_model_for_tier(self, tier: PerformanceTier) -> str:
        """
        Map performance tier to Claude model name.

        Raises:
            ValueError: If tier is not supported.
        """
        if tier not in self.MODEL_TIERS:
            raise ValueError(
                f"Unsupported tier '{tier}' for Claude. "
                f"Supported: {list(self.MODEL_TIERS.keys())}"
            )
        return self.MODEL_TIERS[tier]

    async def upload_file(self, path: str, mime_type: str) -> MessagePart:
        """
        Upload file for Claude by encoding to base64.
        
        Claude doesn't have a separate file upload API like Gemini.
        Instead, files are embedded directly in messages as base64-encoded data.
        
        Returns MessagePart with file_data containing base64-encoded content.
        This maintains hexagonal architecture: file_data is provider-agnostic dict.
        """
        import base64
        import asyncio
        
        # Read file and encode to base64 (async to avoid blocking)
        def read_and_encode():
            with open(path, "rb") as f:
                return base64.standard_b64encode(f.read()).decode("utf-8")
        
        base64_data = await asyncio.to_thread(read_and_encode)
        
        logger.info(f"📎 [ClaudeAdapter] Encoded file to base64: {mime_type}, {len(base64_data)} chars")
        
        return MessagePart(file_data={
            "base64": base64_data,
            "mime_type": mime_type
        })

    def _get_claude_content_type(self, mime_type: str) -> Optional[str]:
        """
        Map MIME type to Claude content type.

        Claude API supports:
        - "image"    for images (image/jpeg, image/png, image/gif, image/webp)
        - "document" ONLY for application/pdf

        Returns None for unsupported types — callers must skip those parts.
        """
        if mime_type.startswith("image/"):
            return "image"
        elif mime_type == "application/pdf":
            return "document"
        else:
            return None  # Not supported by Claude API

    def _find_tool_use_id(self, messages: List[Message], tool_name: str, current_idx: int, used_ids: Optional[set] = None) -> str:
        """
        Find the tool_use ID for a given tool name from previous messages.

        Claude requires strict matching: tool_result must reference a tool_use ID
        from a previous assistant message.

        Args:
            messages: Full message history
            tool_name: Name of the tool to find
            current_idx: Current message index (search backwards from here)
            used_ids: Set of already-matched IDs to skip (for parallel same-tool calls)

        Returns:
            tool_use ID if found, otherwise "unknown"
        """
        if used_ids is None:
            used_ids = set()

        # Search backwards through messages
        for i in range(current_idx - 1, -1, -1):
            prev_msg = messages[i]

            # Only look in model/assistant messages
            if prev_msg.role != "model":
                continue

            # Check raw_content first (preserves original Claude structure)
            if prev_msg.raw_content and hasattr(prev_msg.raw_content, 'content'):
                for content_block in prev_msg.raw_content.content:
                    if hasattr(content_block, 'type') and content_block.type == "tool_use":
                        if hasattr(content_block, 'name') and content_block.name == tool_name:
                            if content_block.id not in used_ids:
                                return content_block.id

            # Fallback: check parts
            for part in prev_msg.parts:
                if part.tool_call and part.tool_call.name == tool_name:
                    if part.tool_call.thought_signature and part.tool_call.thought_signature not in used_ids:
                        return part.tool_call.thought_signature

        # TEMP tracing (2026-06-29): dump what the backward search actually saw in every
        # prior model message, so we know WHY no id matched (name mismatch? all sigs None?).
        _seen = []
        for i in range(current_idx - 1, -1, -1):
            pm = messages[i]
            if pm.role != "model":
                continue
            if pm.raw_content and hasattr(pm.raw_content, "content"):
                _seen.append((i, "raw", [(getattr(b, "name", None), getattr(b, "id", None))
                              for b in pm.raw_content.content
                              if getattr(b, "type", None) == "tool_use"]))
            else:
                _seen.append((i, "parts", [(p.tool_call.name, p.tool_call.thought_signature)
                              for p in pm.parts if p.tool_call]))
        logger.warning(
            "🔎 [ClaudeAdapter] Could not find tool_use ID for tool '%s' (used_ids=%s) → 'unknown'. "
            "Prior model messages' tool_use (idx,source,[(name,id)])=%s",
            tool_name, sorted(i for i in used_ids if i and i != "unknown"), _seen,
        )
        return "unknown"

    @staticmethod
    def _add_persona_anchor(
        messages: List[Message], system_instruction: Optional[str], turn_key: Optional[str] = None
    ) -> List[Message]:
        """Place the persona anchor right after USER_TURN_SYSTEM_ANCHOR.

        Claude has no `developer` role, so the turn anchor stays in the user message
        (where it is followed well). OpenAI/Grok get the persona block in their
        developer item; here it rides next to the turn anchor, in the same channel.
        Keyed when the request carries the turn's key: the anchor and the persona block
        then travel inside one `<system_note key="…">` (SYSTEM_TURN_FINGERPRINT_RFC §4.8).
        Searches backwards through ALL messages: from delegation turn 2 the last user
        message is a tool-result turn, and the anchor sits further up. Only a text part
        that STARTS with the anchor counts (BaseAgent prepends it; a project turn sends it as a
        turn-local part of its own, which stays turn-local with the persona block in it); a part
        that merely contains its text is skipped. No-op when there is neither a persona block nor a key.
        """
        block = USER_TURN_SYSTEM_ANCHOR
        persona_anchor = build_persona_anchor(system_instruction)
        if persona_anchor:
            block = f"{USER_TURN_SYSTEM_ANCHOR}\n\n{persona_anchor}"
        if turn_key:
            block = wrap_system(block, turn_key)
        if block == USER_TURN_SYSTEM_ANCHOR:
            return messages
        for idx in range(len(messages) - 1, -1, -1):
            message = messages[idx]
            if message.role != "user":
                continue
            for i, part in enumerate(message.parts):
                if not part.text or not part.text.startswith(USER_TURN_SYSTEM_ANCHOR):
                    continue
                new_part = part.model_copy(update={"text": block + part.text[len(USER_TURN_SYSTEM_ANCHOR):]})
                new_message = message.model_copy(update={
                    "parts": message.parts[:i] + [new_part] + message.parts[i + 1:],
                })
                return messages[:idx] + [new_message] + messages[idx + 1:]
        return messages

    async def _convert_messages(
        self,
        messages: List[Message],
        cache_last_message: bool = False,
        cache_marker: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        claude_messages = []
        # Claude message index -> index of the last block of the user's own words, for a message whose parts end in
        # turn-local parts (a project turn, PROJECT_CHANNELS_RFC §5.3).
        own_words_blocks: Dict[int, int] = {}
        for idx, msg in enumerate(messages):
            # TEMP tool-id tracing (2026-06-29): for any message carrying tool parts, dump
            # role / raw_content presence / each tool_call's thought_signature / each
            # tool_response's carried tool_use_id. This shows the EXACT message where the id
            # is missing in the history that the engine assembled.
            _tc_sigs = [p.tool_call.thought_signature for p in msg.parts if p.tool_call]
            _tr_ids = [(p.tool_response.get("name"), p.tool_response.get("tool_use_id"))
                       for p in msg.parts if p.tool_response]
            if _tc_sigs or _tr_ids:
                logger.info(
                    "🔎 [_convert_messages] msg %d role=%s raw_content=%s tool_call_sigs=%s tool_response=%s",
                    idx, msg.role, msg.raw_content is not None, _tc_sigs, _tr_ids,
                )
            # ====================================================================
            # MODIFIED Provider Refactor Session 22.1: Preserve provider-specific IDs
            # Issue: Round-trip loses Claude tool_use IDs when using raw_content
            # Fix: Use raw_content directly if available (preserves original structure)
            # ====================================================================
            logger.debug(
                f"[ClaudeAdapter] Converting message {idx}: role={msg.role}, "
                f"parts_count={len(msg.parts)}, has_raw_content={msg.raw_content is not None}"
            )

            if msg.raw_content and hasattr(msg.raw_content, 'content'):
                # Use raw Claude message content directly (preserves IDs)
                role = "assistant" if msg.role == "model" else "user"
                content_list = list(msg.raw_content.content)
                logger.debug(f"[ClaudeAdapter] Using raw_content: {len(content_list)} parts")
                claude_messages.append({
                    "role": role,
                    "content": content_list
                })
                continue

            # Convert from domain objects
            content_parts: List[Dict[str, Any]] = []
            used_tool_ids: set = set()  # Track matched tool_use IDs within this message
            # Most recent tool_result block emitted in THIS message. A file_data part
            # that follows a tool_response belongs to that tool's output and must nest
            # INTO its tool_result.content — see the file_data branch below.
            last_tool_result: Optional[Dict[str, Any]] = None
            own_end = own_words_end(msg)
            for part_idx, p in enumerate(msg.parts):
                if part_idx == own_end and content_parts and not msg.request_local:
                    own_words_blocks[len(claude_messages)] = len(content_parts) - 1
                if p.text:
                    content_parts.append({"type": "text", "text": p.text})
                    last_tool_result = None
                    logger.debug(f"[ClaudeAdapter]   Part {part_idx}: text ({len(p.text)} chars)")
                elif p.tool_call:
                    # Use thought_signature as ID (preserves Claude's original ID)
                    tool_id = p.tool_call.thought_signature or f"call_{int(time.time()*1000)}"
                    if not p.tool_call.thought_signature:
                        # TEMP tracing (2026-06-29): a tool_call reached serialization with NO id —
                        # this is the orphan trigger. The matching tool_result will resolve to a
                        # DIFFERENT value, so log loudly where it happened.
                        logger.warning(
                            "🔎 [_convert_messages] msg %d tool_call '%s' has NO thought_signature "
                            "→ minted synthetic id=%s (orphan risk)",
                            idx, p.tool_call.name, tool_id,
                        )
                    content_parts.append({
                        "type": "tool_use",
                        "id": tool_id,
                        "name": p.tool_call.name,
                        "input": p.tool_call.args
                    })
                    last_tool_result = None
                    logger.debug(f"[ClaudeAdapter]   Part {part_idx}: tool_call name={p.tool_call.name} id={tool_id}")
                elif p.tool_response:
                    # Prefer the tool_use id carried explicitly on the tool_response
                    # (set by build_tool_turn from the originating ToolCall). This is
                    # the exact id the provider assigned to the matching tool_use block,
                    # so it is order-independent and immune to same-name collisions across
                    # turns / parallel fan-out. Fall back to the legacy backward name
                    # search only for history that predates the explicit id (e.g. tool
                    # turns built before this change, or providers without a call id).
                    tool_name = p.tool_response.get("name", "")
                    tool_id = p.tool_response.get("tool_use_id") or self._find_tool_use_id(
                        messages, tool_name, idx, used_tool_ids
                    )
                    used_tool_ids.add(tool_id)
                    tool_result_block = {
                        "type": "tool_result",
                        "tool_use_id": tool_id,
                        "content": str(p.tool_response["response"])
                    }
                    content_parts.append(tool_result_block)
                    last_tool_result = tool_result_block
                    logger.debug(f"[ClaudeAdapter]   Part {part_idx}: tool_response name={tool_name} id={tool_id}")
                elif p.file_data:
                    # 🆕 HEXAGONAL: Adapter handles provider-specific file preparation.
                    block = await self._build_file_content_block(p.file_data, part_idx)
                    if block is None:
                        continue  # ref-only / unsupported: nothing to inline
                    if last_tool_result is not None:
                        # This file is the binary output of the preceding tool_result
                        # (e.g. open_file returning an image). Anthropic requires the
                        # tool_result blocks that answer a parallel tool_use turn to be
                        # CONTIGUOUS at the start of the user message — a sibling image
                        # block between two tool_results orphans the later tool_use and
                        # 400s ("tool_use ids ... without tool_result blocks immediately
                        # after"). Nest the file INTO its owning tool_result.content
                        # instead (Anthropic accepts a list of text/image blocks there).
                        self._nest_file_block(last_tool_result, block)
                    else:
                        content_parts.append(block)

            # Claude roles are 'user' and 'assistant'
            role = "assistant" if msg.role == "model" else "user"
            logger.debug(f"[ClaudeAdapter] Created message: role={role}, content_parts={len(content_parts)}")
            claude_messages.append({"role": role, "content": content_parts})

        # Multi-turn loop caching: rolling sliding window of cache_control
        # breakpoints on user messages.
        #
        # We place TWO breakpoints (BP_new + BP_prev) within the messages
        # array on every multi-turn request:
        #   BP_new  → last content block of the LAST user message
        #             (write a fresh cache entry at the new frontier)
        #   BP_prev → last content block of the previous user message
        #             (re-affirms the prior turn's cache write — keeps the
        #             lookback chain unbroken when a single turn produces
        #             >20 content blocks of tool_use/tool_result, which can
        #             happen on parallel batch tool calls)
        #
        # Why both markers (not just BP_new): Anthropic's lookback window is
        # 20 blocks. A single consolidation turn with 12+ parallel tool calls
        # easily produces 24+ blocks (tool_use × N + tool_result × N), pushing
        # the previous user message past the lookback horizon. With BP_prev
        # explicitly set on the same position the prior turn wrote, the new
        # request anchors directly at the prior cache write — distance 0 in
        # the lookback window, guaranteed HIT.
        #
        # Why on USER messages (not assistant): tool_result blocks live in
        # user messages, and the heaviest content (long search outputs) is
        # there. Caching at user-message boundaries gives the largest reusable
        # prefix per write.
        #
        # Total breakpoints: 1 on system static + up to 2 on messages = max 3.
        # Anthropic limit is 4. A project turn uses the fourth slot for BP_own
        # (below); no other request does.
        #
        # A request-local message (`Message.request_local`: the fold's final message,
        # PROJECT_CHANNELS_RFC §5.5) is never re-sent by a later request, so a write on it is never read: it is left
        # out, and BP_new/BP_prev go on the last two user messages before it — the positions the owner's turns already
        # wrote, which this request then only reads. `claude_messages` is one entry per message, in order.
        if cache_last_message and claude_messages:
            user_indices = [
                i for i, m in enumerate(claude_messages)
                if m.get("role") == "user" and not messages[i].request_local
            ]

            def _mark_last_block(msg_idx: int, label: str) -> None:
                content = claude_messages[msg_idx].get("content")
                if not isinstance(content, list) or not content:
                    return
                last_block = content[-1]
                if not isinstance(last_block, dict):
                    return
                last_block["cache_control"] = dict(cache_marker or {"type": "ephemeral"})
                logger.debug(
                    "💾 [ClaudeAdapter] cache_control on %s user message "
                    "(idx=%s, block_type=%s)",
                    label, msg_idx, last_block.get("type"),
                )

            if user_indices:
                # BP_new on the last user message
                _mark_last_block(user_indices[-1], "last")
                # BP_prev on the previous user message (sliding window)
                if len(user_indices) >= 2:
                    _mark_last_block(user_indices[-2], "prev")

            # BP_own — a project turn (PROJECT_CHANNELS_RFC §5.3): the latest user message whose own words are
            # followed by turn-local parts (anchor, persona block, notes) gets a breakpoint on its last own-words
            # block. The next turn re-sends that message from storage as the own words alone, so its BP_prev lands on
            # these same bytes and reads the cache through them instead of re-writing the history. Total stays ≤ 4:
            # system static + last + prev + own. A request without turn-local parts never gets one.
            if own_words_blocks:
                own_msg = max(own_words_blocks)
                block = claude_messages[own_msg]["content"][own_words_blocks[own_msg]]
                if isinstance(block, dict):
                    block["cache_control"] = dict(cache_marker or {"type": "ephemeral"})

        self._diagnose_tool_pairing(claude_messages)
        return claude_messages

    async def _build_file_content_block(
        self, file_data: Dict[str, Any], part_idx: int
    ) -> Optional[Dict[str, Any]]:
        """Build a Claude image/document content block from a MessagePart.file_data.

        Returns None when there is nothing to inline (GCS reference-only, unsupported
        MIME type, or read failure) — the caller skips it. Placement (sibling block vs
        nested inside a tool_result) is the caller's concern; this only prepares the
        block.
        """
        if "base64" in file_data:
            # Already base64 encoded (from history).
            mime_type = file_data["mime_type"]
            content_type = self._get_claude_content_type(mime_type)
            if content_type is None:
                logger.warning(f"[ClaudeAdapter]   Part {part_idx}: skipping unsupported MIME type '{mime_type}' (Claude only accepts image/* and application/pdf)")
                return None
            logger.debug(f"[ClaudeAdapter]   Part {part_idx}: {content_type} from history ({mime_type}, {len(file_data['base64'])} chars)")
            block = {
                "type": content_type,
                "source": {"type": "base64", "media_type": mime_type, "data": file_data["base64"]},
            }
            if content_type == "document":
                block["citations"] = {"enabled": True}
            return block
        if "path" in file_data:
            # New file: read and encode to base64.
            try:
                import aiofiles
                import base64

                async with aiofiles.open(file_data["path"], "rb") as f:
                    file_content = await f.read()

                base64_data = base64.b64encode(file_content).decode("utf-8")
                mime_type = file_data["mime_type"]
                content_type = self._get_claude_content_type(mime_type)
                if content_type is None:
                    logger.warning(f"[ClaudeAdapter]   Part {part_idx}: skipping unsupported MIME type '{mime_type}' (Claude only accepts image/* and application/pdf)")
                    return None
                logger.info(f"📎 [ClaudeAdapter]   Part {part_idx}: {content_type} encoded ({mime_type}, {len(base64_data)} chars)")
                block = {
                    "type": content_type,
                    "source": {"type": "base64", "media_type": mime_type, "data": base64_data},
                }
                if content_type == "document":
                    block["citations"] = {"enabled": True}
                return block
            except Exception as e:
                logger.error(f"❌ [ClaudeAdapter]   Part {part_idx}: Failed to encode file: {e}")
                return None
        if "ref" in file_data:
            # GCS reference — no content to display, text label already in message.
            logger.debug(f"[ClaudeAdapter]   Part {part_idx}: file ref '{file_data['ref']}' (no binary content)")
            return None
        logger.warning(f"[ClaudeAdapter]   Part {part_idx}: Unsupported file_data format: {list(file_data.keys())}")
        return None

    @staticmethod
    def _block_field(block: Any, field: str) -> Any:
        """Read a field from a content block that may be a dict (reconstructed)
        or an SDK object (passed through verbatim from raw_content)."""
        if isinstance(block, dict):
            return block.get(field)
        return getattr(block, field, None)

    def _diagnose_tool_pairing(self, claude_messages: List[Dict[str, Any]]) -> None:
        """Assert Anthropic's tool-pairing invariant and log loudly on violation.

        Anthropic rejects a request (HTTP 400 invalid_request_error) when a
        tool_result block's tool_use_id does not correspond to a tool_use block
        in the IMMEDIATELY preceding message. That 400 carries only an id and an
        index — useless for diagnosis after the fact. This pass detects the same
        condition before the call and logs the offending id alongside the ids
        that WERE available, so a recurrence (this fired once in 30 days under
        heavy parallel fan-out) is debuggable from one log line instead of a bare
        provider error. Non-fatal by design: it adds visibility, not a new failure
        mode — the request is still sent and the provider remains the source of truth.
        """
        for idx, msg in enumerate(claude_messages):
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            result_ids = [
                self._block_field(b, "tool_use_id")
                for b in content
                if self._block_field(b, "type") == "tool_result"
            ]
            if not result_ids:
                continue
            prev_content = claude_messages[idx - 1].get("content") if idx > 0 else None
            available_ids = set()
            if isinstance(prev_content, list):
                available_ids = {
                    self._block_field(b, "id")
                    for b in prev_content
                    if self._block_field(b, "type") == "tool_use"
                }
            orphans = [rid for rid in result_ids if rid not in available_ids]
            if orphans:
                logger.error(
                    "❌ [ClaudeAdapter] tool_result/tool_use mismatch at message %s: "
                    "orphaned tool_use_id(s)=%s not in previous message's tool_use ids=%s "
                    "(this WILL be rejected by Anthropic as invalid_request_error). "
                    "result_ids=%s",
                    idx, orphans, sorted(i for i in available_ids if i), result_ids,
                )

    def _convert_tools(self, tools: List[Any]) -> List[Dict[str, Any]]:
        claude_tools = []
        for tool in tools:
            if isinstance(tool, dict):
                claude_tools.append({
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "input_schema": tool.get("parameters", {"type": "object", "properties": {}})
                })
        return claude_tools

    _STOP_REASONS = {
        "end_turn": FinishReason.STOP,
        "stop_sequence": FinishReason.STOP,
        "tool_use": FinishReason.STOP,
        "max_tokens": FinishReason.MAX_TOKENS,
        "model_context_window_exceeded": FinishReason.MAX_TOKENS,
        "refusal": FinishReason.SAFETY,
    }

    @classmethod
    def _map_finish_reason(cls, response) -> Optional[FinishReason]:
        """Normalize ``stop_reason``, so a truncated reply is not reported as empty."""
        raw = getattr(response, "stop_reason", None)
        if not isinstance(raw, str):
            return None
        return cls._STOP_REASONS.get(raw, FinishReason.OTHER)

    def _parse_deliver_call(self, content: Any, response: types.Message) -> Optional[ToolCall]:
        """One ``deliver_response`` tool_use block -> ToolCall, args ``{"response": <as the model gave it>}``.

        No parsing, no stripping: ``extract_structured_response`` parses the string downstream so the
        text and deliver paths share one parser. Returns None for a truncated, unusable call."""
        raw_input = content.input
        has_response = isinstance(raw_input, dict) and "response" in raw_input
        raw = raw_input["response"] if has_response else None
        truncated = self._map_finish_reason(response) == FinishReason.MAX_TOKENS
        usable = isinstance(raw, (str, dict)) and raw not in ("", {})
        if truncated and not usable:
            return None
        if not has_response and not isinstance(raw_input, dict) and raw_input is not None:
            logger.warning(
                "[ClaudeAdapter] event=claude_deliver_path outcome=non_dict_input model=%s input_type=%s "
                "— deliver_response input is not an object; passing empty args",
                getattr(response, "model", None), type(raw_input).__name__,
            )
        args = {"response": raw} if has_response else (dict(raw_input) if isinstance(raw_input, dict) else {})
        return ToolCall(name=content.name, args=args, thought_signature=content.id)

    def _parse_response(self, response: types.Message, deliver_path: bool = False) -> LLMResponse:
        self._raise_on_refusal(response)
        text = ""
        tool_calls = []
        truncated_deliver = False

        for content in response.content:
            if content.type == "thinking":
                # Extended thinking block — internal reasoning trace, not part of the output.
                # Skipped intentionally; the text blocks that follow contain the actual response.
                continue
            elif content.type == "text":
                text += content.text
            elif content.type == "tool_use":
                if deliver_path and content.name == self.DELIVER_RESPONSE_TOOL_NAME:
                    call = self._parse_deliver_call(content, response)
                    if call is None:
                        truncated_deliver = True
                    else:
                        tool_calls.append(call)
                    continue
                tool_calls.append(ToolCall(
                    name=content.name,
                    args=content.input,
                    thought_signature=content.id # Use ID as signature for Claude
                ))

        if truncated_deliver:
            # A cut `deliver_response` (max_tokens, no usable `response`) means the answer never
            # arrived. Drop EVERY tool call of this response, not only the deliver one: a kept
            # sibling makes the engine record the turn with raw_content that still holds the dropped
            # tool_use and no tool_result for it -> the next Claude request is a 400. Text is kept.
            dropped = [b.name for b in response.content if getattr(b, "type", None) == "tool_use"]
            logger.error(
                "❌ [ClaudeAdapter] event=llm_response_parse source=deliver outcome=truncated "
                "model=%s output_tokens=%s dropped_tool_calls=%s",
                getattr(response, "model", None), response.usage.output_tokens, dropped,
            )
            tool_calls = []

        # TEMP tool-id tracing (2026-06-29): dump the raw SDK tool_use block ids so we
        # can see whether the id is present AT PARSE TIME (the SDK boundary) or lost later.
        if tool_calls:
            _blocks = [(getattr(b, "name", None), getattr(b, "id", None))
                       for b in response.content if getattr(b, "type", None) == "tool_use"]
            logger.info("🔎 [_parse_response] SDK tool_use blocks (name,id)=%s  stop_reason=%s",
                        _blocks, getattr(response, "stop_reason", None))

        if os.getenv("ANTHROPIC_LOG"):
            # Debug capture (raw wire): every response content block verbatim — block type,
            # text/thinking body, and tool_use.input (incl. the `response` string of a
            # `deliver_response` call). Gated + never raises.
            try:
                _raw = [{
                    "type": getattr(b, "type", None),
                    "name": getattr(b, "name", None),
                    "text": getattr(b, "text", None),
                    "thinking": getattr(b, "thinking", None),
                    "input": getattr(b, "input", None),
                } for b in response.content]
                logger.info("🧪 [RAW-RESP] stop_reason=%s content=%s",
                            getattr(response, "stop_reason", None),
                            json.dumps(_raw, ensure_ascii=False, default=str))
            except Exception:  # noqa: BLE001 — debug logging must never break parsing
                logger.info("🧪 [RAW-RESP] <unserializable content>")

        # Parse usage metadata — cache tokens included directly
        usage = response.usage
        usage_metadata = UsageMetadata(
            prompt_tokens=usage.input_tokens,
            completion_tokens=usage.output_tokens,
            total_tokens=usage.input_tokens + usage.output_tokens,
            cache_read_tokens=getattr(usage, 'cache_read_input_tokens', 0),
            cache_creation_tokens=getattr(usage, 'cache_creation_input_tokens', 0),
            cache_creation_1h_tokens=_cache_write_1h_tokens(usage),
        )

        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            finish_reason=self._map_finish_reason(response),
            raw_content=response,
            usage_metadata=usage_metadata,
        )
