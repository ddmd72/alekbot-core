"""
Unit tests for ConfigurationService (OAuth Multi-Tenant Session 6).

RFC: docs/10_rfcs/MULTI_TENANT_OAUTH_RFC.md
"""
import logging
from types import SimpleNamespace

import pytest

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.domain.config_resolution import BuiltInConfig, SystemEntry
from src.domain.setting_registry import SettingRef, Source
from src.services.configuration_service import SYSTEM_LEVEL_MAX_AGE_S, ConfigurationService
from src.ports.account_repository import AccountRepository
from src.ports.user_repository import UserRepository
from unittest.mock import MagicMock
from src.domain.user import UserProfile, UserBotConfig
from src.domain.billing import BillingAccount, AccountTier
from tests.support.firestore_eval import EvalDb
from tests.support.system_config_store import FakeSystemConfigStore


# ============================================================================
# Fixtures
# ============================================================================
@pytest.fixture
def config_service():
    """Create ConfigurationService instance."""
    return ConfigurationService(user_repo=MagicMock(spec=UserRepository), account_repo=MagicMock(spec=AccountRepository), built_in=BuiltInConfig(intent_access={}))


@pytest.fixture
def test_user_default():
    """User with default config (no customizations)."""
    return UserProfile(
        user_id="user-1",
        email="user1@example.com",
        display_name="User 1",
        account_id="account-1",
    )


@pytest.fixture
def test_user_custom():
    """User with custom config overrides."""
    return UserProfile(
        user_id="user-2",
        email="user2@example.com",
        display_name="User 2",
        account_id="account-1",
        config=UserBotConfig(
            temperature=0.9,
            agent_tiers={"quick": "balanced"},
        ),
    )


@pytest.fixture
def test_account_no_defaults():
    """Account with no defaults set."""
    return BillingAccount(
        account_id="account-1",
        tier=AccountTier.FREE,
        iam_policy={"user-1": "owner"},
    )


@pytest.fixture
def test_account_with_defaults():
    """Account with defaults configured."""
    return BillingAccount(
        account_id="account-1",
        tier=AccountTier.PRO,
        iam_policy={"user-1": "owner", "user-2": "member"},
        account_defaults=UserBotConfig(
            temperature=0.7,
            default_tier="eco",
            agent_tiers={"router": "eco", "planning": "balanced"},
        ),
    )


# ============================================================================
# get_effective_config() Tests
# ============================================================================
def test_get_effective_config_no_account_defaults(
    config_service, test_user_custom, test_account_no_defaults
):
    """Test Case 1: No account defaults → use user config as-is."""
    effective = config_service.get_effective_config(
        test_user_custom, test_account_no_defaults
    )

    # Should return user config unchanged
    assert effective.temperature == 0.9
    assert effective.agent_tiers == {"quick": "balanced"}


def test_get_effective_config_user_has_no_overrides(
    config_service, test_user_default, test_account_with_defaults
):
    """Test Case 2: User has default config → use account defaults."""
    effective = config_service.get_effective_config(
        test_user_default, test_account_with_defaults
    )

    # Should return account defaults
    assert effective.temperature == 0.7
    assert effective.default_tier == "eco"
    assert effective.agent_tiers == {"router": "eco", "planning": "balanced"}


def test_get_effective_config_merge(
    config_service, test_user_custom, test_account_with_defaults
):
    """Test Case 3: User has overrides → merge account defaults + user overrides."""
    effective = config_service.get_effective_config(
        test_user_custom, test_account_with_defaults
    )

    # User temperature override should win
    assert effective.temperature == 0.9

    # Account default_tier should be used (user didn't override)
    assert effective.default_tier == "eco"

    # Dict merge: account tiers + user tiers
    assert effective.agent_tiers == {
        "router": "eco",  # from account
        "planning": "balanced",  # from account
        "quick": "balanced",  # from user
    }


def test_get_effective_config_user_overrides_scalar_field(config_service):
    """Test scalar field override (temperature)."""
    user = UserProfile(
        user_id="user-3",
        email="user3@example.com",
        account_id="account-1",
        config=UserBotConfig(temperature=0.95),
    )

    account = BillingAccount(
        account_id="account-1",
        tier=AccountTier.FREE,
        iam_policy={"user-3": "member"},
        account_defaults=UserBotConfig(temperature=0.7),
    )

    effective = config_service.get_effective_config(user, account)

    # User override should win
    assert effective.temperature == 0.95


