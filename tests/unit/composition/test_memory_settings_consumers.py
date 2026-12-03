"""The memory and context settings have one reader: the resolver behind `ConfigurationService` (CONFIG_OVERRIDE_HIERARCHY_RFC
§4.4, §5 S3). Each consumer runs over the real `ConfigurationService` with a stored SYSTEM level and an ACCOUNT level: the
agent factory's build (search limit, recent full turns, the consolidator's biography limits), the biographical cache's
own rebuild (the same ACCOUNT-level limits, so both paths read one value), the SYSTEM-only consolidation window (the
session store's sliding window and `$consolidate`, over the cached SYSTEM level) and the janitor's review interval. What is asserted is the value each consumer acts on."""
from datetime import timedelta
from typing import Any, Dict, Optional
from unittest.mock import AsyncMock, Mock

import pytest

from src.adapters.fact_management_adapter import FactManagementAdapter
from src.composition.built_in_config import build_built_in_config
from src.composition.user_agent_factory import UserAgentFactory
from src.config.environment import Environment, EnvironmentConfig
from src.config.settings import consolidation_settings
from src.domain.billing import BillingAccount
from src.domain.config_resolution import BuiltInConfig, SystemEntry
from src.domain.settings import ConsolidationSettings
from src.domain.user import UserBotConfig, UserProfile
from src.services.biographical_context_service import BiographicalContextService
from src.domain.config_admin import AdminTarget, SettingChange
from src.domain.setting_registry import Invalid, Level, SettingRef, declaration
from src.services.configuration_service import SYSTEM_LEVEL_MAX_AGE_S, ConfigurationService
from src.services.consolidation_window_resolver import ConsolidationWindowResolver
from src.services.fact_lifecycle_sweep_service import FactLifecycleSweepService
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from tests.support.agent_services_kit import user_agent_factory_kwargs
from tests.support.fact_kit import ACC
from tests.support.fact_review_world import ReviewWorld
from tests.support.system_config_store import FakeSystemConfigStore
from tests.unit.adapters.test_session_store_kit import SID, TEXTS, Handoffs, append_each, make_store, new_db, settle, texts
from tests.unit.handlers.test_conversation_handler_utils import _make_handler
from tests.unit.services.test_config_admin_service import World as AdminWorld
from tests.unit.services.test_biographical_context_explicit_limits import _LimitHonouringRepo, _mindset, _plain
from tests.unit.services.test_fact_lifecycle_sweep_review import Accounts as ReviewAccounts
from tests.unit.services.test_fact_lifecycle_sweep_review import Users as ReviewUsers
from tests.unit.services.test_fact_lifecycle_sweep_review import daily, due
from tests.unit.services.test_user_agent_factory import _make_context

USER_ID, ACCOUNT_ID = "usr-1", "acc-1"
PRODUCTION = BuiltInConfig(intent_access={}, scalars={"consolidation_threshold": 50, "consolidation_batch_size": 30})


class Accounts:
    def __init__(self, defaults: Optional[UserBotConfig]) -> None:
        self.account = BillingAccount(account_id=ACCOUNT_ID, account_defaults=defaults)

    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        return self.account if account_id == ACCOUNT_ID else None


class FailingUsers:
    async def get_user(self, user_id: str) -> None:
        raise RuntimeError("user store down")


def profile_users(user: UserBotConfig) -> Any:
    users = AsyncMock()
    users.get_user = AsyncMock(return_value=UserProfile(user_id=USER_ID, account_id=ACCOUNT_ID, config=user))
    return users


def configuration(*, system: Dict[str, Any], account: Optional[UserBotConfig], user: UserBotConfig) -> ConfigurationService:
    """The real resolver over one user of one account and a stored SYSTEM level (keys by path)."""
    store = FakeSystemConfigStore({key: SystemEntry(value, None) for key, value in system.items()})
    return ConfigurationService(user_repo=profile_users(user), account_repo=Accounts(account), built_in=PRODUCTION,
                                system_store=store)


# ------------------------------------------------------------------------------------------------ the agent factory

async def build_agents(config_service: ConfigurationService, user: UserBotConfig) -> Dict[str, Any]:
    context_builder = Mock()
    context_builder.build = Mock(side_effect=lambda agent_type, cfg: _make_context(agent_type, "gemini-2.0-flash"))
    repository = AsyncMock()
    repository.get_active_facts = AsyncMock(return_value=[])
    deps = {"config": {"GEMINI_API_KEY": "k", "ANTHROPIC_API_KEY": "k", "CONSOLIDATION": ConsolidationSettings()},
            "deploy_topology": Mock(), "coordinator": Mock(), "user_repo": profile_users(user),
            "session_store": Mock(), "embedding_service": Mock(), "fact_search": Mock(), "repository": repository,
            "config_service": config_service, "biographical_context_service": Mock(),
            "context_builder": context_builder, "assembly_service": None,
            "fact_management_adapter_factory": Mock(return_value=Mock(spec=FactManagementAdapter)),
            "email_search_service": Mock()}
    return await UserAgentFactory(**user_agent_factory_kwargs(**deps))._create_and_cache_agents(USER_ID)


