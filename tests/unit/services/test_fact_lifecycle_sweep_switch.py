"""The per-account switch of the fact lifecycle (`fact_lifecycle_enabled`): the janitor does not visit an account whose
resolved value is False (no staling, no review task, no counters row, no refused-expiry alert), an enabled account in the
same run is swept as before, the owner user's value wins over the account's, and a janitor without the configuration
sweeps every account.

The real service on the review world (as in `test_fact_lifecycle_sweep_review.py`), with a configuration over two accounts."""
import logging
from datetime import timedelta
from typing import Dict, Optional

from src.domain.billing import BillingAccount
from src.domain.config_resolution import BuiltInConfig
from src.domain.fact_lifecycle_day import CounterField
from src.domain.user import UserBotConfig, UserProfile
from src.services.configuration_service import ConfigurationService
from src.services.fact_lifecycle_sweep_service import FactLifecycleSweepService
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from tests.support.fact_kit import ACC, OTHER
from tests.support.fact_lifecycle_world import PAST
from tests.support.fact_review_world import ReviewWorld
from tests.unit.services.test_fact_lifecycle_sweep_review import daily, daily_ids, due, review_tasks
from tests.unit.services.test_fact_review_selection import USER

OTHER_USER = "usr-2"
TZ = "Europe/Lisbon"


class Accounts:
    """ACC owned by USER and OTHER by OTHER_USER, each with its own defaults."""

    def __init__(self, defaults: Dict[str, Optional[UserBotConfig]]) -> None:
        self.held = {
            ACC: BillingAccount(account_id=ACC, iam_policy={USER: "owner"}, account_defaults=defaults.get(ACC)),
            OTHER: BillingAccount(account_id=OTHER, iam_policy={OTHER_USER: "owner"}, account_defaults=defaults.get(OTHER)),
        }

    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        return self.held.get(account_id)


class Users:
    def __init__(self, enabled: Dict[str, Optional[bool]]) -> None:
        self.held = {
            user: UserProfile(user_id=user, account_id=account,
                              config=UserBotConfig(timezone=TZ, fact_lifecycle_enabled=enabled.get(user)))
            for user, account in ((USER, ACC), (OTHER_USER, OTHER))
        }

    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return self.held.get(user_id)


def switched(world: ReviewWorld, *, user: Optional[Dict[str, Optional[bool]]] = None,
             account: Optional[Dict[str, Optional[bool]]] = None) -> FactLifecycleSweepService:
    accounts = Accounts({key: UserBotConfig(fact_lifecycle_enabled=value) for key, value in (account or {}).items()})
    users = Users(user or {})
    return FactLifecycleSweepService(
        world.repo, world.counters, world.sink, False, clock=world.clock,
        review_store=world.review_store, task_queue=world.queue,
        owner_zones=OwnerTimezoneResolver(accounts, users),
        configuration=ConfigurationService(user_repo=users, account_repo=accounts, built_in=BuiltInConfig(intent_access={})),
        bio_cache=world.bio,
    )


async def two_accounts_with_a_due_fact(world: ReviewWorld):
    mine = await due(world, "Alex has a dentist appointment")
    other = await world.seed("Clara waters the plants", account=OTHER, expires_at=PAST)
    return mine, other


async def test_a_switched_off_account_is_not_swept_and_an_enabled_one_is(caplog):
    world = ReviewWorld()
    off, on = await two_accounts_with_a_due_fact(world)

    with caplog.at_level(logging.INFO):
        result = await switched(world, user={USER: False}).sweep()

    assert world.docs[off]["state"] == "current" and world.docs[on]["state"] == "stale"
    assert daily_ids(world) == {f"{OTHER}:{world.now.date().isoformat()}"}
    assert (result["accounts"], result["lifecycle_off"], result["staled"]) == (1, 1, 1)
    assert any("skipped: lifecycle off" in r.getMessage() for r in caplog.records)


async def test_a_switched_off_account_gets_no_review_task():
    world = ReviewWorld()
    await world.seed_stale("Clara kept a diary entry")                     # a stale fact and no review yet: the review is due

    off = await switched(world, user={USER: False}).sweep()
    assert review_tasks(world) == [] and off["review_enqueued"] == 0

    on = await switched(world).sweep()
    assert len(review_tasks(world)) == 1 and on["review_enqueued"] == 1


async def test_a_switched_off_account_is_not_alerted_for_yesterdays_refused_expiry_calls():
    world = ReviewWorld()
    yesterday = world.now.date() - timedelta(days=1)
    await world.counters.add(ACC, yesterday, {CounterField.EXPIRY_TOOL_ERRORS: 5})

    await switched(world, user={USER: False}).sweep()

    assert [text for text in world.sink.texts if text.startswith("🚨")] == []
    assert daily_ids(world) == set()


async def test_the_owner_users_value_wins_over_the_accounts():
    world = ReviewWorld()
    off, _ = await two_accounts_with_a_due_fact(world)

    await switched(world, user={USER: False}, account={ACC: True}).sweep()
    assert world.docs[off]["state"] == "current"

    await switched(world, user={USER: True}, account={ACC: False}).sweep()
    assert world.docs[off]["state"] == "stale" and daily(world)["staled"] == 1


async def test_the_accounts_value_applies_when_the_owner_user_sets_none():
    world = ReviewWorld()
    off, on = await two_accounts_with_a_due_fact(world)

    await switched(world, account={ACC: False}).sweep()

    assert (world.docs[off]["state"], world.docs[on]["state"]) == ("current", "stale")


async def test_without_the_configuration_every_account_is_swept():
    world = ReviewWorld()
    off, on = await two_accounts_with_a_due_fact(world)

    janitor = FactLifecycleSweepService(world.repo, world.counters, world.sink, False, clock=world.clock, bio_cache=world.bio)
    result = await janitor.sweep()

    assert (world.docs[off]["state"], world.docs[on]["state"]) == ("stale", "stale")
    assert result["accounts"] == 2 and "lifecycle_off" not in result
