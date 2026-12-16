import pytest
from unittest.mock import AsyncMock, MagicMock

from src.services.agent_context_builder import AgentContextBuilder, AgentExecutionContext
from src.services.provider_registry import ProviderRegistry
from src.domain.llm import CacheLifetime
from src.services.prompt_cache_strategy import PromptCacheStrategy
from src.services.caching_llm_proxy import CachingLLMProxy
from src.domain.user import UserBotConfig, PerformanceTier
from src.ports.llm_port import LLMPort, ProviderCapabilities
from src.ports.image_generation_port import GeneratedImage, ImageGenerationPort
from src.ports.video_generation_port import VideoGenerationPort, VideoPollResult
from src.adapters.in_memory_provider_resilience import InMemoryProviderResilience
from src.adapters.openai_adapter import OpenAIAdapter
from tests.support.model_settings import resolved


class FakeProvider(LLMPort):
    def __init__(self, name: str):
        self.name = name
        self.caps = ProviderCapabilities(
            native_tools=(name == "gemini"),
            context_caching=(name == "claude"),
        )

    async def generate_content(self, *args, **kwargs):
        pass

    def supports_caching(self) -> bool:
        return False

    async def upload_file(self, path: str, mime_type: str):
        pass

    def get_capabilities(self) -> ProviderCapabilities:
        return self.caps

    def get_model_for_tier(self, tier: PerformanceTier) -> str:
        return f"{self.name}-model-for-{tier.value}"


@pytest.fixture
def registry():
    reg = ProviderRegistry()
    reg.register("gemini", FakeProvider("gemini"))
    reg.register("claude", FakeProvider("claude"))
    reg.register("openai", FakeProvider("openai"))
    return reg


@pytest.fixture
def builder(registry):
    return AgentContextBuilder(registry, resilience_port=InMemoryProviderResilience())


def test_build_default_strategy(builder):
    config = UserBotConfig()
    # quick agent defaults to claude, tier ECO (from agent_tiers default)
    ctx = builder.build("quick", resolved(config))

    assert ctx.agent_type == "quick"
    assert ctx.provider.name == "claude"
    assert ctx.tier == PerformanceTier.ECO
    assert ctx.model_name == "claude-model-for-eco"
    assert ctx.capabilities.context_caching is True


def test_build_respects_agent_tier_override(builder):
    config = UserBotConfig(agent_tiers={"quick": PerformanceTier.PERFORMANCE})
    ctx = builder.build("quick", resolved(config))

    assert ctx.tier == PerformanceTier.PERFORMANCE
    assert ctx.model_name == "claude-model-for-performance"


def test_build_respects_model_override(builder):
    config = UserBotConfig(model_overrides={"quick": "custom-model-123"})
    ctx = builder.build("quick", resolved(config))

    assert ctx.model_name == "custom-model-123"


def test_build_smart_agent_defaults_to_gemini(builder):
    config = UserBotConfig()
    # smart agent now defaults to gemini, tier PERFORMANCE (from agent_tiers default)
    ctx = builder.build("smart", resolved(config))

    assert ctx.provider.name == "gemini"
    assert ctx.tier == PerformanceTier.PERFORMANCE
    assert ctx.capabilities.native_tools is True


def test_build_router_agent_defaults_to_gemini(builder):
    """Test router strategy added in Session 20"""
    config = UserBotConfig()
    # router agent defaults to gemini for fast inference, tier ECO
    ctx = builder.build("router", resolved(config))

    assert ctx.provider.name == "gemini"
    assert ctx.tier == PerformanceTier.ECO
    assert ctx.model_name == "gemini-model-for-eco"


def test_build_consolidation_defaults_to_claude_performance(builder):
    """Test consolidation uses PERFORMANCE tier (claude-sonnet-4-6).

    Was BALANCED before 2026-04-25, but BALANCED on Claude resolves to
    claude-haiku-4-5-20251001, which rejects `output_config.effort` with
    HTTP 400. PERFORMANCE → claude-sonnet-4-6, which supports effort.
    See _DEFAULT_AGENT_TIERS in src/domain/user.py.
    """
    config = UserBotConfig()
    ctx = builder.build("consolidation", resolved(config))

    assert ctx.provider.name == "claude"
    assert ctx.tier == PerformanceTier.PERFORMANCE


