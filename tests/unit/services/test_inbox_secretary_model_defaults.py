"""The inbox secretary's default models (decisions/inbox_secretary.md, owner decision 2026-12-16): Gemini Flash
(gemini-3.8-flash, BALANCED) as the primary, OpenAI gpt-6-luna at ECO as the fallback. Resolved through the real
adapters' tier maps."""
from unittest.mock import MagicMock

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.gemini_adapter import GeminiAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.domain.user import PerformanceTier, UserBotConfig
from src.services.agent_context_builder import AgentContextBuilder
from src.services.provider_registry import ProviderRegistry
from tests.support.model_settings import resolved


def _builder(monkeypatch):
    monkeypatch.delenv("CLAUDE_SMALL_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_TIER_OVERRIDES", raising=False)
    registry = ProviderRegistry()
    registry.register("claude", ClaudeAdapter(api_key="k"))
    registry.register("openai", OpenAIAdapter(api_key="k"))
    registry.register("gemini", GeminiAdapter(api_key="k"))
    resilience = MagicMock()
    resilience.is_provider_open.return_value = False
    return AgentContextBuilder(registry, resilience_port=resilience)


def test_default_is_gemini_flash_with_luna_at_eco_as_the_fallback(monkeypatch):
    ctx = _builder(monkeypatch).build("inbox_secretary", resolved(UserBotConfig()))
    assert (ctx.provider_name, ctx.tier, ctx.model_name) == ("gemini", PerformanceTier.BALANCED, "gemini-3.8-flash")
    assert (ctx.fallback_provider_name, ctx.fallback_model_name) == ("openai", "gpt-6-luna")
    assert isinstance(ctx.fallback_provider, OpenAIAdapter)


def test_a_cabinet_switch_to_openai_leaves_no_fallback(monkeypatch):
    cfg = UserBotConfig(agent_providers={"inbox_secretary": "openai"})
    ctx = _builder(monkeypatch).build("inbox_secretary", resolved(cfg))
    assert (ctx.provider_name, ctx.model_name) == ("openai", "gpt-6-luna")
    assert ctx.fallback_provider is None