async def test_the_factory_builds_the_agents_with_the_system_and_account_values():
    user = UserBotConfig(biographical_cache_limit=90, principles_cache_limit=2)     # the user's limits are not read
    config_service = configuration(
        system={"semantic_search_limit": 44, "history_recent_full_turns": 5, "principles_cache_limit": 11},
        account=UserBotConfig(history_recent_full_turns=3, biographical_cache_limit=40), user=user)

    cached = await build_agents(config_service, user)

    assert cached["router_agent"].prefetch_limit == 44                                  # SYSTEM
    assert cached["quick_agent"].history_recent_full_turns == 3                          # ACCOUNT over SYSTEM
    assert cached["smart_agent"].history_recent_full_turns == 3
    consolidator = cached["consolidation_agent"]
    assert (consolidator.facts_limit, consolidator.principles_limit) == (40, 11)          # ACCOUNT, SYSTEM


async def test_a_user_value_wins_and_a_stored_zero_inherits():
    user = UserBotConfig(semantic_search_limit=0, history_recent_full_turns=6)
    config_service = configuration(system={"semantic_search_limit": 44}, account=None, user=user)

    cached = await build_agents(config_service, user)

    assert cached["router_agent"].prefetch_limit == 44
    assert cached["quick_agent"].history_recent_full_turns == 6


async def test_the_chat_history_window_reaches_smart_and_quick_from_the_system_level_only():
    # SYSTEM-only: a value an account or a user stores is not read; with no SYSTEM value the built-in is no count.
    user = UserBotConfig(chat_history_window=3)
    account = UserBotConfig(chat_history_window=5)

    unset = await build_agents(configuration(system={}, account=account, user=user), user)
    set_ = await build_agents(configuration(system={"chat_history_window": 40}, account=account, user=user), user)

    assert (unset["smart_agent"].chat_history_window, unset["quick_agent"].chat_history_window) == (None, None)
    assert (set_["smart_agent"].chat_history_window, set_["quick_agent"].chat_history_window) == (40, 40)


# -------------------------------------------------------------------------- the biography: one value on both paths

async def test_the_consolidator_and_every_other_rebuild_read_the_same_biography_limits():
    user = UserBotConfig(biographical_cache_limit=90, principles_cache_limit=1)
    config_service = configuration(system={"principles_cache_limit": 4},
                                   account=UserBotConfig(biographical_cache_limit=9), user=user)
    consolidator = (await build_agents(config_service, user))["consolidation_agent"]
    service = BiographicalContextService(_LimitHonouringRepo(_mindset(6) + _plain(20)), config_service=config_service)

    resolved = await service.refresh_context(ACCOUNT_ID)
    passed = await service.refresh_context(ACCOUNT_ID, facts_limit=consolidator.facts_limit,
                                           principles_limit=consolidator.principles_limit)

    assert resolved == passed
    assert (len(resolved["principles"]), len(resolved["facts"])) == (4, 3)      # 9 selected: 6 principles, 4 kept


# ------------------------------------------------- the consolidation window: SYSTEM-only, the sliding window and `$consolidate`

class FailingStore(FakeSystemConfigStore):
    async def get(self):
        raise RuntimeError("system document unreadable")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.mark.parametrize("system, account, user, expected", [
    pytest.param({}, None, UserBotConfig(), (50, 30), id="built-in-is-the-processs"),
    pytest.param({"consolidation_threshold": 40}, UserBotConfig(consolidation_batch_size=20),
                 UserBotConfig(consolidation_threshold=25), (40, 30), id="system-only-lower-levels-not-read"),
    pytest.param({"consolidation_batch_size": 0}, None, UserBotConfig(), (50, 30), id="a-stored-zero-inherits"),
])
async def test_the_handler_and_the_sliding_window_read_the_system_consolidation_settings(system, account, user,
                                                                                         expected):
    handler, agent_factory, _, _ = _make_handler()
    agent_factory.config_service = configuration(system=system, account=account, user=user)

    settings = await handler._get_consolidation_config(USER_ID)
    window = await ConsolidationWindowResolver(agent_factory.config_service).resolve(f"{USER_ID}:C1")

    assert (settings.threshold, settings.batch_size) == expected and window == expected
    assert (settings.max_queue_messages, settings.max_retry_attempts) == (
        handler.global_config.max_queue_messages, handler.global_config.max_retry_attempts)


async def test_a_failed_system_read_gives_the_built_in():
    handler, agent_factory, _, _ = _make_handler()
    agent_factory.config_service = ConfigurationService(user_repo=FailingUsers(), account_repo=Accounts(None),
                                                        built_in=PRODUCTION, system_store=FailingStore())

    settings = await handler._get_consolidation_config(USER_ID)

    assert (settings.threshold, settings.batch_size) == (50, 30)
    assert await ConsolidationWindowResolver(agent_factory.config_service).resolve("s") == (50, 30)


