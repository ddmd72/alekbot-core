"""ConfigAdminService (CONFIG_OVERRIDE_HIERARCHY_RFC §4.7, §4.8) over the real Firestore user, account, whitelist and
facts PIN stores on one `EvalDb`, the SYSTEM store twin (`tests/support/system_config_store.py`), the real
`ConfigurationService`, and the account lock world of `tests/support/pin_lock_world.py` (device sessions, the real
`AccountLockService`, notices to recording channels). Assertions are on the stored documents, what readers resolve,
and what reached the channels; the agent factory and the biography refresher are fakes holding their state.

The cast: `user-owner` (the system owner, account `acct-owner`), `user-alex` and `user-clara` (both in `acct-alex`).
"""
import logging
from types import SimpleNamespace
from typing import List, Set

import pytest

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_facts_pin_repo import FirestoreFactsPinRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.adapters.firestore_whitelist_repo import FirestoreWhitelistRepository
from src.domain.billing import BillingAccount
from src.domain.config_admin import AdminAction, AdminActor, AdminRefusal, AdminTarget, SettingChange
from src.domain.config_resolution import BuiltInConfig, SystemEntry
from src.domain.device_session import SessionAuthKind
from src.domain.setting_registry import Effect, Invalid, Level, SettingRef, Source, ValueKind
from src.domain.ui_messages import UIMessage
from src.domain.user import UserBotConfig, UserProfile
from src.ports.agent_factory_port import AgentFactoryPort
from src.ports.biographical_cache_port import BiographicalCacheRefresher
from src.services.config_admin_service import ConfigAdminService
from src.services.configuration_service import ConfigurationService
from tests.support.firestore_eval import EvalDb
from tests.support.pin_lock_world import PinLockWorld, en
from tests.support.system_config_store import FakeSystemConfigStore

USERS, ACCOUNTS, WHITELIST, PINS = "adm_users", "adm_accounts", "adm_whitelist", "adm_pins"
OWNER, ALEX, CLARA = "user-owner", "user-alex", "user-clara"
BUILT_IN = BuiltInConfig(intent_access={"tutor_chat": True, "generate_image": True, "generate_video": False})
IMAGE = SettingRef("intent_access", "generate_image")
FLAG = SettingRef("external_tasks_enabled")


class Agents(AgentFactoryPort):
    """A factory holding which users have a built agent snapshot, and how often the prompt cache was reset."""

    def __init__(self, cached: Set[str]) -> None:
        self.cached = set(cached)
        self.prompt_resets = 0
        self.prompts_dropped: List[str] = []

    async def create_agent_on_demand(self, agent_type: str, user_id: str) -> bool:
        return True

    def invalidate_user_cache(self, user_id: str) -> None:
        self.cached.discard(user_id)

    def invalidate_user_prompt_cache(self, user_id: str) -> None:
        self.prompts_dropped.append(user_id)

    def invalidate_prompt_cache(self) -> None:
        self.prompt_resets += 1


class Biography(BiographicalCacheRefresher):
    def __init__(self) -> None:
        self.rebuilt: List[str] = []

    async def refresh_cache(self, owner_id, facts_limit=None, principles_limit=None) -> None:
        self.rebuilt.append(owner_id)


class World:
    def __init__(self) -> None:
        self.locks = PinLockWorld()
        self.clock = self.locks.clock
        self.db = EvalDb()
        self.accounts = FirestoreAccountRepository(self.db, ACCOUNTS)
        self.users = FirestoreUserRepository(
            self.db, SimpleNamespace(domain_users_collection=USERS, is_production=False), self.accounts)
        self.whitelist = FirestoreWhitelistRepository(self.db, SimpleNamespace(domain_whitelist_collection=WHITELIST))
        self.pins = FirestoreFactsPinRepository(self.db, PINS, USERS)
        self.system = FakeSystemConfigStore()
        self.configuration = ConfigurationService(
            user_repo=self.users, account_repo=self.accounts, built_in=BUILT_IN, system_store=self.system)
        self.agents = Agents({OWNER, ALEX, CLARA})
        self.biography = Biography()
        self.service = ConfigAdminService(
            users=self.users, accounts=self.accounts, system_store=self.system, whitelist=self.whitelist,
            facts_pins=self.pins, agents=self.agents, biography=self.biography, account_lock=self.locks.lock,
            sessions=self.locks.devices, configuration=self.configuration, owner_user_id=OWNER, clock=self.clock)
        self.owner = AdminActor(OWNER, "sid-owner")

    async def seed(self, **configs: UserBotConfig) -> None:
        await self.locks.seed()
        await self.locks.add_session("sid-owner", user_id=OWNER)        # a Google sign-in now: a fresh proof
        await self.accounts.create_account(BillingAccount(account_id="acct-owner"))
        await self.accounts.create_account(BillingAccount(account_id="acct-alex"))
        for user_id, account_id, email in ((OWNER, "acct-owner", "owner@example.org"),
                                           (ALEX, "acct-alex", "alex@example.com"),
                                           (CLARA, "acct-alex", "clara@example.com")):
            await self.users.create_user(UserProfile(
                user_id=user_id, account_id=account_id, email=email, display_name=user_id.removeprefix("user-"),
                config=configs.get(user_id.removeprefix("user-"), UserBotConfig())))
        self.db.collection(WHITELIST).docs["config"] = {"allowed_emails": ["alex@example.com"],
                                                        "allowed_domains": ["example.org"]}

    def user_doc(self, user_id: str) -> dict:
        return self.db.collection(USERS).docs[user_id]

    def account_doc(self, account_id: str) -> dict:
        return self.db.collection(ACCOUNTS).docs[account_id]

    async def apply(self, target, *changes, actor=None):
        preview = await self.service.preview(target, list(changes))
        return await self.service.apply(actor or self.owner, target, list(changes), preview.expected)

    def stale_proof(self) -> None:
        self.clock.advance(minutes=6)


@pytest.fixture
async def world():
    w = World()
    await w.seed()
    return w


def access(**values: bool) -> UserBotConfig:
    return UserBotConfig(intent_access=values)


# ------------------------------------------------------------------------------------------------------ preview

