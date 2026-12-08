import pytest

from src.services.cost_calculator import calculate_cost


def test_calculate_cost_unknown_model():
    cost = calculate_cost("unknown-model", prompt_tokens=1000, completion_tokens=1000)
    assert cost == 0.0


def test_calculate_cost_gpt56_input_output():
    # GPT-5.6 list prices per 1M after the 2026-07-30 cut: Luna $0.20/$1.20 (was $1/$6),
    # Terra $2/$12 (was $2.50/$15), Sol $5/$30 (unchanged).
    assert calculate_cost("gpt-5.6-luna", prompt_tokens=1_000_000, completion_tokens=0) == 0.20
    assert calculate_cost("gpt-5.6-luna", prompt_tokens=0, completion_tokens=1_000_000) == 1.20
    assert calculate_cost("gpt-5.6-terra", prompt_tokens=1_000_000, completion_tokens=0) == 2.00
    assert calculate_cost("gpt-5.6-terra", prompt_tokens=0, completion_tokens=1_000_000) == 12.00
    assert calculate_cost("gpt-5.6-sol", prompt_tokens=1_000_000, completion_tokens=0) == 5.00
    assert calculate_cost("gpt-5.6-sol", prompt_tokens=0, completion_tokens=1_000_000) == 30.00


def test_calculate_cost_gpt56_cache_read_and_write():
    # cache_read = 0.10x input; cache_write = 1.25x input (new billed dimension on 5.6).
    # The multipliers survived the 2026-07-30 cut — only the base moved.
    # Luna input $0.20/1M → 1M cache-read = $0.02, 1M cache-write = $0.25.
    assert calculate_cost("gpt-5.6-luna", prompt_tokens=0, completion_tokens=0,
                          cache_read_tokens=1_000_000) == 0.02
    assert calculate_cost("gpt-5.6-luna", prompt_tokens=0, completion_tokens=0,
                          cache_creation_tokens=1_000_000) == 0.25


def test_calculate_cost_grok_input_output():
    # xAI list prices per 1M, verified against the live rate card 2026-08-14.
    # grok-4.6 undercuts Sonnet 5 on output ($6 vs $10) at the same $2 input.
    assert calculate_cost("grok-4.6", prompt_tokens=1_000_000, completion_tokens=0) == 2.00
    assert calculate_cost("grok-4.6", prompt_tokens=0, completion_tokens=1_000_000) == 6.00
    assert calculate_cost("grok-4.5", prompt_tokens=1_000_000, completion_tokens=0) == 2.00
    assert calculate_cost("grok-4.5", prompt_tokens=0, completion_tokens=1_000_000) == 6.00
    assert calculate_cost("grok-4.3", prompt_tokens=1_000_000, completion_tokens=0) == 1.25
    assert calculate_cost("grok-4.3", prompt_tokens=0, completion_tokens=1_000_000) == 2.50


def test_calculate_cost_grok_cache_read():
    # xAI caches automatically; cache_read is the cached-input price as a multiplier
    # of input — 4.6: 0.50/2.00, 4.5: 0.30/2.00, 4.3: 0.20/1.25.
    assert calculate_cost("grok-4.6", prompt_tokens=0, completion_tokens=0,
                          cache_read_tokens=1_000_000) == 0.50
    assert calculate_cost("grok-4.5", prompt_tokens=0, completion_tokens=0,
                          cache_read_tokens=1_000_000) == 0.30
    assert round(calculate_cost("grok-4.3", prompt_tokens=0, completion_tokens=0,
                                cache_read_tokens=1_000_000), 4) == 0.20


def test_calculate_cost_grok_charges_nothing_for_cache_writes():
    """Unlike GPT-5.6 (1.25x input), xAI does not bill cache creation."""
    assert calculate_cost("grok-4.6", prompt_tokens=0, completion_tokens=0,
                          cache_creation_tokens=1_000_000) == 0.0


def test_retired_grok_ids_priced_far_below_what_actually_runs():
    """grok-4-1-fast-* are retired: absent from GET /v1/models, yet they still answer
    HTTP 200 while xAI serves grok-4.3. Requesting one does not fail, it MIS-BILLS —
    which is why MODEL_TIERS must only carry IDs the models endpoint lists. These
    entries are kept solely so historical rows still price."""
    retired = calculate_cost("grok-4-1-fast-non-reasoning",
                             prompt_tokens=1_000_000, completion_tokens=1_000_000)
    actually_served = calculate_cost("grok-4.3",
                                     prompt_tokens=1_000_000, completion_tokens=1_000_000)
    assert retired == 0.70
    assert actually_served == 3.75
    assert actually_served > retired * 5


# ============================================================================
# Invariant: every tier-resolvable model must be priced
#
# calculate_cost returns 0.0 for an unknown model — SILENTLY. So a tier pointing
# at an id absent from _PRICING_PER_MILLION_TOKENS does not fail, it bills that
# traffic at zero. This has now happened twice: the retired grok-4-1-fast-* ids
# (under-reported ~5x) and gemini-3.5-flash-lite when ECO was pinned off the
# `-latest` alias (would have reported $0.00). One assertion closes both.
# ============================================================================

def _all_tier_models():
    from src.adapters.claude_adapter import ClaudeAdapter
    from src.adapters.gemini_adapter import GeminiAdapter
    from src.adapters.grok_adapter import GrokAdapter
    from src.adapters.openai_adapter import OpenAIAdapter

    for adapter in (ClaudeAdapter, GeminiAdapter, GrokAdapter, OpenAIAdapter):
        for tier, model in adapter.MODEL_TIERS.items():
            yield adapter.__name__, tier, model