def test_get_effective_config_dict_deep_merge(config_service):
    """Test dict field deep merge (agent_tiers)."""
    user = UserProfile(
        user_id="user-4",
        email="user4@example.com",
        account_id="account-1",
        config=UserBotConfig(
            agent_tiers={"quick": "eco", "specialist": "eco"}
        ),
    )

    account = BillingAccount(
        account_id="account-1",
        tier=AccountTier.FREE,
        iam_policy={"user-4": "member"},
        account_defaults=UserBotConfig(
            agent_tiers={"router": "balanced", "planning": "eco"}
        ),
    )

    effective = config_service.get_effective_config(user, account)

    # Should have keys from both account and user
    assert effective.agent_tiers == {
        "router": "balanced",  # from account
        "planning": "eco",  # from account
        "quick": "eco",  # from user
        "specialist": "eco",  # from user
    }


def test_get_effective_config_empty_account_defaults(config_service):
    """Test with account_defaults = UserBotConfig() (all defaults)."""
    user = UserProfile(
        user_id="user-5",
        email="user5@example.com",
        account_id="account-1",
        config=UserBotConfig(temperature=0.8),
    )

    account = BillingAccount(
        account_id="account-1",
        tier=AccountTier.FREE,
        iam_policy={"user-5": "owner"},
        account_defaults=UserBotConfig(),  # Empty defaults
    )

    effective = config_service.get_effective_config(user, account)

    # User override should still apply
    assert effective.temperature == 0.8


# ============================================================================
# _is_default_config() Tests
# ============================================================================
def test_is_default_config_true(config_service):
    """Test detection of default config (no customizations)."""
    default_config = UserBotConfig()

    assert config_service._is_default_config(default_config) is True


def test_is_default_config_false_scalar_override(config_service):
    """Test detection of customized config (scalar field changed)."""
    custom_config = UserBotConfig(temperature=0.9)

    assert config_service._is_default_config(custom_config) is False


def test_is_default_config_false_dict_override(config_service):
    """Test detection of customized config (dict field changed)."""
    custom_config = UserBotConfig(agent_tiers={"router": "eco"})

    assert config_service._is_default_config(custom_config) is False


def test_is_default_config_false_multiple_overrides(config_service):
    """Test detection of customized config (multiple fields changed)."""
    custom_config = UserBotConfig(
        temperature=0.85,
        default_tier="balanced",
        agent_tiers={"quick": "eco"},
    )

    assert config_service._is_default_config(custom_config) is False


# ============================================================================
# _merge_configs() Tests
# ============================================================================
def test_merge_configs_scalar_override(config_service):
    """Test merging with scalar field override."""
    base = UserBotConfig(temperature=0.7, default_tier="eco")
    overrides = UserBotConfig(temperature=0.9)

    merged = config_service._merge_configs(base, overrides)

    # Override should win for temperature
    assert merged.temperature == 0.9
    # Base should be used for default_tier
    assert merged.default_tier == "eco"


def test_merge_configs_dict_deep_merge(config_service):
    """Test merging with dict deep merge."""
    base = UserBotConfig(
        agent_tiers={"router": "eco", "planning": "balanced"}
    )
    overrides = UserBotConfig(
        agent_tiers={"quick": "eco", "specialist": "eco"}
    )

    merged = config_service._merge_configs(base, overrides)

    # Should have keys from both base and overrides
    assert merged.agent_tiers == {
        "router": "eco",
        "planning": "balanced",
        "quick": "eco",
        "specialist": "eco",
    }


def test_merge_configs_override_wins_in_dict_conflict(config_service):
    """Test dict merge where override wins for conflicting keys."""
    base = UserBotConfig(agent_tiers={"router": "eco"})
    overrides = UserBotConfig(agent_tiers={"router": "eco"})

    merged = config_service._merge_configs(base, overrides)

    # Override should win
    assert merged.agent_tiers == {"router": "eco"}