class TestPreviewAffected:

    async def test_a_system_change_reaches_every_user_not_overriding_it_below(self):
        w = World()
        await w.seed(clara=access(generate_image=True))
        preview = await w.service.preview(AdminTarget.system(), [SettingChange(IMAGE, False)])
        (line,) = preview.changes
        assert (line.old, line.new, line.source_old, line.source_new) == (True, False, Source.BUILT_IN, Source.SYSTEM)
        assert line.affected.user_ids == (ALEX, OWNER) and line.affected.count == 2
        assert preview.expected == {"intent_access:generate_image": None} and preview.refusal is None

    async def test_an_account_change_reaches_its_members_not_overriding_it(self):
        w = World()
        await w.seed(clara=access(generate_image=True))
        preview = await w.service.preview(AdminTarget.account("acct-alex"), [SettingChange(IMAGE, False)])
        (line,) = preview.changes
        assert line.affected.user_ids == (ALEX,)
        assert (line.source_old, line.source_new) == (Source.BUILT_IN, Source.ACCOUNT)

    async def test_a_user_change_reaches_that_user_and_a_change_that_moves_nothing_reaches_nobody(self, world):
        moving = await world.service.preview(AdminTarget.user(ALEX), [SettingChange(IMAGE, False)])
        same = await world.service.preview(AdminTarget.user(ALEX), [SettingChange(IMAGE, True)])
        assert moving.changes[0].affected.user_ids == (ALEX,)
        assert same.changes[0].affected.count == 0 and same.changes[0].source_new is Source.USER

    async def test_a_system_flag_edit_reaches_nobody_while_users_store_a_dense_false(self):
        w = World()
        await w.seed(**{name: UserBotConfig(external_tasks_enabled=False) for name in ("owner", "alex", "clara")})
        (line,) = (await w.service.preview(AdminTarget.system(), [SettingChange(FLAG, True)])).changes
        assert line.affected.count == 0 and line.requires_proof is True

    async def test_the_flag_names_its_effect_and_an_intent_none(self, world):
        flag = await world.service.preview(AdminTarget.account("acct-alex"), [SettingChange(FLAG, True)])
        intent = await world.service.preview(AdminTarget.account("acct-alex"), [SettingChange(IMAGE, False)])
        assert [(e.effect, e.users) for e in flag.changes[0].effects] == [(Effect.EVICT_AGENT_SNAPSHOT, 2)]
        assert intent.changes[0].effects == ()

    async def test_a_revert_restores_the_stored_value(self):
        w = World()
        await w.seed(alex=access(generate_image=False))
        (line,) = (await w.service.preview(AdminTarget.user(ALEX), [SettingChange(IMAGE, None)])).changes
        assert line.revert == SettingChange(IMAGE, False) and (line.stored_old, line.stored_new) == (False, None)

    @pytest.mark.parametrize("change, invalid", [
        (SettingChange(SettingRef("no_such_key"), True), Invalid.UNKNOWN_KEY),
        (SettingChange(SettingRef("intent_access", "ask_alek"), False), Invalid.UNKNOWN_MEMBER),
        (SettingChange(FLAG, "yes"), Invalid.BAD_VALUE),
        (SettingChange(SettingRef("whitelist_emails", "robin@example.net"), True), Invalid.LEVEL_NOT_ACCEPTED),
    ])
    async def test_an_invalid_change_refuses_the_set(self, world, change, invalid):
        preview = await world.service.preview(AdminTarget.user(ALEX), [SettingChange(IMAGE, False), change])
        assert preview.refusal is AdminRefusal.INVALID and preview.changes[1].invalid is invalid

    async def test_a_missing_target_is_not_found(self, world):
        assert (await world.service.preview(AdminTarget.user("user-none"), [])).refusal is AdminRefusal.NOT_FOUND


# -------------------------------------------------------------------------------------------------------- apply

class TestApply:

    async def test_a_user_change_writes_only_its_path(self, world):
        before = world.user_doc(ALEX)
        result = await world.apply(AdminTarget.user(ALEX), SettingChange(IMAGE, False))
        after = world.user_doc(ALEX)
        assert result.applied and after["config"]["intent_access"] == {"generate_image": False}
        assert {k: v for k, v in after["config"].items() if k != "intent_access"} == \
            {k: v for k, v in before["config"].items() if k != "intent_access"}
        assert {k for k in after if after[k] != before[k]} == {"config", "updated_at"}
        assert (await world.configuration.effective_for(ALEX)).is_intent_available("generate_image") is False

    async def test_removing_a_value_deletes_the_key_and_the_user_inherits(self):
        w = World()
        await w.seed(alex=access(generate_image=False, tutor_chat=False))
        assert (await w.apply(AdminTarget.user(ALEX), SettingChange(IMAGE, None))).applied
        assert w.user_doc(ALEX)["config"]["intent_access"] == {"tutor_chat": False}

    async def test_an_account_change_writes_the_account_defaults_path_only(self, world):
        before = world.account_doc("acct-alex")
        assert (await world.apply(AdminTarget.account("acct-alex"), SettingChange(IMAGE, False))).applied
        after = world.account_doc("acct-alex")
        assert after["account_defaults"] == {"intent_access": {"generate_image": False}}
        assert {k for k in after if after[k] != before.get(k)} == {"account_defaults"}
        assert (await world.configuration.effective_for(CLARA)).get(IMAGE).source is Source.ACCOUNT

    async def test_a_system_change_is_recorded_over_its_built_in_and_resolves_at_once(self, world):
        assert (await world.configuration.effective_for(ALEX)).is_intent_available("generate_image") is True
        assert (await world.apply(AdminTarget.system(), SettingChange(IMAGE, False))).applied
        assert world.system.entries == {"intent_access.generate_image": SystemEntry(value=False, set_over=True)}
        resolved = (await world.configuration.effective_for(ALEX)).get(IMAGE)
        assert (resolved.value, resolved.source) == (False, Source.SYSTEM)

    async def test_a_stale_expected_value_refuses_and_writes_nothing(self, world):
        before = world.user_doc(ALEX)
        result = await world.service.apply(world.owner, AdminTarget.user(ALEX), [SettingChange(IMAGE, False)],
                                           {"intent_access:generate_image": True})
        assert (result.applied, result.refusal) == (False, AdminRefusal.STALE)
        assert world.user_doc(ALEX) == before

    async def test_a_value_changed_after_the_preview_refuses_the_whole_set(self, world):
        changes = [SettingChange(IMAGE, False), SettingChange(FLAG, False)]
        preview = await world.service.preview(AdminTarget.user(ALEX), changes)
        await world.users.update_user_fields(
            (await world.users.get_user(ALEX)).model_copy(update={"config": access(generate_image=True)}),
            ["config.intent_access"])
        before = world.user_doc(ALEX)
        result = await world.service.apply(world.owner, AdminTarget.user(ALEX), changes, preview.expected)
        assert result.refusal is AdminRefusal.STALE and world.user_doc(ALEX) == before

    async def test_a_system_compare_that_fails_writes_nothing(self, world):
        preview = await world.service.preview(AdminTarget.system(), [SettingChange(IMAGE, False)])
        world.system.entries["intent_access.generate_image"] = SystemEntry(True, True)
        result = await world.service.apply(world.owner, AdminTarget.system(), [SettingChange(IMAGE, False)],
                                           preview.expected)
        assert result.refusal is AdminRefusal.STALE and world.system.writes == 0

    async def test_turning_the_flag_on_evicts_the_affected_snapshots_and_an_intent_evicts_none(self, world):
        assert (await world.apply(AdminTarget.account("acct-alex"), SettingChange(IMAGE, False))).applied
        assert world.agents.cached == {OWNER, ALEX, CLARA}
        assert (await world.apply(AdminTarget.account("acct-alex"), SettingChange(FLAG, True))).applied
        assert world.agents.cached == {OWNER}

    async def test_a_set_spanning_two_documents_is_refused(self, world):
        result = await world.apply(AdminTarget.system(), SettingChange(IMAGE, False),
                                   SettingChange(SettingRef("whitelist_domains", "example.net"), None))
        assert result.refusal is AdminRefusal.MIXED_DOCUMENTS and world.system.writes == 0

    async def test_anyone_but_the_system_owner_is_refused(self, world):
        before = world.user_doc(ALEX)
        result = await world.apply(AdminTarget.user(ALEX), SettingChange(IMAGE, False),
                                   actor=AdminActor(ALEX, "sid-alex"))
        assert result.refusal is AdminRefusal.NOT_OWNER and world.user_doc(ALEX) == before

    async def test_each_change_logs_one_line_with_the_owner_prefix(self, world, caplog):
        with caplog.at_level(logging.INFO):
            await world.apply(AdminTarget.user(ALEX), SettingChange(IMAGE, False), SettingChange(FLAG, False))
        lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("⚙️ Admin")]
        assert lines == ["⚙️ Admin user-own: user:user-ale/intent_access:generate_image: None → False",
                         "⚙️ Admin user-own: user:user-ale/external_tasks_enabled: None → False"]


