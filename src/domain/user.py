from enum import Enum
from typing import Dict, List, Optional, Any, Sequence, Tuple, TYPE_CHECKING
from datetime import datetime, timezone
from uuid import uuid4
from pydantic import BaseModel, Field
from .fact_domains import config_key, voice_open_default
from .language import LanguageCode
from .task_complexity import TaskComplexity

if TYPE_CHECKING:
    from .complexity_settings import ComplexitySettings

class UserTier(str, Enum):
    FREE = "free"
    PRO = "pro"
    ENTERPRISE = "enterprise"
    ADMIN = "admin"

class LLMProvider(str, Enum):
    GEMINI = "gemini"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GROK = "grok"


# ============================================================================
# NEW Provider Refactor Session 2: Performance tier abstraction
# Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
# Purpose: Decouple agent performance requirements from model strings
# RFC: docs/architecture/rfcs/PROVIDER_SPLIT_RFC.md Section 2
# ==========================================================================
class PerformanceTier(str, Enum):
    ECO = "eco"
    BALANCED = "balanced"
    PERFORMANCE = "performance"
    ULTRA = "ultra"
    # Reserved slots — default to ECO models in all adapters.
    # Use via UserBotConfig.agent_tiers or complexity_settings_overrides
    # to plug in experimental / provider-specific models as needed.
    TIER1 = "tier1"
    TIER2 = "tier2"
    TIER3 = "tier3"


# ============================================================================
# NEW Provider Refactor Session 3: Prompt preferences abstraction
# Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
# Purpose: Centralize prompt customization settings
# ============================================================================
class PromptPreferences(BaseModel):
    """User preferences for prompt customization."""
    # NOTE: Semantic meaning of custom_kernel_* fields is not fully documented.
    # These fields are actively used by UserPromptBuilder but may need clarification.
    # Keep for now pending usage verification.
    custom_kernel_id: Optional[str] = None
    custom_kernel_light_id: Optional[str] = None
    custom_examples_id: Optional[str] = None
    custom_anchors_id: Optional[str] = None
    custom_instructions: Optional[str] = None
    language: str = "uk"
    vibe: str = "friendly"  # friendly, professional, witty

# Registry keys (fact_domains.py) Lelik's call-start prompt carries by default: the registry's
# `voice_open` domains (FACT_PROFILE_RFC §6 row 4); the built-in of the `voice_fact_domains` setting.
DEFAULT_VOICE_FACT_DOMAINS = voice_open_default()
# The default stored before the registry (owner decision 2026-10-21); a stored list equal to it
# reads as DEFAULT_VOICE_FACT_DOMAINS (voice_domain_keys).
LEGACY_DEFAULT_VOICE_FACT_DOMAINS = ("biographical", "preference")


def voice_domain_keys(stored: Optional[Sequence[str]]) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """Lelik's voice list as registry keys, and the stored values that map to none (fact profile RFC §6 row 4): how
    the resolved `voice_fact_domains` is read (`EffectiveConfig.voice_domain_keys`).

    None (no level sets it) is the registry default; a stored list equal to the old default (in any order) reads as the
    registry default; any other value maps through `config_key` (a registry key to itself, an old fact-domain value to
    the keys that replace it). An empty list carries no fact.
    """
    if stored is None:
        return voice_open_default(), ()
    values = list(stored)
    if sorted(values) == sorted(LEGACY_DEFAULT_VOICE_FACT_DOMAINS):
        return voice_open_default(), ()
    keys: List[str] = []
    unknown: List[str] = []
    for value in values:
        mapped = config_key(value)
        if not mapped:
            unknown.append(value)
        keys.extend(key for key in mapped if key not in keys)
    return tuple(keys), tuple(unknown)