def test_merge_configs_all_fields_default(config_service):
    """Test merging when override config has all defaults."""
    base = UserBotConfig(temperature=0.7, default_tier="eco")
    overrides = UserBotConfig()  # All defaults

    merged = config_service._merge_configs(base, overrides)

    # Should use base values
    assert merged.temperature == 0.7
    assert merged.default_tier == "eco"


def test_merge_configs_empty_dicts(config_service):
    """Test merging with empty dict fields."""
    base = UserBotConfig(agent_tiers={})
    overrides = UserBotConfig(agent_tiers={"quick": "eco"})

    merged = config_service._merge_configs(base, overrides)

    # Should have override dict
    assert merged.agent_tiers == {"quick": "eco"}


# ============================================================================
# has_user_overrides() Tests
# ============================================================================
def test_has_user_overrides_false(config_service, test_user_default):
    """Test user with no overrides."""
    assert config_service.has_user_overrides(test_user_default) is False


def test_has_user_overrides_true(config_service, test_user_custom):
    """Test user with custom overrides."""
    assert config_service.has_user_overrides(test_user_custom) is True


def test_has_user_overrides_single_field(config_service):
    """Test user with single field override."""
    user = UserProfile(
        user_id="user-6",
        email="user6@example.com",
        account_id="account-1",
        config=UserBotConfig(temperature=0.8),
    )

    assert config_service.has_user_overrides(user) is True


# ============================================================================
# get_override_summary() Tests
# ============================================================================
def test_get_override_summary_no_account_defaults(
    config_service, test_user_custom, test_account_no_defaults
):
    """Test override summary when account has no defaults."""
    summary = config_service.get_override_summary(
        test_user_custom, test_account_no_defaults
    )

    # Should return empty dict (no comparison possible)
    assert summary == {}


def test_get_override_summary_no_user_overrides(
    config_service, test_user_default, test_account_with_defaults
):
    """Test override summary when user has no overrides."""
    summary = config_service.get_override_summary(
        test_user_default, test_account_with_defaults
    )

    # Should return empty dict (user uses defaults)
    assert summary == {}


def test_get_override_summary_with_overrides(
    config_service, test_user_custom, test_account_with_defaults
):
    """Test override summary when user has custom overrides."""
    summary = config_service.get_override_summary(
        test_user_custom, test_account_with_defaults
    )

    # Should show overridden fields
    assert "temperature" in summary
    assert summary["temperature"]["account_default"] == 0.7
    assert summary["temperature"]["user_override"] == 0.9

    assert "agent_tiers" in summary
    assert summary["agent_tiers"]["account_default"] == {
        "router": "eco",
        "planning": "balanced",
    }
    assert summary["agent_tiers"]["user_override"] == {"quick": "balanced"}


def test_get_override_summary_user_matches_account(config_service):
    """Test override summary when user value matches account default."""
    user = UserProfile(
        user_id="user-7",
        email="user7@example.com",
        account_id="account-1",
        config=UserBotConfig(temperature=0.7),  # Same as account
    )

    account = BillingAccount(
        account_id="account-1",
        tier=AccountTier.FREE,
        iam_policy={"user-7": "member"},
        account_defaults=UserBotConfig(temperature=0.7),
    )

    summary = config_service.get_override_summary(user, account)

    # Should be empty (user value matches account default)
    assert summary == {}


# ============================================================================
# reset_user_config() Tests
# ============================================================================
def test_reset_user_config(config_service, test_user_custom):
    """Test resetting user config to defaults."""
    # Verify user has custom config
    assert test_user_custom.config.temperature == 0.9

    # Reset config
    updated_user = config_service.reset_user_config(test_user_custom)

    # Config should be default
    assert updated_user.config.temperature == UserBotConfig().temperature
    assert updated_user.config.agent_tiers == UserBotConfig().agent_tiers


def test_reset_user_config_already_default(config_service, test_user_default):
    """Test resetting user config that's already default."""
    updated_user = config_service.reset_user_config(test_user_default)

    # Should still be default
    default_config = UserBotConfig()
    assert updated_user.config.temperature == default_config.temperature


