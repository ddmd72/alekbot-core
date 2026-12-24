from __future__ import annotations

from typing import Dict, Optional, Any, Callable, TYPE_CHECKING

from ..domain.config_resolution import EffectiveConfig
from ..domain.exceptions import UnsupportedProviderError
from ..domain.llm import CacheLifetime
from ..domain.project import ProjectExecutionSetting
from ..domain.user import PerformanceTier, lift_to_floor
from ..ports.llm_port import LLMPort, AgentExecutionContext
from ..ports.deep_research_port import DeepResearchPort
from ..ports.image_generation_port import ImageGenerationPort
from ..ports.video_generation_port import VideoGenerationPort
from ..ports.prompt_cache_strategy_port import PromptCacheStrategyPort
from ..ports.provider_resilience_port import ProviderResiliencePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .provider_registry import ProviderRegistry
    from ..domain.llm import PromptCacheConfig
    from ..domain.complexity_settings import ComplexitySettings

# Backward-compat re-export: importers of agent_context_builder still work unchanged.
__all__ = ["AgentExecutionContext", "AgentContextBuilder"]

# The model a project of the type (its value) runs on under this setting, in the place of the one its tier names; None:
# the tier's own.
TypeModel = Callable[[str, ProjectExecutionSetting], Optional[str]]


def no_type_model(_project_type: str, _setting: ProjectExecutionSetting) -> Optional[str]:
    """The default source: no type has a model of its own."""
    return None


