"""`build_provider_catalogue` (the read-only block of the administration area's system page): the allowed providers come
from the agent provider strategy, the models from each registered provider's own tier mapping and the project tier
floors from each provider's declared capabilities."""
from src.composition.config_admin_setup import build_provider_catalogue
from src.domain.llm import ProviderCapabilities
from src.domain.user import PerformanceTier
from src.services.agent_context_builder import AgentProviderStrategy
from src.services.provider_registry import ProviderRegistry


class _Provider:
    def __init__(self, prefix: str, unmapped=(), project_tier_floor=None) -> None:
        self._prefix, self._unmapped = prefix, set(unmapped)
        self._capabilities = ProviderCapabilities(project_tier_floor=project_tier_floor)

    def get_model_for_tier(self, tier: PerformanceTier) -> str:
        if tier in self._unmapped:
            raise ValueError(f"unsupported tier {tier}")
        return f"{self._prefix}-{tier.value}"

    def get_capabilities(self) -> ProviderCapabilities:
        return self._capabilities


def test_the_catalogue_lists_the_strategys_providers_and_each_providers_tier_models():
    registry = ProviderRegistry()
    registry.register("alpha", _Provider("a"))
    registry.register("beta", _Provider("b", unmapped=[PerformanceTier.ULTRA]))

    catalogue = build_provider_catalogue(registry).plain()

    assert catalogue["allowed_providers"]["smart"] == list(AgentProviderStrategy.STRATEGIES["smart"]["allowed_providers"])
    assert catalogue["models"]["alpha"] == {tier.value: f"a-{tier.value}" for tier in PerformanceTier}
    assert "ultra" not in catalogue["models"]["beta"] and catalogue["models"]["beta"]["eco"] == "b-eco"


def test_the_catalogue_carries_each_declared_project_tier_floor_and_none_for_a_provider_without_one():
    registry = ProviderRegistry()
    registry.register("alpha", _Provider("a", project_tier_floor=PerformanceTier.PERFORMANCE))
    registry.register("beta", _Provider("b"))

    assert dict(build_provider_catalogue(registry).project_tier_floors) == {"alpha": PerformanceTier.PERFORMANCE}


class _NoCapabilities(_Provider):
    """A provider whose capabilities cannot be read (here: the call raises)."""

    def get_capabilities(self) -> ProviderCapabilities:
        raise RuntimeError("capabilities unavailable")


def test_a_provider_whose_capabilities_cannot_be_read_declares_no_floor_and_keeps_its_models():
    registry = ProviderRegistry()
    registry.register("alpha", _Provider("a", project_tier_floor=PerformanceTier.PERFORMANCE))
    registry.register("beta", _NoCapabilities("b"))

    catalogue = build_provider_catalogue(registry)

    assert dict(catalogue.project_tier_floors) == {"alpha": PerformanceTier.PERFORMANCE}
    assert catalogue.models["beta"]["eco"] == "b-eco"
