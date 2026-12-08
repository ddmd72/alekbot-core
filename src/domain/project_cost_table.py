"""The cost table the projects specialist proposes a project's model from (alek-ops design
`project_conversational_management.md`, "Mechanism"; PROJECT_CHANNELS_RFC §5.4).

A project runs on a provider and a tier of Smart's, fixed for its session. The owner should not need model names or
prices to choose one, and the model that proposes it must not guess them: code builds the table. One row per provider
Smart may run on (`ProviderCatalogue.allowed_providers["smart"]`, registered in this deployment) and per tier Smart is
offered at (`SMART_TIERS`): the model the provider serves at that tier (the adapters' tier maps, read into the
catalogue), its output price from the billing table, a cost class by fixed output-price thresholds, and its ratio to the
owner's main Smart setting (output price over the main setting's output price). The output price is the measure because
a chat turn's cost grows with what the model writes, and the cache keeps the repeated input cheap on every provider. A
model with no price row has no class and no ratio: it is shown as unknown, never as free.

Public interface:
    CostClass                                    the four classes
    SMART_TIERS                                  the tiers a project may run on
    cost_class(output_usd) -> CostClass          the class of an output price (USD per million tokens)
    CostRow, CostTable                           one row; the table with the main setting's row
    build_cost_table(catalogue, main, price)     the table
    render_ratio(ratio) -> str                   "x0.5"

The module holds the small types of one concept (the cost table) on purpose, waiving the one-public-class rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, List, Optional, Tuple

from .project import ProjectExecutionSetting
from .provider_catalogue import ProviderCatalogue
from .user import PerformanceTier, lift_to_floor

SMART_AGENT_TYPE = "smart"
SMART_TIERS: Tuple[PerformanceTier, ...] = (
    PerformanceTier.ECO, PerformanceTier.BALANCED, PerformanceTier.PERFORMANCE, PerformanceTier.ULTRA,
)


class CostClass(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    VERY_HIGH = "very_high"


# Output price in USD per million tokens, upper bounds inclusive: a small model, a mid model, a large one, the largest.
_THRESHOLDS: Tuple[Tuple[float, CostClass], ...] = (
    (3.0, CostClass.LOW), (12.0, CostClass.MEDIUM), (30.0, CostClass.HIGH),
)


def cost_class(output_usd: float) -> CostClass:
    """The class of an output price (USD per million tokens) by the fixed thresholds."""
    for bound, klass in _THRESHOLDS:
        if output_usd <= bound:
            return klass
    return CostClass.VERY_HIGH


def render_ratio(ratio: float) -> str:
    """A ratio to the main setting as the owner and the model read it: `x0.5`, `x2`, `x1`."""
    return f"x{ratio:.2f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class CostRow:
    """One provider at one tier: its model, its output price (None: no price row), its class and its ratio to the
    main setting (None when either price is unknown)."""
    provider: str
    tier: PerformanceTier
    model: str
    output_usd: Optional[float]
    cost_class: Optional[CostClass]
    ratio: Optional[float]


@dataclass(frozen=True)
class CostTable:
    """The rows, the owner's main Smart setting and its row (None when that provider or tier is not in the table)."""
    rows: Tuple[CostRow, ...]
    main: ProjectExecutionSetting
    main_row: Optional[CostRow]

    def row(self, provider: str, tier: PerformanceTier) -> Optional[CostRow]:
        return next((r for r in self.rows if r.provider == provider and r.tier is tier), None)

    def render(self) -> str:
        """The table as the specialist reads it: the main setting first, then one line per row."""
        lines = [f"The owner's main Smart setting: {_setting(self.main)}"
                 + (f" ({_cost(self.main_row)})" if self.main_row is not None else " (not in the table)") + "."]
        for r in self.rows:
            ratio = render_ratio(r.ratio) if r.ratio is not None else "ratio unknown"
            lines.append(f"- provider {r.provider}, tier {r.tier.value}: {r.model}; {_cost(r)}; {ratio} the main "
                         "setting's price")
        return "\n".join(lines)


def _setting(setting: ProjectExecutionSetting) -> str:
    effort = f", thinking effort {setting.thinking_effort}" if setting.thinking_effort else ""
    return f"provider {setting.provider}, tier {setting.tier.value}{effort}"


def _cost(row: CostRow) -> str:
    if row.output_usd is None or row.cost_class is None:
        return "price unknown"
    return f"output ${row.output_usd:g} per million tokens, cost {row.cost_class.value.replace('_', ' ')}"


def build_cost_table(catalogue: ProviderCatalogue, main: ProjectExecutionSetting,
                     price: Callable[[str], Optional[float]]) -> CostTable:
    """The table (module docstring): Smart's allowed providers that the catalogue has models for, in the catalogue's
    allowed order, each at every tier of `SMART_TIERS` it maps at or above its project tier floor (a tier below it is
    not offered to a project); `price` is the billing table's output price. The main setting's price is read before
    that cut, so its ratio holds even when the main setting sits below a floor."""
    priced: List[Tuple[str, PerformanceTier, str, Optional[float]]] = []
    for provider in catalogue.allowed_providers.get(SMART_AGENT_TYPE, ()):
        models = catalogue.models.get(provider)
        if not models:
            continue
        for tier in SMART_TIERS:
            model = models.get(tier.value)
            if model:
                priced.append((provider, tier, model, price(model)))
    main_price = next((p for prov, tier, _, p in priced if prov == main.provider and tier is main.tier), None)
    rows = tuple(
        CostRow(provider=prov, tier=tier, model=model, output_usd=p,
                cost_class=cost_class(p) if p is not None else None,
                ratio=round(p / main_price, 2) if p is not None and main_price else None)
        for prov, tier, model, p in priced
        if lift_to_floor(tier, catalogue.project_tier_floors.get(prov)) is tier)
    main_row = next((r for r in rows if r.provider == main.provider and r.tier is main.tier), None)
    return CostTable(rows=rows, main=main, main_row=main_row)