async def test_the_cached_system_level_bounds_the_reads_of_every_message():
    clock, store = Clock(), FakeSystemConfigStore()
    resolver = ConsolidationWindowResolver(ConfigurationService(
        user_repo=FailingUsers(), account_repo=Accounts(None), built_in=PRODUCTION, system_store=store,
        monotonic=clock))

    windows = [await resolver.resolve(f"u{i}:C1") for i in range(50)]
    store.entries["consolidation_threshold"] = SystemEntry(40, 50)          # written outside this process
    clock.now += SYSTEM_LEVEL_MAX_AGE_S - 1
    stale = await resolver.resolve("u1:C1")
    clock.now += 2
    fresh = await resolver.resolve("u1:C1")

    assert set(windows) == {(50, 30)} and stale == (50, 30) and fresh == (40, 30)
    assert store.reads == 2


async def test_an_admin_system_edit_reaches_the_sliding_window_after_the_invalidation(kit_db):
    admin = AdminWorld()
    await admin.seed()
    resolver = ConsolidationWindowResolver(admin.configuration)
    assert await resolver.resolve(SID) == (70, 50)                          # now cached: the built-in

    applied = await admin.apply(AdminTarget.system(), SettingChange(SettingRef("consolidation_threshold"), 3),
                                SettingChange(SettingRef("consolidation_batch_size"), 1))
    reads = admin.system.reads                                              # the admin's own reads included
    handoffs = Handoffs()
    store = make_store(new_db(kit_db), handoffs=handoffs, threshold_resolver=resolver.resolve)
    await append_each(store, 4, SID)
    await settle(store)

    assert applied.applied
    assert texts(store, SID) == TEXTS[1:4] and handoffs.calls == [("u1", SID, TEXTS[:1])]     # window 3, batch 1
    assert admin.system.reads == reads + 1                                  # four messages, one re-read after the edit


def test_lower_levels_cannot_be_edited():
    for key in ("consolidation_threshold", "consolidation_batch_size"):
        decl = declaration(key)
        assert set(decl.levels) == {Level.SYSTEM}
        assert decl.validate(Level.USER, None, 40) is Invalid.LEVEL_NOT_ACCEPTED


@pytest.mark.parametrize("env, expected", [(Environment.PRODUCTION, (50, 30)), (Environment.DEVELOPMENT, (70, 50))])
async def test_the_built_in_is_the_environments_global_consolidation_settings(env, expected):
    env_config = EnvironmentConfig()
    env_config.env = env
    built_in = build_built_in_config(consolidation_settings(env_config))
    resolved = await ConfigurationService(user_repo=FailingUsers(), account_repo=Accounts(None),
                                          built_in=built_in).effective_for(USER_ID)
    assert (resolved.consolidation_threshold, resolved.consolidation_batch_size) == expected


# ------------------------------------------------------------------------------------- the janitor's review interval

@pytest.mark.parametrize("system_interval, account_interval, user_interval, days", [
    pytest.param(3, None, None, 3, id="system"),
    pytest.param(3, 2, None, 2, id="account-over-system"),
    pytest.param(3, None, 0, 3, id="a-stored-zero-inherits"),
])
async def test_the_breaker_uses_the_resolved_review_interval(system_interval, account_interval, user_interval, days):
    async def run(world: ReviewWorld) -> Dict[str, Any]:
        accounts, users = ReviewAccounts(True, account_interval), ReviewUsers(user_interval)
        store = FakeSystemConfigStore({"fact_review_interval_days": SystemEntry(system_interval, 1)})
        return await FactLifecycleSweepService(
            world.repo, world.counters, world.sink, False, clock=world.clock,
            review_store=world.review_store, task_queue=world.queue,
            owner_zones=OwnerTimezoneResolver(accounts, users), bio_cache=world.bio,
            configuration=ConfigurationService(user_repo=users, account_repo=accounts,
                                               built_in=BuiltInConfig(intent_access={}), system_store=store),
        ).sweep()

    limit = timedelta(days=days, hours=72)
    at_the_edge = ReviewWorld()
    await at_the_edge.seed_state(account_id=ACC, last_review_at=at_the_edge.now - limit)
    await at_the_edge.seed_stale("A stale placeholder fact")
    await due(at_the_edge, "Alex has a dentist appointment")
    await run(at_the_edge)
    assert daily(at_the_edge)["breaker"] == "ok"

    past_it = ReviewWorld()
    await past_it.seed_state(account_id=ACC, last_review_at=past_it.now - limit - timedelta(seconds=1))
    await past_it.seed_stale("A stale placeholder fact")
    await due(past_it, "Alex has a dentist appointment")
    await run(past_it)
    assert daily(past_it)["breaker"] == "tripped"