# -------------------------------------------------------------------------------------------------------- proof

class TestFreshProof:

    async def test_turning_the_flag_on_without_a_fresh_proof_is_refused_and_writes_nothing(self, world):
        world.stale_proof()
        before = world.user_doc(ALEX)
        result = await world.apply(AdminTarget.user(ALEX), SettingChange(FLAG, True))
        assert result.refusal is AdminRefusal.PROOF_REQUIRED and result.refusal.value == "passkey_required"
        assert world.user_doc(ALEX) == before

    async def test_a_fresh_google_sign_in_turns_the_flag_on(self, world):
        assert (await world.apply(AdminTarget.user(ALEX), SettingChange(FLAG, True))).applied
        assert (await world.configuration.effective_for(ALEX)).external_tasks_enabled is True

    async def test_a_fresh_passkey_assertion_on_an_old_session_turns_the_flag_on(self, world):
        await world.locks.add_session("sid-old", user_id=OWNER, auth_kind=SessionAuthKind.PASSKEY,
                                      auth_at=world.clock.now)
        world.stale_proof()
        assert await world.locks.devices.record_passkey_assertion("sid-old", OWNER, world.clock.now)
        result = await world.apply(AdminTarget.user(ALEX), SettingChange(FLAG, True),
                                   actor=AdminActor(OWNER, "sid-old"))
        assert result.applied

    async def test_another_users_session_is_no_proof(self, world):
        result = await world.apply(AdminTarget.user(CLARA), SettingChange(FLAG, True),
                                   actor=AdminActor(OWNER, "sid-alex"))
        assert result.refusal is AdminRefusal.PROOF_REQUIRED

    async def test_turning_the_flag_off_needs_no_proof(self):
        w = World()
        await w.seed(alex=UserBotConfig(external_tasks_enabled=True))
        w.stale_proof()
        assert (await w.apply(AdminTarget.user(ALEX), SettingChange(FLAG, False))).applied
        assert w.user_doc(ALEX)["config"]["external_tasks_enabled"] is False

    async def test_a_whitelist_add_without_a_fresh_proof_is_refused_and_writes_nothing(self, world):
        world.stale_proof()
        before = dict(world.db.collection(WHITELIST).docs["config"])
        result = await world.apply(AdminTarget.system(), SettingChange(SettingRef("whitelist_emails", "Robin@Example.net"),
                                                                       True))
        assert result.refusal is AdminRefusal.PROOF_REQUIRED
        assert world.db.collection(WHITELIST).docs["config"] == before

    async def test_a_whitelist_add_with_a_fresh_proof_is_stored_lowercased(self, world):
        result = await world.apply(AdminTarget.system(), SettingChange(SettingRef("whitelist_emails", "Robin@Example.net"),
                                                                       True))
        assert result.applied
        assert (await world.whitelist.get_whitelist()).allowed_emails == {"alex@example.com", "robin@example.net"}

    async def test_a_whitelist_removal_needs_no_proof(self, world):
        world.stale_proof()
        result = await world.apply(AdminTarget.system(), SettingChange(SettingRef("whitelist_domains", "example.org"),
                                                                       None))
        assert result.applied and world.db.collection(WHITELIST).docs["config"]["allowed_domains"] == []


# ------------------------------------------------------------------------------------------------------ actions

class TestActions:

    async def apply(self, world, target, action, actor=None):
        preview = await world.service.preview_action(target, action)
        return await world.service.apply_action(actor or world.owner, target, action, preview.expected)

    async def test_a_lock_writes_the_operator_reason_and_runs_the_follow_up(self, world):
        result = await self.apply(world, AdminTarget.user(ALEX), AdminAction.LOCK)
        doc = world.user_doc(ALEX)
        assert result.applied and (doc["is_active"], doc["inactive_reason"]) == (False, "operator")
        assert world.locks.devices.sessions["sid-alex"].revoked_at is not None
        assert world.locks.devices.sessions["sid-owner"].revoked_at is None
        notice = en(UIMessage.ACCOUNT_LOCKED_OPERATOR_NOTICE)
        assert world.locks.sent == [("slack", "C-alex", notice), ("telegram", "chat-alex", notice)]
        assert ALEX not in world.agents.cached
        assert (await world.users.get_user(ALEX)).is_active is False

    async def test_locking_the_system_owner_is_refused_and_writes_nothing(self, world):
        before = world.user_doc(OWNER)
        preview = await world.service.preview_action(AdminTarget.user(OWNER), AdminAction.LOCK)
        result = await world.service.apply_action(world.owner, AdminTarget.user(OWNER), AdminAction.LOCK,
                                                  {"is_active": True, "inactive_reason": None})
        assert preview.refusal is result.refusal is AdminRefusal.OWNER_LOCK_REFUSED
        assert world.user_doc(OWNER) == before and world.locks.sent == []

    async def test_a_lock_on_a_changed_state_is_stale(self, world):
        result = await world.service.apply_action(world.owner, AdminTarget.user(ALEX), AdminAction.LOCK,
                                                  {"is_active": False, "inactive_reason": None})
        assert result.refusal is AdminRefusal.STALE and world.user_doc(ALEX)["is_active"] is True

    async def test_an_unlock_clears_both_fields_resets_the_counter_and_keeps_the_digests(self, world):
        assert await world.pins.set_codes(ALEX, "pin-digest", "duress-digest", world.clock.now, replace=False)
        for _ in range(5):
            await world.pins.check(ALEX, "wrong", "wrong", world.clock.now)
        assert world.user_doc(ALEX)["is_active"] is False
        preview = await world.service.preview_action(AdminTarget.user(ALEX), AdminAction.UNLOCK)
        assert preview.has_pin is True
        result = await world.service.apply_action(world.owner, AdminTarget.user(ALEX), AdminAction.UNLOCK,
                                                  preview.expected)
        doc, record = world.user_doc(ALEX), world.db.collection(PINS).docs[ALEX]
        assert result.applied and (doc["is_active"], doc["inactive_reason"]) == (True, None)
        assert record["wrong_in_row"] == 0
        assert (record["pin_digest"], record["duress_digest"]) == ("pin-digest", "duress-digest")

    async def test_a_user_without_a_pin_record_unlocks(self, world):
        await world.users.compare_and_set_fields(CLARA, {"is_active": (True, False),
                                                         "inactive_reason": (None, "operator")})
        result = await self.apply(world, AdminTarget.user(CLARA), AdminAction.UNLOCK)
        assert result.applied and world.user_doc(CLARA)["is_active"] is True
        assert CLARA not in world.db.collection(PINS).docs

    async def test_an_unlock_without_a_fresh_proof_is_refused_and_writes_nothing(self, world):
        await world.users.compare_and_set_fields(CLARA, {"is_active": (True, False),
                                                         "inactive_reason": (None, "operator")})
        world.stale_proof()
        result = await self.apply(world, AdminTarget.user(CLARA), AdminAction.UNLOCK)
        assert result.refusal is AdminRefusal.PROOF_REQUIRED and world.user_doc(CLARA)["is_active"] is False

    async def test_unlocking_an_active_user_is_refused(self, world):
        result = await self.apply(world, AdminTarget.user(ALEX), AdminAction.UNLOCK)
        assert result.refusal is AdminRefusal.NOT_LOCKED

    async def test_the_cache_actions_reach_the_factory_and_the_rebuild_the_account(self, world):
        assert (await self.apply(world, AdminTarget.user(CLARA), AdminAction.RESET_USER_CACHE)).applied
        assert (await self.apply(world, AdminTarget.system(), AdminAction.RESET_PROMPT_CACHE)).applied
        assert (await self.apply(world, AdminTarget.account("acct-alex"), AdminAction.REBUILD_BIOGRAPHY)).applied
        assert world.agents.cached == {OWNER, ALEX} and world.agents.prompt_resets == 1
        assert world.biography.rebuilt == ["acct-alex"]

    async def test_an_action_on_the_wrong_kind_of_target_is_refused(self, world):
        result = await self.apply(world, AdminTarget.account("acct-alex"), AdminAction.LOCK)
        assert result.refusal is AdminRefusal.WRONG_TARGET