# ============================================================================
# apply_account_defaults() Tests
# ============================================================================
def test_apply_account_defaults(config_service, test_account_no_defaults):
    """Test updating account defaults."""
    new_defaults = UserBotConfig(
        temperature=0.8,
        default_tier="balanced",
        agent_tiers={"router": "eco"},
    )

    # Apply new defaults
    updated_account = config_service.apply_account_defaults(
        test_account_no_defaults, new_defaults
    )

    # Account should have new defaults
    assert updated_account.account_defaults is not None
    assert updated_account.account_defaults.temperature == 0.8
    assert updated_account.account_defaults.default_tier == "balanced"
    assert updated_account.account_defaults.agent_tiers == {"router": "eco"}


def test_apply_account_defaults_replace_existing(
    config_service, test_account_with_defaults
):
    """Test replacing existing account defaults."""
    # Verify existing defaults
    assert test_account_with_defaults.account_defaults.temperature == 0.7

    new_defaults = UserBotConfig(temperature=0.95, default_tier="eco")

    # Apply new defaults
    updated_account = config_service.apply_account_defaults(
        test_account_with_defaults, new_defaults
    )

    # Account should have new defaults
    assert updated_account.account_defaults.temperature == 0.95
    assert updated_account.account_defaults.default_tier == "eco"


def test_apply_account_defaults_empty(config_service, test_account_with_defaults):
    """Test setting account defaults to empty config."""
    empty_defaults = UserBotConfig()

    updated_account = config_service.apply_account_defaults(
        test_account_with_defaults, empty_defaults
    )

    # Account should have empty defaults
    assert updated_account.account_defaults is not None
    default_config = UserBotConfig()
    assert updated_account.account_defaults.temperature == default_config.temperature


# ============================================================================
# get_semantic_search_limit() / get_biographical_cache_limit() /
# get_principles_cache_limit() / get_history_recent_full_turns() /
# get_bio_keywords_query1/2/3() — 3-level priority (user > account > system)
# ============================================================================

def _cfg(**kwargs):
    return UserBotConfig(**kwargs)


class TestGetSemanticSearchLimit:
    def test_user_override(self, config_service):
        assert config_service.get_semantic_search_limit(_cfg(semantic_search_limit=80)) == 80

    def test_account_default(self, config_service):
        assert config_service.get_semantic_search_limit(
            _cfg(), account_defaults=_cfg(semantic_search_limit=50)
        ) == 50

    def test_system_default(self, config_service):
        from src.domain.settings import SearchConfig
        assert config_service.get_semantic_search_limit(_cfg()) == SearchConfig().DEFAULT_SEMANTIC_SEARCH_LIMIT


class TestGetBiographicalCacheLimit:
    def test_user_override(self, config_service):
        assert config_service.get_biographical_cache_limit(_cfg(biographical_cache_limit=90)) == 90

    def test_account_default(self, config_service):
        assert config_service.get_biographical_cache_limit(
            _cfg(), account_defaults=_cfg(biographical_cache_limit=60)
        ) == 60

    def test_system_default(self, config_service):
        from src.domain.settings import SearchConfig
        assert config_service.get_biographical_cache_limit(_cfg()) == SearchConfig().DEFAULT_BIOGRAPHICAL_CACHE_LIMIT


class TestGetPrinciplesCacheLimit:
    def test_user_override(self, config_service):
        assert config_service.get_principles_cache_limit(_cfg(principles_cache_limit=25)) == 25

    def test_account_default(self, config_service):
        assert config_service.get_principles_cache_limit(
            _cfg(), account_defaults=_cfg(principles_cache_limit=18)
        ) == 18

    def test_system_default(self, config_service):
        from src.domain.settings import SearchConfig
        assert config_service.get_principles_cache_limit(_cfg()) == SearchConfig().DEFAULT_PRINCIPLES_CACHE_LIMIT


class TestGetHistoryRecentFullTurns:
    def test_user_override(self, config_service):
        assert config_service.get_history_recent_full_turns(_cfg(history_recent_full_turns=8)) == 8

    def test_account_default(self, config_service):
        assert config_service.get_history_recent_full_turns(
            _cfg(), account_defaults=_cfg(history_recent_full_turns=4)
        ) == 4

    def test_system_default(self, config_service):
        from src.domain.settings import SearchConfig
        assert config_service.get_history_recent_full_turns(_cfg()) == SearchConfig().DEFAULT_HISTORY_RECENT_FULL_TURNS


