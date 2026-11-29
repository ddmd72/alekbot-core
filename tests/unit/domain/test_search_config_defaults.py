"""SearchConfig defaults are built per instance — no None state, no shared mutable lists."""
from src.domain.billing import AccountTier
from src.domain.settings import SearchConfig


def test_every_default_is_populated_without_post_init():
    config = SearchConfig()

    # S6: the biographical keyword lists are deleted; the tiered limit maps are the remaining built defaults
    for limits in (config.TIERED_SEMANTIC_LIMITS, config.TIERED_BIOGRAPHICAL_LIMITS, config.TIERED_PRINCIPLES_LIMITS):
        assert set(limits) == {AccountTier.FREE, AccountTier.FAMILY, AccountTier.PRO, AccountTier.ENTERPRISE}


def test_mutating_one_instance_does_not_leak_into_the_next():
    first = SearchConfig()
    # S6: the keyword lists are deleted; every remaining mutable default (the three tiered maps) is checked
    first.TIERED_SEMANTIC_LIMITS[AccountTier.FREE] = 999
    first.TIERED_BIOGRAPHICAL_LIMITS[AccountTier.FREE] = 999
    first.TIERED_PRINCIPLES_LIMITS[AccountTier.FREE] = 999

    second = SearchConfig()

    assert second.TIERED_SEMANTIC_LIMITS[AccountTier.FREE] == 20
    assert 999 not in (second.TIERED_BIOGRAPHICAL_LIMITS[AccountTier.FREE], second.TIERED_PRINCIPLES_LIMITS[AccountTier.FREE])