class AgentProviderStrategy:
    """
    Defines default providers and allowed overrides for different agent types.

    Keys per entry: `default_provider`, `allowed_providers`, `required_capabilities`, `fallback` (the provider
    BaseAgent._call_llm fails over to on a FAILOVER_TRIGGER_TYPES error, or None) and, optionally, `fallback_tier`
    (the PerformanceTier the fallback's model is resolved at; absent = the primary's tier).
    """
    STRATEGIES = {
        "router": {
            "default_provider": "gemini",
            "allowed_providers": ["grok", "gemini", "openai"],
            "required_capabilities": ["fast_inference"],
            "fallback": "gemini"
        },
        # The project pilot's selectors: RouterAgent's providers (one structured JSON reply, schema enforced natively).
        "playbook_selector": {
            # gpt-6-luna at ECO without reasoning (owner, 2026-12-05: the selector lab put it first — clean on chat
            # turns, no failed calls); Haiku is the fallback.
            "default_provider": "openai",
            "allowed_providers": ["openai", "claude", "gemini", "grok"],
            "required_capabilities": ["fast_inference"],
            "fallback": "claude"
        },
        "quick": {
            "default_provider": "claude",
            "allowed_providers": ["grok", "gemini", "claude", "openai"],
            "required_capabilities": ["native_tools"],
            "fallback": "gemini"
        },
        "smart": {
            "default_provider": "gemini",
            "allowed_providers": ["claude", "openai", "gemini", "grok"],
            "required_capabilities": ["tool_orchestration"],
            "fallback": "gemini"
        },
        "web_search": {
            "default_provider": "openai",
            "allowed_providers": ["openai", "gemini", "claude"],
            "required_capabilities": ["native_tools"],
            "fallback": "gemini"
        },
        # No cross-provider fallback by owner ruling 2026-10-23 (P9 D8): memory quality over availability.
        "consolidation": {
            "default_provider": "claude",
            "allowed_providers": ["claude", "gemini", "openai"],
            "required_capabilities": ["context_caching"],
            "fallback": None
        },
        # The memory-search slots call (one structured JSON reply): Claude only, so the pinned Haiku id is
        # always sent to a Claude provider whatever the user's provider preference. The router's slots call does
        # not use this entry: it runs on the router's own context.
        "fact_query_slots": {
            "default_provider": "claude",
            "allowed_providers": ["claude"],
            "required_capabilities": [],
            "fallback": None
        },
        # The fact profiler (FACT_PROFILE_RFC §4.1): one structured call per fact, pinned to Claude. No cross-provider
        # fallback: memory quality over availability, owner ruling 2026-10-23 (P9 D8).
        "fact_profiler": {
            "default_provider": "claude",
            "allowed_providers": ["claude"],
            "required_capabilities": [],
            "fallback": None
        },
        # The email card writer (email index v2): one structured call per mail on the pinned Gemini Flash-Lite the
        # probe measured. No fallback: an outage leaves the card pending (RFC 6.3), and a fallback model would write
        # cards of another measured quality.
        "email_card": {
            "default_provider": "gemini",
            "allowed_providers": ["gemini"],
            "required_capabilities": [],
            "fallback": None
        },
        # The end-of-call note (VOICE_COMPANION_RFC §4.9). Same providers as "quick", the strategy it used to inherit,
        # but no cross-provider fallback by owner ruling 2026-10-23 (P9 D8): a lost call note is an accepted trade-off
        # (rarely critical; the failure posts an ops alert in voice_control_plane_app), cheaper than a second
        # summarizer with its own prompt and quality.
        "lelik_summarizer": {
            "default_provider": "claude",
            "allowed_providers": ["grok", "gemini", "claude", "openai"],
            "required_capabilities": ["native_tools"],
            "fallback": None
        },
        "postprocessing": {
            "default_provider": "gemini",
            "allowed_providers": ["gemini"],   # locked: response_schema is Gemini-only
            "required_capabilities": ["fast_inference"],
            "fallback": "gemini"
        },
        # Memory search key formulation: response_mime_type="application/json" is Gemini-only.
        # Claude/OpenAI ignore it and wrap JSON in markdown → parse failure.
        "facts_memory": {
            "default_provider": "gemini",
            "allowed_providers": ["gemini"],
            "required_capabilities": ["fast_inference"],
            "fallback": None
        },
        "email_classifier": {
            "default_provider": "gemini",
            "allowed_providers": ["gemini"],
            "required_capabilities": ["native_tools"],
            "fallback": "gemini"
        },
        "email_search": {
            "default_provider": "gemini",
            "allowed_providers": ["gemini"],
            "required_capabilities": ["native_tools"],
            "fallback": "gemini"
        },
        # code_execution is Gemini-only (sandbox Python execution).
        # Lelik's fast lookup (VOICE_COMPANION_RFC §4.15.1): Gemini ECO + Google Search, ~2 s.
        "web_search_light": {
            "default_provider": "gemini",
            "allowed_providers": ["gemini", "openai", "claude"],
            "required_capabilities": ["native_tools"],
            "fallback": None
        },
        "compute": {
            "default_provider": "gemini",
            "allowed_providers": ["gemini"],
            "required_capabilities": ["native_tools"],
            "fallback": None
        },
        # MCP-backed: provider-agnostic. MCP tools passed as FunctionDeclaration
        # dicts — adapters convert natively, so any native_tools provider works.
        # Default OpenAI (BALANCED → gpt-5.4-mini): nano was too weak for multi-turn
        # tool synthesis; mini adds reasoning quality while thinking="low" keeps
        # latency bounded. Tier pinned to BALANCED via _DEFAULT_AGENT_TIERS.
        "maps_search": {
            "default_provider": "openai",
            "allowed_providers": ["openai", "gemini", "claude"],
            "required_capabilities": ["native_tools"],
            "fallback": None
        },
        # Claude Haiku 5.5 (ECO) with thinking "low" (owner decision 2026-12-22, measured on invented task lists
        # against Gemini 3.8 Flash). The Gemini fallback is resolved by `fallback_tier` at BALANCED (gemini-3.8-flash), not at the
        # agent's ECO tier, which on Gemini is flash-lite.
        "tasks": {
            "default_provider": "claude",
            "allowed_providers": ["gemini", "claude"],
            "required_capabilities": ["native_tools"],
            "fallback": "gemini",
            "fallback_tier": PerformanceTier.BALANCED,
        },
        # The drive specialist (DRIVE_SPECIALIST_RFC §5.1): Claude BALANCED (claude-sonnet-5-5), adaptive thinking at
        # medium. The fallback is OpenAI at PERFORMANCE (gpt-6.2-sol; OpenAI's BALANCED is luna). It covers provider
        # errors on the FIRST call only: after a tool turn the transcript is provider-locked and BaseAgent raises
        # instead of failing over. It does NOT guard against Sonnet 5.5's filler-tool stall
        # (decisions/sonnet55_adaptive_thinking_stall.md): that is bounded by DRIVE.max_turns and the soft deadline,
        # and a turn-cap exit is logged at ERROR and alerted (DriveAgent).
        "drive": {
            "default_provider": "claude",
            "allowed_providers": ["claude", "openai"],
            "required_capabilities": ["native_tools"],
            "fallback": "openai",
            "fallback_tier": PerformanceTier.PERFORMANCE,
        },
        # The task specialist (EXTERNAL_TASK_QUEUE_RFC §5.3): Claude BALANCED, thinking low. Any native-tools provider
        # can carry it: the brief is copied and checked in code, not trusted to the model.
        "external_tasks": {
            "default_provider": "claude",
            "allowed_providers": ["claude", "openai", "gemini"],
            "required_capabilities": ["native_tools"],
            "fallback": "openai",
        },
        # The projects specialist (alek-ops design project_conversational_management.md): a tool loop like the task
        # specialist's; its proposals are checked in code.
        "projects": {
            "default_provider": "claude",
            "allowed_providers": ["claude", "openai", "gemini"],
            "required_capabilities": ["native_tools"],
            "fallback": "openai",
        },
        "notes": {
            "default_provider": "openai",
            "allowed_providers": ["openai", "gemini", "claude"],
            "required_capabilities": ["native_tools"],
            "fallback": "gemini"
        },
        # Deep analytical work: domain decomposition, competency scoring. Reasoning model.
        "domain_researcher": {
            "default_provider": "openai",
            "allowed_providers": ["openai", "claude", "gemini"],
            "required_capabilities": [],
            "fallback": "gemini"
        },
        # Deep research uses DeepResearchPort (not LLMPort) — AgentContextBuilder.build() is
        # NOT called for this agent type. This entry exists solely for unified default/allowed
        # provider declaration. UserAgentFactory reads default_provider from here.
        "deep_research": {
            "default_provider": "claude",
            "allowed_providers": ["claude"],
            "required_capabilities": [],
            "fallback": None
        },
        # Claude is best for structured JSON layout with complex document content.
        # No tool calling needed — single LLM call, pure JSON output.
        "doc_planner": {
            "default_provider": "claude",
            "allowed_providers": ["claude", "gemini", "openai"],
            "required_capabilities": [],
            "fallback": "gemini"
        },
        # Claude is best for code generation (docx npm JS script).
        "doc_generator": {
            "default_provider": "claude",
            "allowed_providers": ["claude", "gemini", "openai"],
            "required_capabilities": [],
            "fallback": "gemini"
        },
        # PDF generator: Gemini BALANCED for HTML+CSS code generation.
        "pdf_generator": {
            "default_provider": "gemini",
            "allowed_providers": ["claude", "gemini", "openai"],
            "required_capabilities": [],
            "fallback": "claude"
        },
        # HTML page generator: Gemini PERFORMANCE for max-quality single-pass page generation.
        # grok-4.6 became the default 2026-08-15 on owner judgement of output quality,
        # backed by a same-input measurement (scripts/html_page/ab_grok.py replaying the
        # real briefing delegation): $0.1332 vs gemini-pro-latest's $0.1999 (0.67x) for
        # 229s vs 120s. The extra latency is acceptable because create_html_page is an
        # ASYNC intent — nobody waits on it. Fallback is gemini, the previous default
        # and the only provider with a proven track record on these pages.
        "html_page": {
            "default_provider": "grok",
            "allowed_providers": ["grok", "gemini", "claude", "openai"],
            "required_capabilities": [],
            "fallback": "gemini"
        },
        # Drive indexer agents (USER_DRIVE_INDEXING_RFC §24.2, D7 rev 3.17): a PDF window or an image in, structured
        # JSON out. The primary is a configuration switch; the pick is checked live on the owner's files. Fallback:
        # Gemini Flash (owner decision 2026-10-13) — `fallback_tier` resolves it at BALANCED (gemini-3.8-flash), not
        # at the agents' ECO tier, which on Gemini is flash-lite. Only when both fail is it an outage that defers
        # model work (§24.8). An account-level 4xx on the primary is not failed over (LLMClientError).
        # The reader defaults to OpenAI (gpt-6-luna at ECO) with triage: one provider for both drive model calls,
        # the one the live check (2026-10-13) found exact.
        "drive_reader": {
            "default_provider": "openai",
            "allowed_providers": ["claude", "openai"],   # gemini is the fallback only, never a primary
            "required_capabilities": ["vision"],
            "fallback": "gemini",
            "fallback_tier": PerformanceTier.BALANCED,
        },
        # The owner inbox's secretary (decisions/inbox_secretary.md): a letter's text and files in, a Markdown record
        # out. The owner chose Gemini Flash as the primary on 2026-12-16 (gemini-3.8-flash at BALANCED, set by its
        # default tier in `_DEFAULT_AGENT_TIERS`); the fallback is OpenAI gpt-6-luna, which `fallback_tier` ECO resolves
        # (applied as written: `_build` reads it for any fallback, below or above the primary's tier). If the owner
        # switches the secretary to OpenAI in the Cabinet, the fallback equals the primary and `_build` skips it: the
        # secretary then has no fallback. Both providers cache the shared prompt prefix implicitly.
        "inbox_secretary": {
            "default_provider": "gemini",
            "allowed_providers": ["gemini", "openai", "claude"],
            "required_capabilities": ["vision"],
            "fallback": "openai",
            "fallback_tier": PerformanceTier.ECO,
        },
        # Triage defaults to OpenAI (gpt-6-luna at ECO): in the live check (2026-10-13) Claude Haiku 5.5 shifted the
        # captions of a 16-image batch by one image in 1 call of 5 (11 captions on the wrong files); Luna shifted
        # none in 8, at a third of the cost.
        "drive_triage": {
            "default_provider": "openai",
            "allowed_providers": ["claude", "openai"],   # gemini is the fallback only, never a primary
            "required_capabilities": ["vision"],
            "fallback": "gemini",
            "fallback_tier": PerformanceTier.BALANCED,
        },
        # Search v2 enrichment (USER_DRIVE_INDEXING_RFC §25.4.4): the profiler (one profile per text file) and the
        # passage hints (doc2query) resolve like the reader without vision — OpenAI gpt-6-luna at ECO by default, the
        # Claude switch, Gemini Flash (BALANCED) as the fallback only.
        "drive_profiler": {
            "default_provider": "openai",
            "allowed_providers": ["claude", "openai"],   # gemini is the fallback only, never a primary
            "required_capabilities": [],
            "fallback": "gemini",
            "fallback_tier": PerformanceTier.BALANCED,
        },
        "drive_passages": {
            "default_provider": "openai",
            "allowed_providers": ["claude", "openai"],   # gemini is the fallback only, never a primary
            "required_capabilities": [],
            "fallback": "gemini",
            "fallback_tier": PerformanceTier.BALANCED,
        },
        # Image generation: text-LLM axis (prompt-crafting call) — see
        # resolve_image_generation_context() below for the image-rendering axis,
        # which uses the SAME resolved provider name against a separate registry.
        # RFC §6 decision #8: grok-only, no fallback (no second image adapter yet).
        "image_generation": {
            "default_provider": "grok",
            "allowed_providers": ["grok"],
            "required_capabilities": [],
            "fallback": None,
        },
        # Video generation: text-LLM axis — see resolve_video_generation_context()
        # below for the video-rendering axis, which uses the SAME resolved provider
        # name against a separate registry. grok-only, no fallback.
        "video_generation": {
            "default_provider": "grok",
            "allowed_providers": ["grok"],
            "required_capabilities": [],
            "fallback": None,
        },
    }

    @classmethod
    def get_strategy(cls, agent_type: str) -> Dict[str, Any]:
        """Get strategy for agent type. Defaults to 'quick' if unknown."""
        return cls.STRATEGIES.get(agent_type, cls.STRATEGIES["quick"])


