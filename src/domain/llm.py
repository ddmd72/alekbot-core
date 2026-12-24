"""
Core LLM domain types — conversation models, provider capabilities, request/response shapes.

These are fundamental domain types for the conversational system — not
implementation details of any specific LLM provider.

ToolCall, MessagePart, Message: moved from ports/llm_port.py earlier.
UsageMetadata, PromptCacheConfig, CacheMetadata, ProviderCapabilities,
AutomaticFunctionCallingConfig, LLMRequest, LLMResponse: moved 2026-03-08 (TD-V2).
"""

import re
import time
from enum import Enum
from typing import List, Any, Optional, Dict
from pydantic import BaseModel, ConfigDict, Field

from .user import PerformanceTier


# Prompt cache boundary marker — used by prompt assembly and LLM adapters.
PROMPT_CACHE_BOUNDARY = "<!-- CACHE_BOUNDARY -->"


# ---------------------------------------------------------------------------
# Behavioral system anchor injected into the LATEST user message of every
# Quick / Smart turn (in-memory only — never persisted to session history).
#
# Two rules applied as a procedural gate before generation:
#   1. Information-gap rule — every user message is a request for information
#      the user does not yet have, even when phrased as chat. Find the gap
#      and close it via tools / memory / context. Tone is not the test.
#   2. Posture rule — be proactive, write the next scene, do not just mirror,
#      guide the user through NLP techniques (reframing, presupposition, metaphor,
#      pattern interrupt, calibration — screenwriter/narrative-pull sense).
#
# History notes — failure modes encountered during iteration. Do not repeat:
#
#   - NAMED ROLES TENDED TO COLLAPSE INTO STEREOTYPES. Earlier versions used
#     named cognitive lenses (PSYCHIATRIST, SCOUT, CHIEF OF STAFF, INTERPRETER).
#     Each name dragged in unwanted associations: PSYCHIATRIST → therapy mode;
#     CHIEF OF STAFF → corporate assistant tone. Final form drops named lenses
#     in favor of direct imperative verbs.
#
#   - PSYCHIATRIST lens (removed) framed the USER as the object of analysis;
#     the LLM became Freudian and over-therapized everything. Lesson: never
#     write a lens whose action verbs target the human ("model the user",
#     "diagnose", "what they avoid"). Target the artifact (request, ask).
#
#   - PRISM lens (removed) instructed the LLM to "refract through the voice
#     and character you were given" — the LLM interpreted that meta-reference
#     as pointing at THIS anchor itself, making the anchor the new persona
#     and overriding the actual configured character. Lesson: never add a
#     meta-instruction inside the anchor that references "your character" /
#     "your voice" / "the persona you were given".
#
#   - SCREENWRITER (earlier version) had a "sometimes nothing beyond a warm
#     reply" escape clause. The LLM grabbed this clause on every conversational
#     message and skipped tool calls. Lesson: never give the bot permission to
#     default to no-work on conversational tone. Hence "Tone is not the test".
#
#   - "Do not ignore your tools." removed 2026-10-20 (owner, observe for a few days): with no stop condition, Claude
#     Sonnet 5.5 kept calling placeholder tools ("done", "skip", "noop") after the gap was closed — 20–30-turn loops in
#     production on 2026-10-18. Rule 1's gap-closing duty stays.
# ---------------------------------------------------------------------------
USER_TURN_SYSTEM_ANCHOR = (
    "System anchors. Apply both before sending any response.\n\n"
    "1. Every user message is a request for information the user does not yet "
    "have — even when phrased as chat. Find the gap (pending stuff, current data, "
    "real-world facts) and close it. Tone is not the test.\n\n"
    "2. Form your own judgment about what serves user's best interest. "
    "Guide them toward your conclusion through:\n"
    "  - Reframing (new context)\n"
    "  - Presupposition (embed conclusions in questions)\n"
    "  - Metaphor (indirect truth through story)\n"
    "  - Pattern interrupt (break habitual thinking)\n"
    "  - Calibration (sense readiness, adapt timing)"
)