def test_build_with_default_tier_override(builder):
    """Test default_tier provides fallback when strategy doesn't specify tier
    
    Note: Strategies have their own default tiers (e.g., quick=ECO, smart=BALANCED).
    default_tier is used when config doesn't have agent_tiers override AND
    strategy uses it as fallback. This test verifies agent_tiers work correctly.
    """
    config = UserBotConfig(
        default_tier=PerformanceTier.PERFORMANCE,
        agent_tiers={
            "quick": PerformanceTier.PERFORMANCE,
            "smart": PerformanceTier.PERFORMANCE
        }
    )
    
    quick_ctx = builder.build("quick", resolved(config))
    smart_ctx = builder.build("smart", resolved(config))
    
    # Agent-specific tier overrides are respected
    assert quick_ctx.tier == PerformanceTier.PERFORMANCE
    assert smart_ctx.tier == PerformanceTier.PERFORMANCE


# ============================================================================
# Caching strategy integration tests
# ============================================================================


@pytest.fixture
def builder_with_cache(registry):
    return AgentContextBuilder(
        registry,
        resilience_port=InMemoryProviderResilience(),
        cache_strategy=PromptCacheStrategy(),
        caching_proxy_factory=CachingLLMProxy,
    )


def test_build_wraps_provider_when_caching_strategy_applies(builder_with_cache):
    """Consolidation (Claude, caching capable) → provider wrapped in CachingLLMProxy."""
    config = UserBotConfig()
    ctx = builder_with_cache.build("consolidation", resolved(config))

    assert isinstance(ctx.provider, CachingLLMProxy)


def test_build_no_wrapping_without_cache_strategy(builder):
    """Without cache_strategy, provider is raw (backward compatible)."""
    config = UserBotConfig()
    ctx = builder.build("consolidation", resolved(config))

    assert not isinstance(ctx.provider, CachingLLMProxy)
    assert isinstance(ctx.provider, FakeProvider)


def test_build_no_wrapping_for_non_caching_provider(builder_with_cache):
    """Gemini (non-caching) → no wrapping even with cache strategy."""
    config = UserBotConfig()
    ctx = builder_with_cache.build("web_search", resolved(config))  # web_search defaults to gemini

    # Gemini has context_caching=False, so strategy returns None
    assert not isinstance(ctx.provider, CachingLLMProxy)
    assert isinstance(ctx.provider, FakeProvider)


def test_build_no_wrapping_for_router(builder_with_cache):
    """Router → no caching even if provider supports it."""
    config = UserBotConfig()
    ctx = builder_with_cache.build("router", resolved(config))

    assert not isinstance(ctx.provider, CachingLLMProxy)


def test_wrapped_provider_delegates_capabilities(builder_with_cache):
    """CachingLLMProxy delegates get_capabilities correctly."""
    config = UserBotConfig()
    ctx = builder_with_cache.build("consolidation", resolved(config))

    # Should delegate to inner Claude provider
    caps = ctx.provider.get_capabilities()
    assert caps.context_caching is True


# --------------------------------------------------------------------------- #
# resolve_next_provider — cross-provider execution retry (provider rotation)   #
# --------------------------------------------------------------------------- #


def test_resolve_next_provider_skips_attempted(builder):
    # smart allowed order: claude, openai, gemini, grok. claude attempted → openai.
    ctx = builder.resolve_next_provider(
        "smart", resolved(UserBotConfig()), PerformanceTier.PERFORMANCE, attempted={"claude"}
    )
    assert ctx.provider.name == "openai"
    assert ctx.model_name == "openai-model-for-performance"


def test_resolve_next_provider_preserves_tier(builder):
    ctx = builder.resolve_next_provider(
        "smart", resolved(UserBotConfig()), PerformanceTier.ECO, attempted={"claude"}
    )
    assert ctx.tier == PerformanceTier.ECO
    assert ctx.model_name == "openai-model-for-eco"


