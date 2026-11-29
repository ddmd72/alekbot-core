"""The built-in floor of the models group (CONFIG_OVERRIDE_HIERARCHY_RFC §5 S4) and its reading rules.

`model_built_ins(...)` turns the code's model defaults into the model families of `BuiltInConfig`: composition feeds it
from the provider strategy (each agent's default and allowed providers), the agents that read a thinking effort or a
model pin, the adapters' tier maps (the catalogue) and the code pins; domain and services never import the strategy.
Built-in values are plain strings (a tier as its value): the shape the area's client sends and the SYSTEM document
stores. A `BuiltInConfig` built without them resolves no model setting; its accessors then read the domain's built-ins
(the rules below), as an empty resolution does.

Reading rules the resolver's accessors apply (`EffectiveConfig.agent_tier` and its siblings):
- **tier** — the value a level sets, else `_DEFAULT_AGENT_TIERS`, else (an agent type with no built-in tier) the
  stored `UserBotConfig.default_tier` of the user's level (else the account's), else `TIER_FALLBACK` (ECO): the
  getter's fallback before the registry, kept so the move changes no user's tier.
- **thinking / pin** are returned as stored (an empty thinking effort stays empty: the drive and task agents tell it
  from None); an empty pin is no pin.
- **provider** — lowercased and stripped; None or empty = the strategy's default. Whether it is allowed for the agent
  is the context builder's check (a value outside `allowed_providers` is skipped there, as before).
- **thinking / pin** — None = the agent's own default (the adapter's, the code's).
- **complexity** — per field: the resolved member, else the built-in table; `intent_remap` is never resolved.

This module is the group's vocabulary: its value objects and rules live together on purpose.
"""
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple

from .complexity_settings import DEFAULT_COMPLEXITY_SETTINGS
from .provider_catalogue import ProviderCatalogue
from .user import _DEFAULT_AGENT_TIERS, PerformanceTier

# The tier of an agent type that has no built-in one.
TIER_FALLBACK = PerformanceTier.ECO


@dataclass(frozen=True)
class CodePin:
    """A model the code pins for an agent on one provider when no level pins one (consolidation's Claude model): shown
    as a built-in, applied by the agent's own wiring (a Claude id sent to another provider would be refused)."""
    provider: str
    model: str


def default_tier(agent_type: str) -> PerformanceTier:
    """The built-in tier of an agent type."""
    return _DEFAULT_AGENT_TIERS.get(agent_type, TIER_FALLBACK)


def as_tier(value: Any, fallback: PerformanceTier) -> PerformanceTier:
    """A stored tier as the enum; `fallback` for a value that names no tier (a SYSTEM document edited by hand)."""
    if isinstance(value, PerformanceTier):
        return value
    try:
        return PerformanceTier(value)
    except ValueError:
        return fallback


def as_name(value: Any) -> Optional[str]:
    """A provider name or a model id as stored: stripped (a provider also lowercased by its reader), None when empty."""
    text = value.strip() if isinstance(value, str) else ""
    return text or None


def _complexity_built_ins() -> Dict[str, Dict[str, Any]]:
    return {
        "complexity_tier": {c.value: s.tier.value if s.tier else None for c, s in DEFAULT_COMPLEXITY_SETTINGS.items()},
        "complexity_thinking": {c.value: s.thinking_effort for c, s in DEFAULT_COMPLEXITY_SETTINGS.items()},
        "complexity_provider": {c.value: s.provider_override for c, s in DEFAULT_COMPLEXITY_SETTINGS.items()},
    }


def model_built_ins(*, agent_types: Iterable[str], default_providers: Mapping[str, str],
                    thinking_agents: Iterable[str], pinned_agents: Iterable[str], catalogue: ProviderCatalogue,
                    code_pins: Optional[Mapping[str, CodePin]] = None) -> Dict[str, Any]:
    """The `BuiltInConfig` fields of the models group. `agent_types`: the members of the tier and provider families
    (the agent types whose context is built from a user's settings); `thinking_agents` / `pinned_agents`: the agent
    types whose wiring reads a thinking effort / applies a model pin (a member nobody reads is no setting)."""
    agents = sorted(set(agent_types))
    return {
        "agent_tiers": {agent: default_tier(agent).value for agent in agents},
        "agent_providers": {agent: default_providers.get(agent) for agent in agents},
        "agent_thinking": {agent: None for agent in sorted(set(thinking_agents))},
        "model_overrides": {agent: None for agent in sorted(set(pinned_agents))},
        **_complexity_built_ins(),
        "catalogue": catalogue,
        "code_pins": dict(code_pins or {}),
    }


def catalogue_models(catalogue: ProviderCatalogue, provider: Optional[str]) -> Tuple[str, ...]:
    """The models a provider serves at its tiers, sorted and without repeats; empty for a provider it does not know."""
    return tuple(sorted(set((catalogue.models.get(provider or "") or {}).values())))


def effective_provider(resolved: Any, default: Optional[str], allowed: Optional[Tuple[str, ...]]) -> Optional[str]:
    """The provider an agent runs on: the resolved one when its strategy allows it (no allowed list known: any), else
    the strategy's default (`AgentContextBuilder.resolve_provider_name`'s rule, for the area's view and checks)."""
    name = as_name(resolved)
    name = name.lower() if name else None
    if name and (allowed is None or name in allowed):
        return name
    return default