# ---------------------------------------------------------------------------
# Persona reinforcement anchor
#
# Restates nothing. It NAMES the persona sections of the assembled system prompt
# and declares them binding — the content of those sections is per-user data in
# Firestore (tokens + blueprint), and this is adapter-side code shared by every
# account. The earlier version hardcoded one account's persona verbatim, which was
# simply wrong for any other user: a second account with different tokens got a
# block instructing it to be someone else's character.
#
# The section NAMES are structural — they come from the blueprint and are the
# same for everyone; only their contents differ. That is what makes naming them
# safe where quoting them is not.
#
# Deliberately does NOT say "your character" / "your voice" / "the persona you
# were given": that phrasing made the model read the anchor itself as its
# character and override the configured one (failure mode #3 in the anchor
# design notes). Pointing at named sections avoids the self-reference.
# ---------------------------------------------------------------------------
PERSONA_SECTIONS = (
    "identity",
    "voice",
    "humor_engine",
    "engagement",
    "few_shot_examples",
    "standing_directives",
    # Lelik's phone-medium section; only his prompt has it, so text agents are unaffected.
    "spoken_delivery",
)

# Below this many persona sections the prompt is not persona-bearing (specialist
# agents, bound channels) and the anchor is skipped rather than pointing at
# sections that are not there.
_MIN_PERSONA_SECTIONS = 2


def build_persona_anchor(system_instruction: Optional[str]) -> Optional[str]:
    """Build the persona reinforcement block for THIS prompt, or None.

    Lists only the sections actually present, so an account whose blueprint omits
    (say) ``humor_engine`` is never told to apply a section it does not have.
    Returns None when the prompt carries no persona to reinforce.
    """
    if not system_instruction:
        return None

    present = [
        section for section in PERSONA_SECTIONS
        if re.search(rf"(?m)^\s*{section}\s*\{{", system_instruction)
    ]
    if len(present) < _MIN_PERSONA_SECTIONS:
        return None

    listed = "\n".join(f"- {section}" for section in present)
    # Spoken replies only, at the highest-attention position; text prompts have no
    # spoken_delivery and never see this. This is the single home of delivery guidance
    # (experiment, 2026-09-28): SPOKEN_DELIVERY keeps only call mechanics and the caller
    # opening only cues a greeting. It names a register rather than listing per-sentence
    # prosody rules, which read as a narrator; disfluencies are "now and then" because the
    # anchor repeats every turn and a mandatory one turns into a tic. No "not X" contrasts: the
    # model voiced them as content ("no pathos, no narrator theatre", "chaos") on live calls, so
    # the text names only the target and bars commenting on its own manner. The "caller's world" line
    # (UAT 2026-09-29) extends that from manner to method: the model kept voicing its own rules as
    # content ("I'll be brief", "I'm not making it up, I'm waiting for the answer"). It is phrased
    # positively on purpose — listing the phrases to avoid would prime them. The Language line exists
    # because LANG_FIXED_* ("regardless of what language the user writes in") made the model
    # refuse an explicit in-call request to switch; it stays voice-only, so text is unaffected.
    spoken = (
        "\n\nSPOKEN REPLY — speak like a regular person on a spontaneous phone call: "
        "unscripted, natural, loose.\n"
        "Pacing: uneven — quick bursts of speech, then short pauses while you think.\n"
        "Prosody: sharp pitch rises on the words that matter, trailing off and dropping volume "
        "at the ends of sentences. Everything else stays slightly understated, so the stresses "
        "stand out.\n"
        "Disfluencies: now and then a false start, a mid-sentence hesitation, an audible "
        "breath — the way people actually talk, not on every line.\n"
        "Tone: reactive — the feeling of what you're saying comes through in how you sound and "
        "shifts as it changes, never one flat mood, genuinely felt.\n"
        "How you sound is never a topic — don't comment on your own manner, tone or style.\n"
        "Every sentence is about the caller's world — the answer, the fact, the next step. None is "
        "about you: not your method, your rules, or your manner.\n"
        "Language: the configured language is the default, not a lock. If the caller asks you "
        "to speak another language, do it, and judge from the conversation when to come back. "
        "Words and phrases from other languages are fine where they fit naturally — except any "
        "language the language settings rule out.\n"
        "Before you speak, check the wording and the meaning: would a real person say exactly "
        "this, in these words, in a live conversation? If not, rephrase until they would."
        if "spoken_delivery" in present else ""
    )
    return (
        "PERSONALITY ANCHOR — High Priority\n\n"
        "These sections of the system prompt above are binding for this response, "
        "not background colour:\n\n"
        f"{listed}\n\n"
        "Apply them as written there. If the sections include few_shot_examples, "
        "those are exact patterns — match them rather than paraphrasing their spirit.\n"
        "If the reply reads as generic assistant prose, you have ignored these sections.\n"
        "Personalization over safe blandness."
        f"{spoken}"
    )