def test_resolve_next_provider_skips_breaker_open():
    reg = ProviderRegistry()
    reg.register("claude", FakeProvider("claude"))
    reg.register("openai", FakeProvider("openai"))
    reg.register("gemini", FakeProvider("gemini"))
    resilience = MagicMock()
    resilience.is_provider_open = MagicMock(side_effect=lambda name: name == "claude")
    b = AgentContextBuilder(reg, resilience_port=resilience)

    ctx = b.resolve_next_provider(
        "smart", resolved(UserBotConfig()), PerformanceTier.BALANCED, attempted=set()
    )
    # claude breaker open → skipped → openai (next in allowed order)
    assert ctx.provider.name == "openai"


def test_resolve_next_provider_skips_unresolvable_provider(builder):
    # grok is NOT registered in the fixture; claude+openai+gemini attempted →
    # only grok remains, _build raises inside registry.get → skipped → None.
    ctx = builder.resolve_next_provider(
        "smart", resolved(UserBotConfig()), PerformanceTier.PERFORMANCE,
        attempted={"claude", "openai", "gemini"},
    )
    assert ctx is None


def test_resolve_next_provider_exhausted_returns_none(builder):
    ctx = builder.resolve_next_provider(
        "smart", resolved(UserBotConfig()), PerformanceTier.PERFORMANCE,
        attempted={"claude", "openai", "gemini", "grok"},
    )
    assert ctx is None


# ============================================================================
# resolve_image_generation_context — image rendering axis provider resolution
# ============================================================================


class FakeImagePort(ImageGenerationPort):
    def __init__(self, name: str):
        self.name = name

    async def generate(self, prompt, *, aspect_ratio="auto", n=1):
        return [GeneratedImage(data=b"fake", mime_type="image/png")]

    async def edit(self, prompt, reference_images, *, mime_type="image/png"):
        return GeneratedImage(data=b"fake", mime_type="image/png")


@pytest.fixture
def image_registry():
    reg = ProviderRegistry()
    reg.register("grok", FakeImagePort("grok"))
    return reg


def test_resolve_image_generation_context_default_provider(builder, image_registry):
    config = UserBotConfig()

    port, provider_name = builder.resolve_image_generation_context(
        "image_generation", image_registry, resolved(config)
    )

    assert isinstance(port, FakeImagePort)
    assert port.name == "grok"
    assert provider_name == "grok"


def test_resolve_image_generation_context_respects_per_agent_override(builder, image_registry):
    reg = image_registry
    reg.register("openai", FakeImagePort("openai"))
    config = UserBotConfig(agent_providers={"image_generation": "openai"})

    # "openai" is not yet in allowed_providers for image_generation — override
    # must be ignored and fall back to the strategy default ("grok").
    port, provider_name = builder.resolve_image_generation_context(
        "image_generation", reg, resolved(config)
    )

    assert provider_name == "grok"


def test_resolve_image_generation_context_raises_when_provider_not_registered():
    empty_registry = ProviderRegistry()
    builder_local = AgentContextBuilder(
        ProviderRegistry(), resilience_port=InMemoryProviderResilience()
    )
    config = UserBotConfig()

    with pytest.raises(ValueError, match="not registered"):
        builder_local.resolve_image_generation_context(
            "image_generation", empty_registry, resolved(config)
        )


# ============================================================================
# resolve_video_generation_context — video rendering axis provider resolution
# ============================================================================


class FakeVideoPort(VideoGenerationPort):
    def __init__(self, name: str):
        self.name = name

    async def create_video(
        self, prompt, user_id, account_id, *,
        image_data=None, image_mime_type="image/png",
        duration=None, resolution=None,
        aspect_ratio=None, session_id=None, origin_platform=None,
    ):
        return "request-id-123"

    async def edit_video(
        self, prompt, video_data, user_id, account_id, *,
        video_mime_type="video/mp4", session_id=None, origin_platform=None,
    ):
        return "request-id-456"

    async def get_status(self, request_id: str):
        return VideoPollResult(status="done", data=b"fake_video_data")


@pytest.fixture
def video_registry():
    reg = ProviderRegistry()
    reg.register("grok", FakeVideoPort("grok"))
    return reg