# --------------------------------------------------------------------------------------------------------- view

class TestView:

    async def test_a_user_card_shows_every_level_the_effective_value_and_its_source(self):
        w = World()
        await w.seed(alex=access(generate_video=True))
        await w.accounts.compare_and_set_fields("acct-alex", {"account_defaults.intent_access.generate_image":
                                                              (None, False)})
        w.system.entries["intent_access.tutor_chat"] = SystemEntry(False, True)
        rows = {r.ref: r for r in (await w.service.view(AdminTarget.user(ALEX))).rows}
        video, image, tutor = (rows[SettingRef("intent_access", m)] for m in ("generate_video", "generate_image",
                                                                               "tutor_chat"))
        assert (video.built_in, video.user, video.effective, video.source) == (False, True, True, Source.USER)
        assert (image.account, image.effective, image.source) == (False, False, Source.ACCOUNT)
        assert (tutor.system, tutor.effective, tutor.source, tutor.drift) == (False, False, Source.SYSTEM, None)
        assert rows[FLAG].effective is False and rows[FLAG].source is Source.BUILT_IN

    async def test_the_system_page_shows_drift_and_the_whitelist(self, world):
        world.system.entries["intent_access.generate_video"] = SystemEntry(True, True)    # recorded over True; now False
        view = await world.service.view(AdminTarget.system())
        rows = {r.ref: r for r in view.rows}
        drift = rows[SettingRef("intent_access", "generate_video")].drift
        assert (drift.recorded, drift.current) == (True, False)
        assert rows[SettingRef("whitelist_emails")].members == ("alex@example.com",)
        assert rows[SettingRef("whitelist_domains")].members == ("example.org",)

    async def test_the_read_only_blocks_of_a_user_and_an_account(self, world):
        user = await world.service.view(AdminTarget.user(ALEX))
        account = await world.service.view(AdminTarget.account("acct-alex"))
        assert user.read_only["user_decided"]["timezone"] == "UTC" and user.read_only["is_active"] is True
        assert set(account.read_only["stored_not_applied"]) == {"tier", "daily_token_limit", "monthly_cost_limit"}

    async def test_the_lists(self, world):
        assert [u.user_id for u in await world.service.list_users()] == [ALEX, CLARA, OWNER]
        assert {(a.account_id, a.members) for a in await world.service.list_accounts()} == {
            ("acct-alex", 2), ("acct-owner", 1)}


class TestResetUserCache:
    """`reset_user_cache` (owner decision): the user card's cache action resets both of that user's caches."""

    async def test_the_preview_lists_both_effects(self, world):
        preview = await world.service.preview_action(AdminTarget.user(CLARA), AdminAction.RESET_USER_CACHE)
        assert [(e.effect, e.users) for e in preview.effects] == [
            (Effect.EVICT_AGENT_SNAPSHOT, 1), (Effect.DROP_USER_PROMPTS, 1)]
        assert preview.affected.user_ids == (CLARA,) and preview.refusal is None

    async def test_the_apply_evicts_the_snapshot_and_drops_only_that_users_prompts(self, world):
        preview = await world.service.preview_action(AdminTarget.user(CLARA), AdminAction.RESET_USER_CACHE)
        result = await world.service.apply_action(world.owner, AdminTarget.user(CLARA), AdminAction.RESET_USER_CACHE,
                                                  preview.expected)
        assert result.applied
        assert world.agents.cached == {OWNER, ALEX} and world.agents.prompts_dropped == [CLARA]
        assert world.agents.prompt_resets == 0


# ------------------------------------------------------------------------------------- memory and context (S3)

SEARCH = SettingRef("semantic_search_limit")
FACTS = SettingRef("biographical_cache_limit")
PRINCIPLES = SettingRef("principles_cache_limit")
THRESHOLD = SettingRef("consolidation_threshold")


