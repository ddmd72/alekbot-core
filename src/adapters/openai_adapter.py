"""
OpenAI Adapter
==============

Adapter for OpenAI Responses API.
Implements the LLMPort port with full feature parity with GeminiAdapter and ClaudeAdapter.

Supported features:
- Native function/tool calling (internally-tagged; strict=False sent explicitly — the API defaults it to True)
- Web search (native {"type": "web_search"} tool with url_citation annotations)
- JSON mode (text.format)
- Streaming
- Vision (multimodal, base64 images)
- Large context window (1M tokens on gpt-5 family)

Model tiers are pinned to the gpt-5 family.
Verify model IDs at https://platform.openai.com/docs/models before changing.

Sampling parameters (temperature, top_p, etc.) are not supported by the gpt-5 family.
No sampling parameter is sent at all (see decisions/temperature_removed.md).

Migration from Chat Completions to Responses API (2026-04):
- client.chat.completions.create → client.responses.create
- messages → instructions + input
- tools: nested function wrapper removed (internally-tagged)
- response: choices[0].message → output items + output_text
- tool results: role=tool → type=function_call_output
- web_search: native tool with url_citation annotations in output
- response_format → text.format
- store=False for privacy (no server-side storage)
"""

import asyncio
import base64
import copy
import hashlib
import json
import os
import openai
from typing import List, Any, Optional, Set, Dict, Tuple
from openai import AsyncOpenAI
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
from ..domain.memory_telemetry import payload_fields
from ..domain.project_cache_schedule import PING_LEAD_S
from ..domain.user import PerformanceTier
from ..domain.drive_image_mime import VISION_MIME_TYPES
from ..domain.document_limits import native_ceiling
from ..domain.native_format import NativeFormat
from ..domain.native_session import NativeSession
from ..domain.exceptions import (
    LLMAccountError,
    LLMClientError,
    LLMNetworkError,
    LLMRateLimitError,
    LLMServerError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from ..utils.logger import logger


# Error codes OpenAI puts on an account-level failure (the error body's `code`, lifted onto the SDK exception).
# An exhausted quota normally arrives as HTTP 429 and stays LLMRateLimitError; on any other 4xx these are
# LLMAccountError — about the account, not the request.
_ACCOUNT_ERROR_CODES = frozenset({"insufficient_quota", "billing_hard_limit_reached", "billing_not_active"})

# The project cache keep-alive (decisions/project_cache_keepalive.md): the 30-minute prefix lifetime of the GPT-5.6+
# models less `PING_LEAD_S` (five minutes) for the task's queue delay and the read's own time; the fold's schedule reads
# the lifetime back from this interval (`project_cache_schedule.cache_ttl_s`).
_RETENTION_30M_KEEPALIVE_S = 30 * 60 - PING_LEAD_S
# The smallest `max_output_tokens` the Responses API accepts (an integer of at least 16).
_MIN_OUTPUT_TOKENS = 16
# json_object mode requires the literal word "json" in the input: a leading developer item says it.
_JSON_OBJECT_FORMAT: Dict[str, Any] = {"format": {"type": "json_object"}}
_JSON_DEVELOPER_ITEM: Dict[str, Any] = {"role": "developer", "content": "Respond in JSON."}

# The native codec (NATIVE_PROJECT_HISTORY_RFC §3.3). The version changes whenever what the codec builds changes for
# the same inputs (the head's shape, the item encoding): a session opened by another version is another build.
OPENAI_NATIVE_CODEC = "openai.responses/1"
# What every native request asks of the provider: nothing kept server-side, and every reasoning item returned with its
# encrypted content, so the session replays from its own items alone.
_NATIVE_INCLUDE = ["reasoning.encrypted_content"]
_NATIVE_BREAKPOINT: Dict[str, Any] = {"mode": "explicit"}


# What OpenAI models read natively (EXTERNAL_FILES_RFC §4.3): the four image formats up to 5 MiB, a PDF up to 20 MiB.
# The PDF page cap: https://developers.openai.com/api/docs/guides/pdf-files documents no page limit (only 50 MB per
# file), so this takes the smallest documented value among the other providers (Claude's 100). A measured spike
# (U0-e) will replace it.
_OPENAI_NATIVE_FORMATS = tuple(
    NativeFormat(m, native_ceiling("image"), 1) for m in VISION_MIME_TYPES
) + (NativeFormat("application/pdf", native_ceiling("pdf"), 100),)


def _default_filename(mime: str) -> str:
    """A neutral name for a file part that carries none (the Responses API wants one for input_file)."""
    return "document.pdf" if mime == "application/pdf" else "document"


class OpenAIAdapter(LLMPort):
    """
    Adapter for OpenAI Responses API.
    Uses official openai SDK. No custom base_url (api.openai.com).
    """

    # ========================================================================
    # Tier-to-model mapping — GPT-6 family since 2026-10-03 (5.6 Luna/Terra/Sol before).
    # ECO:         gpt-6-luna   ($0.10/$0.50) — fetch_url A/B vs gpt-5.4-nano: 4:4, -56% cost
    # BALANCED:    gpt-6-luna   — Smart dry-run A/B vs gpt-5.6-luna 7:1 (-37%), search_web 6:2 (-40%),
    #                             maps geo suite on par, no fabrication
    # PERFORMANCE: gpt-6.1-sol  ($2/$10, cache read 0.05x)
    # ULTRA:       gpt-6-astra  ($10/$50) — top of the family; ULTRA saw no traffic in 14 days
    # TIER1:       gpt-6.1-terra ($1/$5, cache read 0.05x) — trial slot: half of Sol, ~1.5x faster, ≈ quality in a
    #                             2026-11-13 eval; selected only by an explicit tier1 override in a user's config
    # TIER2/3:     gpt-6-luna   (reserved slots, default to ECO)
    # gpt-6-luna reasons when `reasoning` is omitted, so a no-thinking caller gets effort "none"
    # (_THINKING_OFF_EFFORT) — the default-reasoning latency that kept gpt-5.6-luna off ECO.
    # Instant rollback without a redeploy: OPENAI_TIER_OVERRIDES / `make openai-rollback`.
    # Stand: scripts/validation/ab_agent_models.py; record: decisions/model_refresh_2026_10.md.
    # Verify model IDs at https://platform.openai.com/docs/models
    # ========================================================================
    MODEL_TIERS = {
        PerformanceTier.ECO:         "gpt-6-luna",
        PerformanceTier.BALANCED:    "gpt-6-luna",
        PerformanceTier.PERFORMANCE: "gpt-6.1-sol",
        PerformanceTier.ULTRA:       "gpt-6-astra",
        PerformanceTier.TIER1:       "gpt-6.1-terra",
        PerformanceTier.TIER2:       "gpt-6-luna",
        PerformanceTier.TIER3:       "gpt-6-luna",
    }

    # Models that do not support sampling parameters (temperature, top_p, etc.):
    # - gpt-5 family: confirmed via 400 error on temperature!=default (empirically verified)
    # - o1, o3 families: OpenAI reasoning models, documented restriction
    # Detected by model name prefix.
    # - gpt-6 family: 400 "Unsupported parameter: 'temperature'" (probed 2026-10-03)
    _REASONING_PREFIXES = ("gpt-5", "gpt-6", "o1", "o3")

    # Reasoning models whose minimum `reasoning.effort` is "medium": they 400 on
    # "low" ("Unsupported value: 'low' ... Supported: 'medium', 'high', 'xhigh'").
    # Pro-tier reasoning models (gpt-5.5-pro) floor at medium; the mini / nano / 5.4
    # models accept "low". Matched by name prefix; low is clamped up to medium.
    _MIN_MEDIUM_EFFORT_PREFIXES = ("gpt-5.5-pro",)
    # Models whose minimum is "low": gpt-6.1-sol 400s on "none" (probed 2026-10-03). A "none"
    # request is clamped up to "low".
    _MIN_LOW_EFFORT_PREFIXES = ("gpt-6.1-sol",)

    # Effort to send when the caller requests NO thinking, for models that reason when
    # `reasoning` is omitted. gpt-6-luna spends reasoning tokens by default (probed 2026-10-03);
    # gpt-5.6-luna's unrequested reasoning is what made it 2.3x slower than nano on the router.
    # Exact ids, not prefixes: each entry is a probed fact about one model.
    _THINKING_OFF_EFFORT = {"gpt-6-luna": "none"}

    # Efforts forwarded as-is. "minimal" is rejected by the whole gpt-6 family, so it is not here.
    _EFFORTS = ("none", "low", "medium", "high", "xhigh")

    # Models that DEPRECATED `prompt_cache_retention` (GPT-5.6 and later families). On these,
    # the 24h retention param is accepted-but-ignored (probed 2026-07-13 — no 400); retention is
    # 30m-only. Implicit caching stays automatic (no breakpoints), but OpenAI recommends setting
    # `prompt_cache_key` for reliable prefix matching. Extend when 5.7+ ships. See
    # decisions / GPT_5_6_MIGRATION_RFC.md §3.3.
    _DEPRECATED_RETENTION_PREFIXES = ("gpt-5.6", "gpt-6")

    # ========================================================================
    # Provider capability declaration
    # ========================================================================
    CAPABILITIES = ProviderCapabilities(
        native_tools=True,
        # Responses API automatically caches prompt prefixes ≥1024 tokens since late 2024.
        # Fully transparent — no cache_control markers required from caller.
        context_caching=True,
        vision=True,
        max_context_window=1047576,
        supports_system_prompt=True,
        supports_json_mode=True,
        native_grounding=True,  # {"type": "web_search"} with url_citation annotations
        native_codec=OPENAI_NATIVE_CODEC,
    )

    def __init__(self, api_key: str) -> None:
        self.client = AsyncOpenAI(
            api_key=api_key,
            timeout=300.0,
            max_retries=2,
        )
        logger.info("✅ [OpenAIAdapter] Initialized: base_url=api.openai.com, timeout=300s")
        # Rollback lever (no redeploy): OPENAI_TIER_OVERRIDES="balanced=gpt-5.6-luna,eco=gpt-5.4-nano"
        # remaps tiers live — `make openai-rollback`. Optional knob → os.getenv, not load_settings().
        overrides = self._parse_tier_overrides(os.getenv("OPENAI_TIER_OVERRIDES", ""))
        if overrides:
            self.MODEL_TIERS = {**self.MODEL_TIERS, **overrides}
            logger.warning("⚠️ [OpenAIAdapter] tier overrides active: %s",
                           {t.value: m for t, m in overrides.items()})

    @staticmethod
    def _parse_tier_overrides(raw: str) -> Dict["PerformanceTier", str]:
        """`tier=model,tier=model` → {PerformanceTier: model}. A malformed pair is logged and
        skipped — a typo in a rollback switch must not take the adapter down."""
        overrides: Dict[PerformanceTier, str] = {}
        for pair in filter(None, (p.strip() for p in raw.split(","))):
            tier, sep, model = pair.partition("=")
            try:
                if not sep or not model.strip():
                    raise ValueError(pair)
                overrides[PerformanceTier(tier.strip().lower())] = model.strip()
            except ValueError:
                logger.error("❌ [OpenAIAdapter] ignoring malformed OPENAI_TIER_OVERRIDES pair %r", pair)
        return overrides

    async def generate_content(self, request: LLMRequest) -> LLMResponse:
        """Generate content using OpenAI Responses API."""
        if request.native_session is not None:
            return await self._generate_native(request, request.native_session)
        model_name = request.model_name
        system_instruction = request.system_instruction
        messages = request.messages
        tools = request.tools
        response_mime_type = request.response_mime_type
        response_schema = request.response_schema
        cache_config = request.cache_config
        force_tool_use = request.force_tool_use
        use_grounding = request.use_grounding
        thinking = request.thinking

        # Strip PROMPT_CACHE_BOUNDARY marker — OpenAI doesn't use it. Capture the static
        # prefix (before the boundary) first: it is the stable cacheable head, used to derive
        # the GPT-5.6 `prompt_cache_key`. Falls back to the full instruction when unmarked.
        cache_key_seed = system_instruction
        if system_instruction and PROMPT_CACHE_BOUNDARY in system_instruction:
            cache_key_seed = system_instruction.split(PROMPT_CACHE_BOUNDARY, 1)[0]
            system_instruction = system_instruction.replace(PROMPT_CACHE_BOUNDARY, "\n")

        # Extract USER_TURN_SYSTEM_ANCHOR from the last user message if present.
        # For OpenAI, developer role has higher priority than user message content,
        # so we move the anchor there (higher attention weight).
        # Searches backwards through ALL messages, not just the last one. BaseAgent
        # prepends the anchor to the latest user message when the execution starts;
        # from delegation turn 2 onward the last message is a tool-result turn — role
        # "user", but its parts carry tool_response and no text. Looking only at
        # messages[-1] therefore found nothing on every turn after the first, leaving
        # the anchor buried mid-history in the weakest channel the API offers while
        # the developer item carried only the persona block. Confirmed against
        # production traffic 2026-08-15.
        extracted_anchor = None
        messages_for_conversion = messages
        # Read before the anchor moves: a project turn whose only turn-local part is the anchor is still laid out as one.
        turn_local_at = self._turn_local_message(messages)
        for idx in range(len(messages) - 1, -1, -1):
            message = messages[idx]
            if message.role != "user":
                continue
            found = False
            for i, part in enumerate(message.parts):
                if not (part.text and USER_TURN_SYSTEM_ANCHOR in part.text):
                    continue
                if part.turn_local and part.text == USER_TURN_SYSTEM_ANCHOR:
                    # A project turn sends the anchor as a turn-local part of its own: it moves whole.
                    extracted_anchor = USER_TURN_SYSTEM_ANCHOR
                    new_msg = message.model_copy(update={"parts": message.parts[:i] + message.parts[i + 1:]})
                    messages_for_conversion = messages[:idx] + [new_msg] + messages[idx + 1:]
                    found = True
                    break
                cleaned_text = part.text.replace(USER_TURN_SYSTEM_ANCHOR + "\n\n", "")
                extracted_anchor = USER_TURN_SYSTEM_ANCHOR
                new_part = MessagePart(
                    text=cleaned_text,
                    full_text=part.full_text,
                    file_data=part.file_data,
                    tool_call=part.tool_call,
                    tool_response=part.tool_response,
                    consolidation_text=part.consolidation_text,
                )
                new_parts = message.parts[:i] + [new_part] + message.parts[i+1:]
                new_msg = Message(role="user", parts=new_parts, raw_content=message.raw_content)
                messages_for_conversion = messages[:idx] + [new_msg] + messages[idx+1:]
                found = True
                break
            if found:
                break

        # Convert domain messages to Responses API input items. A project turn (turn-local parts after the owner's own
        # words) also marks explicit cache breakpoints, on models that take them and with caching on.
        input_items = await self._convert_input(
            messages_for_conversion,
            cache_breakpoints=bool(cache_config and cache_config.enabled and self._deprecates_retention(model_name)),
            turn_local_at=turn_local_at,
        )

        # Convert tools to Responses API format (internally-tagged, no nested function wrapper)
        api_tools = self._convert_tools(tools) if tools else []

        # Inject native web search tool when grounding is requested.
        # Responses API supports {"type": "web_search"} natively on all models.
        # Results include url_citation annotations with source URLs.
        # Reasoning effort handling lives below — when grounding is on without an
        # explicit thinking value, we still must enable reasoning at "low" so that
        # gpt-5.4 doesn't fall back to "none" (which disables agentic search:
        # iterative search, open_page, find_in_page).
        if use_grounding:
            api_tools = [{"type": "web_search"}] + api_tools

        # Build text format for JSON mode. Responses API uses text.format.
        #   grounding      → no format: "Web Search cannot be used with JSON mode" (400).
        #   dict schema    → json_schema (strict=False): the schema is sent to the model so it
        #                    populates every described field (json_object sends no schema, so
        #                    the model only follows the prompt and drops structure — e.g. empty
        #                    rich_content widgets). strict=False because our variant schemas
        #                    can't satisfy strict=True (it requires additionalProperties:false +
        #                    every field required). Coexists with function tools — verified:
        #                    the model emits a function_call on delegation turns and schema-
        #                    conforming JSON only on the final text turn.
        #   mime_type only → json_object (valid JSON, no schema). OpenAI requires the literal
        #                    word "json" in the input when json_object is active.
        text_format = self._text_format(response_schema, response_mime_type, use_grounding)
        if text_format == _JSON_OBJECT_FORMAT:
            input_items.insert(0, dict(_JSON_DEVELOPER_ITEM))

        # Build developer_message combining extracted anchor + personality anchor.
        # Both are high-priority overrides for OpenAI (developer role has higher
        # attention weight than system_instruction in 2026 models).
        developer_parts = []

        # Add extracted USER_TURN_SYSTEM_ANCHOR if present
        if extracted_anchor:
            developer_parts.append(extracted_anchor)

        # Persona reinforcement. Names the sections present in THIS user's assembled
        # prompt instead of restating one account's persona — the previous block
        # hardcoded "Ranevskaya-filtered" and similar, which is another user's
        # character when a second account runs through the same adapter.
        persona_anchor = build_persona_anchor(system_instruction)
        if persona_anchor:
            developer_parts.append(persona_anchor)

        # Inject combined developer_message if we have any parts
        if developer_parts:
            combined_developer = "\n\n".join(developer_parts)
            input_items.insert(0, {"role": "developer", "content": combined_developer})

        n_file_parts, file_chars = self._file_payload(input_items)
        if n_file_parts:
            logger.info(
                "memory.payload openai %s files=%s %.1fMB", model_name, n_file_parts, file_chars / (1024 * 1024),
                extra={"json_fields": payload_fields("openai", model_name, len(input_items), n_file_parts, file_chars)},
            )

        logger.info(
            "🔍 [OpenAIAdapter] Request: model=%s input_items=%s tools=%s json_mode=%s grounding=%s thinking=%s",
            model_name,
            len(input_items),
            len(api_tools),
            text_format is not None,
            use_grounding,
            thinking or "none",
        )

        # Build create kwargs
        create_kwargs: dict = dict(
            model=model_name,
            input=input_items,
            # Stored in the OpenAI dashboard for debugging, unless the caller forbids it (drive agents, §24.2).
            store=request.allow_provider_storage,
        )
        if system_instruction:
            create_kwargs["instructions"] = system_instruction
        if request.prefill_only:
            # The cache keep-alive: the answer is discarded, so the smallest output the API takes. The reasoning setting
            # stays the request's own (below), so the request differs from a real turn's only after the prefix.
            create_kwargs["max_output_tokens"] = _MIN_OUTPUT_TOKENS
        elif request.max_tokens:
            create_kwargs["max_output_tokens"] = request.max_tokens
        if api_tools:
            create_kwargs["tools"] = api_tools
            create_kwargs["tool_choice"] = "required" if force_tool_use else "auto"

        # Reasoning effort: map unified `thinking` parameter to OpenAI
        # `reasoning.effort`. Only reasoning models (gpt-5/o1/o3) accept it.
        # Precedence:
        #   1. Explicit `thinking` from caller (low/medium/high) — preferred.
        #   2. Grounding without explicit thinking → force "low" so agentic
        #      search stays enabled (gpt-5.4 default "none" disables it).
        # Combined case (thinking + grounding): the explicit thinking value wins.
        reasoning_config = self._reasoning_config(model_name, thinking, use_grounding)
        if reasoning_config:
            create_kwargs["reasoning"] = reasoning_config

        if text_format:
            create_kwargs["text"] = text_format
        if cache_config and cache_config.enabled:
            if self._deprecates_retention(model_name):
                # GPT-5.6+: `prompt_cache_retention` is deprecated (ignored, ttl 30m-only). Implicit
                # caching is automatic — no breakpoints. Set `prompt_cache_key` for the reliable
                # prefix matching OpenAI recommends on 5.6+. SDK 2.30 has no kwarg → send via extra_body.
                cache_key = self._prompt_cache_key(cache_key_seed)
                if cache_key:
                    create_kwargs.setdefault("extra_body", {})["prompt_cache_key"] = cache_key
            else:
                create_kwargs["prompt_cache_retention"] = "24h"

        response = await self._create(create_kwargs, request.timeout)
        return self._parse_response(response)

    def _text_format(self, response_schema: Any, response_mime_type: Optional[str],
                     use_grounding: bool) -> Optional[Dict[str, Any]]:
        """The `text` value for a request's output format, or None (see the comment at its call site)."""
        if use_grounding:
            return None
        if isinstance(response_schema, dict):
            return {"format": {
                "type": "json_schema",
                "name": "response",
                "schema": self._to_openai_json_schema(response_schema),
                "strict": False,
            }}
        if response_mime_type == "application/json":
            return {"format": {"type": "json_object"}}
        return None

    def _reasoning_config(self, model_name: str, thinking: Optional[str], use_grounding: bool) -> Optional[Dict[str, Any]]:
        """The `reasoning` value for a request, or None (not a reasoning model, or no effort to send)."""
        reasoning_effort: Optional[str] = None
        if self._is_reasoning_model(model_name):
            if thinking:
                reasoning_effort = thinking if thinking in self._EFFORTS else "medium"
            elif use_grounding:
                reasoning_effort = "low"
            else:
                reasoning_effort = self._THINKING_OFF_EFFORT.get(model_name)
        if reasoning_effort == "none" and any(
            model_name.startswith(p) for p in self._MIN_LOW_EFFORT_PREFIXES
        ):
            reasoning_effort = "low"
        # Capability gate: some reasoning models reject "low" (min "medium"). Clamp
        # instead of forwarding → avoids HTTP 400 (2026-07-13: gpt-5.5-pro + a "low"
        # thinking value or grounding-forced "low"). Covers both sources above.
        if reasoning_effort in ("none", "low") and any(
            model_name.startswith(p) for p in self._MIN_MEDIUM_EFFORT_PREFIXES
        ):
            reasoning_effort = "medium"
        if not reasoning_effort:
            return None
        reasoning_config: Dict[str, Any] = {"effort": reasoning_effort}
        # Gate reasoning.summary to the PERFORMANCE/ULTRA models for observability (bounds
        # extra tokens). Read from the tier map so it follows a tier flip.
        if model_name in (self.MODEL_TIERS[PerformanceTier.PERFORMANCE],
                          self.MODEL_TIERS[PerformanceTier.ULTRA]):
            reasoning_config["summary"] = "concise"
        return reasoning_config

    async def _create(self, create_kwargs: Dict[str, Any], request_timeout: Optional[int]) -> Any:
        """One `responses.create` call, mapping SDK errors to typed LLMError."""
        # Honor an explicit caller timeout at the SDK level via the per-request
        # `timeout` kwarg — otherwise the client's 300s ceiling fires first and
        # clamps the effective timeout, cutting off long reasoning generations
        # (e.g. DocPlanner ~360s) at 300s. The outer asyncio.wait_for bounds the
        # TOTAL wall-time (including any SDK retries) to the same value, so a
        # retry cannot push the call past the Cloud Task deadline.
        if request_timeout:
            create_kwargs["timeout"] = float(request_timeout)
        try:
            _coro = self.client.responses.create(**create_kwargs)
            response = await (
                asyncio.wait_for(_coro, timeout=request_timeout)
                if request_timeout else _coro
            )
        except asyncio.TimeoutError as e:
            raise LLMTimeoutError(f"request timeout after {request_timeout}s") from e
        except openai.APITimeoutError as e:
            # SDK-level timeout (default httpx 300s when request.timeout is None).
            raise LLMTimeoutError(str(e)) from e
        except openai.RateLimitError as e:
            raise LLMRateLimitError(str(e), http_status=429) from e
        except openai.APIConnectionError as e:
            raise LLMNetworkError(str(e)) from e
        except openai.APIStatusError as e:
            status = getattr(e, "status_code", None)
            if status == 503:
                raise LLMUnavailableError(str(e), http_status=503) from e
            if isinstance(status, int) and 500 <= status < 600:
                raise LLMServerError(str(e), http_status=status) from e
            # 4xx (non-429) → deterministic client error. Not a failover trigger;
            # surfaces immediately + alerts. An account-level code (billing limit,
            # quota) is LLMAccountError: not about the request (drive indexer: an outage).
            if isinstance(status, int) and 400 <= status < 500:
                if getattr(e, "code", None) in _ACCOUNT_ERROR_CODES:
                    raise LLMAccountError(str(e), http_status=status) from e
                raise LLMClientError(str(e), http_status=status) from e
            logger.error(
                "❌ [OpenAIAdapter] API error: model=%s status=%s error=%s",
                create_kwargs.get("model"), status, str(e),
                exc_info=True,
            )
            raise
        except Exception as e:
            logger.error(
                "❌ [OpenAIAdapter] Unexpected error: model=%s error=%s",
                create_kwargs.get("model"), str(e),
                exc_info=True,
            )
            raise
        return response

    def _is_reasoning_model(self, model_name: str) -> bool:
        """Return True for reasoning models (no sampling params; reasoning.effort applies)."""
        return any(model_name.startswith(p) for p in self._REASONING_PREFIXES)

    def _deprecates_retention(self, model_name: str) -> bool:
        """True for models (GPT-5.6+) where `prompt_cache_retention` is deprecated → use
        `prompt_cache_key` instead. See `_DEPRECATED_RETENTION_PREFIXES`."""
        return any(model_name.startswith(p) for p in self._DEPRECATED_RETENTION_PREFIXES)

    @staticmethod
    def _prompt_cache_key(seed: Optional[str]) -> Optional[str]:
        """Derive a stable `prompt_cache_key` from the static prompt prefix. Requests sharing the
        same cacheable head hash to the same key, which OpenAI uses to route them to a machine
        holding the cached prefix (better implicit-cache hit-rate on GPT-5.6+). None → no key."""
        if not seed:
            return None
        return "alek-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:48]

    @staticmethod
    def _to_openai_json_schema(schema: dict) -> dict:
        """Normalize a response schema for OpenAI's `text.format.json_schema`.

        Lowercases `type` values: some callers (RouterAgent) declare Gemini-native
        uppercase types ("OBJECT"/"STRING"), which OpenAI rejects ("'STRING' is not
        valid under any of the given schemas"). Every other keyword — `nullable`,
        `maxLength`, `enum`, nested objects/arrays, and bare `{"type": "object"}` —
        is accepted under strict=False and passes through unchanged.
        """
        def norm(node):
            if isinstance(node, dict):
                return {
                    k: (v.lower() if k == "type" and isinstance(v, str) else norm(v))
                    for k, v in node.items()
                }
            if isinstance(node, list):
                return [norm(item) for item in node]
            return node

        return norm(schema)

    def supports_caching(self) -> bool:
        return False

    def cache_keepalive_s(self, model_name: str, lifetime: CacheLifetime) -> Optional[int]:
        """GPT-5.6+ keeps a prefix 30 minutes and a read extends it (probed 2026-12-03 on gpt-6.1-sol: a prefix read
        at 25, 50 and 75 minutes was still read whole at 75; https://developers.openai.com/api/docs/guides/prompt-caching,
        "Cache lifetime"): a keep-alive 25 minutes after the last request. Older models are sent the 24-hour retention:
        none."""
        return _RETENTION_30M_KEEPALIVE_S if self._deprecates_retention(model_name) else None

    def get_capabilities(self) -> ProviderCapabilities:
        return self.CAPABILITIES

    def native_formats(self, model_name: str) -> Tuple[NativeFormat, ...]:
        """Images and PDF for the GPT models; nothing for any other name."""
        return _OPENAI_NATIVE_FORMATS if model_name.startswith("gpt-") else ()

    def get_model_for_tier(self, tier: PerformanceTier) -> str:
        if tier not in self.MODEL_TIERS:
            raise ValueError(
                f"Unsupported tier '{tier}' for OpenAI. "
                f"Supported: {list(self.MODEL_TIERS.keys())}"
            )
        return self.MODEL_TIERS[tier]

    async def upload_file(self, path: str, mime_type: str) -> MessagePart:
        """
        Upload file for OpenAI by encoding to base64.
        OpenAI vision accepts base64-encoded images in message content.
        """
        import base64
        import asyncio

        def read_and_encode():
            with open(path, "rb") as f:
                return base64.standard_b64encode(f.read()).decode("utf-8")

        base64_data = await asyncio.to_thread(read_and_encode)
        logger.info(f"📎 [OpenAIAdapter] Encoded file to base64: {mime_type}, {len(base64_data)} chars")

        return MessagePart(file_data={
            "base64": base64_data,
            "mime_type": mime_type
        })

    # ------------------------------------------------------------------
    # Input conversion (domain Messages → Responses API input items)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Native sessions (NATIVE_PROJECT_HISTORY_RFC §3.1-§3.3)
    # ------------------------------------------------------------------

    def open_native_session(self, request: LLMRequest) -> NativeSession:
        """The head of a native session: `instructions` (the system prompt, its boundary marker turned into a line
        break), the leading developer items (the persona anchor of that prompt; "Respond in JSON." in json_object
        mode), the tools and tool choice, the reasoning setting, the output format and the cache routing, exactly as
        `generate_content` builds them for an ordinary request. Grounding is refused: web search answers are not part
        of a stored session."""
        if request.use_grounding:
            raise ValueError("a native OpenAI session takes no grounding")
        model_name = request.model_name
        system_instruction = request.system_instruction
        cache_key_seed = system_instruction
        if system_instruction and PROMPT_CACHE_BOUNDARY in system_instruction:
            cache_key_seed = system_instruction.split(PROMPT_CACHE_BOUNDARY, 1)[0]
            system_instruction = system_instruction.replace(PROMPT_CACHE_BOUNDARY, "\n")
        params: Dict[str, Any] = {"model": model_name}
        if system_instruction:
            params["instructions"] = system_instruction
        tools = self._convert_tools(request.tools) if request.tools else []
        if tools:
            params["tools"] = tools
            params["tool_choice"] = "required" if request.force_tool_use else "auto"
        reasoning = self._reasoning_config(model_name, request.thinking, use_grounding=False)
        if reasoning:
            params["reasoning"] = reasoning
        text_format = self._text_format(request.response_schema, request.response_mime_type, use_grounding=False)
        if text_format:
            params["text"] = text_format
        if self._deprecates_retention(model_name):
            cache_key = self._prompt_cache_key(cache_key_seed)
            if cache_key:
                params["extra_body"] = {"prompt_cache_key": cache_key}
        else:
            params["prompt_cache_retention"] = "24h"
        lead: List[Dict[str, Any]] = []
        persona_anchor = build_persona_anchor(system_instruction)
        if persona_anchor:
            lead.append({"role": "developer", "content": persona_anchor})
        if text_format == _JSON_OBJECT_FORMAT:
            lead.append(dict(_JSON_DEVELOPER_ITEM))
        digest_source = {"codec": OPENAI_NATIVE_CODEC, "tools": tools, "format": text_format}
        return NativeSession(
            codec=OPENAI_NATIVE_CODEC,
            head={"params": params, "lead": lead},
            build_digest=hashlib.sha256(
                json.dumps(digest_source, sort_keys=True, ensure_ascii=False).encode("utf-8")
            ).hexdigest(),
        )

    async def _generate_native(self, request: LLMRequest, session: NativeSession) -> LLMResponse:
        """A native request: the head's leading items, the stored items, then `request.messages` encoded once.

        Sent with `store=false` and the reasoning items' encrypted content included, so every reasoning item replays
        from the session itself. Breakpoints are placed here, on copies: the last text block of the last two user
        items and, when the request ends in a tool result (a request inside a tool loop, or its keep-alive), the last
        text block of that `function_call_output`; a request-local message's items are skipped. The answer's
        `native_items` are the encoded new items (no markers) and every output item, as the provider returned it."""
        if session.codec != OPENAI_NATIVE_CODEC:
            raise ValueError(f"OpenAIAdapter cannot send a {session.codec} session")
        create_kwargs: Dict[str, Any] = copy.deepcopy(session.head["params"])
        if request.model_name != create_kwargs["model"]:
            raise ValueError(
                f"a native session runs on its head's model {create_kwargs['model']}, not {request.model_name}"
            )
        new_items, local = self._encode_native(request.messages)
        stored = len(session.items)
        marked = self._native_breakpoints([*session.items, *new_items], skip={stored + i for i in local})
        create_kwargs["input"] = [*copy.deepcopy(session.head["lead"]), *marked]
        create_kwargs["store"] = False
        create_kwargs["include"] = list(_NATIVE_INCLUDE)
        if request.prefill_only:
            create_kwargs["max_output_tokens"] = _MIN_OUTPUT_TOKENS
        elif request.max_tokens:
            create_kwargs["max_output_tokens"] = request.max_tokens
        logger.info(
            "🔍 [OpenAIAdapter] event=native_request model=%s stored_items=%s new_items=%s",
            create_kwargs["model"], stored, len(new_items),
        )
        response = await self._create(create_kwargs, request.timeout)
        llm_response = self._parse_response(response)
        output = [item.model_dump(mode="json", exclude_none=True) for item in response.output]
        return llm_response.model_copy(update={"native_items": [*new_items, *output]})

    def _encode_native(self, messages: List[Message]) -> Tuple[List[Dict[str, Any]], Set[int]]:
        """This call's new domain messages as Responses API input items, with no marker, and the indices of the items
        of request-local messages. A tool result is a `function_call_output` by the provider's own call id (never
        searched), its `output` always a list of content blocks (a string cannot carry a breakpoint), a file the tool
        returned nested in it; the message's text and other files are one `user` item with list content after its
        tool results. Only user messages: a model output enters a session only as the provider returned it."""
        items: List[Dict[str, Any]] = []
        local: Set[int] = set()
        for msg in messages:
            if msg.role != "user":
                raise ValueError(f"a native request's new messages are user messages, not {msg.role}")
            start = len(items)
            blocks: List[Dict[str, Any]] = []
            last_output: Optional[List[Dict[str, Any]]] = None
            for part in msg.parts:
                if part.text:
                    blocks.append({"type": "input_text", "text": part.text})
                    last_output = None
                elif part.tool_call:
                    raise ValueError("a native request's new messages carry no tool call")
                elif part.tool_response:
                    call_id = part.tool_response.get("tool_use_id")
                    if not call_id:
                        raise ValueError(f"tool result '{part.tool_response.get('name')}' has no call id")
                    last_output = [{"type": "input_text", "text": str(part.tool_response.get("response", ""))}]
                    items.append({"type": "function_call_output", "call_id": call_id, "output": last_output})
                elif part.file_data:
                    if "ref" in part.file_data:
                        continue
                    block = self._file_input_part(part.file_data)
                    if last_output is not None:
                        last_output.append(block)
                    else:
                        blocks.append(block)
            if blocks:
                items.append({"role": "user", "content": blocks})
            if len(items) == start:
                raise ValueError("a native request's new message has no content")
            if msg.request_local:
                local.update(range(start, len(items)))
        return items, local

    @classmethod
    def _native_breakpoints(cls, items: List[Dict[str, Any]], skip: Set[int]) -> List[Dict[str, Any]]:
        """`items` with `_NATIVE_BREAKPOINT` on the last text block of the last two user items not in `skip`, and on
        the last text block of the final item when it is a `function_call_output` not in `skip`. The marked items and
        their blocks are copies; the stored dicts are never touched."""
        marked = list(items)
        targets = [i for i, item in enumerate(marked) if item.get("role") == "user" and i not in skip][-2:]
        last = len(marked) - 1
        if marked and last not in skip and marked[last].get("type") == "function_call_output":
            targets.append(last)
        for i in targets:
            key = "content" if marked[i].get("role") == "user" else "output"
            blocks = marked[i].get(key)
            if not isinstance(blocks, list):
                continue
            copied = [dict(block) for block in blocks]
            cls._mark_breakpoint(copied)
            marked[i] = {**marked[i], key: copied}
        return marked

    @staticmethod
    def _turn_local_message(messages: List[Message]) -> Optional[int]:
        """The index of the latest user message whose own words are followed by turn-local parts (a project turn), or
        None. A tool-result message never counts."""
        return max((i for i, m in enumerate(messages) if m.role == "user" and own_words_end(m) is not None
                    and not any(p.tool_call or p.tool_response for p in m.parts)), default=None)

    async def _convert_input(self, messages: List[Message], cache_breakpoints: bool = False,
                             turn_local_at: Optional[int] = None) -> List[dict]:
        """
        Convert domain Message objects to Responses API input format.

        A request with a message at `turn_local_at` (a project turn whose user message ends in turn-local parts,
        PROJECT_CHANNELS_RFC §5.3; read by the caller before the anchor part moved out) is laid out for the cache: every user item carries list content (one form in every request of the project, so
        the history's bytes do not change from turn to turn), the owner's own words are one item and the turn-local
        parts a separate `user` item after it, and with `cache_breakpoints` the own words and the previous user text
        item each carry `prompt_cache_breakpoint` on their last text block. The next turn re-sends the own words from
        storage as its previous user item, with a breakpoint at the same position: OpenAI looks a cached prefix up
        only at a breakpoint of the request itself. Any other request is converted as before.

        Responses API input is a list of items:
        - User messages:   {"role": "user", "content": "..."}
        - Model messages:  {"role": "assistant", "content": "..."}
        - Function calls:  {"type": "function_call", "call_id": "...", "name": "...", "arguments": "..."}
        - Function results: {"type": "function_call_output", "call_id": "...", "output": "..."}

        System instruction is NOT included — it goes into the separate `instructions` parameter.
        """
        items: List[dict] = []
        marked = turn_local_at
        user_text_items: Dict[int, int] = {}   # message index -> its user content item (marked requests only)

        for idx, msg in enumerate(messages):
            role = "assistant" if msg.role == "model" else msg.role

            if idx == marked:
                own_end = own_words_end(msg) or len(msg.parts)   # the anchor alone was turn-local: all own words
                own = self._user_content_blocks(msg.parts[:own_end])
                local = self._user_content_blocks(msg.parts[own_end:])
                if own:
                    if cache_breakpoints:
                        self._mark_breakpoint(own)
                    items.append({"role": role, "content": own})
                if local:
                    single = len(local) == 1 and local[0].get("type") == "input_text"
                    items.append({"role": role, "content": local[0]["text"] if single else local})
                continue

            # Model messages with raw_content: pass output items through directly
            if msg.role == "model" and msg.raw_content is not None:
                raw = msg.raw_content
                # Responses API format: list of output items
                if isinstance(raw, list):
                    items.extend(raw)
                    continue
                # Pre-migration Chat Completions format: ChatCompletionMessage object
                if hasattr(raw, "tool_calls") and raw.tool_calls:
                    if raw.content:
                        items.append({"role": "assistant", "content": raw.content})
                    for tc in raw.tool_calls:
                        items.append({
                            "type": "function_call",
                            "call_id": tc.id,
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        })
                    continue
                if hasattr(raw, "content") and raw.content:
                    items.append({"role": "assistant", "content": raw.content})
                    continue

            content_parts: List[Any] = []
            function_calls: List[dict] = []
            used_call_ids: Set[str] = set()

            for part in msg.parts:
                if part.text:
                    content_parts.append({"type": "input_text", "text": part.text})
                elif part.tool_call:
                    function_calls.append({
                        "type": "function_call",
                        "call_id": part.tool_call.thought_signature or f"call_{len(function_calls)}",
                        "name": part.tool_call.name,
                        "arguments": json.dumps(part.tool_call.args),
                    })
                elif part.tool_response:
                    # Function call output — find call_id from preceding function_call
                    tool_name = part.tool_response.get("name", "")
                    call_id = self._find_call_id(messages, tool_name, idx, used_call_ids)
                    used_call_ids.add(call_id)
                    items.append({
                        "type": "function_call_output",
                        "call_id": call_id,
                        "output": str(part.tool_response.get("response", "")),
                    })
                elif part.file_data:
                    if "ref" in part.file_data:
                        logger.debug(f"[OpenAIAdapter] file ref '{part.file_data['ref']}' (no binary content)")
                        continue
                    content_parts.append(self._file_input_part(part.file_data))

            # Build item
            if content_parts:
                if marked is not None and role == "user":
                    # A marked request: list content for every user item (docstring).
                    if not any(p.tool_response for p in msg.parts):
                        user_text_items[idx] = len(items)
                    items.append({"role": role, "content": content_parts})
                # Single text part → plain string content
                elif len(content_parts) == 1 and content_parts[0].get("type") == "input_text":
                    items.append({"role": role, "content": content_parts[0]["text"]})
                else:
                    items.append({"role": role, "content": content_parts})
            if function_calls:
                items.extend(function_calls)

        if marked is not None and cache_breakpoints:
            previous = max((i for i in user_text_items if i < marked), default=None)
            if previous is not None:
                self._mark_breakpoint(items[user_text_items[previous]]["content"])
        return items

    def _user_content_blocks(self, parts: List[MessagePart]) -> List[dict]:
        """The content blocks of a user message's text and file parts (a `ref` file part is a label only)."""
        blocks: List[dict] = []
        for part in parts:
            if part.text:
                blocks.append({"type": "input_text", "text": part.text})
            elif part.file_data and "ref" not in part.file_data:
                blocks.append(self._file_input_part(part.file_data))
        return blocks

    @staticmethod
    def _mark_breakpoint(blocks: List[dict]) -> None:
        """An explicit cache breakpoint on the last text block of `blocks` (GPT-5.6+ explicit prompt caching: OpenAI
        writes the prefix up to it and looks a cached prefix up there on a later request)."""
        for block in reversed(blocks):
            if block.get("type") == "input_text":
                block["prompt_cache_breakpoint"] = {"mode": "explicit"}
                return

    def _find_call_id(
        self,
        messages: List[Message],
        tool_name: str,
        current_idx: int,
        used_ids: Set[str],
    ) -> str:
        """Find the call_id for a function call by name from preceding model messages.

        Tracks used_ids to handle multiple calls to the same function in one turn.
        """
        for i in range(current_idx - 1, -1, -1):
            prev = messages[i]
            if prev.role != "model":
                continue

            if prev.raw_content is not None:
                raw = prev.raw_content
                # Responses API format: list of output items
                if isinstance(raw, list):
                    for item in raw:
                        if getattr(item, "type", None) == "function_call" and getattr(item, "name", "") == tool_name:
                            cid = item.call_id
                            if cid not in used_ids:
                                return cid
                # Pre-migration Chat Completions format
                elif hasattr(raw, "tool_calls") and raw.tool_calls:
                    for tc in raw.tool_calls:
                        if tc.function.name == tool_name and tc.id not in used_ids:
                            return tc.id

            # thought_signature stored in parts
            for part in prev.parts:
                if part.tool_call and part.tool_call.name == tool_name and part.tool_call.thought_signature:
                    sig = part.tool_call.thought_signature
                    if sig not in used_ids:
                        return sig

        raise ValueError(f"[OpenAIAdapter] call_id not found for function '{tool_name}'")

    @staticmethod
    def _file_payload(input_items: List[dict]) -> Tuple[int, int]:
        """(number of file parts, total characters of their base64 data URLs) in a built request."""
        count = chars = 0
        for item in input_items:
            content = item.get("content") if isinstance(item, dict) else None
            if not isinstance(content, list):
                continue
            for part in content:
                if not isinstance(part, dict):
                    continue
                url = part.get("image_url") if part.get("type") == "input_image" else part.get("file_data")
                if isinstance(url, str) and part.get("type") in ("input_image", "input_file"):
                    count += 1
                    chars += len(url)
        return count, chars

    @staticmethod
    def _file_input_part(file_data: dict) -> dict:
        """One file part, inline: an image as `input_image`, any other file as `input_file` with a filename and a
        base64 data URL (USER_DRIVE_INDEXING_RFC §24.2: no Files API upload, which was never deleted). A part that
        cannot be built raises LLMClientError: a request silently missing its file answers about nothing."""
        mime = file_data.get("mime_type", "application/octet-stream")
        b64 = file_data.get("base64")
        if not b64 and "path" in file_data:
            try:
                with open(file_data["path"], "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("utf-8")
            except OSError as e:
                logger.error(f"[OpenAIAdapter] Cannot read file part ({mime}): {e}")
                raise LLMClientError(f"file part unreadable ({mime})") from e
        if not b64:
            logger.error(f"[OpenAIAdapter] File part without content: keys={sorted(file_data)}")
            raise LLMClientError(f"file part without content ({mime})")
        if mime.startswith("image/"):
            return {"type": "input_image", "image_url": f"data:{mime};base64,{b64}", "detail": "auto"}
        name = file_data.get("name") or (os.path.basename(file_data["path"]) if "path" in file_data else "")
        return {"type": "input_file", "filename": name or _default_filename(mime),
                "file_data": f"data:{mime};base64,{b64}"}

    def _convert_tools(self, tools: List[Any]) -> List[dict]:
        """Convert domain tool definitions to Responses API format.

        Responses API uses internally-tagged format (no nested function wrapper):
        {"type": "function", "name": "...", "parameters": {...}, "strict": False}

        `strict` is always sent as False. Omitted, the Responses API defaults it to True and
        rewrites the schema (every property required, additionalProperties:false — probed
        2026-10-09). delegate_to_specialist's `context` is one object shared by ~15 intents,
        so strict grammar forces every intent's field on every call, and a key the prompt asks
        for but the schema lacks becomes a masked token: the model emitted whitespace up to
        max_output_tokens (64k, ~13 min). See decisions/delegate_tool_contract_and_strict.md.
        """
        api_tools = []
        for tool in tools:
            if isinstance(tool, dict):
                api_tools.append({
                    "type": "function",
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": tool.get("parameters", {
                        "type": "object",
                        "properties": {},
                    }),
                    "strict": False,
                })
        return api_tools

    # Responses API: status="incomplete" + incomplete_details.reason says why output stopped.
    _INCOMPLETE_REASONS = {
        "max_output_tokens": FinishReason.MAX_TOKENS,
        "content_filter": FinishReason.SAFETY,
    }

    @classmethod
    def _map_finish_reason(cls, response) -> Optional[FinishReason]:
        """Normalize why generation stopped, so a truncated reply is not reported as empty."""
        status = getattr(response, "status", None)
        if status == "completed":
            return FinishReason.STOP
        if status != "incomplete":
            return None
        details = getattr(response, "incomplete_details", None)
        reason = getattr(details, "reason", None)
        logger.warning(
            "⚠️ [OpenAIAdapter] Incomplete response: model=%s reason=%s",
            getattr(response, "model", "?"),
            reason,
        )
        return cls._INCOMPLETE_REASONS.get(reason, FinishReason.OTHER)

    def _parse_response(self, response) -> LLMResponse:
        """Parse Responses API response into domain LLMResponse.

        Response structure:
        - response.output: list of output items (message, function_call, web_search_call)
        - response.output_text: helper for concatenated text content
        - response.usage: token usage
        - output_text items may contain annotations (url_citation from web search)
        """
        text = response.output_text or ""

        # Log web search queries for debugging
        for item in response.output:
            item_type = getattr(item, "type", None)
            if item_type == "web_search_call":
                action = getattr(item, "action", None)
                if action:
                    action_type = getattr(action, "type", "")
                    queries = getattr(action, "queries", None)
                    if queries:
                        for q in queries:
                            logger.info(f"🔍 [OpenAIAdapter] web_search [{action_type}]: {q}")
                    elif action_type == "open_page":
                        url = getattr(action, "url", "")
                        logger.info(f"🔍 [OpenAIAdapter] web_search [open_page]: {url}")

        # Extract url_citation annotations from output items.
        # Append as a sources block so downstream agents receive URLs.
        annotations = []
        for item in response.output:
            item_type = getattr(item, "type", None)
            if item_type == "message":
                for content_block in getattr(item, "content", []):
                    block_type = getattr(content_block, "type", None)
                    if block_type == "output_text":
                        for ann in getattr(content_block, "annotations", []) or []:
                            if getattr(ann, "type", None) == "url_citation":
                                title = getattr(ann, "title", "") or ""
                                url = getattr(ann, "url", "") or ""
                                if url:
                                    annotations.append(f"- [{title}]({url})" if title else f"- {url}")

        if annotations:
            # Deduplicate while preserving order
            seen = set()
            unique = []
            for a in annotations:
                if a not in seen:
                    seen.add(a)
                    unique.append(a)
            text += "\n\n*Sources:*\n" + "\n".join(unique)

        # Extract function calls from output items
        tool_calls = []
        for item in response.output:
            item_type = getattr(item, "type", None)
            if item_type == "function_call":
                name = getattr(item, "name", "")
                arguments = getattr(item, "arguments", "")
                call_id = getattr(item, "call_id", "")
                try:
                    args = json.loads(arguments) if arguments else {}
                except json.JSONDecodeError:
                    # Truncated JSON — almost always max_tokens hit mid-arguments.
                    # Surface this as structured error so callers can distinguish
                    # "API truncated" from "model passed empty args".
                    logger.warning(
                        f"[OpenAIAdapter] Truncated tool args for {name} "
                        f"(len={len(arguments)}): {arguments[:200]}..."
                    )
                    args = {
                        "_parse_error": "truncated_json",
                        "_raw_prefix": arguments[:500],
                    }
                tool_calls.append(ToolCall(
                    name=name,
                    args=args,
                    thought_signature=call_id,
                ))

        # Usage metadata
        # OpenAI: input_tokens is the total and INCLUDES both cached_tokens and
        # cache_write_tokens (live probe 2026-10-13: input 7017 = 3 + 7014 written).
        # Subtract both so the three legs never overlap, as Anthropic reports them:
        # calculate_cost bills prompt at 1x, reads and writes at their own multipliers.
        # Subtracting only `cached` billed every written token at 1x + 1.25x.
        usage_metadata = None
        if response.usage:
            cached = 0
            cache_write = 0
            itd = getattr(response.usage, "input_tokens_details", None)
            if itd:
                cached = getattr(itd, "cached_tokens", 0) or 0
                # cache_write_tokens sits in input_tokens_details next to cached_tokens, NOT in
                # output_tokens_details. It only became a declared field in openai SDK 2.45.0;
                # on older pins it still arrives because InputTokensDetails allows extra fields.
                cache_write = getattr(itd, "cache_write_tokens", 0) or 0
            total_input = getattr(response.usage, "input_tokens", 0) or 0
            if cached + cache_write > total_input:
                # Never seen in production (30 days, 2026-10-13), but a third-party usage
                # object in decisions/openai_cache_write_tokens_location.md has it. Reads and
                # writes then overlap and calculate_cost over-bills the overlap; say so.
                logger.warning(
                    "⚠️ [OpenAIAdapter] cache legs overlap: input=%s cached=%s cache_write=%s — cost over-reported",
                    total_input, cached, cache_write,
                )
            usage_metadata = UsageMetadata(
                prompt_tokens=max(total_input - cached - cache_write, 0),
                completion_tokens=getattr(response.usage, "output_tokens", 0) or 0,
                total_tokens=total_input + (getattr(response.usage, "output_tokens", 0) or 0),
                cache_read_tokens=cached,
                cache_creation_tokens=cache_write,
            )

        if not text and not tool_calls:
            logger.warning(
                "⚠️ [OpenAIAdapter] Empty response: model=%s output_items=%s",
                getattr(response, "model", "?"),
                len(response.output),
            )

        logger.info(
            "🔍 [OpenAIAdapter] Response: text_len=%s tool_calls=%s tokens=%s",
            len(text),
            len(tool_calls),
            usage_metadata.total_tokens if usage_metadata else 0,
        )

        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            finish_reason=self._map_finish_reason(response),
            raw_content=response.output,  # Store output items for multi-turn
            usage_metadata=usage_metadata,
        )
