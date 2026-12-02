"""Claude prices a 5-minute cache write at 1.25x input and a 1-hour write at 2x (project turns send ttl "1h").

`cache_creation_1h_tokens` is a SUBSET of `cache_creation_tokens`; with only a total the whole write is priced at the
5-minute multiplier (the behaviour before the split existed). Rates: claude-sonnet-5-5 input is $2.00 per 1M.
"""
import pytest

from src.domain.billing import CACHE_WRITE_1H_MULT, ModelUsage, TokenLedger, calculate_cost

MODEL = "claude-sonnet-5-5"
ONE_M = 1_000_000
SHORT = 2.00 * 1.25  # one million 5-minute written tokens
LONG = 2.00 * CACHE_WRITE_1H_MULT  # one million 1-hour written tokens


def test_the_one_hour_multiplier_is_twice_the_input_price():
    assert CACHE_WRITE_1H_MULT == 2.0


def test_five_minute_writes_only():
    # The adapter reports total == 5m part and a 1h part of 0.
    assert calculate_cost(MODEL, 0, 0, cache_creation_tokens=ONE_M, cache_creation_1h_tokens=0) == pytest.approx(SHORT)


def test_one_hour_writes_only():
    cost = calculate_cost(MODEL, 0, 0, cache_creation_tokens=ONE_M, cache_creation_1h_tokens=ONE_M)
    assert cost == pytest.approx(LONG)


def test_both_lifetimes_in_one_turn():
    cost = calculate_cost(MODEL, 0, 0, cache_creation_tokens=3 * ONE_M, cache_creation_1h_tokens=ONE_M)
    assert cost == pytest.approx(2 * SHORT + LONG)


def test_a_total_only_keeps_the_five_minute_price():
    assert calculate_cost(MODEL, 0, 0, cache_creation_tokens=ONE_M) == pytest.approx(SHORT)


def test_a_one_hour_part_larger_than_the_total_is_clamped_to_it():
    cost = calculate_cost(MODEL, 0, 0, cache_creation_tokens=ONE_M, cache_creation_1h_tokens=5 * ONE_M)
    assert cost == pytest.approx(LONG)


def test_a_model_without_a_write_price_stays_free_of_write_cost():
    assert calculate_cost("gemini-3.8-flash", 0, 0, cache_creation_tokens=ONE_M, cache_creation_1h_tokens=ONE_M) == 0.0


def test_the_ledger_carries_the_split_to_the_price():
    ledger = TokenLedger()
    ledger.add(MODEL, cache_creation_tokens=ONE_M, cache_creation_1h_tokens=ONE_M)
    ledger.add(MODEL, cache_creation_tokens=ONE_M)
    usage = ledger.by_model[MODEL]
    assert isinstance(usage, ModelUsage)
    assert (usage.cache_creation_tokens, usage.cache_creation_1h_tokens) == (2 * ONE_M, ONE_M)
    assert usage.cost(MODEL) == pytest.approx(SHORT + LONG)