class TestMemoryAndContext:

    async def test_a_system_limit_evicts_the_users_it_reaches_and_they_resolve_it(self):
        w = World()
        await w.seed(clara=UserBotConfig(semantic_search_limit=12))
        preview = await w.service.preview(AdminTarget.system(), [SettingChange(SEARCH, 44)])
        (line,) = preview.changes
        assert (line.old, line.new, line.source_new) == (30, 44, Source.SYSTEM)
        assert line.affected.user_ids == (ALEX, OWNER)
        assert [(e.effect, e.users) for e in line.effects] == [(Effect.EVICT_AGENT_SNAPSHOT, 2)]

        result = await w.service.apply(w.owner, AdminTarget.system(), [SettingChange(SEARCH, 44)], preview.expected)

        assert result.applied and w.agents.cached == {CLARA}
        assert (await w.configuration.effective_for(ALEX)).semantic_search_limit == 44
        assert (await w.configuration.effective_for(CLARA)).semantic_search_limit == 12

    async def test_an_account_biography_limit_rebuilds_that_account_and_evicts_its_members(self, world):
        preview = await world.service.preview(AdminTarget.account("acct-alex"), [SettingChange(FACTS, 40)])
        (line,) = preview.changes
        assert [(e.effect, e.users, e.accounts) for e in line.effects] == [
            (Effect.REBUILD_BIOGRAPHY, 0, 1), (Effect.EVICT_AGENT_SNAPSHOT, 2, 0)]

        result = await world.apply(AdminTarget.account("acct-alex"), SettingChange(FACTS, 40))

        assert result.applied and world.biography.rebuilt == ["acct-alex"] and world.agents.cached == {OWNER}
        assert world.account_doc("acct-alex")["account_defaults"]["biographical_cache_limit"] == 40
        assert (await world.configuration.effective_for_account("acct-alex")).biographical_cache_limit == 40

    async def test_a_system_biography_limit_rebuilds_every_account_it_reaches(self, world):
        await world.apply(AdminTarget.account("acct-owner"), SettingChange(PRINCIPLES, 9))
        world.biography.rebuilt.clear()

        result = await world.apply(AdminTarget.system(), SettingChange(PRINCIPLES, 12))

        assert result.applied and world.biography.rebuilt == ["acct-alex"]
        assert (await world.configuration.effective_for_account("acct-owner")).principles_cache_limit == 9
        assert (await world.configuration.effective_for_account("acct-alex")).principles_cache_limit == 12

    async def test_a_biography_limit_is_refused_on_a_user_card(self, world):
        result = await world.apply(AdminTarget.user(ALEX), SettingChange(FACTS, 40))
        assert result.refusal is AdminRefusal.INVALID
        assert result.preview.changes[0].invalid is Invalid.LEVEL_NOT_ACCEPTED
        assert world.user_doc(ALEX)["config"].get("biographical_cache_limit") is None

    @pytest.mark.parametrize("value", [0, -2, 2.5, True, "30"])
    async def test_a_value_below_one_or_not_an_integer_is_refused_and_nothing_is_written(self, world, value):
        before = dict(world.user_doc(ALEX)["config"])
        result = await world.apply(AdminTarget.user(ALEX), SettingChange(SEARCH, value))
        assert result.refusal is AdminRefusal.INVALID and result.preview.changes[0].invalid is Invalid.BAD_VALUE
        assert world.user_doc(ALEX)["config"] == before and world.agents.cached == {OWNER, ALEX, CLARA}

    async def test_a_consolidation_value_is_system_only_has_no_effect_and_is_read_at_once(self, world):
        preview = await world.service.preview(AdminTarget.system(), [SettingChange(THRESHOLD, 25)])
        assert preview.changes[0].effects == () and preview.changes[0].affected.count == 3

        result = await world.apply(AdminTarget.system(), SettingChange(THRESHOLD, 25))

        assert result.applied and world.agents.cached == {OWNER, ALEX, CLARA} and world.biography.rebuilt == []
        assert (await world.configuration.effective_for_system()).consolidation_threshold == 25
        for target in (AdminTarget.user(ALEX), AdminTarget.account("acct-alex")):
            refused = await world.apply(target, SettingChange(THRESHOLD, 30))
            assert refused.preview.changes[0].invalid is Invalid.LEVEL_NOT_ACCEPTED
            assert THRESHOLD not in {r.ref for r in (await world.service.view(target)).rows}

    async def test_the_chat_history_window_is_system_only_unset_by_default_and_evicts_every_snapshot(self, world):
        window = SettingRef("chat_history_window")
        row = {r.ref: r for r in (await world.service.view(AdminTarget.system())).rows}[window]
        assert (row.built_in, row.effective, row.source) == (None, None, Source.BUILT_IN)   # the whole session

        preview = await world.service.preview(AdminTarget.system(), [SettingChange(window, 40)])
        (line,) = preview.changes
        assert (line.old, line.new, line.source_new) == (None, 40, Source.SYSTEM)
        assert [(e.effect, e.users) for e in line.effects] == [(Effect.EVICT_AGENT_SNAPSHOT, 3)]
        result = await world.service.apply(world.owner, AdminTarget.system(), [SettingChange(window, 40)],
                                           preview.expected)

        assert result.applied and world.agents.cached == set()
        assert world.system.entries["chat_history_window"] == SystemEntry(40, None)
        assert (await world.configuration.effective_for(ALEX)).chat_history_window == 40

        assert (await world.apply(AdminTarget.system(), SettingChange(window, None))).applied     # reset
        assert (await world.configuration.effective_for(ALEX)).chat_history_window is None
        for target in (AdminTarget.user(ALEX), AdminTarget.account("acct-alex")):
            refused = await world.apply(target, SettingChange(window, 30))
            assert refused.preview.changes[0].invalid is Invalid.LEVEL_NOT_ACCEPTED

    async def test_a_numeric_row_carries_its_kind_minimum_and_levels_and_a_boolean_row_its_kind(self, world):
        user_rows = {r.ref: r for r in (await world.service.view(AdminTarget.user(ALEX))).rows}
        account_rows = {r.ref: r for r in (await world.service.view(AdminTarget.account("acct-alex"))).rows}
        search = user_rows[SEARCH]
        assert (search.value_kind, search.minimum, search.levels) == (
            ValueKind.INTEGER, 1, (Level.SYSTEM, Level.ACCOUNT, Level.USER))
        assert (search.built_in, search.effective, search.source) == (30, 30, Source.BUILT_IN)
        assert FACTS not in user_rows
        assert (account_rows[FACTS].levels, account_rows[FACTS].minimum) == ((Level.SYSTEM, Level.ACCOUNT), 1)
        flag = user_rows[FLAG]
        assert (flag.value_kind, flag.minimum, flag.levels) == (
            ValueKind.BOOLEAN, None, (Level.SYSTEM, Level.ACCOUNT, Level.USER))

    async def test_a_bounded_row_carries_its_maximum_and_a_value_above_it_is_refused(self, world):
        depth = SettingRef("memory_search_subject_confidence")
        rows = {r.ref: r for r in (await world.service.view(AdminTarget.user(ALEX))).rows}
        assert (rows[depth].minimum, rows[depth].maximum, rows[depth].effective) == (50, 100, 80)
        assert rows[SEARCH].maximum is None
        refused = await world.apply(AdminTarget.user(ALEX), SettingChange(depth, 101))
        assert not refused.applied and refused.preview.changes[0].invalid is Invalid.BAD_VALUE
        assert (await world.apply(AdminTarget.user(ALEX), SettingChange(depth, 100))).applied
        assert (await world.configuration.effective_for(ALEX)).memory_search_subject_confidence == 100

    async def test_a_stored_zero_shows_as_stored_and_the_effective_value_inherits(self):
        w = World()
        await w.seed(alex=UserBotConfig(history_recent_full_turns=0))
        w.system.entries["history_recent_full_turns"] = SystemEntry(4, 2)
        row = {r.ref: r for r in (await w.service.view(AdminTarget.user(ALEX))).rows}[
            SettingRef("history_recent_full_turns")]
        assert (row.user, row.system, row.effective, row.source) == (0, 4, 4, Source.SYSTEM)


