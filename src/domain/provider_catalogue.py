"""ProviderCatalogue — the read-only block of the system page of the administration area: which providers each agent
may run on and which model each registered provider serves at each performance tier. Built once in composition from the
agent provider strategy and the registered adapters; the admin service only shows it."""
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Dict, Mapping, Tuple


@dataclass(frozen=True)
class ProviderCatalogue:
    """`allowed_providers`: agent type -> its allowed providers; `models`: provider -> tier value -> model name."""
    allowed_providers: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    models: Mapping[str, Mapping[str, str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "allowed_providers", MappingProxyType(
            {agent: tuple(providers) for agent, providers in self.allowed_providers.items()}))
        object.__setattr__(self, "models", MappingProxyType(
            {provider: MappingProxyType(dict(tiers)) for provider, tiers in self.models.items()}))

    def plain(self) -> Dict[str, Any]:
        """The catalogue as plain JSON-ready data."""
        return {"allowed_providers": {a: list(p) for a, p in sorted(self.allowed_providers.items())},
                "models": {p: dict(t) for p, t in sorted(self.models.items())}}