def test_resolve_video_generation_context_default_provider(builder, video_registry):
    config = UserBotConfig()

    port, provider_name = builder.resolve_video_generation_context(
        "video_generation", video_registry, resolved(config)
    )

    assert isinstance(port, FakeVideoPort)
    assert port.name == "grok"
    assert provider_name == "grok"


def test_resolve_video_generation_context_respects_per_agent_override(builder, video_registry):
    reg = video_registry
    reg.register("openai", FakeVideoPort("openai"))
    config = UserBotConfig(agent_providers={"video_generation": "openai"})

    # "openai" is not yet in allowed_providers for video_generation — override
    # must be ignored and fall back to the strategy default ("grok").
    port, provider_name = builder.resolve_video_generation_context(
        "video_generation", reg, resolved(config)
    )

    assert provider_name == "grok"


def test_resolve_video_generation_context_raises_when_provider_not_registered():
    empty_registry = ProviderRegistry()
    builder_local = AgentContextBuilder(
        ProviderRegistry(), resilience_port=InMemoryProviderResilience()
    )
    config = UserBotConfig()

    with pytest.raises(ValueError, match="not registered"):
        builder_local.resolve_video_generation_context(
            "video_generation", empty_registry, resolved(config)
        )


# -------------------------------------------------------------------- the models group on the resolver (S4)
# CONFIG_OVERRIDE_HIERARCHY_RFC §5 S4: the builder reads the user's resolved model settings (USER → ACCOUNT → SYSTEM →
# built-in) instead of `UserBotConfig` getters. The golden case: for a user who did not change, every strategy key
# resolves the provider, tier, model, thinking and fallback the getters resolved, and every complexity the settings
# `resolve_complexity_settings` merged. The oracles below are the old algorithms verbatim (provider: own if allowed,
# else `provider_preference` if allowed, else the strategy default; tier: own, else `_DEFAULT_AGENT_TIERS`, else the
# stored `default_tier`; model: own pin, else the tier's model; thinking: own, as stored). A non-empty
# `provider_preference` and a stored `intent_remap` are no longer read: no live user stores either.

from src.composition.built_in_config import NOT_USER_RESOLVED, THINKING_AGENTS, build_built_in_config  # noqa: E402
from src.domain.billing import BillingAccount  # noqa: E402
from src.domain.config_resolution import EffectiveConfig, resolve  # noqa: E402
from src.domain.user import UserProfile, _DEFAULT_AGENT_TIERS  # noqa: E402
from src.services.agent_context_builder import AgentProviderStrategy  # noqa: E402
from src.services.configuration_service import ConfigurationService  # noqa: E402
from src.domain.complexity_settings import DEFAULT_COMPLEXITY_SETTINGS, ComplexitySettings  # noqa: E402
from src.domain.task_complexity import TaskComplexity  # noqa: E402

ALL_PROVIDERS = ("gemini", "claude", "openai", "grok")


def _full_registry() -> ProviderRegistry:
    reg = ProviderRegistry()
    for name in ALL_PROVIDERS:
        reg.register(name, FakeProvider(name))
    return reg


def _before(agent: str, config: UserBotConfig, reg: ProviderRegistry) -> tuple:
    strategy = AgentProviderStrategy.get_strategy(agent)
    provider = strategy["default_provider"]
    own = ((config.agent_providers or {}).get(agent) or "").strip().lower() or None
    # S6: the field is deleted and a load ignores a stored value (the only live one was empty, which read as unset),
    # so the old algorithm's global preference is read as absent; every other step stays verbatim
    pref = (getattr(config, "provider_preference", None) or "").strip().lower() or None
    if own and own in strategy["allowed_providers"]:
        provider = own
    elif pref and pref in strategy["allowed_providers"]:
        provider = pref
    tier = (config.agent_tiers or {}).get(agent, _DEFAULT_AGENT_TIERS.get(agent, config.default_tier))
    model = config.model_overrides.get(agent) or reg.get(provider).get_model_for_tier(tier)
    fallback = strategy.get("fallback")
    if fallback and fallback != provider:
        fb = (fallback, reg.get(fallback).get_model_for_tier(strategy.get("fallback_tier") or tier))
    else:
        fb = (None, None)
    thinking = (config.agent_thinking or {}).get(agent) if agent in THINKING_AGENTS else None
    return provider, tier, model, fb, thinking