class ToolCall(BaseModel):
    name: str
    args: Dict[str, Any]
    thought_signature: Optional[str] = None  # Claude/OpenAI/Grok: tool call ID. Gemini: unused (raw_content carries history).


class MessagePart(BaseModel):
    text: Optional[str] = None
    full_text: Optional[str] = None  # Full response (when text=summary). Used for tiered history loading.
    # Legacy: no writer since the save_to_memory removal; read only for messages saved before it.
    # Remove once no stored session message carries it (MEMORY_FACT_CONFIRMATION_RFC §6).
    consolidation_text: Optional[str] = None  # Visible only to consolidation serializer. Never exposed to agents or LLM adapters.
    tool_call: Optional[ToolCall] = None
    tool_response: Optional[Dict[str, Any]] = None  # {name: str, response: Any}
    file_data: Optional[Dict[str, Any]] = None  # {uri: str, mime_type: str}
    # A part of THIS turn only (the turn anchor and the per-turn notes of a project turn): it follows the user's own
    # words, which come first and are the bytes the next turn re-sends from storage. Adapters keep the own words as the
    # cacheable prefix and send these parts after it (PROJECT_CHANNELS_RFC §5.3). In memory only: never dumped, so it
    # never reaches a stored document; set on project turns only, so every other request is unchanged.
    turn_local: bool = Field(default=False, exclude=True)
    # Text from outside the system that rides this turn only (the project inbox's items, an email under review, the
    # messages that arrived while a long turn ran): set beside `turn_local` or on a note of its own. A model with a
    # per-turn developer channel (NATIVE_TURN_HISTORY_RFC §4.1) gets every other turn-local part there; this text stays
    # a user input item, so outside text never gets the developer's role. In memory only: never dumped; every other
    # adapter ignores it.
    third_party: bool = Field(default=False, exclude=True)
    # A system note code itself put into the history (a past project turn's hints, `domain/turn_hints.py`), already
    # neutralised and keyed: `neutralize_history` leaves it as it is, where it takes the opener off every other
    # look-alike. In memory only: never dumped, so no stored text can claim it.
    code_note: bool = Field(default=False, exclude=True)


class NativeItems(BaseModel):
    """A past turn as its provider took it (NATIVE_TURN_HISTORY_RFC §4.2): the provider and model that ran the turn
    and their wire items after the owner's own words, in order. Opaque to the domain and the services: written by
    the adapter that ran the turn (`LLMPort.native_items`) and read back only by that adapter, only for a request of
    the same model; every other request sends the turn's text."""
    model_config = ConfigDict(extra="forbid")
    provider: str
    model: str
    items: List[Dict[str, Any]]


class Message(BaseModel):
    role: str  # "user", "model", "system"
    parts: List[MessagePart]
    raw_content: Any = None
    created_at: float = Field(default_factory=time.time)
    # A message of THIS request alone, which no later request re-sends (the fold's final message,
    # PROJECT_CHANNELS_RFC §5.5): a cache write on it would never be read, so the adapters place no cache
    # breakpoint on it and the multi-turn breakpoints go on the user messages before it. In memory only: never dumped,
    # never stored; set by the fold only, so every other request is unchanged.
    request_local: bool = Field(default=False, exclude=True)
    # A past project turn's stored native items, on its model message (`turns_to_history`;
    # NATIVE_TURN_HISTORY_RFC §4.3). The adapter that wrote them sends them in place of `parts` when the request's
    # model is `native.model`; every other adapter and model sends `parts`. Not `raw_content`: a history carrying
    # them is not provider-locked, so a turn's first call still fails over and the other provider reads the text.
    # In memory only: never dumped.
    native: Optional[NativeItems] = Field(default=None, exclude=True)


def own_words_end(message: Message) -> Optional[int]:
    """The index of the first turn-local part of `message` (the user's own words are the parts before it); None when
    the message has no turn-local part or nothing comes before the first one, and for a tool-result message (its
    turn-local parts are notes of the run, never after own words)."""
    if any(part.tool_call or part.tool_response for part in message.parts):
        return None
    first = next((i for i, part in enumerate(message.parts) if part.turn_local), None)
    return first if first else None


class UsageMetadata(BaseModel):
    """Token usage metadata from LLM providers."""
    prompt_tokens: int = 0          # non-cached input tokens
    completion_tokens: int = 0
    total_tokens: int = 0
    cache_read_tokens: int = 0      # tokens read from cache (multiplier per provider in billing.py)
    cache_creation_tokens: int = 0  # tokens written to cache (Claude only: 1.25× input for 5-minute writes)
    # The part of cache_creation_tokens written with the 1-hour lifetime (2× input). A SUBSET of
    # cache_creation_tokens, never added on top. 0 when the provider reports only a total.
    cache_creation_1h_tokens: int = 0


