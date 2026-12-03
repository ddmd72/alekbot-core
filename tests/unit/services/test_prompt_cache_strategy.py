"""Tests for PromptCacheStrategy — business rules for prompt caching resolution."""

import pytest

from src.services.prompt_cache_strategy import PromptCacheStrategy
from src.domain.llm import CacheLifetime
from src.ports.llm_port import ProviderCapabilities, PromptCacheConfig


@pytest.fixture
def strategy():
    return PromptCacheStrategy()


@pytest.fixture
def caching_capabilities():
    return ProviderCapabilities(context_caching=True)


@pytest.fixture
def non_caching_capabilities():
    return ProviderCapabilities(context_caching=False)


def test_consolidation_with_caching_provider(strategy, caching_capabilities):
    """Consolidation agent + caching provider → cache enabled."""
    result = strategy.resolve("consolidation", caching_capabilities)
    assert result is not None
    assert isinstance(result, PromptCacheConfig)
    assert result.enabled is True


def test_smart_with_caching_provider(strategy, caching_capabilities):
    """Smart agent + caching provider → cache enabled."""
    result = strategy.resolve("smart", caching_capabilities)
    assert result is not None
    assert result.enabled is True


def test_quick_with_caching_provider(strategy, caching_capabilities):
    """Quick agent + caching provider → cache enabled."""
    result = strategy.resolve("quick", caching_capabilities)
    assert result is not None
    assert result.enabled is True


def test_router_returns_none(strategy, caching_capabilities):
    """Router agent → no caching (short prompts, single-shot)."""
    result = strategy.resolve("router", caching_capabilities)
    assert result is None


def test_web_search_returns_none(strategy, caching_capabilities):
    """WebSearch agent → no caching (no system prompt)."""
    result = strategy.resolve("web_search", caching_capabilities)
    assert result is None


def test_non_caching_provider_always_returns_none(strategy, non_caching_capabilities):
    """Non-caching provider (Gemini/Grok) → None for all agent types."""
    for agent_type in ["consolidation", "smart", "quick", "router", "web_search"]:
        result = strategy.resolve(agent_type, non_caching_capabilities)
        assert result is None, f"Expected None for {agent_type} with non-caching provider"


def test_unknown_agent_type_returns_none(strategy, caching_capabilities):
    """Unknown agent type → None (safe default)."""
    result = strategy.resolve("future_agent", caching_capabilities)
    assert result is None


# ---------------------------------------------------------------------------
# cache_last_message — multi-turn loop caching gate
# ---------------------------------------------------------------------------

def test_consolidation_enables_cache_last_message(strategy, caching_capabilities):
    """Consolidation runs guaranteed multi-turn loop → second breakpoint on."""
    result = strategy.resolve("consolidation", caching_capabilities)
    assert result is not None
    assert result.cache_last_message is True


def test_smart_enables_cache_last_message(strategy, caching_capabilities):
    """Smart is forced through deliver_response terminal tool — empirically
    100% of recent runs are ≥2 turns → second breakpoint on."""
    result = strategy.resolve("smart", caching_capabilities)
    assert result is not None
    assert result.cache_last_message is True


def test_quick_does_not_enable_cache_last_message(strategy, caching_capabilities):
    """Quick has no terminal tool — most calls are single-turn text responses.
    Second breakpoint would pay +25% write surcharge with no read."""
    result = strategy.resolve("quick", caching_capabilities)
    assert result is not None
    assert result.enabled is True
    assert result.cache_last_message is False


def test_websearch_does_not_enable_cache_last_message(strategy, caching_capabilities):
    """WebSearch is single LLM call with native grounding — no follow-up turn."""
    result = strategy.resolve("websearch", caching_capabilities)
    assert result is not None
    assert result.enabled is True
    assert result.cache_last_message is False


def test_default_lifetime_is_standard(strategy, caching_capabilities):
    assert strategy.resolve("smart", caching_capabilities).lifetime == CacheLifetime.STANDARD


def test_long_lifetime_is_carried_into_the_config(strategy, caching_capabilities):
    result = strategy.resolve("smart", caching_capabilities, CacheLifetime.LONG)
    assert result.enabled is True
    assert result.cache_last_message is True
    assert result.lifetime == CacheLifetime.LONG


def test_long_lifetime_does_not_enable_caching_for_a_non_caching_provider(strategy, non_caching_capabilities):
    assert strategy.resolve("smart", non_caching_capabilities, CacheLifetime.LONG) is None


def test_long_lifetime_does_not_enable_caching_for_an_uncacheable_agent(strategy, caching_capabilities):
    assert strategy.resolve("router", caching_capabilities, CacheLifetime.LONG) is None


def test_the_projects_specialist_caches_its_prefix_and_its_rolling_transcript(strategy, caching_capabilities,
                                                                               non_caching_capabilities):
    """The key is the manifest's agent type, the one `AgentContextBuilder` resolves with (a key that differs from it,
    as `websearch` against `web_search`, is never cached)."""
    from src.infrastructure.agent_manifest import PROJECTS
    result = strategy.resolve(PROJECTS.agent_type, caching_capabilities)
    assert result is not None and result.enabled is True and result.cache_last_message is True
    assert strategy.resolve(PROJECTS.agent_type, non_caching_capabilities) is None