class TestGetBioKeywords:
    def test_query1_user_override(self, config_service):
        kw = ["identity", "name"]
        assert config_service.get_bio_keywords_query1(_cfg(bio_keywords_query1=kw)) == kw

    def test_query1_account_default(self, config_service):
        kw = ["identity"]
        assert config_service.get_bio_keywords_query1(
            _cfg(), account_defaults=_cfg(bio_keywords_query1=kw)
        ) == kw

    def test_query1_system_default(self, config_service):
        from src.domain.settings import SearchConfig
        result = config_service.get_bio_keywords_query1(_cfg())
        assert result == SearchConfig().DEFAULT_BIO_KEYWORDS_QUERY1

    def test_query2_user_override(self, config_service):
        kw = ["medical", "health"]
        assert config_service.get_bio_keywords_query2(_cfg(bio_keywords_query2=kw)) == kw

    def test_query2_account_default(self, config_service):
        kw = ["health"]
        assert config_service.get_bio_keywords_query2(
            _cfg(), account_defaults=_cfg(bio_keywords_query2=kw)
        ) == kw

    def test_query2_system_default(self, config_service):
        from src.domain.settings import SearchConfig
        result = config_service.get_bio_keywords_query2(_cfg())
        assert result == SearchConfig().DEFAULT_BIO_KEYWORDS_QUERY2

    def test_query3_user_override(self, config_service):
        kw = ["assets", "vehicles"]
        assert config_service.get_bio_keywords_query3(_cfg(bio_keywords_query3=kw)) == kw

    def test_query3_account_default(self, config_service):
        kw = ["finance"]
        assert config_service.get_bio_keywords_query3(
            _cfg(), account_defaults=_cfg(bio_keywords_query3=kw)
        ) == kw

    def test_query3_system_default(self, config_service):
        from src.domain.settings import SearchConfig
        result = config_service.get_bio_keywords_query3(_cfg())
        assert result == SearchConfig().DEFAULT_BIO_KEYWORDS_QUERY3


class TestGetMaxVideoDuration:
    def test_user_override(self, config_service):
        assert config_service.get_max_video_duration(_cfg(max_video_duration_s=20)) == 20

    def test_account_default(self, config_service):
        assert config_service.get_max_video_duration(
            _cfg(), account_defaults=_cfg(max_video_duration_s=15)
        ) == 15

    def test_system_default(self, config_service):
        from src.services.configuration_service import DEFAULT_MAX_VIDEO_DURATION_S
        assert config_service.get_max_video_duration(_cfg()) == DEFAULT_MAX_VIDEO_DURATION_S

    def test_user_override_takes_priority_over_account_default(self, config_service):
        assert config_service.get_max_video_duration(
            _cfg(max_video_duration_s=20), account_defaults=_cfg(max_video_duration_s=15)
        ) == 20


# ============================================================================
# effective_for: the three levels read from the real user and account stores
# ============================================================================
class _Stores:
    """The real user and account repositories on one evaluating Firestore fake, under the service."""

    def __init__(self) -> None:
        self.db = EvalDb()
        self.accounts = FirestoreAccountRepository(self.db, "accounts")
        self.users = FirestoreUserRepository(
            self.db, SimpleNamespace(domain_users_collection="users", is_production=False), self.accounts)
        self.service = ConfigurationService(user_repo=self.users, account_repo=self.accounts, built_in=SYSTEM_ACCESS)

    async def add_account(self, account_defaults=None) -> None:
        await self.accounts.create_account(BillingAccount(account_id="acc-1", account_defaults=account_defaults))

    async def add_user(self, user_id="usr-1", account_id="acc-1", **access: bool) -> None:
        await self.users.create_user(UserProfile(
            user_id=user_id, account_id=account_id, config=UserBotConfig(intent_access=access)))


SYSTEM_ACCESS = BuiltInConfig(intent_access={"tutor_chat": True, "generate_image": True, "generate_video": False})


def _boom(*_args, **_kwargs):
    raise ConnectionError("backend unavailable")


