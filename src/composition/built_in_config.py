"""The built-in floor of the configuration resolver (CONFIG_OVERRIDE_HIERARCHY_RFC §4.2, §4.4, §5 S4), built from the code
that owns each default, for every process that resolves configuration (the main service's container, the drive indexer,
the strip tool), so all resolve over the same floor:

    build_built_in_config(consolidation=None, registry=None) -> BuiltInConfig
    build_provider_catalogue(registry) -> ProviderCatalogue   the allowed providers and each provider's tier models

- intent availability: the agent declarations (`system_intent_defaults(ALL_DESCRIPTORS)`);
- the consolidation threshold and batch size: the process's global consolidation settings (they differ per
  environment, `config.settings.consolidation_settings`); None (a process that consolidates nothing, the indexer)
  keeps the declarations' own built-ins;
- the models group: the provider strategy (`AgentProviderStrategy.STRATEGIES`: each agent's default and allowed
  providers), the default tiers (`domain/user.py::_DEFAULT_AGENT_TIERS`, ECO for an agent type without one; the user's stored `default_tier` overrides
  that ECO when no level sets the tier), the agents
  whose wiring reads a thinking effort or applies a model pin (below), the catalogue of the registered adapters' tier
  models (`build_provider_catalogue`; without a registry only the allowed providers, no models), and consolidation's
  code pin on Claude;
- the owner inbox: each registered type's built-in policy (`OWNER_INBOX_TYPES`, `inbox_built_ins`), so every process sees
  the same inbox members.

The member lists name what the wiring reads, so a member nobody reads is no setting: a new reader of `agent_thinking`
adds its agent type to `THINKING_AGENTS`; an agent type whose context is not built from a user's settings goes in
`NOT_USER_RESOLVED`.
"""
from typing import Optional

from ..domain.config_resolution import BuiltInConfig
from ..domain.setting_registry import CONSOLIDATION_BATCH_SIZE, CONSOLIDATION_THRESHOLD
from ..domain.settings import ConsolidationSettings
from ..domain.model_settings import model_built_ins
from ..domain.owner_inbox_settings import inbox_built_ins
from ..domain.provider_catalogue import ProviderCatalogue
from ..domain.user import _DEFAULT_AGENT_TIERS, PerformanceTier
from ..infrastructure.agent_manifest import ALL_DESCRIPTORS, DRIVE_SPECIALIST, EXTERNAL_TASKS, PROJECTS
from ..infrastructure.agent_registry import system_intent_defaults
from ..services.agent_context_builder import AgentProviderStrategy
from ..services.provider_registry import ProviderRegistry
from ..utils.logger import logger
from .consolidation_model_setup import AGENT_TYPE as CONSOLIDATION, CONSOLIDATION_CODE_PIN
from .owner_inbox_types import OWNER_INBOX_TYPES

# Built once per account with no user's settings: the card writer and the fact profiler (their models are pinned by a
# knob); a level never reaches them.
NOT_USER_RESOLVED = frozenset({"email_card", "fact_profiler"})
# The agents whose wiring passes a thinking effort on (user_agent_factory: smart, the task specialist; the drive
# specialist; the drive indexer's agents through drive_agent_build and the reader runner; the inbox secretary's runner).
THINKING_AGENTS = frozenset({
    "smart", EXTERNAL_TASKS.agent_type, DRIVE_SPECIALIST.agent_type, PROJECTS.agent_type,
    "drive_reader", "drive_triage", "drive_profiler", "drive_passages", "inbox_secretary",
})
# The agent types `AgentContextBuilder._build` resolves no model for (deep research: the job adapter picks it) or whose
# model a knob replaces after the build (the memory-search slots call).
NOT_PINNABLE = frozenset({"deep_research", "fact_query_slots"})


def build_provider_catalogue(registry: ProviderRegistry) -> ProviderCatalogue:
    """The allowed providers of every agent type (`AgentProviderStrategy.STRATEGIES`) and, per registered provider, its
    model at every tier (`get_model_for_tier`; a tier a provider does not map is left out) and its project tier floor
    (`ProviderCapabilities.project_tier_floor`, when it declares one). Like a tier, the floor is read best effort: a
    provider whose capabilities cannot be read declares no floor and is logged, and the catalogue is still built (the
    admin page and the cost table need it; a project run reads the floor from the live capabilities in
    `AgentContextBuilder._build` anyway)."""
    models = {}
    floors = {}
    for name in registry.list_available():
        provider = registry.get(name)
        try:
            floor = provider.get_capabilities().project_tier_floor
        except Exception as exc:
            logger.warning(f"⚙️ Provider catalogue: {name} declares no readable capabilities, so no project floor: {exc}")
            floor = None
        if isinstance(floor, PerformanceTier):
            floors[name] = floor
        tiers = {}
        for tier in PerformanceTier:
            try:
                tiers[tier.value] = provider.get_model_for_tier(tier)
            except Exception as exc:
                logger.debug(f"⚙️ Provider catalogue: {name} has no model for tier {tier.value}: {exc}")
        models[name] = tiers
    return ProviderCatalogue(
        allowed_providers={agent: tuple(s.get("allowed_providers", ()))
                           for agent, s in AgentProviderStrategy.STRATEGIES.items()},
        models=models, project_tier_floors=floors)


def build_built_in_config(consolidation: Optional[ConsolidationSettings] = None,
                          registry: Optional[ProviderRegistry] = None) -> BuiltInConfig:
    strategies = AgentProviderStrategy.STRATEGIES
    agents = (set(strategies) | set(_DEFAULT_AGENT_TIERS)) - NOT_USER_RESOLVED
    catalogue = (build_provider_catalogue(registry) if registry is not None else ProviderCatalogue(
        allowed_providers={agent: tuple(s.get("allowed_providers", ())) for agent, s in strategies.items()}))
    scalars = {} if consolidation is None else {CONSOLIDATION_THRESHOLD.key: consolidation.threshold,
                                                CONSOLIDATION_BATCH_SIZE.key: consolidation.batch_size}
    return BuiltInConfig(
        intent_access=system_intent_defaults(ALL_DESCRIPTORS), scalars=scalars,
        **model_built_ins(
            agent_types=agents,
            default_providers={agent: s["default_provider"] for agent, s in strategies.items()},
            thinking_agents=THINKING_AGENTS & agents,
            pinned_agents=agents - NOT_PINNABLE,
            catalogue=catalogue,
            code_pins={CONSOLIDATION: CONSOLIDATION_CODE_PIN}),
        **inbox_built_ins({r.type_id: r.policy for r in OWNER_INBOX_TYPES}))