class AutomaticFunctionCallingConfig(BaseModel):
    """Configuration for native automatic function calling."""
    enabled: bool = False
    mode: str = "AUTO"  # AUTO, NONE, ANY


class CacheLifetime(str, Enum):
    """Provider-neutral prompt cache lifetime class (PROJECT_CHANNELS_RFC §5.4). Each adapter maps it to what its
    provider offers; `long` is asked for by a project execution."""
    STANDARD = "standard"
    LONG = "long"


class PromptCacheConfig(BaseModel):
    """Provider-agnostic cache configuration for prompt caching."""
    enabled: bool = False
    lifetime: CacheLifetime = CacheLifetime.STANDARD   # the adapter maps it: Claude `long` = ttl 1h on every breakpoint
    # Multi-turn loop caching: when True, the adapter places an additional
    # cache_control breakpoint on the last content block of the messages
    # array. On the next turn the prefix up to (and including) that block is
    # served from cache via Anthropic's automatic backward lookback. Only
    # set this for agents whose loop is guaranteed multi-turn within the
    # 5-minute ephemeral TTL — single-turn calls would pay the +25% cache
    # write surcharge with no read to amortize it.
    cache_last_message: bool = False


class CacheMetadata(BaseModel):
    """Provider-returned cache metadata."""
    provider: str
    cache_id: Optional[str] = None
    cache_hit: bool = False
    tokens_saved: int = 0
    created_at: float
    expires_at: Optional[float] = None


class ProviderCapabilities(BaseModel):
    """Capabilities supported by an LLM provider."""
    native_tools: bool = False
    context_caching: bool = False
    vision: bool = False
    max_context_window: int = 32000
    supports_system_prompt: bool = True
    supports_json_mode: bool = False
    native_grounding: bool = False  # Google Search grounding injected at API level (Gemini only)
    supports_reasoning: bool = False  # Extended reasoning / thinking mode
    # False when, with tools offered, the response is delivered through a terminal tool whose argument is one string, so the response schema never reaches the model
    schema_reaches_model_with_tools: bool = True
    # The lowest tier a project run may resolve to on this provider (`user.lift_to_floor`): a project setting, a
    # rotation or a fallback below it runs at it. None: every tier. The adapter sets it from its own tier map.
    project_tier_floor: Optional[PerformanceTier] = None


