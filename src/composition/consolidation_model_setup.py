"""
Consolidation agent model pin (owner ruling 2026-11-20, decisions/sonnet55_adaptive_thinking_stall.md).

Public interface:
    consolidation_context(context_builder, config) -> AgentExecutionContext   the context ConsolidationAgent runs with
    CONSOLIDATION_CODE_PIN                                                    the pin as the models group shows it

The agent's tier stays PERFORMANCE, but on Claude that tier resolves to the model the adapter (or the global
`CLAUDE_PERFORMANCE_MODEL` env var, which a deploy resets) names. Consolidation must not move with it, so on Claude
the context's model is replaced by `ConsolidationAgentConfig.claude_model`. Another provider keeps its own tier model
(a Claude id sent there would be refused), and a model pin set at any level (`model_overrides["consolidation"]`,
resolved USER → ACCOUNT → SYSTEM) still wins. The administration area shows this pin as the agent's built-in
(`CONSOLIDATION_CODE_PIN`, `BuiltInConfig.code_pins`).
"""
from typing import Any

from ..domain.config_resolution import EffectiveConfig
from ..domain.model_settings import CodePin
from ..infrastructure.agent_config import CONSOLIDATION
from ..ports.llm_port import AgentExecutionContext

AGENT_TYPE = "consolidation"
PINNED_PROVIDER = "claude"
CONSOLIDATION_CODE_PIN = CodePin(provider=PINNED_PROVIDER, model=CONSOLIDATION.claude_model)


def consolidation_context(context_builder: Any, config: EffectiveConfig) -> AgentExecutionContext:
    context = context_builder.build(AGENT_TYPE, config)
    if context.provider_name != PINNED_PROVIDER or config.model_pin(AGENT_TYPE):
        return context
    return context.model_copy(update={"model_name": CONSOLIDATION.claude_model})