# ------------------------------------------------------------------------------------------- the models group (S4)
# The same world over the production built-in floor with a catalogue: `claude` serves two models, `gemini` and `openai`
# one each (smart may run on claude, openai, gemini, grok; postprocessing on gemini only).

from src.composition.built_in_config import build_built_in_config  # noqa: E402
from src.domain.complexity_settings import ComplexitySettings  # noqa: E402
from src.domain.model_settings import CodePin  # noqa: E402
from src.domain.task_complexity import TaskComplexity  # noqa: E402
from src.domain.user import PerformanceTier  # noqa: E402
from src.ports.llm_port import LLMPort  # noqa: E402
from src.services.provider_registry import ProviderRegistry  # noqa: E402

MODELS = {"claude": {"eco": "claude-small", "balanced": "claude-mid", "performance": "claude-mid"},
          "gemini": {"eco": "gemini-one", "balanced": "gemini-one", "performance": "gemini-one"},
          "openai": {"eco": "openai-one", "balanced": "openai-one", "performance": "openai-one"}}


class _TierModels(LLMPort):
    def __init__(self, models):
        self._models = models

    def get_model_for_tier(self, tier):
        return self._models.get(tier.value, self._models["eco"])

    async def generate_content(self, *a, **k): ...
    def supports_caching(self): return False
    async def upload_file(self, *a, **k): ...
    def get_capabilities(self): ...


def _models_world(**configs: UserBotConfig) -> World:
    world = World()
    registry = ProviderRegistry()
    for name, models in MODELS.items():
        registry.register(name, _TierModels(models))
    world.configuration = ConfigurationService(user_repo=world.users, account_repo=world.accounts,
                                               built_in=build_built_in_config(registry=registry), system_store=world.system)
    world.service = ConfigAdminService(
        users=world.users, accounts=world.accounts, system_store=world.system, whitelist=world.whitelist,
        facts_pins=world.pins, agents=world.agents, biography=world.biography, account_lock=world.locks.lock,
        sessions=world.locks.devices, configuration=world.configuration, owner_user_id=OWNER, clock=world.clock)
    return world


def _ref(key: str, member: str) -> SettingRef:
    return SettingRef(key, member)


class TestModelsView:

    async def test_the_view_carries_the_dense_agent_table_and_the_complexity_table(self):
        w = _models_world()
        await w.seed(clara=UserBotConfig(agent_providers={"smart": "claude"}, model_overrides={"smart": "claude-mid"}))
        view = await w.service.view(AdminTarget.user(CLARA))
        assert not any(r.group == "admin.group.models" for r in view.rows)           # only as the two tables
        smart = next(row for row in view.models if row.agent_type == "smart")
        assert (smart.tier.effective, smart.tier.source) == ("performance", Source.BUILT_IN)
        assert (smart.provider.user, smart.provider.built_in, smart.provider.source) == ("claude", "gemini",
                                                                                         Source.USER)
        assert smart.effective_provider == "claude" and smart.allowed_providers == ("claude", "openai", "gemini",
                                                                                     "grok")
        assert smart.catalogue == ("claude-mid", "claude-small") and smart.effective_model == "claude-mid"
        assert smart.thinking is not None and smart.model is not None and not smart.pin_outside_catalogue
        quick = next(row for row in view.models if row.agent_type == "quick")
        assert quick.thinking is None                                               # quick's wiring reads none
        assert [row.complexity for row in view.complexity] == [c.value for c in TaskComplexity]
        deep = next(row for row in view.complexity if row.complexity == "deep_reasoning")
        assert (deep.tier.effective, deep.thinking.effective, deep.provider.effective) == ("performance", "high", None)

    async def test_a_stored_pin_outside_the_catalogue_is_shown_and_kept(self):
        w = _models_world()
        await w.seed(clara=UserBotConfig(model_overrides={"smart": "retired-model-7"}))
        smart = next(r for r in (await w.service.view(AdminTarget.user(CLARA))).models if r.agent_type == "smart")
        assert smart.pin_outside_catalogue and smart.model.effective == "retired-model-7"
        assert smart.effective_model == "retired-model-7"                           # applied, never dropped
        assert w.user_doc(CLARA)["config"]["model_overrides"] == {"smart": "retired-model-7"}

    async def test_a_stored_provider_the_agent_may_not_run_on_is_flagged_and_the_default_shown(self):
        w = _models_world()
        await w.seed(clara=UserBotConfig(agent_providers={"postprocessing": "claude"}))
        row = next(r for r in (await w.service.view(AdminTarget.user(CLARA))).models if r.agent_type == "postprocessing")
        assert row.provider_not_allowed and row.effective_provider == "gemini"
        assert row.effective_model == "gemini-one"

    async def test_an_agent_type_without_a_default_tier_shows_the_users_stored_default_tier(self):
        w = _models_world()
        await w.seed(clara=UserBotConfig(default_tier=PerformanceTier.BALANCED))
        rows = {r.agent_type: r for r in (await w.service.view(AdminTarget.user(CLARA))).models}
        assert rows["fact_query_slots"].effective_tier == "balanced"
        assert rows["smart"].effective_tier == "performance"
        alex = {r.agent_type: r for r in (await w.service.view(AdminTarget.user(ALEX))).models}
        assert alex["fact_query_slots"].effective_tier == "eco"

    async def test_the_code_pin_is_the_consolidation_models_built_in_on_claude(self):
        w = _models_world()
        await w.seed()
        row = next(r for r in (await w.service.view(AdminTarget.system())).models if r.agent_type == "consolidation")
        assert isinstance(row.code_pin, CodePin) and row.code_pin.provider == "claude"
        assert row.effective_provider == "claude" and row.effective_model == row.code_pin.model


