"""The projects specialist's cost table (`domain/project_cost_table.py`): rows from the provider catalogue and the
price table, cost classes by the fixed output-price thresholds, ratios to the owner's main Smart setting."""
import pytest

from src.domain.billing import output_price
from src.domain.project import ProjectExecutionSetting
from src.domain.project_cost_table import CostClass, build_cost_table, cost_class, render_ratio
from src.domain.provider_catalogue import ProviderCatalogue
from src.domain.user import PerformanceTier as T

PRICES = {"small-1": 0.5, "mid-1": 10.0, "large-1": 20.0, "huge-1": 40.0}
CATALOGUE = ProviderCatalogue(
    allowed_providers={"smart": ("alpha", "beta", "gamma"), "notes": ("delta",)},
    models={"alpha": {"eco": "small-1", "balanced": "mid-1", "performance": "large-1", "ultra": "huge-1",
                      "tier1": "small-1"},
            "beta": {"eco": "unpriced-1", "balanced": "mid-1"},
            "delta": {"eco": "small-1"}})
MAIN = ProjectExecutionSetting(provider="alpha", tier=T.BALANCED, thinking_effort="medium")


def table(main=MAIN):
    return build_cost_table(CATALOGUE, main, PRICES.get)


@pytest.mark.parametrize("price, expected", [
    (0.0, CostClass.LOW), (3.0, CostClass.LOW), (3.01, CostClass.MEDIUM), (12.0, CostClass.MEDIUM),
    (20.0, CostClass.HIGH), (30.0, CostClass.HIGH), (30.5, CostClass.VERY_HIGH)])
def test_the_class_follows_the_fixed_output_price_thresholds(price, expected):
    assert cost_class(price) is expected


def test_rows_are_smarts_registered_providers_at_the_offered_tiers_with_classes_and_ratios():
    rows = {(r.provider, r.tier): r for r in table().rows}
    # gamma is allowed but has no models here; tier1 is not offered; delta is not Smart's
    assert set(rows) == {("alpha", T.ECO), ("alpha", T.BALANCED), ("alpha", T.PERFORMANCE), ("alpha", T.ULTRA),
                         ("beta", T.ECO), ("beta", T.BALANCED)}
    assert (rows["alpha", T.ECO].cost_class, rows["alpha", T.ECO].ratio) == (CostClass.LOW, 0.05)
    assert (rows["alpha", T.ULTRA].cost_class, rows["alpha", T.ULTRA].ratio) == (CostClass.VERY_HIGH, 4.0)
    assert (rows["beta", T.BALANCED].model, rows["beta", T.BALANCED].ratio) == ("mid-1", 1.0)


def test_a_model_with_no_price_has_no_class_and_no_ratio_never_free():
    row = table().row("beta", T.ECO)
    assert (row.model, row.output_usd, row.cost_class, row.ratio) == ("unpriced-1", None, None, None)
    assert "beta, tier eco: unpriced-1; price unknown; ratio unknown" in table().render()


def test_a_main_setting_outside_the_table_leaves_every_ratio_unknown():
    t = table(ProjectExecutionSetting(provider="gamma", tier=T.BALANCED))
    assert t.main_row is None and all(r.ratio is None for r in t.rows)
    assert "(not in the table)" in t.render()


def test_the_render_names_the_main_setting_and_every_row():
    text = table().render()
    assert text.splitlines()[0] == ("The owner's main Smart setting: provider alpha, tier balanced, thinking effort "
                                    "medium (output $10 per million tokens, cost medium).")
    assert "- provider alpha, tier ultra: huge-1; output $40 per million tokens, cost very high; x4 the main" in text


def test_a_tier_below_the_providers_project_floor_is_not_offered_and_ratios_keep_the_main_price():
    floored = ProviderCatalogue(allowed_providers=CATALOGUE.allowed_providers, models=CATALOGUE.models,
                                project_tier_floors={"alpha": T.PERFORMANCE})
    t = build_cost_table(floored, MAIN, PRICES.get)

    assert {(r.provider, r.tier) for r in t.rows} == {("alpha", T.PERFORMANCE), ("alpha", T.ULTRA),
                                                      ("beta", T.ECO), ("beta", T.BALANCED)}
    assert t.row("alpha", T.PERFORMANCE).ratio == 2.0      # against alpha·balanced, which is no longer offered
    assert t.main_row is None and "(not in the table)" in t.render()
    assert "tier eco: small-1" not in t.render()


@pytest.mark.parametrize("ratio, text", [(0.5, "x0.5"), (2.0, "x2"), (1.0, "x1"), (0.05, "x0.05")])
def test_a_ratio_reads_without_trailing_zeros(ratio, text):
    assert render_ratio(ratio) == text


def test_the_billing_output_price_reads_the_price_table():
    assert output_price("claude-sonnet-5-5") == 10.0
    assert output_price("no-such-model") is None
