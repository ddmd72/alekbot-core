"""
Unit tests for ConfigurationService: the configuration resolved over the levels (CONFIG_OVERRIDE_HIERARCHY_RFC).
"""
import logging
from types import SimpleNamespace

import pytest

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.domain.config_resolution import BuiltInConfig, SystemEntry
from src.domain.setting_registry import SettingRef, Source
from src.services.configuration_service import SYSTEM_LEVEL_MAX_AGE_S, ConfigurationService
from src.domain.user import UserProfile, UserBotConfig
from src.domain.billing import BillingAccount
from tests.support.firestore_eval import EvalDb
from tests.support.system_config_store import FakeSystemConfigStore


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


# ============================================================================
# resolve: the owner inbox's settings port (VOICE_NOTES_RFC §9.10)
# ============================================================================
class TestResolveInboxSettings:
    """`resolve(user_id, type_id)` is the `InboxSettingsPort` the owner inbox reads: field by field, fresh every call."""

    @staticmethod
    def _stores() -> "_Stores":
        from datetime import time
        from src.domain.owner_inbox_policy import (
            ChatDetail, InboxExecution, InboxInvariants, InboxOption, InboxSchedule, InboxSettings, InboxTypePolicy,
            OptionEffect,
        )
        from src.domain.owner_inbox_settings import inbox_built_ins
        policy = InboxTypePolicy(
            settings=InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(8, 30),)),
            invariants=InboxInvariants(chat_detail=ChatDetail.FULL, execution=InboxExecution.immediate(),
                                       options=(InboxOption("accept", OptionEffect.ACCEPT),)))
        stores = _Stores()
        stores.service = ConfigurationService(
            user_repo=stores.users, account_repo=stores.accounts,
            built_in=BuiltInConfig(intent_access={}, **inbox_built_ins({"voice_note": policy})))
        return stores

    async def test_a_user_with_no_override_gets_the_types_built_in(self):
        from datetime import time
        stores = self._stores()
        await stores.add_account()
        await stores.add_user()

        got = await stores.service.resolve("usr-1", "voice_note")

        assert got.run_times == (time(8, 30),) and got.schedule.value == "daily"

    async def test_the_user_is_read_fresh_on_every_call(self):
        from datetime import time
        stores = self._stores()
        await stores.add_account()
        await stores.add_user()
        assert (await stores.service.resolve("usr-1", "voice_note")).run_times == (time(8, 30),)

        await stores.users.create_user(UserProfile(user_id="usr-1", account_id="acc-1", config=UserBotConfig(
            inbox_run_times={"voice_note": ["20:00"]})))

        assert (await stores.service.resolve("usr-1", "voice_note")).run_times == (time(20, 0),)

    async def test_a_type_nobody_registered_raises_a_lookup_error(self):
        stores = self._stores()
        await stores.add_account()
        await stores.add_user()

        with pytest.raises(LookupError):
            await stores.service.resolve("usr-1", "no_such_type")