# The built-in tier of each agent type: the tier family's built-in (`model_settings.model_built_ins`), under the
# USER, ACCOUNT and SYSTEM levels; an agent type absent here runs at the stored `default_tier` (ECO unless set). Add new agent
# types here.
_DEFAULT_AGENT_TIERS: Dict[str, "PerformanceTier"] = {
    "router": PerformanceTier.ECO,
    "quick": PerformanceTier.ECO,
    "smart": PerformanceTier.PERFORMANCE,
    # PERFORMANCE → claude-sonnet-4-6. Required for consolidation:
    # BALANCED on Claude mapped to Haiku 4.5 (until 2026-10-08), which lacks extended-thinking
    # effort support → 400 invalid_request_error. Sonnet 4.6 is sufficient
    # quality-wise; opus-4-7 was 5x more expensive without proportional gain.
    # Multi-turn cache markers in the Claude adapter (cache_last_message +
    # sliding rolling window) further offset cost on later turns.
    "consolidation": PerformanceTier.PERFORMANCE,
    # Same judgment-call quality bar as consolidation (extraction is a
    # deliberate "what's worth remembering" decision, not mechanical work).
    "tutor_extractor": PerformanceTier.PERFORMANCE,
    # RFC docs/10_rfcs/VOICE_COMPANION_RFC.md §4.9: "Bulk noisy-text summarization
    # is a cheap-tier job" — unlike tutor_extractor, this is mechanical
    # end-of-call summarization, not a judgment call about what to remember
    # (it has no CompanionRecord store to write judgment calls into at all).
    # Explicit pin, not left to fall through to the ECO fallback: not
    # manifest-registered (same as tutor_extractor), so
    # test_every_llm_agent_has_a_default_tier can't catch a missing entry here.
    "lelik_summarizer": PerformanceTier.ECO,
    # Stays BALANCED for the agent as a whole — this tier serves the `search_web` intent,
    # which is genuine multi-angle research. Measured 2026-07-29 on real user queries
    # (scripts/websearch/ab_user_queries.py): ECO/nano was 3.7x cheaper but returned 6.0
    # findings vs 7.9, dropped the OUTPUT_FORMAT JSON on 1 of 7, and ran 38.7s avg vs 18.7s
    # with a 79s outlier against a 90s agent timeout. The cheap tier is applied only to the
    # mechanical `fetch_url` intent — see WebSearchAgentConfig.fetch_url_tier.
    "web_search": PerformanceTier.BALANCED,
    # BALANCED → gpt-6-luna on OpenAI since 2026-10-03 (scripts/websearch/ab_maps_models.py --fresh:
    # on par with gpt-5.6-luna, no fabrication; it called tools on 5/5 geo queries vs luna's 2/5).
    # The history below is about gpt-5.6-luna. Was gpt-5.4-mini
    # until the GPT-5.6 tier remap on 2026-07-13 — maps moved model as a side effect of
    # that remap, not by decision. Latency stays bounded by thinking="low" + turn count,
    # not model size.
    #
    # Re-tested 2026-07-29 against cheap Gemini and OpenAI models on a purpose-built geo
    # suite through the real agent and live MCP (scripts/websearch/ab_maps_models.py).
    # Keep luna. The cheap models are cheap because they skip the work, and they fail
    # SILENTLY — the answer looks well-formed:
    #   • gemini-3.5-flash-lite ($0.30/$2.50, 2x faster) matches luna on small lookups
    #     (3 Lidl stores, 2 police stations — identical grounded facts), but on
    #     "top 10 museums by rating" it spent 3 tool calls where luna spent 13 and
    #     invented the numbers: review counts rounded as "27,000+"/"800+" where Maps
    #     returns 57,563/3,917, ratings off by 0.1-0.3, wrong street numbers — all under
    #     REAL place links. It also ignored "ranked by rating" and padded the list with a
    #     non-museum. Fabrication under a valid citation is the worst failure mode here.
    #   • gemini-3.6-flash is 5x DEARER than luna ($1.50/$7.50 plus more turns) and
    #     fabricated three alternative Porto→Munich routes with road names and tolls from
    #     memory, all sharing the single distance the route tool actually returned.
    #   • gpt-5.4-nano made ZERO tool calls across 6 queries while still emitting text —
    #     it does not register that it has tools. Confirms the original ECO rejection.
    # Only luna consistently states what the tools cannot answer (no showtimes, no route
    # alternatives) instead of filling the gap. Full analysis + the query suite live in
    # the harness; see also decisions/websearch_per_intent_tier.md for the sibling
    # per-intent split on web_search.
    "maps_search": PerformanceTier.BALANCED,
    "facts_memory": PerformanceTier.ECO,
    "email_search": PerformanceTier.ECO,
    "postprocessing": PerformanceTier.BALANCED,
    "email_classifier": PerformanceTier.BALANCED,
    "deep_research": PerformanceTier.BALANCED,       # BALANCED → claude-sonnet; ULTRA → claude-opus-4-8
    "doc_planner": PerformanceTier.PERFORMANCE,      # JSON layout spec — max quality
    "doc_generator": PerformanceTier.BALANCED,   # JS code generation + retries
    "pdf_generator": PerformanceTier.BALANCED,      # HTML+CSS generation → Puppeteer
    "html_page": PerformanceTier.PERFORMANCE,        # Full HTML+CSS+JS page — max quality
    "notes": PerformanceTier.PERFORMANCE,              # Multi-turn with chain delegation to compute
    "domain_researcher": PerformanceTier.PERFORMANCE, # Deep analytical reasoning (OpenAI o3/o4)
    "tutor": PerformanceTier.BALANCED,  # conversational chat, not deep reasoning — cost-appropriate default
    "web_search_light": PerformanceTier.ECO,  # one grounded call for a live phone call: latency first
    "compute": PerformanceTier.ECO,      # Gemini code_execution sandbox — mechanical, not reasoning-bound
    "tasks": PerformanceTier.BALANCED,   # Multi-turn CRUD over TasksProviderPort — real reasoning, not mechanical
    # The drive specialist (DRIVE_SPECIALIST_RFC §5.1): BALANCED → claude-sonnet-5-5 (owner decision 2026-10-22).
    "drive": PerformanceTier.BALANCED,
    # The task specialist (EXTERNAL_TASK_QUEUE_RFC §5.3): rare calls, the brief is copied verbatim and checked in code,
    # so a mid model is enough.
    "external_tasks": PerformanceTier.BALANCED,
    # Single LLM call crafts the Aurora prompt (RFC decision #1: full LLM agent
    # specifically because ECO-quality crafting degrades the technique clusters
    # — text-heavy layouts, asset-set style-locking — the RFC identified as
    # needing real reasoning). See decisions/agent_tier_default_enforcement.md.
    # Drive indexer agents (USER_DRIVE_INDEXING_RFC §24.2, §24.9): verbatim transcription and photo triage at
    # ≈ $0.0006 a page. ECO = claude-haiku-5-5 / gpt-6-luna ($0.10 / $0.50 per million tokens).
    "drive_reader": PerformanceTier.ECO,
    "drive_triage": PerformanceTier.ECO,
    # Search v2 enrichment (USER_DRIVE_INDEXING_RFC §25.4.4): a profile per text file, passage hints per chunk.
    "drive_profiler": PerformanceTier.ECO,
    "drive_passages": PerformanceTier.ECO,
    # The fact profiler (FACT_PROFILE_RFC §4.1): the model is pinned by FACT_PROFILER_MODEL, not by this tier; the tier
    # only satisfies the default-tier invariant.
    "fact_profiler": PerformanceTier.BALANCED,
    # The email card writer: the model is pinned by EMAIL_CARD_MODEL; the tier only satisfies the default-tier invariant.
    "email_card": PerformanceTier.ECO,
    "image_generation": PerformanceTier.PERFORMANCE,
    "video_generation": PerformanceTier.PERFORMANCE,  # motion-prompt quality — same reasoning as image_generation
}
# Every entry here was missing until 2026-08-23 for "compute"/"tasks"/"image_generation" —
# each agent fell through silently to the user's default tier (ECO unless the user configured
# otherwise) with no error, no log line, nothing. NEW_AGENT_PLAYBOOK.md's "Which
# PerformanceTier?" question never told implementers to add the answer HERE. Every agent_type
# in agent_manifest.ALL_DESCRIPTORS that makes an LLM call must have an entry — enforced by
# tests/unit/domain/test_user.py::test_every_llm_agent_has_a_default_tier.