class TestModelsChanges:

    async def test_a_provider_outside_the_agents_allowed_set_is_refused(self):
        w = _models_world()
        await w.seed()
        preview = await w.service.preview(AdminTarget.user(CLARA), [
            SettingChange(_ref("agent_providers", "postprocessing"), "claude")])
        assert preview.refusal is AdminRefusal.INVALID and preview.changes[0].invalid is Invalid.BAD_VALUE

    async def test_a_pin_must_be_in_the_catalogue_of_the_provider_the_agent_runs_on(self):
        w = _models_world()
        await w.seed()
        on_gemini = await w.service.preview(AdminTarget.user(CLARA), [
            SettingChange(_ref("model_overrides", "smart"), "claude-mid")])
        assert on_gemini.changes[0].invalid is Invalid.BAD_VALUE
        with_provider = await w.service.preview(AdminTarget.user(CLARA), [
            SettingChange(_ref("agent_providers", "smart"), "claude"),
            SettingChange(_ref("model_overrides", "smart"), "claude-mid")])
        assert with_provider.refusal is None
        removing = await w.service.preview(AdminTarget.user(CLARA), [
            SettingChange(_ref("model_overrides", "smart"), None)])
        assert removing.refusal is None

    async def test_an_account_tier_is_written_on_the_account_and_evicts_the_members_it_moves(self):
        w = _models_world()
        await w.seed(clara=UserBotConfig(agent_tiers={"smart": PerformanceTier.BALANCED}))
        result = await w.apply(AdminTarget.account("acct-alex"), SettingChange(_ref("agent_tiers", "smart"), "ultra"))
        assert result.applied
        assert w.account_doc("acct-alex")["account_defaults"] == {"agent_tiers": {"smart": "ultra"}}
        line = result.preview.changes[0]
        assert line.affected.user_ids == (ALEX,)                    # clara keeps her own tier
        assert w.agents.cached == {OWNER, CLARA}
        assert (await w.configuration.effective_for(ALEX)).agent_tier("smart") is PerformanceTier.ULTRA
        assert (await w.configuration.effective_for(CLARA)).agent_tier("smart") is PerformanceTier.BALANCED

    async def test_a_complexity_field_is_written_alone_and_the_others_still_inherit(self):
        w = _models_world()
        await w.seed()
        result = await w.apply(AdminTarget.user(CLARA),
                               SettingChange(_ref("complexity_thinking", "deep_reasoning"), "medium"))
        assert result.applied
        stored = w.user_doc(CLARA)["config"]["complexity_settings_overrides"]
        assert stored == {"deep_reasoning": {"thinking_effort": "medium"}}
        got = (await w.configuration.effective_for(CLARA)).complexity_settings(TaskComplexity.DEEP_REASONING)
        assert (got.tier, got.thinking_effort) == (PerformanceTier.PERFORMANCE, "medium")

    async def test_a_system_tier_records_the_built_in_it_was_set_over(self):
        w = _models_world()
        await w.seed()
        assert (await w.apply(AdminTarget.system(), SettingChange(_ref("agent_tiers", "quick"), "balanced"))).applied
        assert w.system.entries["agent_tiers.quick"] == SystemEntry("balanced", "eco")
        assert w.agents.cached == set()                             # every user moved: every snapshot evicted

    async def test_a_tier_value_outside_the_tiers_is_refused(self):
        w = _models_world()
        await w.seed()
        preview = await w.service.preview(AdminTarget.user(CLARA), [
            SettingChange(_ref("agent_tiers", "smart"), "warp")])
        assert preview.changes[0].invalid is Invalid.BAD_VALUE

    async def test_a_stored_complexity_entry_of_the_old_shape_resolves_field_by_field(self):
        w = _models_world()
        await w.seed(clara=UserBotConfig(complexity_settings_overrides={
            TaskComplexity.SIMPLE_ANALYTICS: ComplexitySettings(tier=PerformanceTier.ULTRA)}))
        rows = {r.complexity: r for r in (await w.service.view(AdminTarget.user(CLARA))).complexity}
        simple = rows["simple_analytics"]
        assert (simple.tier.user, simple.tier.source) == ("ultra", Source.USER)
        assert (simple.thinking.effective, simple.thinking.source) == ("low", Source.BUILT_IN)


# ------------------------------------------------------------------------------------------- voice and limits (S5)

PROVIDER, DOMAINS = SettingRef("voice_provider"), SettingRef("voice_fact_domains")
VIDEO, COST = SettingRef("max_video_duration_s"), SettingRef("daily_cost_limit")


class TestVoiceAndLimits:

    async def test_the_cost_alert_is_a_row_of_system_and_account_cards_only_and_reads_the_account_entity(self, world):
        world.db.collection(ACCOUNTS).docs["acct-alex"] = {**world.account_doc("acct-alex"), "daily_cost_limit": 12.5}
        account = {r.ref: r for r in (await world.service.view(AdminTarget.account("acct-alex"))).rows}
        assert (account[COST].account, account[COST].effective, account[COST].source) == (12.5, 12.5, Source.ACCOUNT)
        assert (account[COST].value_kind, account[COST].minimum, account[COST].levels) == (
            ValueKind.DECIMAL, 0.01, (Level.SYSTEM, Level.ACCOUNT))
        system = {r.ref: r for r in (await world.service.view(AdminTarget.system())).rows}
        assert (system[COST].effective, system[COST].source) == (5.0, Source.BUILT_IN)
        user = {r.ref for r in (await world.service.view(AdminTarget.user(ALEX))).rows}
        assert COST not in user and {PROVIDER, DOMAINS, VIDEO} <= user

    async def test_a_choice_row_offers_its_values_with_labels_and_an_old_list_reads_as_the_default(self):
        w = World()
        await w.seed(alex=UserBotConfig(voice_fact_domains=["preference", "biographical"]))
        view = await w.service.view(AdminTarget.user(ALEX))
        domains = view.options[DOMAINS.token]
        assert "agent_directives" not in domains.allowed and domains.allowed[0] == "biography"
        assert domains.labels["food"]["fr"] and set(domains.labels) == set(domains.allowed)
        row = next(r for r in view.rows if r.ref == DOMAINS)
        assert (row.user, row.source) == (["preference", "biographical"], Source.USER)
        assert domains.reads_as["user"] == domains.reads_as["built_in"] == domains.reads_as["effective"]
        assert view.options[PROVIDER.token].allowed == ("xai", "openai") and VIDEO.token not in view.options

    async def test_an_account_change_set_writes_the_entity_threshold_and_a_level_map_value_in_one_write(self, world):
        result = await world.apply(AdminTarget.account("acct-alex"), SettingChange(COST, 8),
                                   SettingChange(VIDEO, 20))
        assert result.applied
        doc = world.account_doc("acct-alex")
        assert doc["daily_cost_limit"] == 8.0 and type(doc["daily_cost_limit"]) is float
        assert doc["account_defaults"]["max_video_duration_s"] == 20
        assert (await world.configuration.effective_for(CLARA)).max_video_duration_s == 20
        assert (await world.configuration.effective_for_account("acct-alex")).daily_cost_limit == 8.0
        assert ALEX not in world.agents.cached and CLARA not in world.agents.cached     # the video cap evicts
        reset = await world.apply(AdminTarget.account("acct-alex"), SettingChange(COST, None))
        assert reset.applied and "daily_cost_limit" not in world.account_doc("acct-alex")

    async def test_a_system_threshold_reaches_the_users_of_accounts_without_their_own(self, world):
        world.db.collection(ACCOUNTS).docs["acct-alex"] = {**world.account_doc("acct-alex"), "daily_cost_limit": 9.0}
        (line,) = (await world.service.preview(AdminTarget.system(), [SettingChange(COST, 3.0)])).changes
        assert line.affected.user_ids == (OWNER,) and line.effects == ()
        assert line.applies_when.value == "next_usage_increment"

    async def test_a_voice_list_is_stored_in_the_registry_order_and_an_invalid_one_is_refused(self, world):
        result = await world.apply(AdminTarget.user(ALEX), SettingChange(DOMAINS, ["work", "food"]))
        assert result.applied and world.user_doc(ALEX)["config"]["voice_fact_domains"] == ["food", "work"]
        assert (await world.configuration.effective_for(ALEX)).voice_domain_keys() == (("food", "work"), ())
        for bad in (["food", "food"], ["agent_directives"], ["biographical"], "food"):
            preview = await world.service.preview(AdminTarget.user(ALEX), [SettingChange(DOMAINS, bad)])
            assert preview.refusal is AdminRefusal.INVALID and preview.changes[0].invalid is Invalid.BAD_VALUE, bad
        empty = await world.apply(AdminTarget.user(CLARA), SettingChange(DOMAINS, []))
        assert empty.applied and (await world.configuration.effective_for(CLARA)).voice_domain_keys() == ((), ())

    @pytest.mark.parametrize("ref, value, level", [
        (PROVIDER, "grok", Level.SYSTEM), (VIDEO, 0, Level.SYSTEM), (COST, 0, Level.SYSTEM), (COST, 0.001, Level.ACCOUNT),
        (COST, True, Level.ACCOUNT),
    ])
    async def test_a_value_outside_the_registry_is_refused(self, world, ref, value, level):
        target = AdminTarget.system() if level is Level.SYSTEM else AdminTarget.account("acct-alex")
        preview = await world.service.preview(target, [SettingChange(ref, value)])
        assert preview.refusal is AdminRefusal.INVALID

    async def test_the_threshold_is_refused_on_a_user(self, world):
        preview = await world.service.preview(AdminTarget.user(ALEX), [SettingChange(COST, 3.0)])
        assert preview.changes[0].invalid is Invalid.LEVEL_NOT_ACCEPTED

    async def test_a_system_voice_provider_evicts_the_users_it_reaches(self, world):
        result = await world.apply(AdminTarget.system(), SettingChange(PROVIDER, "openai"))
        assert result.applied and world.agents.cached == set()
        assert (await world.configuration.effective_for(ALEX)).voice_provider == "openai"


