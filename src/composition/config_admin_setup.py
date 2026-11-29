"""Wiring of the administration area's write service (CONFIG_OVERRIDE_HIERARCHY_RFC §4.7): `ConfigAdminService` over the
graph's stores, the agent factory (snapshot and prompt-cache eviction), the biography refresher, the account lock and the
device session store (the fresh-proof check), with the system owner's user id. The read-only provider catalogue of the
system page is built here too (`build_provider_catalogue`) and travels beside the service on the graph: the service may
not import the provider strategy (REQ-ARCH-22) and its constructor is at the arity cap.

Built in the graph after the agent factory; the owner id is the optional knob `DOCS_OWNER_USER_ID`, read by `config/system_owner.owner_user_id()` (the one reader, shared with the
web owner gate): unset, nobody is the owner and every apply is refused.
"""
from typing import Optional

from ..config.system_owner import owner_user_id as configured_owner_user_id
from ..domain.provider_catalogue import ProviderCatalogue
from ..domain.user import PerformanceTier
from ..ports.agent_factory_port import AgentFactoryPort
from ..services.agent_context_builder import AgentProviderStrategy
from ..services.config_admin_service import ConfigAdminService
from ..services.provider_registry import ProviderRegistry
from ..utils.logger import logger
from .identity_setup import DeviceAuth, Identity
from .service_container import ServiceContainer


def build_provider_catalogue(registry: ProviderRegistry) -> ProviderCatalogue:
    """The allowed providers of every agent type (`AgentProviderStrategy.STRATEGIES`) and, per registered provider, its
    model at every tier (`get_model_for_tier`; a tier a provider does not map is left out)."""
    models = {}
    for name in registry.list_available():
        provider = registry.get(name)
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
        models=models)


def build_config_admin(*, container: ServiceContainer, identity: Identity, device_auth: DeviceAuth,
                       agents: AgentFactoryPort, owner_user_id: Optional[str] = None) -> ConfigAdminService:
    owner = owner_user_id if owner_user_id is not None else configured_owner_user_id()
    return ConfigAdminService(
        users=identity.user_repo, accounts=identity.account_repo, system_store=container.system_config_store,
        whitelist=identity.whitelist_repo, facts_pins=device_auth.facts_pins, agents=agents,
        biography=container.biographical_context_service, account_lock=device_auth.account_lock,
        sessions=device_auth.session_repo, configuration=container.config_service, owner_user_id=owner)