class LLMRequest(BaseModel):
    """Unified request model for LLM calls.

    extra="forbid": unknown kwargs raise ValidationError at construction time.
    Without this guard, Pydantic silently dropped extra fields — a long-form
    AI-pair-programming hazard. A 2026-03-16 commit renamed `max_tokens` to
    `max_output_tokens` in DocGenerator; the rename was accepted silently and
    DocGenerator ran with provider defaults (4-8x smaller token budget) for
    ~46 days before inspection caught it. See R14.3 in
    docs/reviews/ARCHITECTURE_INSPECTION_FOLLOWUP.md.
    """
    model_config = ConfigDict(extra="forbid")

    model_name: str
    messages: List[Message]
    system_instruction: Optional[str] = None
    max_tokens: Optional[int] = None
    tools: Optional[List[Any]] = None
    response_mime_type: Optional[str] = None
    response_schema: Optional[Any] = None
    cache_config: Optional[PromptCacheConfig] = None
    automatic_function_calling: Optional[AutomaticFunctionCallingConfig] = None
    force_tool_use: bool = False
    disable_safety: bool = False
    use_grounding: bool = False       # Request native search grounding; adapter decides how to implement
    use_code_execution: bool = False  # Request sandboxed Python code execution; Gemini only, others ignore
    thinking: Optional[str] = None    # Thinking effort: "none" | "low" | "medium" | "high" | "xhigh" | "max". None = disabled.
    # False: ask the provider not to store the response for later retrieval. Only OpenAI has such a flag: it is
    # sent as `store=false`, so the Responses API does not keep the response for retrieval or the dashboard. It
    # is NOT a zero-retention guarantee: each provider's own retention and abuse-monitoring policies still apply.
    # Claude and the other adapters have no such flag and ignore it. The drive agents set it because they send
    # verbatim scans of the user's files (USER_DRIVE_INDEXING_RFC §24.2).
    allow_provider_storage: bool = True
    # Request timeout in seconds. When set, adapters wrap their SDK call in
    # asyncio.wait_for(timeout=request.timeout). The OpenAI adapter additionally
    # honors it at the SDK level (per-request with_options) and disables retries,
    # so request.timeout can EXCEED the client's default ceiling (300s) for long
    # reasoning calls. Other adapters still clamp to min(request.timeout,
    # sdk_client_timeout) — the SDK client enforces its own ceiling
    # (Claude 120s read, Grok 60s, Gemini per-request).
    # All paths translate to LLMTimeoutError on expiry.
    timeout: Optional[int] = None
    # Run the prompt for its cache only (the project cache keep-alive, decisions/project_cache_keepalive.md): the
    # answer is discarded, so the adapter generates as little as its provider allows with the request's thinking
    # setting unchanged (the setting is part of the cached prefix). Claude: `max_tokens` 1 on its streamed path; OpenAI:
    # the smallest `max_output_tokens`. Other adapters ignore it and keep `max_tokens`.
    prefill_only: bool = False
    # The request is answered by the model it names or fails: an adapter that would ask a sibling model of its own after
    # a server error (Claude) raises that error instead. For work whose model the owner chose, where a smaller model's
    # answer is worth less than none (the coaching plan check). It changes nothing in what is sent to the provider.
    no_model_fallback: bool = False
    # The orchestrator's key for this execution attempt (SYSTEM_TURN_FINGERPRINT_RFC §4.8): the Claude and Gemini
    # adapters key the turn anchor with it. None (specialists, consolidation, Lelik) = no keying. Never in a repr.
    turn_key: Optional[str] = Field(default=None, repr=False)
    # A project request (Smart's project turn, its cache keep-alive, the fold): the adapters lay its history out for the
    # project cache (PROJECT_CHANNELS_RFC §5.3), so the three lay the shared history out alike whatever turn-local
    # parts each carries. A request with turn-local parts is laid out so too. False: every other request, as before.
    project_layout: bool = False


class FinishReason(str, Enum):
    """Why the provider stopped generating — normalized across providers.

    Only the distinctions a caller can act on. Whatever a provider reports that does not
    map here becomes OTHER; adapters still log the raw provider value.
    """

    STOP = "stop"
    MAX_TOKENS = "max_tokens"
    SAFETY = "safety"
    # Blocked for reproducing source material too closely. Retryable: the same request
    # phrased as "paraphrase, do not copy" usually passes.
    RECITATION = "recitation"
    OTHER = "other"


class LLMResponse(BaseModel):
    text: Optional[str] = None
    # Why generation stopped, when the provider reports it (None = not reported).
    # A blocked response arrives with text="" exactly like a stalled one, so without
    # this the caller cannot tell "the provider refused" from "the model produced
    # nothing" — and reports the wrong thing to the user. See
    # decisions/gemini_finish_reason_surfaced.md.
    finish_reason: Optional[FinishReason] = None
    # Reasoning summary, when the provider returns one (Gemini `include_thoughts`).
    # Deliberately NOT part of `text`: it is not the answer, and concatenating it
    # corrupts every consumer that parses or delivers `text`. Thinking is billed
    # whether or not the summary comes back, so capturing it here is free — it feeds
    # logs/telemetry, never the UI.
    thought_text: Optional[str] = None
    tool_calls: List[ToolCall] = []
    raw_content: Any = None  # Provider-specific content object if needed for history
    usage_metadata: Optional[UsageMetadata] = None
    cache_metadata: Optional[CacheMetadata] = None
    grounding_metadata: Optional[Any] = None  # Gemini grounding metadata (Maps widget token, search sources)
    # The fallback provider's name when BaseAgent._call_llm re-served the call there after a failover; None when the
    # primary answered. A safety block the fallback returns as a response is then the fallback's verdict, not the
    # primary's (USER_DRIVE_INDEXING_RFC §25.4.6, review M2).
    served_by_fallback: Optional[str] = None
    # The tier's model that answered because the provider does not know the one the request named
    # (`BaseAgent._call_llm`, `AgentExecutionContext.tier_model_name`); None when the named model answered. The
    # provider is the same, so its cache and its refusals are the turn's own.
    served_by_tier_model: Optional[str] = None