# ------------------------------------------------------------------------------------------------------ the owner inbox

def _inbox_world() -> World:
    """A world whose floor carries one inbox type (`bank_transaction`: daily at 08:30 and 20:00)."""
    from datetime import time
    from src.domain.owner_inbox_policy import (
        ChatDetail, InboxExecution, InboxInvariants, InboxOption, InboxSchedule, InboxSettings, InboxTypePolicy,
        OptionEffect,
    )
    from src.domain.owner_inbox_settings import inbox_built_ins
    policy = InboxTypePolicy(
        settings=InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(8, 30), time(20, 0))),
        invariants=InboxInvariants(chat_detail=ChatDetail.FULL, execution=InboxExecution.immediate(),
                                   options=(InboxOption("accept", OptionEffect.ACCEPT),)))
    world = World()
    world.configuration = ConfigurationService(
        user_repo=world.users, account_repo=world.accounts, system_store=world.system,
        built_in=BuiltInConfig(intent_access={}, **inbox_built_ins({"bank_transaction": policy})))
    world.service = ConfigAdminService(
        users=world.users, accounts=world.accounts, system_store=world.system, whitelist=world.whitelist,
        facts_pins=world.pins, agents=world.agents, biography=world.biography, account_lock=world.locks.lock,
        sessions=world.locks.devices, configuration=world.configuration, owner_user_id=OWNER, clock=world.clock)
    return world


RUN_TIMES = SettingRef("inbox_run_times", "bank_transaction")
SCHEDULE = SettingRef("inbox_schedule", "bank_transaction")
QUIET = SettingRef("inbox_quiet_hours")


class TestOwnerInbox:

    async def test_a_time_list_change_for_one_type_is_previewed_and_applied_sorted(self):
        w = _inbox_world()
        await w.seed()
        target = AdminTarget.user(ALEX)

        preview = await w.service.preview(target, [SettingChange(RUN_TIMES, ["21:15", "07:00"])])
        result = await w.apply(target, SettingChange(RUN_TIMES, ["21:15", "07:00"]))

        (line,) = preview.changes
        assert line.invalid is None and line.stored_new == ["07:00", "21:15"] and line.old == ["08:30", "20:00"]
        assert result.applied
        assert w.user_doc(ALEX)["config"]["inbox_run_times"] == {"bank_transaction": ["07:00", "21:15"]}
        assert (await w.configuration.resolve(ALEX, "bank_transaction")).run_times[0].hour == 7

    async def test_a_list_equal_to_the_built_in_in_another_order_stores_the_same_list_as_the_built_in(self):
        w = _inbox_world()
        await w.seed()

        (line,) = (await w.service.preview(AdminTarget.system(), [SettingChange(RUN_TIMES, ["20:00", "08:30"])])).changes

        assert line.stored_new == line.old == ["08:30", "20:00"]

    @pytest.mark.parametrize("value", [["25:00"], [], ["08:30", "08:30"], ["8:30"], "08:30"])
    async def test_a_bad_time_list_is_refused_as_a_bad_value_and_nothing_is_written(self, value):
        w = _inbox_world()
        await w.seed()

        result = await w.apply(AdminTarget.user(ALEX), SettingChange(RUN_TIMES, value))

        assert not result.applied and result.refusal is AdminRefusal.INVALID
        assert result.preview.changes[0].invalid is Invalid.BAD_VALUE
        assert "inbox_run_times" not in w.user_doc(ALEX)["config"] or not w.user_doc(ALEX)["config"]["inbox_run_times"]

    async def test_a_schedule_no_type_has_is_refused_and_the_account_level_is_not_offered(self):
        w = _inbox_world()
        await w.seed()

        weekly = await w.service.preview(AdminTarget.user(ALEX), [SettingChange(SCHEDULE, "weekly")])
        account = await w.service.preview(AdminTarget.account("acct-alex"), [SettingChange(SCHEDULE, "daily")])

        assert weekly.changes[0].invalid is Invalid.BAD_VALUE
        assert account.changes[0].invalid is Invalid.LEVEL_NOT_ACCEPTED

    async def test_the_schedule_family_row_carries_its_four_options_and_the_other_families_none(self):
        w = _inbox_world()
        await w.seed()

        view = await w.service.view(AdminTarget.user(ALEX))

        assert view.options[SCHEDULE.token].allowed == ("immediate", "daily", "interval", "on_demand")
        assert RUN_TIMES.token not in view.options
        rows = {r.ref: r for r in view.rows}
        assert (rows[RUN_TIMES].value_kind, rows[QUIET].value_kind) == (ValueKind.TIME_LIST, ValueKind.TIME_RANGE)
        assert rows[QUIET].effective == "23:00-08:00" and rows[SCHEDULE].effective == "daily"

    async def test_the_models_families_still_carry_no_options(self):
        w = _models_world()
        await w.seed()

        view = await w.service.view(AdminTarget.user(ALEX))

        assert not any(token.startswith(("agent_", "complexity_", "model_overrides")) for token in view.options)

    async def test_the_account_card_does_not_list_the_inbox_rows(self):
        w = _inbox_world()
        await w.seed()

        refs = {r.ref.key for r in (await w.service.view(AdminTarget.account("acct-alex"))).rows}

        assert not {"inbox_schedule", "inbox_run_times", "inbox_quiet_hours"} & refs