class TestEffectiveFor:

    async def test_the_user_level_wins_over_the_account_defaults_per_intent(self):
        stores = _Stores()
        await stores.add_account(UserBotConfig(intent_access={"tutor_chat": False, "generate_image": False}))
        await stores.add_user(tutor_chat=True)

        got = await stores.service.effective_for("usr-1")

        assert dict(got.intent_access) == {"tutor_chat": True, "generate_image": False, "generate_video": False}

    async def test_a_second_member_of_the_account_inherits_its_defaults(self):
        stores = _Stores()
        await stores.add_account(UserBotConfig(intent_access={"generate_video": True}))
        await stores.add_user(user_id="usr-2")

        assert (await stores.service.effective_for("usr-2")).is_intent_available("generate_video") is True

    async def test_an_account_id_without_an_account_document_is_no_account_level(self):
        stores = _Stores()
        await stores.add_user(generate_image=False)

        got = await stores.service.effective_for("usr-1")

        assert dict(got.intent_access) == {"tutor_chat": True, "generate_image": False, "generate_video": False}

    async def test_an_account_without_defaults_is_no_account_level(self):
        stores = _Stores()
        await stores.add_account(account_defaults=None)
        await stores.add_user(generate_video=True)

        assert dict((await stores.service.effective_for("usr-1")).intent_access) == {
            "tutor_chat": True, "generate_image": True, "generate_video": True}

    async def test_a_user_without_an_account_id_reads_no_account(self, monkeypatch):
        stores = _Stores()
        await stores.add_user(account_id=None, tutor_chat=False)
        monkeypatch.setattr(stores.accounts.accounts_collection, "document", _boom)

        got = await stores.service.effective_for("usr-1")

        assert dict(got.intent_access) == {"tutor_chat": False, "generate_image": True, "generate_video": False}

    async def test_an_unknown_user_gets_the_system_defaults(self):
        stores = _Stores()
        await stores.add_account(UserBotConfig(intent_access={"tutor_chat": False}))

        assert dict((await stores.service.effective_for("usr-9")).intent_access) == dict(SYSTEM_ACCESS.intent_access)

    @pytest.mark.parametrize("store", ["users", "accounts"])
    async def test_a_failed_read_gets_the_system_defaults_and_one_warning(self, store, monkeypatch, caplog):
        stores = _Stores()
        await stores.add_account(UserBotConfig(intent_access={"generate_image": False}))
        await stores.add_user(tutor_chat=False)
        collection = stores.users.users_col if store == "users" else stores.accounts.accounts_collection
        monkeypatch.setattr(collection, "document", _boom)

        with caplog.at_level(logging.WARNING):
            got = await stores.service.effective_for("usr-1")

        assert dict(got.intent_access) == dict(SYSTEM_ACCESS.intent_access)
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert "usr-1" in warnings[0].getMessage() and "ConnectionError" in warnings[0].getMessage()

    async def test_every_call_reads_the_stores_afresh(self):
        stores = _Stores()
        await stores.add_account(UserBotConfig())
        await stores.add_user()
        assert (await stores.service.effective_for("usr-1")).is_intent_available("tutor_chat") is True

        await stores.add_account(UserBotConfig(intent_access={"tutor_chat": False}))
        assert (await stores.service.effective_for("usr-1")).is_intent_available("tutor_chat") is False

        await stores.add_user(tutor_chat=True)
        assert (await stores.service.effective_for("usr-1")).is_intent_available("tutor_chat") is True


# ============================================================================
# effective_for over the stored SYSTEM level (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3, §4.4)
# ============================================================================
class _Monotonic:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class _SystemStores(_Stores):
    """`_Stores` with the SYSTEM store twin under the service and a controlled monotonic clock."""

    def __init__(self, **entries: SystemEntry) -> None:
        super().__init__()
        self.system = FakeSystemConfigStore({path.replace("__", "."): e for path, e in entries.items()})
        self.clock = _Monotonic()
        self.service = ConfigurationService(user_repo=self.users, account_repo=self.accounts, built_in=SYSTEM_ACCESS,
                                            system_store=self.system, monotonic=self.clock)