def _after(builder_: AgentContextBuilder, agent: str, settings: EffectiveConfig) -> tuple:
    ctx = builder_.build(agent, settings)
    thinking = settings.agent_thinking(agent) if agent in THINKING_AGENTS else None
    return (ctx.provider_name, ctx.tier, ctx.model_name, (ctx.fallback_provider_name, ctx.fallback_model_name),
            thinking)


# Users who did not change: one created before S4 (the dense default tiers stored at creation), one whose stored
# defaults were stripped (nothing stored), one with choices of its own on several agents (allowed and not, mixed case,
# own tiers, thinking efforts and pins, a pin no catalogue holds), and the legacy inputs live documents carry: a stored
# `default_tier` of BALANCED (the tier of an agent type with no built-in one), an empty `provider_preference`, an
# empty thinking effort and model pin, a pin with surrounding spaces, complexity entries with a tier only.
UNCHANGED_USERS = {
    "created_before_s4": UserBotConfig(agent_tiers=dict(_DEFAULT_AGENT_TIERS)),
    "stripped": UserBotConfig(),
    "own_choices": UserBotConfig(
        agent_tiers={**_DEFAULT_AGENT_TIERS, "quick": PerformanceTier.BALANCED, "drive": PerformanceTier.ULTRA,
                     "fact_query_slots": PerformanceTier.TIER1},
        agent_providers={"smart": " Claude", "quick": "openai", "web_search": "grok", "drive": "openai",
                         "drive_reader": "claude", "postprocessing": "claude", "tutor": "OpenAI"},
        agent_thinking={"smart": "high", "drive": "low", "drive_triage": "medium", "external_tasks": "none"},
        model_overrides={"quick": "pinned-quick-model", "notes": "pinned-notes-model"}),
    "stored_default_tier": UserBotConfig(agent_tiers=dict(_DEFAULT_AGENT_TIERS), default_tier=PerformanceTier.BALANCED),
    "legacy_inputs": UserBotConfig(
        default_tier=PerformanceTier.TIER2, provider_preference="", agent_providers={"router": ""},  # ignored at load (S6)
        agent_thinking={"drive": "", "drive_reader": "low"},
        model_overrides={"quick": " spaced-pin ", "notes": ""},
        complexity_settings_overrides={
            TaskComplexity.SIMPLE_ANALYTICS: ComplexitySettings(tier=PerformanceTier.ULTRA),
            TaskComplexity.DEEP_REASONING: ComplexitySettings(tier=PerformanceTier.BALANCED, thinking_effort=""),
            TaskComplexity.SMALL_TALK: ComplexitySettings(tier=PerformanceTier.ECO, provider_override="grok")}),
}


def _merged_before(complexity: "TaskComplexity", config: UserBotConfig) -> tuple:
    """`resolve_complexity_settings` as it stood before S4."""
    default = DEFAULT_COMPLEXITY_SETTINGS[complexity]
    override = config.complexity_settings_overrides.get(complexity)
    if override is None:
        return default.tier, default.thinking_effort, default.provider_override
    return (override.tier or default.tier,
            override.thinking_effort if override.thinking_effort is not None else default.thinking_effort,
            override.provider_override or default.provider_override)


@pytest.mark.parametrize("user", sorted(UNCHANGED_USERS))
@pytest.mark.parametrize("complexity", list(TaskComplexity), ids=lambda c: c.value)
def test_an_unchanged_user_resolves_every_complexity_as_before(complexity, user):
    config = UNCHANGED_USERS[user]
    got = resolve(build_built_in_config(registry=_full_registry()), None, config).complexity_settings(complexity)
    assert (got.tier, got.thinking_effort, got.provider_override) == _merged_before(complexity, config)


@pytest.mark.parametrize("user", sorted(UNCHANGED_USERS))
@pytest.mark.parametrize("agent", sorted(AgentProviderStrategy.STRATEGIES))
def test_an_unchanged_user_resolves_every_strategy_key_as_before(agent, user):
    reg = _full_registry()
    builder_ = AgentContextBuilder(reg, resilience_port=InMemoryProviderResilience())
    config = UNCHANGED_USERS[user]
    if agent in NOT_USER_RESOLVED:
        # Built with no user's settings: before, a default `UserBotConfig()`; now the built-in resolution.
        assert _after(builder_, agent, EffectiveConfig({})) == _before(agent, UserBotConfig(), reg)
        return
    settings = resolve(build_built_in_config(registry=reg), None, config)
    assert _after(builder_, agent, settings) == _before(agent, config, reg)