@pytest.mark.parametrize(
    "adapter_name,tier,model",
    list(_all_tier_models()),
    ids=lambda v: str(getattr(v, "value", v)),
)
def test_every_tier_model_has_a_price(adapter_name, tier, model):
    from src.domain.billing import _PRICING_PER_MILLION_TOKENS

    assert model in _PRICING_PER_MILLION_TOKENS, (
        f"{adapter_name}.MODEL_TIERS[{tier}] = {model!r} is not in the pricing table. "
        f"calculate_cost() would silently return 0.0 for every call it serves."
    )


def test_unknown_model_is_free_which_is_why_the_invariant_exists():
    """Documents the trap the test above guards: no exception, no warning, just 0."""
    assert calculate_cost("model-that-does-not-exist",
                          prompt_tokens=1_000_000, completion_tokens=1_000_000) == 0.0


# --- 2026-10-03 price refresh -------------------------------------------------------------

def test_calculate_cost_claude_5_5_generation():
    assert calculate_cost("claude-sonnet-5-5", 1_000_000, 1_000_000) == 12.0
    assert calculate_cost("claude-opus-5-5", 1_000_000, 1_000_000) == 24.0


def test_haiku_5_5_prices_and_cache_multipliers():
    # $0.10 in / $0.50 out per MTok for prompts <= 100K; cache read 10%, 5m write 125% of input.
    assert calculate_cost("claude-haiku-5-5", 1_000_000, 1_000_000) == 0.6
    assert calculate_cost("claude-haiku-5-5", 0, 0, cache_read_tokens=1_000_000) == 0.01
    assert calculate_cost("claude-haiku-5-5", 0, 0, cache_creation_tokens=1_000_000) == 0.125


def test_opus_5_5_cache_read_is_5_percent_of_input():
    # Opus 5.5 reads cache at $0.20 on a $4 input — 5%, not the usual Claude 10%.
    assert calculate_cost("claude-opus-5-5", 0, 0, cache_read_tokens=1_000_000) == 0.20
    assert calculate_cost("claude-opus-5-5", 0, 0, cache_creation_tokens=1_000_000) == 5.0


def test_gemini_current_generation_cache_read_is_10_percent_of_input():
    # 3.x Gemini bills cached input at 10% (3.5-flash-lite $0.03 on $0.30); it used to be 25%.
    assert calculate_cost("gemini-3.5-flash-lite", 0, 0, cache_read_tokens=1_000_000) == 0.03


def test_gemini_flash_latest_holds_the_post_promo_price():
    # gemini-3.8-flash is $0.75/$3.75 until 2026-12-31; we hold the $1.50/$7.50 that follows.
    assert calculate_cost("gemini-flash-latest", 1_000_000, 1_000_000) == 9.0


def test_gpt_5_6_sol_holds_the_standard_price_through_its_promo():
    assert calculate_cost("gpt-5.6-sol", 1_000_000, 1_000_000) == 35.0


def test_calculate_cost_grok_4_7():
    assert calculate_cost("grok-4.7", 1_000_000, 1_000_000) == 8.0
    assert calculate_cost("grok-4.7", 0, 0, cache_read_tokens=1_000_000) == 0.50


def test_calculate_cost_gpt6_family():
    assert calculate_cost("gpt-6-luna", 1_000_000, 1_000_000) == 0.60
    assert calculate_cost("gpt-6-sol", 1_000_000, 1_000_000) == 12.0
    assert calculate_cost("gpt-6-astra", 1_000_000, 1_000_000) == 60.0
    # 6.1-sol reads cache at 5% of input.
    assert calculate_cost("gpt-6.1-sol", 0, 0, cache_read_tokens=1_000_000) == 0.10


def test_calculate_cost_gpt_6_2_sol_every_leg():
    # $2 input, $10 output, cached input $0.10 (5%), 30-minute write $2.50 (1.25x): the 6.1 Sol's tariff.
    assert calculate_cost("gpt-6.2-sol", 1_000_000, 1_000_000) == 12.0
    assert calculate_cost("gpt-6.2-sol", 0, 0, cache_read_tokens=1_000_000) == pytest.approx(0.10)
    assert calculate_cost("gpt-6.2-sol", 0, 0, cache_creation_tokens=1_000_000) == pytest.approx(2.50)


def test_calculate_cost_fable_5_1_and_gemini_3_8_pin():
    assert calculate_cost("claude-fable-5-1", 1_000_000, 1_000_000) == 60.0
    assert calculate_cost("claude-fable-5-1", 0, 0, cache_read_tokens=1_000_000) == 0.25
    # The explicit BALANCED pin is priced like the alias that resolved to it (post-promo hold).
    assert calculate_cost("gemini-3.8-flash", 1_000_000, 1_000_000) == calculate_cost(
        "gemini-flash-latest", 1_000_000, 1_000_000)


def test_calculate_cost_gemini3_pro_and_deep_research_cache_read_is_ten_percent():
    # 3.1 Pro lists cached input at $0.20 on $2.00 input (10%); the legacy 0.25 multiplier is gone.
    # 1M cache-read tokens: models/gemini-3-pro-preview = $0.20, deep-research = $0.125.
    assert calculate_cost("models/gemini-3-pro-preview", 0, 0, cache_read_tokens=1_000_000) == pytest.approx(0.20)
    assert calculate_cost("deep-research-pro-preview-12-2025", 0, 0, cache_read_tokens=1_000_000) == pytest.approx(0.125)