class TestEffectiveForSystemLevel:

    async def test_the_system_level_applies_under_the_account_and_the_user(self):
        stores = _SystemStores(intent_access__generate_video=SystemEntry(True, False),
                               intent_access__tutor_chat=SystemEntry(False, True))
        await stores.add_account(UserBotConfig(intent_access={"tutor_chat": True}))
        await stores.add_user()

        got = await stores.service.effective_for("usr-1")

        assert (got.get(SettingRef("intent_access", "generate_video")).source, got.intent_access["generate_video"]) \
            == (Source.SYSTEM, True)
        assert got.get(SettingRef("intent_access", "tutor_chat")).source is Source.ACCOUNT

    async def test_a_failed_system_read_skips_only_the_system_level_and_a_user_deny_holds(self, monkeypatch, caplog):
        stores = _SystemStores(intent_access__generate_video=SystemEntry(True, False),
                               intent_access__tutor_chat=SystemEntry(True, True))
        await stores.add_account(UserBotConfig(intent_access={"generate_image": False}))
        await stores.add_user(tutor_chat=False)
        monkeypatch.setattr(stores.system, "get", _boom_async)

        with caplog.at_level(logging.WARNING):
            got = await stores.service.effective_for("usr-1")

        assert dict(got.intent_access) == {"tutor_chat": False, "generate_image": False, "generate_video": False}
        assert {ref.member: v.source for ref, v in got.values.items() if ref.member} == {
            "tutor_chat": Source.USER, "generate_image": Source.ACCOUNT, "generate_video": Source.BUILT_IN}
        warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1 and "SYSTEM level" in warnings[0] and "ConnectionError" in warnings[0]

    async def test_a_failed_account_read_resolves_the_system_level_over_the_built_in(self, monkeypatch):
        stores = _SystemStores(intent_access__generate_video=SystemEntry(True, False))
        await stores.add_account(UserBotConfig(intent_access={"generate_image": False}))
        await stores.add_user(tutor_chat=False)
        monkeypatch.setattr(stores.accounts.accounts_collection, "document", _boom)

        got = await stores.service.effective_for("usr-1")

        assert dict(got.intent_access) == {"tutor_chat": True, "generate_image": True, "generate_video": True}
        assert got.get(SettingRef("intent_access", "generate_video")).source is Source.SYSTEM

    async def test_a_failed_user_read_keeps_the_system_level(self, monkeypatch):
        stores = _SystemStores(intent_access__generate_video=SystemEntry(True, False))
        await stores.add_user(tutor_chat=False)
        monkeypatch.setattr(stores.users.users_col, "document", _boom)

        got = await stores.service.effective_for("usr-1")

        assert got.intent_access["generate_video"] is True and got.intent_access["tutor_chat"] is True

    async def test_the_system_level_is_cached_until_invalidated_or_too_old(self):
        stores = _SystemStores()
        await stores.add_user()
        await stores.service.effective_for("usr-1")
        stores.system.entries["intent_access.tutor_chat"] = SystemEntry(False, True)

        assert (await stores.service.effective_for("usr-1")).is_intent_available("tutor_chat") is True
        stores.service.invalidate_system_level()
        assert (await stores.service.effective_for("usr-1")).is_intent_available("tutor_chat") is False

        stores.system.entries.clear()
        stores.clock.now += SYSTEM_LEVEL_MAX_AGE_S
        assert (await stores.service.effective_for("usr-1")).is_intent_available("tutor_chat") is True
        assert stores.system.reads == 3

    async def test_a_read_overtaken_by_an_invalidation_is_not_cached(self, monkeypatch):
        stores = _SystemStores()
        await stores.add_user()
        real_get = stores.system.get

        async def get_then_invalidate():
            level = await real_get()
            stores.service.invalidate_system_level()          # an admin write landed while this read was in flight
            return level

        monkeypatch.setattr(stores.system, "get", get_then_invalidate)
        await stores.service.effective_for("usr-1")
        monkeypatch.setattr(stores.system, "get", real_get)
        stores.system.entries["intent_access.tutor_chat"] = SystemEntry(False, True)

        assert (await stores.service.effective_for("usr-1")).is_intent_available("tutor_chat") is False


async def _boom_async(*_args, **_kwargs):
    raise ConnectionError("backend unavailable")