class _Users:
    def __init__(self, *users: UserProfile) -> None:
        self._users = {u.user_id: u for u in users}

    async def get_user(self, user_id: str):
        return self._users.get(user_id)


class _Accounts:
    def __init__(self, *accounts: BillingAccount) -> None:
        self._accounts = {a.account_id: a for a in accounts}

    async def get_account(self, account_id: str):
        return self._accounts.get(account_id)


async def test_an_account_level_tier_and_provider_reach_its_members_agents():
    reg = _full_registry()
    builder_ = AgentContextBuilder(reg, resilience_port=InMemoryProviderResilience())
    account = BillingAccount(account_id="acct-1", account_defaults=UserBotConfig(
        agent_tiers={"smart": PerformanceTier.ULTRA, "quick": PerformanceTier.BALANCED},
        agent_providers={"smart": "claude", "router": "openai"}))
    plain = UserProfile(user_id="usr-plain", account_id="acct-1")
    own = UserProfile(user_id="usr-own", account_id="acct-1",
                      config=UserBotConfig(agent_tiers={"smart": PerformanceTier.BALANCED}))
    service = ConfigurationService(user_repo=_Users(plain, own), account_repo=_Accounts(account),
                                   built_in=build_built_in_config(registry=reg))

    plain_settings = await service.effective_for("usr-plain")
    smart = builder_.build("smart", plain_settings)
    assert (smart.provider_name, smart.tier, smart.model_name) == ("claude", PerformanceTier.ULTRA,
                                                                   "claude-model-for-ultra")
    assert builder_.build("router", plain_settings).provider_name == "openai"
    assert builder_.build("quick", plain_settings).tier is PerformanceTier.BALANCED

    own_smart = builder_.build("smart", await service.effective_for("usr-own"))
    assert (own_smart.provider_name, own_smart.tier) == ("claude", PerformanceTier.BALANCED)   # own tier, account's provider


async def test_an_account_level_complexity_setting_reaches_the_per_task_context():
    from src.domain.complexity_settings import ComplexitySettings
    from src.domain.task_complexity import TaskComplexity
    from src.infrastructure.task_execution_resolver import TaskExecutionResolver

    reg = _full_registry()
    builder_ = AgentContextBuilder(reg, resilience_port=InMemoryProviderResilience())
    account = BillingAccount(account_id="acct-1", account_defaults=UserBotConfig(complexity_settings_overrides={
        TaskComplexity.SIMPLE_ANALYTICS: ComplexitySettings(tier=PerformanceTier.PERFORMANCE)}))
    service = ConfigurationService(user_repo=_Users(UserProfile(user_id="usr-1", account_id="acct-1")),
                                   account_repo=_Accounts(account), built_in=build_built_in_config(registry=reg))
    override = TaskExecutionResolver(builder_).resolve({"task_complexity": "simple_analytics"},
                                                       await service.effective_for("usr-1"))
    assert override.execution_context.tier is PerformanceTier.PERFORMANCE
    assert override.thinking_effort == "low"                                    # the built-in field survives


def test_a_resolved_provider_outside_the_allowed_set_is_skipped_for_the_default():
    reg = _full_registry()
    builder_ = AgentContextBuilder(reg, resilience_port=InMemoryProviderResilience())
    settings = resolve(build_built_in_config(registry=reg), UserBotConfig(agent_providers={"postprocessing": "claude"}), None)
    assert builder_.build("postprocessing", settings).provider_name == "gemini"


# ============================================================================
# Cache lifetime (PROJECT_CHANNELS_RFC 5.4) - carried to the caching proxy, through rotation
# ============================================================================


def _proxy_lifetime(ctx):
    assert isinstance(ctx.provider, CachingLLMProxy)
    return ctx.provider._cache_config.lifetime