class UserBotConfig(BaseModel):
    """Configuration for the user's personalized bot."""
    # ========================================================================
    # Provider Configuration
    # ========================================================================
    # ========================================================================
    # LEGACY Provider Refactor Session 16: Provider fields deprecated
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Reason: Domain must not contain infrastructure coupling per Master Spec §2.1
    # Use provider_preference instead (added in Session 9)
    # Removal: After UAT and full migration complete
    # ========================================================================
    # light_llm_provider: LLMProvider = LLMProvider.GEMINI
    # smart_llm_provider: LLMProvider = LLMProvider.ANTHROPIC

    # ========================================================================
    # LEGACY Provider Refactor Session 2: Model-based configuration
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Reason: Replaced by tier abstraction for provider independence
    # Removal: Session 10 after UserAgentFactory refactor completes
    # ========================================================================
    # light_model: str = "gemini-3-flash-preview"
    # full_model: str = "gemini-3-flash-preview"
    # smart_model: str = "models/gemini-3-pro-preview"

    # ========================================================================
    # NEW Provider Refactor Session 2: Tier-based configuration
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Abstract performance tier from provider-specific model strings
    # ========================================================================
    # The tier of an agent type with no `_DEFAULT_AGENT_TIERS` entry when no level sets one
    # (`EffectiveConfig.agent_tier`; CONFIG_OVERRIDE_HIERARCHY_RFC §5 S4 keeps it so no user's tier moves). Not a setting
    # of the area; the strip tool reports a stored value other than ECO.
    default_tier: PerformanceTier = PerformanceTier.ECO
    # The models group (USER: UserProfile.config, ACCOUNT: BillingAccount.account_defaults): per-agent tier, provider,
    # thinking effort and model pin, and Smart's settings per complexity, each a registry family
    # (`setting_registry.MODEL_SETTINGS`). Sparse: an absent member inherits; every consumer reads the resolved value
    # (`EffectiveConfig.agent_tier` / `agent_provider` / `agent_thinking` / `model_pin` / `complexity_settings`),
    # never these fields. A stored value equal to what it inherits is removed by `scripts/config/strip_inherited.py`.
    agent_tiers: Optional[Dict[str, PerformanceTier]] = Field(default_factory=dict)

    # ========================================================================
    # NEW Provider Refactor Session 9: Provider preference & model overrides
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Allow user-level provider choice and power-user model overrides
    # ========================================================================
    # Unread since S4 (a global provider between the per-agent one and the strategy default): the strip tool reports
    # every stored value for the owner to move into per-agent providers or drop; the field goes in S6.
    provider_preference: Optional[str] = None  # "gemini" | "claude" | "openai"
    
    # ========================================================================
    # NEW Session 2026-02-12: Per-agent provider selection
    # Purpose: Allow different providers for different agents (e.g., Gemini for router, Claude for smart)
    # ========================================================================
    agent_providers: Optional[Dict[str, str]] = None  # agent_type -> provider_name
    # agent_type -> thinking effort: "none"/"low"/"medium"/"high"/"xhigh". Each adapter maps it to
    # what its model accepts (e.g. Gemini xhigh → HIGH, gpt-6.1-sol none → low, Sonnet 4.6 xhigh → high).
    agent_thinking: Optional[Dict[str, str]] = None

    model_overrides: Dict[str, str] = Field(default_factory=dict)  # agent_type -> model name

    # ========================================================================
    # NEW Task Complexity Settings (RFC: TASK_COMPLEXITY_EXECUTION_SETTINGS_RFC)
    # ========================================================================
    complexity_settings_overrides: Dict[TaskComplexity, "ComplexitySettings"] = Field(default_factory=dict)

    temperature: float = 0.7
    
    # Prompt Overrides (Lineage IDs of custom components)
    # ========================================================================
    # LEGACY Provider Refactor Session 3: Scattered prompt overrides
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Reason: Replaced by centralized PromptPreferences model
    # Removal: Session 13 after PromptBuilder refactor completes
    # ========================================================================
    # custom_kernel_id: Optional[str] = None
    # custom_kernel_light_id: Optional[str] = None
    # custom_examples_id: Optional[str] = None
    
    # Feature Flags
    tools_enabled: List[str] = ["search_memory", "ask_web_search_agent"]
    is_paranoid_mode: bool = False  # Disables vector search, enables encryption

    # Per-intent availability override at this level (USER: UserProfile.config, ACCOUNT:
    # BillingAccount.account_defaults): only differences from the inherited value are stored; an absent intent
    # inherits (domain/config_resolution.py).
    intent_access: Dict[str, bool] = Field(default_factory=dict)

    # Consolidation Overrides
    consolidation_threshold: Optional[int] = None
    consolidation_batch_size: Optional[int] = None

    # Memory review (FACT_LIFECYCLE_RFC D6): days between reviews; None = the account default, then the system default.
    fact_review_interval_days: Optional[int] = None
    # Memory inbox (MCP_MEMORY_SUBMISSIONS_RFC §10.2): days between triage runs; None = the account default, then 1.
    memory_inbox_triage_interval_days: Optional[int] = None

    # ========================================================================
    # NEW Multi-Vector Search Session (2026-02-07): Search context limits
    # Plan: docs/SESSION_2026_02_07_MULTI_VECTOR_SEMANTIC_SEARCH.md
    # Purpose: Account-level control over semantic search context size
    # ========================================================================
    semantic_search_limit: Optional[int] = None  # enriched_context cap (default: 30)
    memory_search_limit: Optional[int] = None    # future: MemorySearchAgent
    
    # ========================================================================
    # NEW Biographical Cache Optimization (2026-02-07): Cache context limits
    # Plan: docs/SESSION_2026_02_07_BIOGRAPHICAL_CACHE_OPTIMIZATION.md
    # RFC: docs/10_rfcs/BIOGRAPHICAL_CACHE_MULTI_VECTOR_RFC.md
    # Purpose: Account-level control over biographical cache size
    # ========================================================================
    biographical_cache_limit: Optional[int] = None  # biographical facts (default: 50)
    principles_cache_limit: Optional[int] = None    # principles/anchors (default: 15)

    # ========================================================================
    # NEW History Optimization (2026-02-18): Tiered history loading
    # Purpose: Last N model turns use full_text, older turns use summary (text)
    # ========================================================================
    history_recent_full_turns: Optional[int] = None  # recent turns with full text (default: 5)

    # ========================================================================
    # Video Generation Cost Safeguard (2026-08-23)
    # RFC: docs/10_rfcs/VIDEO_GENERATION_RFC.md §3.11 decision #10
    # Purpose: a hard cap on generate_video's duration parameter. A setting of the registry
    # (`max_video_duration_s`, CONFIG_OVERRIDE_HIERARCHY_RFC §5 S5: SYSTEM, ACCOUNT, USER; at least 1):
    # None = not set at this level (the built-in is setting_registry.DEFAULT_MAX_VIDEO_DURATION_S).
    # ========================================================================
    max_video_duration_s: Optional[int] = None  # video generation duration cap (built-in: 10)

    # Timezone (IANA name, e.g. "Europe/Lisbon", "America/New_York")
    # Set via Cabinet UI. Used for: datetime injection in prompts, reminder due resolution, next_due computation.
    timezone: str = "UTC"

    # Location (free text, e.g. "Springfield"). Set via Cabinet UI.
    # Injected into knowledge_base {} for agent context (maps, weather, local awareness).
    location: Optional[str] = None

    # Language preferences (RFC: MULTILINGUAL_SUPPORT_RFC.md §4.2)
    # preferred_language: None = use system default for UI; Set = override UI language.
    # agent_mirror: True = bot responds in user's input language; False = always use effective language.
    preferred_language: Optional[LanguageCode] = None
    agent_mirror: bool = True

    # Languages the user may SPEAK in voice messages (ISO-639-1). Order is preserved but
    # means nothing to the recogniser — the provider calls them *possible* languages.
    # Deliberately not LanguageCode: that enum is the closed set of translated UI languages
    # (uk/en/fr/es) and cannot express a language the bot speaks no UI in, e.g. "ru".
    # None = let the provider auto-detect. Set via Cabinet UI.
    voice_languages: Optional[List[str]] = None

    # Registry keys (fact_domains.py) whose ordinary facts reach Lelik's call-start context: an
    # ALLOWLIST (decisions/lelik_warm_context.md; FACT_PROFILE_RFC §6 row 4). Everything else is
    # still reachable through his search_memory tool. A setting of the registry (`voice_fact_domains`,
    # CONFIG_OVERRIDE_HIERARCHY_RFC §5 S5): None = not set at this level (inherits; the built-in is
    # DEFAULT_VOICE_FACT_DOMAINS). Every consumer takes the resolved value, read by `voice_domain_keys`
    # (a stored old fact-domain value is mapped). Plain strings: a typo in a hand-edited Firestore doc must
    # not fail the whole config load — LelikPersonaService warns and ignores it. A stored doc carrying the
    # retired `voice_excluded_fact_domains` key still loads (pydantic ignores extra keys).
    voice_fact_domains: Optional[List[str]] = None

    # Realtime provider for voice calls, a key of domain.voice_provider_profile.VOICE_PROVIDER_PROFILES
    # ("xai" | "openai"). A setting of the registry (`voice_provider`): None = not set at this level (inherits;
    # the built-in is DEFAULT_VOICE_PROVIDER, VOICE_MULTI_PROVIDER_RFC §4.2); consumers take the resolved value.
    voice_provider: Optional[str] = None

    # Gmail auto-indexing schedule
    # gmail_auto_index: enable daily incremental indexing via Cloud Scheduler
    # gmail_auto_index_hour: local hour (0-23) in user's timezone when indexing fires
    gmail_auto_index: bool = False
    gmail_auto_index_hour: int = 8

    # Gmail daily email review
    # gmail_daily_review: enable daily Smart-agent inbox analysis
    # gmail_daily_review_hour: local hour (0-23) in user's timezone when review fires
    gmail_daily_review: bool = False
    gmail_daily_review_hour: int = 9

    # Drive indexing and transcription consent live on the drive connection (MULTI_DRIVE_RFC §3, §4.4:
    # `DriveConnection.indexing_enabled` / `transcribe_enabled`, set by DriveConnectionService).

    # Copy each finished deep research report (its HTML) to the user's drive
    # (decisions/deep_research_drive_copy.md). The Cabinet toggle is the explicit consent; off by default.
    # Read uncached at delivery.
    drive_copy_deep_research: bool = False

    # Deep Research: two-pass mode (second pass = critic reviews first result)
    deep_research_second_pass: bool = False

    # External task queue (EXTERNAL_TASK_QUEUE_RFC §5.10, D7, D12): set only by the operator, through the owner-only
    # administration area or a direct database write, never self-service. None = not set at this level (inherits; the
    # built-in is off, `setting_registry.EXTERNAL_TASKS_BUILT_IN`). Every consumer takes the resolved value
    # (`ConfigurationService.effective_for`), never this field; ExternalTaskService resolves it fresh on every operation.
    # A creation path leaves it None, and `scripts/config/strip_inherited.py` removes a stored value equal to the
    # inherited one.
    external_tasks_enabled: Optional[bool] = None
    
    # ========================================================================
    # NEW Biographical Keywords (2026-02-07): Configurable query keywords
    # Plan: docs/SESSION_2026_02_07_BIOGRAPHICAL_CACHE_REFACTORING.md
    # Purpose: 3-level resolution for biographical search query keywords
    # Backward compatible: If only query1 provided → use for all 3 queries
    # ========================================================================
    bio_keywords_query1: Optional[List[str]] = None  # Query 1: tags + metadata (e.g. ["identity", "name", "bio"])
    bio_keywords_query2: Optional[List[str]] = None  # Query 2: vector + tags (e.g. ["medical", "health"])
    bio_keywords_query3: Optional[List[str]] = None  # Query 3: vector + metadata (e.g. ["assets", "vehicles"])
    
    # ========================================================================
    # LEGACY Provider Refactor Session 3: Prompt UI preferences
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Reason: Replaced by centralized PromptPreferences model
    # Removal: Session 13 after PromptBuilder refactor completes
    # ========================================================================
    # language: str = "en"
    # response_style: str = "standard" # concise, standard, detailed

    # ========================================================================
    # NEW Provider Refactor Session 3: Centralized prompt preferences
    # Plan: docs/architecture/provider_refactor/PROVIDER_REFACTOR_EXECUTION_PLAN.md
    # Purpose: Single source of truth for prompt customization
    # ========================================================================
    prompt_preferences: PromptPreferences = Field(default_factory=PromptPreferences)