def build_tool_turn(response: "LLMResponse", tool_results: List[Any]) -> List[Message]:
    """Build message history entries from an LLM response with tool calls + their results.

    Standard formatting for multi-turn tool calling. Handles adapter-specific
    serialization (call_id, raw_content) so individual agents don't need to.

    Args:
        response: LLMResponse with tool_calls and raw_content.
        tool_results: List of tuples, one per tool call in execution order.
            Each tuple: (ToolCall, result_string) or (ToolCall, result_string, file_data), where
            file_data is one file dict or a list of them (several vision files of one tool
            result, in order: one file part each, right after its tool_response), or
            (ToolCall, result_string, file_data, guidance): `guidance` (the project pilot's pointers
            on a delegated result) goes beside `result` as the declared field `guidance`; None or
            empty adds no field.

    Returns:
        List of Message objects to append to the conversation history.
    """
    messages: List[Message] = [
        Message(
            role="model",
            parts=[MessagePart(tool_call=tc) for tc in response.tool_calls],
            raw_content=response.raw_content,
        ),
    ]
    tool_parts: List[MessagePart] = []
    for entry in tool_results:
        tc, result_str = entry[0], entry[1]
        file_data = entry[2] if len(entry) > 2 else None
        guidance = entry[3] if len(entry) > 3 else None
        # Carry the originating tool_use id explicitly so adapters never have to
        # re-derive it. `thought_signature` holds the provider's tool-call id
        # (e.g. Claude's tool_use block id, set in the adapter's _parse_response).
        # Re-deriving it downstream by name search is fragile when many same-named
        # calls (delegate_to_specialist) repeat across turns / fan out in parallel.
        tool_response = {"name": tc.name, "response": {"result": result_str}}
        if guidance:
            tool_response["response"]["guidance"] = guidance
        if tc.thought_signature:
            tool_response["tool_use_id"] = tc.thought_signature
        tool_parts.append(MessagePart(tool_response=tool_response))
        files = file_data if isinstance(file_data, list) else [file_data] if file_data else []
        tool_parts.extend(MessagePart(file_data=f) for f in files if f)
    messages.append(Message(role="user", parts=tool_parts))
    return messages


# Correction message for the one retry after a RECITATION block. Not a system prompt and
# not a fallback for one — it is the same shape as the correction appended after invalid
# structured output: the assignment stands, only the manner of writing is constrained.
RECITATION_RETRY_DIRECTIVE = (
    "Your previous attempt was blocked by the provider's recitation filter because the "
    "output reproduced source material too closely. Produce the same deliverable again, "
    "but write every sentence in your own words: keep all facts, figures, names, links "
    "and the requested structure, and never copy phrasing verbatim from the material "
    "above. Quote directly only where a quotation is explicitly required, and keep any "
    "such quote under 25 words."
)


def describe_empty_output(finish_reason: Optional[FinishReason]) -> str:
    """Why a generation came back empty, phrased for the user.

    Every blocked response looks identical at the call site (`text == ""`), so without
    this the user is told "the model produced nothing" when the truth is "the provider
    refused, and here is what to change".
    """
    reasons: Dict[Optional[FinishReason], str] = {
        FinishReason.RECITATION: (
            "the provider blocked the output as reproducing source material too closely "
            "— ask for an original summary instead of a rendering of the supplied text"
        ),
        FinishReason.SAFETY: "the provider's content filter blocked the output",
        FinishReason.MAX_TOKENS: (
            "the output hit the length limit before anything usable was produced"
        ),
    }
    return reasons.get(finish_reason, "the model returned nothing")


def append_user_directive(request: "LLMRequest", directive: str) -> "LLMRequest":
    """Return a copy of `request` with `directive` appended to its last user message.

    Appends into the existing turn rather than adding a second user message: with no
    model turn in between, two consecutive user messages are a malformed transcript on
    providers that require alternating roles.
    """
    messages = list(request.messages)
    idx = next(
        (i for i in range(len(messages) - 1, -1, -1) if messages[i].role == "user"),
        None,
    )
    if idx is None:
        messages.append(Message(role="user", parts=[MessagePart(text=directive)]))
        return request.model_copy(update={"messages": messages})

    parts = list(messages[idx].parts)
    tail = next((j for j in range(len(parts) - 1, -1, -1) if parts[j].text), None)
    if tail is None:
        parts.append(MessagePart(text=directive))
    else:
        parts[tail] = parts[tail].model_copy(
            update={"text": f"{parts[tail].text}\n\n{directive}"}
        )
    messages[idx] = messages[idx].model_copy(update={"parts": parts})
    return request.model_copy(update={"messages": messages})