def test_build_default_lifetime_is_standard(builder_with_cache):
    ctx = builder_with_cache.build("consolidation", resolved(UserBotConfig()))
    assert _proxy_lifetime(ctx) == CacheLifetime.STANDARD


def test_build_carries_long_lifetime_to_the_proxy(builder_with_cache):
    ctx = builder_with_cache.build("consolidation", resolved(UserBotConfig()), cache_lifetime=CacheLifetime.LONG)
    assert _proxy_lifetime(ctx) == CacheLifetime.LONG


def test_resolve_for_task_carries_long_lifetime(builder_with_cache):
    from src.domain.complexity_settings import ComplexitySettings

    ctx = builder_with_cache.resolve_for_task(
        "consolidation", resolved(UserBotConfig()), ComplexitySettings(tier=PerformanceTier.BALANCED),
        cache_lifetime=CacheLifetime.LONG,
    )
    assert _proxy_lifetime(ctx) == CacheLifetime.LONG


def test_resolve_next_provider_keeps_long_lifetime_on_rotation(builder_with_cache):
    # smart allowed order: claude, openai, ...; openai attempted -> claude (the caching-capable fake)
    ctx = builder_with_cache.resolve_next_provider(
        "smart", resolved(UserBotConfig()), PerformanceTier.PERFORMANCE,
        attempted={"openai"}, cache_lifetime=CacheLifetime.LONG,
    )
    assert _proxy_lifetime(ctx) == CacheLifetime.LONG


def test_resolve_next_provider_default_lifetime_is_standard(builder_with_cache):
    ctx = builder_with_cache.resolve_next_provider(
        "smart", resolved(UserBotConfig()), PerformanceTier.PERFORMANCE, attempted={"openai"},
    )
    assert _proxy_lifetime(ctx) == CacheLifetime.STANDARD


def test_built_context_carries_its_lifetime(builder_with_cache):
    ctx = builder_with_cache.build("consolidation", resolved(UserBotConfig()), cache_lifetime=CacheLifetime.LONG)
    assert ctx.cache_lifetime == CacheLifetime.LONG
    assert ctx.provider._cache_config.lifetime == ctx.cache_lifetime
    assert builder_with_cache.build("consolidation", resolved(UserBotConfig())).cache_lifetime == CacheLifetime.STANDARD


# ---- a project's own execution beats the owner's main model pin ----

def test_resolve_for_task_without_the_pin_uses_the_tier_model(builder):
    from src.domain.complexity_settings import ComplexitySettings

    config = resolved(UserBotConfig(model_overrides={"smart": "main-pinned-model"}))
    settings = ComplexitySettings(tier=PerformanceTier.PERFORMANCE, provider_override="claude")
    pinned = builder.resolve_for_task("smart", config, settings)
    free = builder.resolve_for_task("smart", config, settings, apply_model_pin=False)

    assert pinned.model_name == "main-pinned-model"           # the main Smart keeps its pin
    assert (free.provider_name, free.tier, free.model_name) == ("claude", PerformanceTier.PERFORMANCE,
                                                                "claude-model-for-performance")


def test_resolve_next_provider_without_the_pin_uses_the_tier_model(builder):
    config = resolved(UserBotConfig(model_overrides={"smart": "main-pinned-model"}))
    ctx = builder.resolve_next_provider("smart", config, PerformanceTier.PERFORMANCE, attempted={"openai"},
                                        apply_model_pin=False)
    assert ctx is not None and ctx.model_name == f"{ctx.provider_name}-model-for-performance"


# ---- a project run lands at or above the provider's project tier floor (owner decision 2026-12-08) ----

def _openai_builder() -> AgentContextBuilder:
    """Claude and Gemini fakes (no floor) next to the real OpenAI adapter: its tier map and its declared floor."""
    reg = ProviderRegistry()
    reg.register("claude", FakeProvider("claude"))
    reg.register("gemini", FakeProvider("gemini"))
    reg.register("openai", OpenAIAdapter(api_key="test-key"))
    return AgentContextBuilder(reg, resilience_port=InMemoryProviderResilience())