class UsageStats(BaseModel):
    """Resource usage tracking."""
    total_requests: int = 0
    total_tokens: int = 0
    last_request_at: Optional[datetime] = None
    
    # Daily counters (reset logic handled by service)
    daily_tokens: int = 0
    daily_requests: int = 0
    daily_reset_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class InactiveReason(str, Enum):
    """Why `UserProfile.is_active` is false, for the operator reading Firestore (CABINET_DEVICE_SESSIONS_RFC §7.8): the
    account lock fired by the duress code or by the fifth wrong facts PIN in a row (written with the flag in the facts
    PIN transaction), or the system owner's lock from the administration area (CONFIG_OVERRIDE_HIERARCHY_RFC §4.8).
    Cleared by the owner's unlock in that area, or by the operator who unlocks by hand."""
    DURESS = "duress"
    PIN_ATTEMPTS = "pin_attempts"
    OPERATOR = "operator"


class UserProfile(BaseModel):
    """Core user identity entity."""
    # Internal Identity
    user_id: str = Field(default_factory=lambda: str(uuid4()))
    email: Optional[str] = None
    display_name: str = "Anonymous"

    # ========================================================================
    # OAuth Multi-Tenant Session 1: OAuth identity integration
    # RFC: docs/10_rfcs/MULTI_TENANT_OAUTH_RFC.md
    # Purpose: Support external OAuth providers (Firebase, AWS Cognito, Okta)
    # ========================================================================
    external_user_id: Optional[str] = None  # OAuth identity: "firebase|abc123", "cognito|xyz789"
    auth_metadata: Optional[Dict[str, Any]] = None  # Provider-specific metadata (name, picture, etc.)

    # Platform Bindings (platform_name -> platform_user_id)
    # e.g., {"slack": "U123456", "telegram": "123456789"}
    platform_identities: Dict[str, str] = {}

    # Billing relationship (account-level quota & billing)
    account_id: Optional[str] = None

    # Configuration & State
    config: UserBotConfig = Field(default_factory=UserBotConfig)

    # ========================================================================
    # REMOVED OAuth Multi-Tenant Session 1: Moved to BillingAccount
    # RFC: docs/10_rfcs/MULTI_TENANT_OAUTH_RFC.md
    # Reason: Single source of truth - tier/usage tracked at account level
    # ========================================================================
    # usage: UsageStats = Field(default_factory=UsageStats)  # → BillingAccount.usage
    # tier: UserTier = UserTier.FREE  # → BillingAccount.tier

    # Metadata
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_active: bool = True
    # Set with is_active=false by the account lock (CABINET_DEVICE_SESSIONS_RFC §7.8); None for an active user and for
    # a user deactivated by hand.
    inactive_reason: Optional[InactiveReason] = None


# ============================================================================
# Pydantic v2: Resolve forward references
#
# UserBotConfig.complexity_settings_overrides uses "ComplexitySettings" as a
# forward ref. Python resolves it only after complexity_settings.py is imported.
# Importing that module here (at the tail of user.py, after all classes are
# defined) is safe: complexity_settings.py imports only PerformanceTier at the
# top (already defined) and UserBotConfig at its own tail (already defined here).
# Python's circular-import guard returns the partial module on re-entry — that is
# enough to let both files finish loading, after which model_rebuild() runs.
# ============================================================================
from . import complexity_settings as _cs  # noqa: F401, E402  — side effect: calls model_rebuild()
from .billing import BillingAccount  # noqa: F401, E402
