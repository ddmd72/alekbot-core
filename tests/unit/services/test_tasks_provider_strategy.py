"""The tasks agent's default model (owner decision 2026-12-22): claude-haiku-5-5 at ECO, failing over to Gemini Flash at
BALANCED (gemini-3.8-flash, not ECO's flash-lite). Resolved through the real adapters' tier maps, so a tier remap that
moves the agent off the decided models fails here."""
from unittest.mock import MagicMock

from src.adapters.claude_adapter import ClaudeAdapter
from src.adapters.gemini_adapter import GeminiAdapter
from src.domain.user import _DEFAULT_AGENT_TIERS, PerformanceTier, UserBotConfig
from src.infrastructure.agent_config import TASKS
from src.services.agent_context_builder import AgentContextBuilder, AgentProviderStrategy
from src.services.provider_registry import ProviderRegistry
from tests.support.model_settings import resolved


def _builder(monkeypatch):
    for knob in ("CLAUDE_SMALL_MODEL", "CLAUDE_BALANCED_MODEL", "CLAUDE_PERFORMANCE_MODEL"):
        monkeypatch.delenv(knob, raising=False)
    registry = ProviderRegistry()
    registry.register("claude", ClaudeAdapter(api_key="k"))
    registry.register("gemini", GeminiAdapter(api_key="k"))
    resilience = MagicMock()
    resilience.is_provider_open.return_value = False
    return AgentContextBuilder(registry, resilience_port=resilience)


def test_the_default_is_claude_haiku_at_eco_with_the_gemini_flash_fallback(monkeypatch):
    ctx = _builder(monkeypatch).build("tasks", resolved(UserBotConfig()))
    assert (ctx.provider_name, ctx.tier, ctx.model_name) == ("claude", PerformanceTier.ECO, "claude-haiku-5-5")
    assert (ctx.fallback_provider_name, ctx.fallback_model_name) == ("gemini", "gemini-3.8-flash")


def test_the_strategy_tier_and_config_entries():
    strategy = AgentProviderStrategy.get_strategy("tasks")
    assert strategy["allowed_providers"] == ["gemini", "claude"]
    assert strategy["fallback_tier"] is PerformanceTier.BALANCED
    assert _DEFAULT_AGENT_TIERS["tasks"] is PerformanceTier.ECO
    assert TASKS.thinking == "low"