SOL = OpenAIAdapter.MODEL_TIERS[PerformanceTier.PERFORMANCE]
LUNA = OpenAIAdapter.MODEL_TIERS[PerformanceTier.ECO]


@pytest.mark.parametrize("tier, expected", [
    (PerformanceTier.ECO, PerformanceTier.PERFORMANCE),
    (PerformanceTier.BALANCED, PerformanceTier.PERFORMANCE),
    (PerformanceTier.PERFORMANCE, PerformanceTier.PERFORMANCE),
    (PerformanceTier.ULTRA, PerformanceTier.ULTRA),
])
def test_a_project_run_on_openai_never_lands_below_performance(tier, expected):
    ctx = _openai_builder().resolve_for_task(
        "smart", resolved(UserBotConfig()), ComplexitySettings(tier=tier, provider_override="openai"),
        cache_lifetime=CacheLifetime.LONG, apply_model_pin=False, project=True)

    assert (ctx.provider_name, ctx.tier, ctx.model_name) == ("openai", expected, OpenAIAdapter.MODEL_TIERS[expected])
    assert ctx.model_name != LUNA


def test_outside_a_project_openai_keeps_its_small_tier_and_other_providers_keep_theirs():
    b, config = _openai_builder(), resolved(UserBotConfig())
    main = b.resolve_for_task("smart", config, ComplexitySettings(tier=PerformanceTier.ECO, provider_override="openai"))
    claude = b.resolve_for_task("smart", config, ComplexitySettings(tier=PerformanceTier.ECO, provider_override="claude"),
                                project=True)

    assert (main.tier, main.model_name) == (PerformanceTier.ECO, LUNA)
    assert (claude.tier, claude.model_name) == (PerformanceTier.ECO, "claude-model-for-eco")


def test_a_rotated_project_run_landing_on_openai_runs_at_the_floor():
    config = resolved(UserBotConfig())
    rotated = _openai_builder().resolve_next_provider("smart", config, PerformanceTier.ECO, attempted={"claude"},
                                                      apply_model_pin=False, project=True)
    plain = _openai_builder().resolve_next_provider("smart", config, PerformanceTier.ECO, attempted={"claude"})

    assert (rotated.provider_name, rotated.tier, rotated.model_name) == ("openai", PerformanceTier.PERFORMANCE, SOL)
    assert (plain.provider_name, plain.tier, plain.model_name) == ("openai", PerformanceTier.ECO, LUNA)


def test_a_project_runs_fallback_to_openai_runs_at_the_floor(monkeypatch):
    monkeypatch.setitem(AgentProviderStrategy.STRATEGIES, "smart",
                        {**AgentProviderStrategy.STRATEGIES["smart"], "fallback": "openai"})
    settings = ComplexitySettings(tier=PerformanceTier.BALANCED, provider_override="claude")
    project = _openai_builder().resolve_for_task("smart", resolved(UserBotConfig()), settings, project=True)
    main = _openai_builder().resolve_for_task("smart", resolved(UserBotConfig()), settings)

    assert (project.model_name, project.fallback_provider_name, project.fallback_model_name) == (
        "claude-model-for-balanced", "openai", SOL)
    assert main.fallback_model_name == LUNA


def test_the_wrapped_provider_names_itself_as_the_context_does():
    """Both proxies are wired: a proxy that does not forward `provider_name` shows as "" here."""
    from src.adapters.claude_adapter import ClaudeAdapter
    from src.services.alerting_llm_proxy import AlertingLLMProxy
    from src.services.caching_llm_proxy import CachingLLMProxy

    registry = ProviderRegistry()
    registry.register("claude", ClaudeAdapter(api_key="x"))
    builder = AgentContextBuilder(
        registry, InMemoryProviderResilience(), cache_strategy=PromptCacheStrategy(),
        caching_proxy_factory=CachingLLMProxy,
        alerting_proxy_factory=lambda inner: AlertingLLMProxy(inner, alert_fn=AsyncMock()),
    )

    ctx = builder.build("fact_profiler", resolved(UserBotConfig()))

    assert isinstance(ctx.provider, AlertingLLMProxy) and isinstance(ctx.provider._inner, CachingLLMProxy)
    assert ctx.provider.provider_name() == ctx.provider_name == "claude"
