"""`build_provider_catalogue` (the read-only block of the administration area's system page): the allowed providers come
from the agent provider strategy and the models from each registered provider's own tier mapping."""
from src.composition.config_admin_setup import build_provider_catalogue
from src.domain.user import PerformanceTier
from src.services.agent_context_builder import AgentProviderStrategy
from src.services.provider_registry import ProviderRegistry


class _Provider:
    def __init__(self, prefix: str, unmapped=()) -> None:
        self._prefix, self._unmapped = prefix, set(unmapped)

    def get_model_for_tier(self, tier: PerformanceTier) -> str:
        if tier in self._unmapped:
            raise ValueError(f"unsupported tier {tier}")
        return f"{self._prefix}-{tier.value}"


def test_the_catalogue_lists_the_strategys_providers_and_each_providers_tier_models():
    registry = ProviderRegistry()
    registry.register("alpha", _Provider("a"))
    registry.register("beta", _Provider("b", unmapped=[PerformanceTier.ULTRA]))

    catalogue = build_provider_catalogue(registry).plain()

    assert catalogue["allowed_providers"]["smart"] == list(AgentProviderStrategy.STRATEGIES["smart"]["allowed_providers"])
    assert catalogue["models"]["alpha"] == {tier.value: f"a-{tier.value}" for tier in PerformanceTier}
    assert "ultra" not in catalogue["models"]["beta"] and catalogue["models"]["beta"]["eco"] == "b-eco"
