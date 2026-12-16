import asyncio
import base64
from typing import List, Any, Optional, Tuple, cast
from google import genai
from google.genai import types, errors as genai_errors
from ..utils.genai_sdk_compat import GENAI_API_VERSION, NETWORK_ERRORS, TIMEOUT_ERRORS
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
from ..domain.llm import FinishReason, USER_TURN_SYSTEM_ANCHOR
from ..domain.system_fingerprint import wrap_system
from ..domain.user import PerformanceTier
from ..domain.drive_image_mime import VISION_MIME_TYPES
from ..domain.document_limits import native_ceiling
from ..domain.native_format import NativeFormat
from ..domain.exceptions import (
    LLMClientError,
    LLMNetworkError,
    LLMRateLimitError,
    LLMServerError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from ..utils.logger import logger

# Gemini finish reasons → domain. Every blocking reason is mapped: a block returns zero
# parts, which is indistinguishable from a stall unless the reason survives translation.
# Unlisted values become OTHER — the raw value is still logged at the call site.
_FINISH_REASONS = {
    "STOP": FinishReason.STOP,
    "MAX_TOKENS": FinishReason.MAX_TOKENS,
    "SAFETY": FinishReason.SAFETY,
    "IMAGE_SAFETY": FinishReason.SAFETY,
    "PROHIBITED_CONTENT": FinishReason.SAFETY,
    "IMAGE_PROHIBITED_CONTENT": FinishReason.SAFETY,
    "BLOCKLIST": FinishReason.SAFETY,
    "SPII": FinishReason.SAFETY,
    "RECITATION": FinishReason.RECITATION,
    "IMAGE_RECITATION": FinishReason.RECITATION,
}


def _map_finish_reason(raw) -> Optional[FinishReason]:
    if raw is None:
        return None
    return _FINISH_REASONS.get(getattr(raw, "name", None) or str(raw), FinishReason.OTHER)


# What Gemini reads natively (EXTERNAL_FILES_RFC §4.3): the four image formats up to 5 MiB, a PDF up to 20 MiB. Pages per
# https://aistudio.google.com/docs/document-processing ("Gemini supports PDF files up to 50MB or 1000 pages"). A
# measured spike (U0-e) will replace it.
_GEMINI_NATIVE_FORMATS = tuple(
    NativeFormat(m, native_ceiling("image"), 1) for m in VISION_MIME_TYPES
) + (NativeFormat("application/pdf", native_ceiling("pdf"), 1000),)


class GeminiAdapter(LLMPort):
    """
    Adapter for Google Gemini API.
    Implements the LLMPort port.
    """

    # ========================================================================
    # NEW Provider Refactor Session 6: Tier-to-model mapping
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Decouple agent performance tier from concrete model names
    # ========================================================================
    MODEL_TIERS = {
        # ECO is PINNED to an explicit generation, not the `-latest` alias. The router
        # runs here, and a router is the one place where a silent model swap is worst:
        # its triage calibration (ROUTER_COGNITIVE_PROCESS, retuned 2026-07-14 against
        # over-escalation) is tuned to a specific model's judgement, and an alias moving
        # under it would change task_complexity — hence Smart's tier and cost — with no
        # deploy and no signal. Bump deliberately, re-running
        # scripts/validation/ab_router_gemini_vs_openai.py. Price must be added to
        # billing.py at the same time: calculate_cost returns 0.0 for an unknown id.
        PerformanceTier.ECO:         "gemini-3.5-flash-lite",
        # Pinned like ECO (2026-10-03): the alias moved 3.6 → 3.8-flash on 2026-09-02 with no
        # decision behind it. gemini-3.8-flash is on a promo until 2026-12-31 (billing holds $1.50/$7.50).
        PerformanceTier.BALANCED:    "gemini-3.8-flash",
        PerformanceTier.PERFORMANCE: "gemini-pro-latest",
        PerformanceTier.ULTRA:       "gemini-pro-latest",   # no Gemini Ultra available yet
        PerformanceTier.TIER1:       "gemini-flash-lite-latest",
        PerformanceTier.TIER2:       "gemini-flash-lite-latest",
        PerformanceTier.TIER3:       "gemini-flash-lite-latest",
    }

    # ========================================================================
    # NEW Provider Refactor Session 6: Provider capability declaration
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Feature gating and runtime validation
    # ========================================================================
    CAPABILITIES = ProviderCapabilities(
        native_tools=True,
        context_caching=False,
        vision=True,
        max_context_window=1000000,
        native_grounding=True,
        supports_reasoning=True,
    )

    def __init__(self, api_key: str):
        # SDK 3.x defaults the Developer API to v1; staying on v1beta is deliberate, a v1 move is a separate decision.
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version=GENAI_API_VERSION))

    async def generate_content(self, request: LLMRequest) -> LLMResponse:
        model_name = request.model_name
        system_instruction = request.system_instruction
        messages = request.messages
        tools = request.tools
        response_mime_type = request.response_mime_type
        response_schema = request.response_schema
        cache_config = request.cache_config
        automatic_function_calling = request.automatic_function_calling
        force_tool_use = request.force_tool_use
        max_tokens = request.max_tokens
        disable_safety = request.disable_safety
        use_grounding = request.use_grounding
        use_code_execution = request.use_code_execution
        thinking = request.thinking
        request_timeout = request.timeout

        # Gemini does not support prompt caching — strip the boundary marker transparently.
        # The marker is an HTML comment injected by PromptAssemblyService for Claude caching;
        # leaving it in a Groovy-DSL system instruction breaks constrained JSON generation.
        if system_instruction and PROMPT_CACHE_BOUNDARY in system_instruction:
            system_instruction = system_instruction.replace(PROMPT_CACHE_BOUNDARY, "").strip()

        # ====================================================================
        # MODIFIED Provider Refactor Session 6: Fail-fast unsupported feature validation
        # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
        # Purpose: Clear error messages for unsupported capabilities
        # ====================================================================
        if cache_config and cache_config.enabled:
            raise ValueError(
                "Gemini does not support prompt caching. "
                "Use a provider with prompt_caching capability (e.g., Claude)."
            )
        # Convert agnostic messages to Gemini-specific contents
        messages = self._key_turn_anchor(messages, request.turn_key)
        contents = await self._convert_messages(messages)

        if tools:
            tools = self._convert_tools_to_sdk_format(tools)
        
        # Determine automatic function calling mode
        afc_enabled = False
        if automatic_function_calling and automatic_function_calling.enabled:
            afc_enabled = True

        # Native Google Search grounding — injected as a special tool when requested.
        # Gemini handles it transparently: model decides when to search, results are
        # embedded in the response text. Cannot be combined with force_tool_use.
        if use_grounding:
            google_search = types.Tool(google_search=types.GoogleSearch())
            tools = [google_search] + (tools or [])

        # Sandboxed Python code execution — Gemini-native, injected transparently.
        # Other providers set use_code_execution=False (ignored at LLMRequest level).
        if use_code_execution:
            code_exec = types.Tool(code_execution=types.ToolCodeExecution())
            tools = [code_exec] + (tools or [])

        tool_config = None
        if force_tool_use and tools:
            tool_config = types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(mode="ANY")
            )

        safety_threshold = "BLOCK_NONE" if disable_safety else "BLOCK_ONLY_HIGH"
        safety_settings = [
            types.SafetySetting(category="HARM_CATEGORY_HARASSMENT", threshold=safety_threshold),
            types.SafetySetting(category="HARM_CATEGORY_HATE_SPEECH", threshold=safety_threshold),
            types.SafetySetting(category="HARM_CATEGORY_SEXUALLY_EXPLICIT", threshold=safety_threshold),
            types.SafetySetting(category="HARM_CATEGORY_DANGEROUS_CONTENT", threshold=safety_threshold),
            types.SafetySetting(category="HARM_CATEGORY_CIVIC_INTEGRITY", threshold=safety_threshold),
        ]

        # Gemini accepts schemas in two shapes: dict-form via response_json_schema (standard
        # JSON Schema, lowercase types) and typed/class-form via response_schema (Gemini-native
        # uppercase types). Route dict → response_json_schema; typed → response_schema.
        # The split is forced by API behavior: passing a plain dict to response_schema returns
        # empty responses; passing a typed schema to response_json_schema is rejected.
        use_json_schema = response_schema is not None and isinstance(response_schema, dict)
        # temperature / top_p / top_k are deprecated by Google (no effect since Gemini 3.6 Flash,
        # hard 400 INVALID_ARGUMENT announced), so none is sent. Determinism comes from
        # response_schema + thinking_level.
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            max_output_tokens=max_tokens,
            tools=tools,
            tool_config=tool_config,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=not afc_enabled),
            response_mime_type=response_mime_type,
            response_json_schema=self._to_json_schema(response_schema) if use_json_schema else None,
            response_schema=None if use_json_schema else response_schema,
            safety_settings=safety_settings,
            thinking_config=(
                # Map unified thinking level to Gemini ThinkingConfig.
                # "low" → LOW (Flash-safe), "medium" → MEDIUM, "high" → HIGH (Pro-grade).
                # "xhigh" and "max" → HIGH: Gemini has no level above HIGH. An unknown value is MEDIUM,
                # as on the other adapters — it used to fall to LOW, so asking for the
                # maximum silently got the minimum.
                # thinking_budget deprecated in Gemini 3+; using thinking_level only.
                # include_thoughts=True surfaces thought text for observability (no extra cost).
                types.ThinkingConfig(
                    thinking_level={
                        "low": types.ThinkingLevel.LOW,
                        "medium": types.ThinkingLevel.MEDIUM,
                        "high": types.ThinkingLevel.HIGH,
                        "xhigh": types.ThinkingLevel.HIGH,
                        "max": types.ThinkingLevel.HIGH,
                    }.get(thinking, types.ThinkingLevel.MEDIUM),
                    include_thoughts=True,
                )
                if thinking else None
            ),
        )

        logger.info(
            "🔍 [GeminiAdapter] Request: model=%s contents_count=%s contents_summary=%s",
            model_name,
            len(contents),
            [
                {
                    "role": getattr(content, "role", None),
                    "parts": len(getattr(content, "parts", []) or [])
                }
                for content in contents
            ]
        )
        _gen_coro = self.client.aio.models.generate_content(
            model=model_name, contents=cast(Any, contents), config=config  # list[Content] is invariant
        )
        try:
            response = await (asyncio.wait_for(_gen_coro, timeout=request_timeout) if request_timeout else _gen_coro)
        except asyncio.TimeoutError as e:
            # Wall-clock budget from request.timeout exhausted — never reached server.
            raise LLMTimeoutError(f"request timeout after {request_timeout}s") from e
        except genai_errors.ClientError as e:
            code = getattr(e, "code", None)
            if code == 429:
                raise LLMRateLimitError(str(e), http_status=429) from e
            # 4xx (non-429) → deterministic client error. Not a failover trigger;
            # surfaces immediately + alerts.
            if isinstance(code, int) and 400 <= code < 500:
                raise LLMClientError(str(e), http_status=code) from e
            raise
        except genai_errors.ServerError as e:
            code = getattr(e, "code", None)
            if code == 503:
                raise LLMUnavailableError(str(e), http_status=503) from e
            if isinstance(code, int) and 500 <= code < 600:
                # 500/502/504 — distinct from 503 maintenance; counted separately by breaker.
                raise LLMServerError(str(e), http_status=code) from e
            raise
        except TIMEOUT_ERRORS as e:
            # SDK-level transport timeout (when request.timeout is None and the
            # httpx client default fires). Map to LLMTimeoutError so the breaker
            # sees the same trigger type as our wait_for path.
            raise LLMTimeoutError(str(e)) from e
        except NETWORK_ERRORS as e:
            # TCP/DNS/SSL handshake failure before any HTTP response.
            raise LLMNetworkError(str(e)) from e
        candidate_count = len(getattr(response, "candidates", []) or [])
        raw_parts_count = None
        if response.candidates:
            content = response.candidates[0].content
            if content and content.parts is not None:
                raw_parts_count = len(content.parts)
        logger.info(
            "🔍 [GeminiAdapter] Raw response: candidates=%s raw_parts=%s",
            candidate_count,
            raw_parts_count
        )
        return self._parse_response(response)

    def supports_caching(self) -> bool:
        return False

    def provider_name(self) -> str:
        return "gemini"

    def native_formats(self, model_name: str) -> Tuple[NativeFormat, ...]:
        """Images and PDF for the Gemini models; nothing for any other name."""
        return _GEMINI_NATIVE_FORMATS if model_name.startswith("gemini-") else ()

    # ====================================================================
    # NEW Provider Refactor Session 6: Provider capabilities accessor
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Expose provider feature support for routing/feature gating
    # ====================================================================
    def get_capabilities(self) -> ProviderCapabilities:
        """
        Return Gemini provider capabilities.

        Gemini supports:
        - Native tools (function calling)
        - Vision (multimodal)

        Gemini does NOT support:
        - Prompt caching
        """
        return self.CAPABILITIES

    # ====================================================================
    # NEW Provider Refactor Session 6: Tier-based model resolution
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Map performance tiers to Gemini models
    # ====================================================================
    def get_model_for_tier(self, tier: PerformanceTier) -> str:
        """
        Map performance tier to Gemini model name.

        Raises:
            ValueError: If tier is not supported.
        """
        if tier not in self.MODEL_TIERS:
            raise ValueError(
                f"Unsupported tier '{tier}' for Gemini. "
                f"Supported: {list(self.MODEL_TIERS.keys())}"
            )
        return self.MODEL_TIERS[tier]

    async def upload_file(self, path: str, mime_type: str) -> MessagePart:
        import asyncio
        uploaded_file = await asyncio.to_thread(
            self.client.files.upload, 
            file=path, 
            config={'mime_type': mime_type}
        )
        return MessagePart(file_data={"uri": uploaded_file.uri, "mime_type": uploaded_file.mime_type})

    @staticmethod
    def _key_turn_anchor(messages: List[Message], turn_key: Optional[str]) -> List[Message]:
        """Put the turn anchor inside a keyed system note (SYSTEM_TURN_FINGERPRINT_RFC §4.8).

        Only a text part that STARTS with USER_TURN_SYSTEM_ANCHOR counts (BaseAgent prepends it); the scan runs
        last to first, so a delegation turn 2 finds the anchor further up. No key: messages unchanged."""
        if not turn_key:
            return messages
        for idx in range(len(messages) - 1, -1, -1):
            message = messages[idx]
            if message.role != "user":
                continue
            for i, part in enumerate(message.parts):
                if not part.text or not part.text.startswith(USER_TURN_SYSTEM_ANCHOR):
                    continue
                keyed = wrap_system(USER_TURN_SYSTEM_ANCHOR, turn_key) + part.text[len(USER_TURN_SYSTEM_ANCHOR):]
                new_part = part.model_copy(update={"text": keyed})
                new_message = message.model_copy(update={
                    "parts": message.parts[:i] + [new_part] + message.parts[i + 1:],
                })
                return messages[:idx] + [new_message] + messages[idx + 1:]
        return messages

    async def _convert_messages(self, messages: List[Message]) -> List[types.Content]:
        gemini_contents = []
        for msg in messages:
            parts = []
            if msg.raw_content:
                gemini_contents.append(msg.raw_content)
                continue

            for p in msg.parts:
                if p.text:
                    parts.append(types.Part(text=p.text))
                elif p.tool_call:
                    parts.append(types.Part(
                        function_call=types.FunctionCall(
                            name=p.tool_call.name,
                            args=p.tool_call.args,
                        )
                    ))
                elif p.tool_response:
                    # FunctionResponse.response is typed as a dict by the Gemini SDK — a
                    # caller that stored a bare string/list (e.g. tasks_agent.py's
                    # {"response": result} with result not guaranteed to be a dict) crashed
                    # the whole conversion with a pydantic ValidationError, silently losing
                    # any part appended after it in the same user turn (plan delta D6).
                    raw_response = p.tool_response["response"]
                    response_payload = (
                        raw_response if isinstance(raw_response, dict)
                        else {"result": raw_response}
                    )
                    parts.append(types.Part(function_response=types.FunctionResponse(
                        name=p.tool_response["name"],
                        response=response_payload
                    )))
                elif p.file_data:
                    # 🆕 HEXAGONAL: Adapter handles provider-specific file preparation
                    if "uri" in p.file_data:
                        # Already uploaded (from history)
                        parts.append(types.Part(file_data=types.FileData(
                            file_uri=p.file_data["uri"],
                            mime_type=p.file_data["mime_type"]
                        )))
                    elif "path" in p.file_data:
                        # New file: upload via Gemini API
                        import asyncio
                        uploaded_file = await asyncio.to_thread(
                            self.client.files.upload,
                            file=p.file_data["path"],
                            config={'mime_type': p.file_data["mime_type"]}
                        )
                        parts.append(types.Part(file_data=types.FileData(
                            file_uri=uploaded_file.uri,
                            mime_type=uploaded_file.mime_type
                        )))
                        logger.info(f"📎 [GeminiAdapter] Uploaded file: {uploaded_file.uri}")
                    elif "base64" in p.file_data:
                        # Inline bytes (the drive reader's PDF window or image, the triage's thumbnails): sent with
                        # the request, never uploaded to the Files API. Dropping the part instead would let the
                        # model answer about a file it never saw. Gemini caps an inline request at 20 MB.
                        parts.append(types.Part.from_bytes(
                            data=base64.b64decode(p.file_data["base64"]),
                            mime_type=p.file_data["mime_type"],
                        ))
                    elif "ref" in p.file_data:
                        logger.debug(f"[GeminiAdapter] file ref '{p.file_data['ref']}' (no binary content)")
                    else:
                        logger.warning(f"⚠️ [GeminiAdapter] Unsupported file_data format: {list(p.file_data.keys())}")
            gemini_contents.append(types.Content(role=msg.role, parts=parts))
        return gemini_contents

    def _convert_tools_to_sdk_format(self, tools: List[Any]) -> List[types.Tool]:
        if not tools:
            return []

        # All function declarations go in ONE Tool — the documented shape for several
        # functions; pre-built Tools (google_search, code_execution) stay separate.
        prebuilt: List[types.Tool] = []
        functions: List[types.FunctionDeclaration] = []
        for tool in tools:
            if isinstance(tool, types.Tool):
                prebuilt.append(tool)
                continue
            functions.append(
                types.FunctionDeclaration(
                    name=tool["name"],
                    description=tool.get("description", ""),
                    parameters=types.Schema(**tool.get("parameters", {})),
                )
            )

        if functions:
            prebuilt.append(types.Tool(function_declarations=functions))
        return prebuilt

    def _to_json_schema(self, schema: Any) -> Any:
        """Recursively lowercase type names for standard JSON Schema (response_json_schema)."""
        if isinstance(schema, dict):
            return {
                k: (v.lower() if k == "type" and isinstance(v, str) else self._to_json_schema(v))
                for k, v in schema.items()
            }
        if isinstance(schema, list):
            return [self._to_json_schema(item) for item in schema]
        return schema

    def _parse_response(self, response) -> LLMResponse:
        if not response.candidates:
            prompt_feedback = getattr(response, "prompt_feedback", None)
            finish_reason = getattr(response, "finish_reason", None)
            logger.error(
                "❌ [GeminiAdapter] Empty candidates! prompt_feedback=%s finish_reason=%s",
                prompt_feedback,
                finish_reason
            )
            return LLMResponse(text="", finish_reason=_map_finish_reason(finish_reason))

        candidate = response.candidates[0]
        finish_reason = getattr(candidate, "finish_reason", None)
        finish_message = getattr(candidate, "finish_message", None)
        um_thoughts = (
            getattr(response.usage_metadata, "thoughts_token_count", None)
            if getattr(response, "usage_metadata", None) else None
        )
        if not candidate.content or not candidate.content.parts:
            safety = getattr(candidate, "safety_ratings", None)
            logger.warning(
                "⚠️ [GeminiAdapter] Empty content/parts "
                "(finish_reason=%s finish_message=%s thoughts=%s safety=%s)",
                finish_reason, finish_message, um_thoughts, safety,
            )
            return LLMResponse(text="", finish_reason=_map_finish_reason(finish_reason))
        # `include_thoughts=True` adds a part carrying the reasoning summary. `p.thought`
        # is a bool FLAG — the reasoning itself lives in that part's `.text`, so joining
        # `.text` across all parts silently puts the reasoning in front of the answer.
        # That shipped 4244 bytes of "**My Approach to Crafting…**" atop a user-facing HTML
        # file and broke json.loads at char 0 for every JSON agent (2026-08-12). Split the
        # two: reasoning is kept (it is billed either way) but never on the answer path.
        text = "".join([p.text for p in candidate.content.parts if p.text and not p.thought])
        thought_text = "".join(
            [p.text for p in candidate.content.parts if p.text and p.thought]
        ) or None
        # Detect "stalled" responses: parts present but no text and no function calls.
        # This is the empty-Turn-2 failure mode we're hunting on flex tier.
        has_function_call = any(p.function_call for p in candidate.content.parts)
        if not text and not has_function_call:
            logger.warning(
                "⚠️ [GeminiAdapter] Stalled response: parts=%s but no text/fc "
                "(finish_reason=%s finish_message=%s thoughts=%s)",
                len(candidate.content.parts), finish_reason, finish_message, um_thoughts,
            )
        logger.info(
            "🔍 [GeminiAdapter] Parsed response: text_len=%s thought_len=%s parts=%s "
            "finish=%s thoughts=%s",
            len(text),
            len(thought_text or ""),
            len(candidate.content.parts),
            finish_reason,
            um_thoughts,
        )

        tool_calls = []
        for part in candidate.content.parts:
            if part.function_call:
                tool_calls.append(ToolCall(
                    name=part.function_call.name,
                    args=part.function_call.args or {},
                    # thought_signature not needed: raw_content carries Gemini history intact
                ))

        # Gemini: prompt_token_count INCLUDES cached_content_token_count (it's the total).
        # Subtract cached so prompt_tokens = uncached only (matches billing formula).
        usage_metadata = None
        if hasattr(response, "usage_metadata") and response.usage_metadata:
            um = response.usage_metadata
            total_input = getattr(um, "prompt_token_count", 0) or 0
            cached = getattr(um, "cached_content_token_count", 0) or 0
            # Thought tokens are billed as output but reported apart from candidates_token_count;
            # completion_tokens is the billed output (as for OpenAI/Claude, whose counts include reasoning).
            visible = getattr(um, "candidates_token_count", 0) or 0
            thoughts = getattr(um, "thoughts_token_count", 0) or 0
            # Code-execution intermediate prompts are billed as input but reported apart from prompt_token_count.
            tool_use = getattr(um, "tool_use_prompt_token_count", None)
            tool_use_prompt = tool_use if isinstance(tool_use, int) else 0
            usage_metadata = UsageMetadata(
                prompt_tokens=total_input - cached + tool_use_prompt,
                completion_tokens=visible + thoughts,
                total_tokens=getattr(um, "total_token_count", 0) or 0,
                cache_read_tokens=cached,
            )

        grounding_metadata = getattr(candidate, "grounding_metadata", None)

        return LLMResponse(
            text=text,
            thought_text=thought_text,
            finish_reason=_map_finish_reason(finish_reason),
            tool_calls=tool_calls,
            # Unfiltered on purpose: Gemini requires thought blocks to be resent
            # exactly as received, so the model turn we replay must keep them.
            raw_content=candidate.content,
            usage_metadata=usage_metadata,
            grounding_metadata=grounding_metadata,
        )