class AgentContextBuilder:
    """
    Service that builds AgentExecutionContext based on the user's resolved model settings and agent type.

    `config` everywhere is the user's `EffectiveConfig` (`ConfigurationService.effective_for`: USER → ACCOUNT → SYSTEM
    → built-in, resolved once per agent build); its typed accessors give the agent's tier, provider, model pin and
    Smart's complexity settings. Follows the strategy defined in AgentProviderStrategy and uses ProviderRegistry
    to resolve concrete LLMPort instances.
    """

    def __init__(
        self,
        registry: ProviderRegistry,
        resilience_port: ProviderResiliencePort,
        cache_strategy: Optional[PromptCacheStrategyPort] = None,
        caching_proxy_factory: Optional[Callable[[LLMPort, PromptCacheConfig], LLMPort]] = None,
        alerting_proxy_factory: Optional[Callable[[LLMPort], LLMPort]] = None,
        type_model: TypeModel = no_type_model,
    ):
        self.registry = registry
        self._resilience_port = resilience_port
        self._cache_strategy = cache_strategy
        self._caching_proxy_factory = caching_proxy_factory
        self._alerting_proxy_factory = alerting_proxy_factory
        self.type_model = type_model    # the model a project type runs on in its tier's place, read at each run

    def resolve_provider_name(self, agent_type: str, config: EffectiveConfig) -> str:
        """
        The provider name for agent_type: the resolved per-agent provider (`config.agent_provider`, USER → ACCOUNT →
        SYSTEM → the strategy default) when it is in the strategy's `allowed_providers`, else the strategy default.

        Shared by build() (LLM context) and external callers that need only the name
        (e.g. UserAgentFactory resolving DeepResearchPort providers).
        """
        strategy = AgentProviderStrategy.get_strategy(agent_type)
        provider_name = strategy["default_provider"]

        # The accessor folds names to lowercase: the registry keys and strategy allowed_providers are lowercase, so a
        # stored value like "openAI" must be folded — otherwise it fails the membership check (silently ignored) OR
        # reaches the registry and 400s "Provider 'openAI' not registered". (Incident 2026-07-13.)
        agent_provider = config.agent_provider(agent_type)
        if agent_provider and agent_provider in strategy["allowed_providers"]:
            provider_name = agent_provider

        return provider_name

    def build(
        self,
        agent_type: str,
        config: EffectiveConfig,
        cache_lifetime: CacheLifetime = CacheLifetime.STANDARD,
    ) -> AgentExecutionContext:
        """
        Build execution context for a specific agent and user.

        Resolution order:
        1. Get strategy for agent_type.
        2. Determine provider: the resolved per-agent provider if allowed, else the strategy default.
        3. Determine tier: the resolved per-agent tier (`_DEFAULT_AGENT_TIERS`, else ECO, under the levels).
        4. Determine model: the resolved model pin OR provider-specific mapping for tier.
        """
        provider_name = self.resolve_provider_name(agent_type, config)
        tier = config.agent_tier(agent_type)
        return self._build(agent_type, config, provider_name, tier, cache_lifetime)

    def resolve_for_task(
        self,
        agent_type: str,
        config: EffectiveConfig,
        settings: "ComplexitySettings",
        cache_lifetime: CacheLifetime = CacheLifetime.STANDARD,
        apply_model_pin: bool = True,
        project: bool = False,
    ) -> AgentExecutionContext:
        """
        Build execution context using dynamically resolved complexity settings.
        Overrides tier and (optionally) provider; all other logic identical to build().
        ``apply_model_pin=False`` ignores the owner's main model pin: a project's own execution setting (provider and
        tier chosen for that channel) must not be replaced by a model the owner pinned for the main Smart.
        ``project=True`` (a project run) lifts the tier to the provider's ``project_tier_floor`` (``_build``).
        """
        provider_name = settings.provider_override or self.resolve_provider_name(agent_type, config)
        return self._build(
            agent_type, config, provider_name, settings.tier or config.agent_tier(agent_type), cache_lifetime,
            apply_model_pin=apply_model_pin, project=project,
        )

    def resolve_next_provider(
        self,
        agent_type: str,
        config: EffectiveConfig,
        tier: PerformanceTier,
        attempted: set[str],
        cache_lifetime: CacheLifetime = CacheLifetime.STANDARD,
        apply_model_pin: bool = True,
        project: bool = False,
    ) -> Optional[AgentExecutionContext]:
        """Resolve a full execution context on the next allowed provider not yet
        attempted and whose breaker is closed, preserving ``tier``.

        Powers cross-provider execution retry (provider rotation): on a terminal
        ``TranscriptLockedError`` the orchestrator re-runs from scratch on another
        provider at the SAME tier. Each provider resolves its own tier→model via
        ``get_model_for_tier`` — no equivalence map. Walks
        ``AgentProviderStrategy.allowed_providers`` in declared order, skipping
        providers already tried and any with an open breaker.

        Reuses ``_build`` (canonical assembly: caching / alerting / resilience /
        single-provider fallback all wired); a provider that fails to resolve is
        skipped, mirroring the single-fallback path in ``_build``. Note ``_build``
        applies ``config.model_pin`` — a cross-provider model pin carries
        over (rare) — unless ``apply_model_pin`` is False (a project turn: its own setting wins).

        Returns ``None`` when every allowed provider is exhausted (caller then
        drops to the Quick fallback).

        ``cache_lifetime`` is carried into ``_build`` so a rotated project turn keeps its long cache lifetime, and
        ``project`` so it keeps the next provider's tier floor.
        """
        strategy = AgentProviderStrategy.get_strategy(agent_type)
        for name in strategy["allowed_providers"]:
            if name in attempted:
                continue
            if self._resilience_port.is_provider_open(name):
                continue
            try:
                return self._build(agent_type, config, name, tier, cache_lifetime, apply_model_pin, project)
            except Exception:
                logger.warning(
                    "llm_rotation_provider_unavailable",
                    extra={
                        "event": "llm_rotation_provider_unavailable",
                        "agent_type": agent_type,
                        "rotation_provider": name,
                    },
                )
        return None

    def _build(
        self,
        agent_type: str,
        config: EffectiveConfig,
        provider_name: str,
        tier: PerformanceTier,
        cache_lifetime: CacheLifetime = CacheLifetime.STANDARD,
        apply_model_pin: bool = True,
        project: bool = False,
    ) -> AgentExecutionContext:
        """Shared context assembly for build() and resolve_for_task().

        A project run (``project``) runs each provider at its ``project_tier_floor`` or above (``lift_to_floor``): a
        setting, a rotation or a fallback whose tier would land on a model the provider rules out for project work
        lands on the floor's model instead. The context's ``tier`` is the tier that ran."""
        strategy = AgentProviderStrategy.get_strategy(agent_type)
        # Defensive normalization: covers every caller, incl. resolve_for_task's
        # `settings.provider_override` (rotation/execution overrides) which bypasses
        # resolve_provider_name. Registry keys are lowercase — fold before lookup.
        provider_name = provider_name.lower() if isinstance(provider_name, str) else provider_name
        provider = self.registry.get(provider_name)
        capabilities = provider.get_capabilities()
        if project:
            tier = lift_to_floor(tier, capabilities.project_tier_floor)

        model_override = config.model_pin(agent_type) if apply_model_pin else None
        model_name = model_override or provider.get_model_for_tier(tier)

        # Apply caching strategy (transparent to agents)
        if self._cache_strategy and self._caching_proxy_factory:
            cache_config = self._cache_strategy.resolve(agent_type, capabilities, cache_lifetime)
            if cache_config:
                provider = self._caching_proxy_factory(provider, cache_config)

        # Wrap with alerting (outermost — sees errors from the real provider call).
        if self._alerting_proxy_factory:
            provider = self._alerting_proxy_factory(provider)

        # Resolve fallback provider from strategy (used by BaseAgent on 429/503).
        # Fallback gets raw provider without caching — cache is useless when switching providers.
        fallback_name = strategy.get("fallback")
        fallback_llm = None
        fallback_model_name = None
        resolved_fallback_name = None
        if fallback_name and fallback_name != provider_name:
            try:
                fb_raw = self.registry.get(fallback_name)
                fallback_llm = self._alerting_proxy_factory(fb_raw) if self._alerting_proxy_factory else fb_raw
                # A strategy may pin the fallback's tier (the drive agents: Gemini Flash, not ECO's flash-lite);
                # otherwise the fallback runs at the primary's tier.
                fallback_tier = strategy.get("fallback_tier") or tier
                if project:
                    fallback_tier = lift_to_floor(fallback_tier, fb_raw.get_capabilities().project_tier_floor)
                fallback_model_name = fb_raw.get_model_for_tier(fallback_tier)
                resolved_fallback_name = fallback_name
            except Exception:
                logger.warning(
                    "llm_fallback_provider_unavailable",
                    extra={
                        "event": "llm_fallback_provider_unavailable",
                        "agent_type": agent_type,
                        "fallback_provider": fallback_name,
                    },
                )

        return AgentExecutionContext(
            agent_type=agent_type,
            provider=provider,
            model_name=model_name,
            tier=tier,
            capabilities=capabilities,
            provider_name=provider_name,
            cache_lifetime=cache_lifetime,
            fallback_provider=fallback_llm,
            fallback_model_name=fallback_model_name,
            fallback_provider_name=resolved_fallback_name,
            resilience_port=self._resilience_port,
        )

    def resolve_async_context(
        self,
        agent_type: str,
        job_registry: ProviderRegistry,
        config: EffectiveConfig,
    ) -> tuple[DeepResearchPort, PerformanceTier, str]:
        """
        Build execution context for an async job agent (DeepResearchPort-backed).

        Uses the same provider resolution as build() for LLMPort.
        Model selection is intentionally NOT done here — it is an adapter-internal
        concern. The adapter maps PerformanceTier → model name via its own MODEL_TIERS
        dict (or a construction-time override from environment config).

        A per-agent override naming a provider outside the strategy's `allowed_providers` raises
        UnsupportedProviderError instead of resolving to the default: for deep research a stale
        "openai" (its adapter is removed) must fail the request, never run silently on Claude.

        Returns:
            (job_port, tier, provider_name)
        """
        override = config.agent_provider(agent_type)
        if override and override not in AgentProviderStrategy.get_strategy(agent_type)["allowed_providers"]:
            raise UnsupportedProviderError(agent_type, override)
        provider_name = self.resolve_provider_name(agent_type, config)
        job_port: DeepResearchPort = job_registry.get(provider_name)
        tier = config.agent_tier(agent_type)
        return job_port, tier, provider_name

    def resolve_image_generation_context(
        self,
        agent_type: str,
        image_registry: "ProviderRegistry",
        config: EffectiveConfig,
    ) -> tuple[ImageGenerationPort, str]:
        """
        Resolve an ImageGenerationPort for the image-rendering axis.

        Mirrors resolve_async_context() (DeepResearchPort) — reuses the same
        provider-name resolution as the text-LLM axis (same
        agent_type strategy entry), but looks the name up in a separate,
        dedicated registry. See docs/10_rfcs/IMAGE_GENERATION_RFC.md §3.7.

        Returns:
            (port, provider_name)
        """
        provider_name = self.resolve_provider_name(agent_type, config)
        port: ImageGenerationPort = image_registry.get(provider_name)
        return port, provider_name

    def resolve_video_generation_context(
        self,
        agent_type: str,
        video_registry: "ProviderRegistry",
        config: EffectiveConfig,
    ) -> tuple[VideoGenerationPort, str]:
        """
        Resolve a VideoGenerationPort for the video-rendering axis.

        Mirrors resolve_image_generation_context() exactly — same
        provider-name resolution as the text-LLM axis (same agent_type strategy
        entry), looked up in a separate, dedicated registry. See
        docs/10_rfcs/VIDEO_GENERATION_RFC.md §3.6.

        Returns:
            (port, provider_name)
        """
        provider_name = self.resolve_provider_name(agent_type, config)
        port: VideoGenerationPort = video_registry.get(provider_name)
        return port, provider_name
