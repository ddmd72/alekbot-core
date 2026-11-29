"""The strip tool for dense residue (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3, `scripts/config/strip_inherited.py`), run over
the real Firestore user and account repositories on one evaluating fake, the SYSTEM store twin and the real
`ConfigurationService`. Assertions are on the stored documents, the printed verdicts, and what readers resolve.

The cast (neutral ids, each longer than the 8 characters the tool prints): accounts `acct-001-long` (stores the flag
as the built-in `False`), `acct-002-long` (turns `generate_video` on, a real override), `acct-003-long` (stores
`generate_video` as the built-in `False`); users 001 and 002 in account 001, 003 and 004 in account 002, 005 and 006 in
account 003.
"""
import copy
from types import SimpleNamespace
from typing import Dict, List

import pytest

from scripts.config.strip_inherited import strip_inherited
from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.domain.billing import BillingAccount
from src.domain.config_resolution import BuiltInConfig, SystemEntry
from src.domain.user import UserBotConfig, UserProfile
from src.services.configuration_service import ConfigurationService
from tests.support.firestore_eval import EvalDb
from tests.support.system_config_store import FakeSystemConfigStore

USERS, ACCOUNTS = "strip_users", "strip_accounts"
BUILT_IN = BuiltInConfig(intent_access={"tutor_chat": True, "generate_video": False})
VIDEO = "generate_video"

CAST = {
    "user-001-long": ("acct-001-long", UserBotConfig(external_tasks_enabled=False)),
    "user-002-long": ("acct-001-long", UserBotConfig(external_tasks_enabled=True, provider_preference="claude")),
    "user-003-long": ("acct-002-long", UserBotConfig(intent_access={VIDEO: True})),
    "user-004-long": ("acct-002-long", UserBotConfig(intent_access={VIDEO: False, "tutor_chat": True})),
    "user-005-long": ("acct-003-long", UserBotConfig(intent_access={VIDEO: True})),
    "user-006-long": ("acct-003-long", UserBotConfig(intent_access={VIDEO: False})),
}
ACCOUNT_DEFAULTS = {
    "acct-001-long": UserBotConfig(external_tasks_enabled=False),
    "acct-002-long": UserBotConfig(external_tasks_enabled=False, intent_access={VIDEO: True}),
    "acct-003-long": UserBotConfig(intent_access={VIDEO: False}),
}


class World:
    def __init__(self) -> None:
        self.db = EvalDb()
        self.accounts = FirestoreAccountRepository(self.db, ACCOUNTS)
        self.users = FirestoreUserRepository(
            self.db, SimpleNamespace(domain_users_collection=USERS, is_production=False), self.accounts)
        self.system = FakeSystemConfigStore()
        self.configuration = ConfigurationService(
            user_repo=self.users, account_repo=self.accounts, built_in=BUILT_IN, system_store=self.system)

    async def seed(self) -> None:
        for account_id, defaults in ACCOUNT_DEFAULTS.items():
            await self.accounts.create_account(BillingAccount(account_id=account_id, account_defaults=defaults))
        for user_id, (account_id, config) in CAST.items():
            await self.users.create_user(UserProfile(
                user_id=user_id, account_id=account_id, email=f"{user_id}@example.com", display_name=user_id,
                config=config))

    def user_config(self, user_id: str) -> Dict:
        return self.db.collection(USERS).docs[user_id]["config"]

    def account_defaults(self, account_id: str) -> Dict:
        return self.db.collection(ACCOUNTS).docs[account_id]["account_defaults"]

    def snapshot(self) -> Dict:
        return {name: {k: dict(v) for k, v in self.db.collection(name).docs.items()} for name in (USERS, ACCOUNTS)}

    async def run(self, **kw) -> tuple:
        lines: List[str] = []
        kw.setdefault("group", "access")
        kw.setdefault("apply", True)
        code = await strip_inherited(self.users, self.accounts, self.system, BUILT_IN, out=lines.append, **kw)
        return code, lines

    async def resolved(self) -> Dict:
        """Every user's resolved values (the sources move: a stripped key now comes from the level below)."""
        return {user_id: {ref: v.value for ref, v in (await self.configuration.effective_for(user_id)).values.items()}
                for user_id in CAST}


@pytest.fixture
async def world() -> World:
    w = World()
    await w.seed()
    return w


def block(lines: List[str], head: str) -> List[str]:
    """The verdict lines printed under the document whose header starts with `head`."""
    start = next(i for i, line in enumerate(lines) if line.startswith(head))
    rest = lines[start + 1:]
    end = next((i for i, line in enumerate(rest) if not line.startswith("  ")), len(rest))
    return rest[:end]


async def test_apply_strips_every_value_equal_to_what_it_inherits_and_keeps_every_real_override(world):
    code, _ = await world.run()
    assert code == 0
    # ACCOUNT level, over SYSTEM (empty) and the built-in.
    assert "external_tasks_enabled" not in world.account_defaults("acct-001-long")       # False == built-in
    assert "external_tasks_enabled" not in world.account_defaults("acct-002-long")
    assert world.account_defaults("acct-002-long")["intent_access"] == {VIDEO: True}       # True != built-in False
    assert world.account_defaults("acct-003-long")["intent_access"] == {}                  # False == built-in
    # USER level, over the account as it stands after its own strip.
    assert "external_tasks_enabled" not in world.user_config("user-001-long")
    assert world.user_config("user-002-long")["external_tasks_enabled"] is True
    assert world.user_config("user-003-long")["intent_access"] == {}                     # True == acct-002-long's
    assert world.user_config("user-004-long")["intent_access"] == {VIDEO: False}          # False != acct-002-long's
    assert world.user_config("user-005-long")["intent_access"] == {VIDEO: True}           # True != built-in (acct stripped)
    assert world.user_config("user-006-long")["intent_access"] == {}                     # False == built-in


async def test_a_users_value_is_compared_with_its_account_after_the_accounts_strip(world):
    """Account 002 keeps `generate_video` on, so user 003's `True` is what it inherits and goes, user 004's `False`
    stays; account 003's `False` is stripped, so user 005's `True` now differs from the built-in and stays."""
    _, lines = await world.run(apply=False)
    assert any("(account)" in line and "-> strip" in line for line in block(lines, "user user-003"))
    assert any("keep" in line for line in block(lines, "user user-004") if VIDEO in line)
    assert any("(built_in)" in line and "keep" in line for line in block(lines, "user user-005"))
    assert any("(built_in)" in line and "-> strip" in line for line in block(lines, "user user-006"))
    assert any("keep" in line for line in block(lines, "account acct-002") if VIDEO in line)
    assert any("-> strip" in line for line in block(lines, "account acct-003"))


async def test_the_inherited_value_includes_the_stored_system_level(world):
    world.system.entries["external_tasks_enabled"] = SystemEntry(value=True, set_over=False)
    await world.run()
    # Against SYSTEM True the accounts' stored False is a real override; a user under it inherits False from the account.
    assert world.account_defaults("acct-001-long")["external_tasks_enabled"] is False
    assert world.account_defaults("acct-002-long")["external_tasks_enabled"] is False
    assert "external_tasks_enabled" not in world.user_config("user-001-long")             # False == acct-001-long's
    assert world.user_config("user-002-long")["external_tasks_enabled"] is True          # True != acct-001-long's


async def test_a_dry_run_prints_every_verdict_and_writes_nothing(world):
    before = world.snapshot()
    code, lines = await world.run(apply=False)
    assert code == 0 and world.snapshot() == before
    assert block(lines, "account acct-001") == [
        "  external_tasks_enabled: stored False, inherited False (built_in) -> strip"]
    assert "  external_tasks_enabled: stored True, inherited False (built_in) -> keep (a real override)" in \
        block(lines, "user user-002")
    summary = next(line for line in lines if line.startswith("summary:"))
    assert "9 documents store a value of the group" in summary
    assert "7 keys to strip, 4 kept as real overrides" in summary
    assert lines[-1].startswith("dry run: nothing written")


async def test_stripping_changes_no_resolved_value_for_any_user(world):
    world.system.entries[f"intent_access.{VIDEO}"] = SystemEntry(value=True, set_over=False)
    before = await world.resolved()
    await world.run()
    assert await world.resolved() == before
    assert world.user_config("user-003-long")["intent_access"] == {}                     # strips did happen
    assert world.account_defaults("acct-002-long")["intent_access"] == {}


async def test_only_strips_just_the_approved_tokens(world):
    await world.run(only={"external_tasks_enabled"})
    assert "external_tasks_enabled" not in world.account_defaults("acct-001-long")
    assert world.account_defaults("acct-003-long")["intent_access"] == {VIDEO: False}
    assert world.user_config("user-006-long")["intent_access"] == {VIDEO: False}


async def test_a_compare_and_set_refusal_is_reported_and_that_document_is_left_as_it_is(world, monkeypatch):
    real = world.users.compare_and_set_fields

    async def a_writer_got_there_first(user_id, updates):
        if user_id == "user-001-long":
            user = await world.users.get_user(user_id)
            user.config.external_tasks_enabled = True
            await world.users.update_user_fields(user, ["config.external_tasks_enabled"])
        return await real(user_id, updates)

    monkeypatch.setattr(world.users, "compare_and_set_fields", a_writer_got_there_first)
    code, lines = await world.run()
    assert code == 2
    assert world.user_config("user-001-long")["external_tasks_enabled"] is True
    assert any(line.startswith("  refused:") for line in block(lines, "user user-001"))
    assert world.user_config("user-006-long")["intent_access"] == {}                     # the others still written
    assert "1 documents refused" in lines[-1]


async def test_an_unknown_group_is_refused_with_nothing_written(world):
    before = world.snapshot()
    code, lines = await world.run(group="voice")
    assert code == 1 and world.snapshot() == before
    assert "access" in lines[0]


async def test_only_the_first_eight_characters_of_an_id_are_printed(world):
    _, lines = await world.run(apply=False)
    text = "\n".join(lines)
    for user_id, (account_id, _) in CAST.items():
        assert user_id not in text and account_id not in text
        assert f"user {user_id[:8]}" in text


async def test_a_listed_account_stored_under_another_document_id_is_skipped_and_reported(world):
    """The listing returns an account's `account_id` field; a document whose field differs from its id is reached by
    no read or write under that field, so the tool reports it and plans nothing for it."""
    stray = BillingAccount(account_id="acct-004-long", account_defaults=UserBotConfig(external_tasks_enabled=False))
    world.db.collection(ACCOUNTS).docs["acct-doc-elsewhere"] = stray.model_dump()
    before = world.snapshot()["strip_accounts"]["acct-doc-elsewhere"]
    code, lines = await world.run()
    assert code == 0
    assert world.snapshot()["strip_accounts"]["acct-doc-elsewhere"] == before
    assert "account acct-004: listed, but its document is stored under another id; skipped" in lines
    assert "summary: 3 accounts (1 more listed under another document id, skipped)" in \
        next(line for line in lines if line.startswith("summary:"))


# ------------------------------------------------------------------------------------- the memory group (S3)

MEMORY_BUILT_IN = BuiltInConfig(intent_access={}, scalars={"consolidation_threshold": 50,
                                                           "consolidation_batch_size": 30})


async def memory_world() -> World:
    """Account 001: a biographical limit as the built-in 65 and a real search limit; user 001 stores a 0, a user-level
    biographical limit (ACCOUNT-level setting) and a consolidation threshold (SYSTEM-only); user 002 a consolidation
    batch size (SYSTEM-only) and the account's search limit."""
    w = World()
    await w.accounts.create_account(BillingAccount(account_id="acct-001-long", account_defaults=UserBotConfig(
        biographical_cache_limit=65, semantic_search_limit=44)))
    for user_id, config in (
            ("user-001-long", UserBotConfig(history_recent_full_turns=0, biographical_cache_limit=90,
                                            consolidation_threshold=50)),
            ("user-002-long", UserBotConfig(consolidation_batch_size=12, semantic_search_limit=44))):
        await w.users.create_user(UserProfile(user_id=user_id, account_id="acct-001-long",
                                              email=f"{user_id}@example.com", display_name=user_id, config=config))
    return w


async def test_the_memory_group_strips_inherited_and_invalid_values_reports_unaccepted_ones_and_keeps_overrides():
    w = await memory_world()
    resolver = ConfigurationService(user_repo=w.users, account_repo=w.accounts, built_in=MEMORY_BUILT_IN,
                                    system_store=w.system)
    before = {u: (await resolver.effective_for(u)).values for u in ("user-001-long", "user-002-long")}

    out: List[str] = []
    code = await strip_inherited(w.users, w.accounts, w.system, MEMORY_BUILT_IN, group="memory", apply=True,
                                 out=out.append)

    assert code == 0
    assert w.account_defaults("acct-001-long")["semantic_search_limit"] == 44                     # real override
    assert "biographical_cache_limit" not in w.account_defaults("acct-001-long")                  # == built-in 65
    one, two = w.user_config("user-001-long"), w.user_config("user-002-long")
    assert "history_recent_full_turns" not in one                                                  # an invalid 0
    assert (one["biographical_cache_limit"], one["consolidation_threshold"]) == (90, 50)           # not a setting here
    assert two["consolidation_batch_size"] == 12 and "semantic_search_limit" not in two          # == the account's
    assert any("history_recent_full_turns: stored 0" in line and "strip (invalid)" in line
               for line in block(out, "user user-001"))
    for line in ("  biographical_cache_limit: stored 90, not a setting at this level -> reported (removed only with "
                 "--only)", "  consolidation_threshold: stored 50, not a setting at this level -> reported (removed "
                 "only with --only)", "  consolidation_batch_size: stored 12, not a setting at this level -> reported "
                 "(removed only with --only)"):
        assert line in block(out, "user user-001") + block(out, "user user-002")
    assert "3 values stored at a level the setting does not accept" in next(
        line for line in out if line.startswith("summary:"))
    after = {u: (await resolver.effective_for(u)).values for u in ("user-001-long", "user-002-long")}
    assert after.keys() == before.keys() and all(
        {r: v.value for r, v in after[u].items()} == {r: v.value for r, v in before[u].items()} for u in after)


async def test_a_value_stored_where_the_setting_is_not_accepted_goes_only_when_named_in_only():
    w = await memory_world()
    out: List[str] = []
    await strip_inherited(w.users, w.accounts, w.system, MEMORY_BUILT_IN, group="memory", apply=True,
                          only={"consolidation_threshold"}, out=out.append)
    one = w.user_config("user-001-long")
    assert "consolidation_threshold" not in one and one["biographical_cache_limit"] == 90
    assert one["history_recent_full_turns"] == 0                       # not named in --only: left
    assert "  consolidation_threshold: stored 50, not a setting at this level -> remove (named in --only)" in \
        block(out, "user user-001")


async def test_the_memory_dry_run_writes_nothing():
    w = await memory_world()
    snapshot = w.snapshot()
    out: List[str] = []
    assert await strip_inherited(w.users, w.accounts, w.system, MEMORY_BUILT_IN, group="memory", apply=False,
                                 out=out.append) == 0
    assert w.snapshot() == snapshot and out[-1].startswith("dry run")


# ------------------------------------------------------------------------------------------- the models group (S4)
# Accounts: `acct-m01-long` stores the dense tiers of its creation date (equal to today's built-ins but for one stale
# `smart` tier) and a provider equal to the strategy's default; `acct-m02-long` stores nothing. Users: m01 (in m01)
# stores the same dense tiers, a pin, a provider preference and a `default_tier` of BALANCED; m02 (in m02) stores the
# built-in tiers, a complexity entry whose tier is the built-in and whose thinking is its own, a tier other than its
# default for an agent type no family has (the card writer), and an intent remap. The dense maps also hold the tiers of
# the agent types no family has at their defaults (dead residue, stripped).

from src.composition.built_in_config import build_built_in_config  # noqa: E402
from src.domain.complexity_settings import ComplexitySettings  # noqa: E402
from src.domain.task_complexity import TaskComplexity  # noqa: E402
from src.domain.user import PerformanceTier, _DEFAULT_AGENT_TIERS  # noqa: E402

MODELS_BUILT_IN = build_built_in_config()
DENSE = dict(_DEFAULT_AGENT_TIERS)
STALE = {**DENSE, "smart": PerformanceTier.BALANCED}


class ModelsWorld(World):
    def __init__(self) -> None:
        super().__init__()
        self.configuration = ConfigurationService(
            user_repo=self.users, account_repo=self.accounts, built_in=MODELS_BUILT_IN, system_store=self.system)

    async def seed(self) -> None:
        await self.accounts.create_account(BillingAccount(account_id="acct-m01-long", account_defaults=UserBotConfig(
            agent_tiers=STALE, agent_providers={"quick": "claude"})))
        await self.accounts.create_account(BillingAccount(account_id="acct-m02-long"))
        users = {
            "user-m01-long": ("acct-m01-long", UserBotConfig(
                agent_tiers=STALE, model_overrides={"quick": "pinned-quick"},
                default_tier=PerformanceTier.BALANCED)),
            "user-m02-long": ("acct-m02-long", UserBotConfig(
                agent_tiers={**DENSE, "email_card": PerformanceTier.ULTRA},
                complexity_settings_overrides={TaskComplexity.DEEP_REASONING: ComplexitySettings(
                    tier=PerformanceTier.PERFORMANCE, thinking_effort="medium")})),
        }
        for user_id, (account_id, config) in users.items():
            await self.users.create_user(UserProfile(
                user_id=user_id, account_id=account_id, email=f"{user_id}@example.com", display_name=user_id,
                config=config))
        # Values of fields S6 deleted, as Firestore still holds them (no model writes them any more): a load ignores
        # them, the strip neither reports nor removes them (RFC §5 S6: stored values of the deleted fields stay).
        self.store_raw(USERS, "user-m01-long", "config", lambda c: c.__setitem__("provider_preference", "openai"))
        self.store_raw(USERS, "user-m02-long", "config", lambda c: c["complexity_settings_overrides"][
            "deep_reasoning"].__setitem__("intent_remap", {"a": "b"}))

    def store_raw(self, collection: str, doc_id: str, field: str, change) -> None:
        docs = self.db.collection(collection).docs
        value = copy.deepcopy(dict(docs[doc_id][field]))
        for key, nested in list(value.items()):
            if isinstance(nested, dict) or hasattr(nested, "items"):
                value[key] = {k: dict(v) if hasattr(v, "items") else v for k, v in nested.items()}
        change(value)
        docs[doc_id][field] = value

    async def run(self, **kw) -> tuple:
        lines: List[str] = []
        kw.setdefault("group", "models")
        kw.setdefault("apply", True)
        code = await strip_inherited(self.users, self.accounts, self.system, MODELS_BUILT_IN, out=lines.append, **kw)
        return code, lines

    async def resolved(self) -> Dict:
        return {user_id: {ref: v.value for ref, v in (await self.configuration.effective_for(user_id)).values.items()}
                for user_id in ("user-m01-long", "user-m02-long")}


@pytest.fixture
async def models_world() -> ModelsWorld:
    w = ModelsWorld()
    await w.seed()
    return w


async def test_models_strips_the_dense_tiers_and_keeps_a_stale_one_for_the_owner(models_world):
    w = models_world
    before = await w.resolved()
    code, _ = await w.run()
    assert code == 0
    assert w.account_defaults("acct-m01-long")["agent_tiers"] == {"smart": "balanced"}     # stale: differs, kept
    assert w.account_defaults("acct-m01-long")["agent_providers"] == {}                   # == the strategy default
    assert w.user_config("user-m01-long")["agent_tiers"] == {}                            # == the account after its strip
    assert w.user_config("user-m01-long")["model_overrides"] == {"quick": "pinned-quick"}  # a real override
    assert w.user_config("user-m02-long")["agent_tiers"] == {"email_card": "ultra"}       # no member, not its default
    assert w.user_config("user-m02-long")["complexity_settings_overrides"]["deep_reasoning"] == {
        "thinking_effort": "medium", "intent_remap": {"a": "b"}, "provider_override": None}
    assert w.user_config("user-m01-long")["provider_preference"] == "openai"            # S6: a deleted field's value stays
    assert await w.resolved() == before                                                    # no resolved value moved


async def test_models_dry_run_prints_the_verdicts_and_reports_what_it_leaves(models_world):
    w = models_world
    before = w.snapshot()
    _, lines = await w.run(apply=False)
    assert w.snapshot() == before
    account = block(lines, "account acct-m01")
    assert "  agent_tiers:smart: stored 'balanced', inherited 'performance' (built_in) -> keep (a real override)" \
        in account
    assert "  agent_tiers:quick: stored 'eco', inherited 'eco' (built_in) -> strip" in account
    user_m01 = block(lines, "user user-m01")
    assert "  agent_tiers:smart: stored 'balanced', inherited 'balanced' (account) -> strip" in user_m01
    assert not any("provider_preference" in line for line in lines)      # S6: the field is deleted; nothing reports it
    assert "  default_tier: stored 'balanced' -> reported (not stripped here)" in user_m01
    user_m02 = block(lines, "user user-m02")
    assert "  complexity_tier:deep_reasoning: stored 'performance', inherited 'performance' (built_in) -> strip" \
        in user_m02
    assert any(line.startswith("  complexity_thinking:deep_reasoning: stored 'medium'") and "keep" in line
               for line in user_m02)
    assert "  agent_tiers.email_card: stored 'ultra' -> reported (not stripped here)" in user_m02
    assert "  agent_tiers:fact_profiler: stored 'balanced', inherited 'balanced' (no setting) -> strip" in account
    assert not any("intent_remap" in line for line in lines)             # S6: the field is deleted; nothing reports it


# --never-effective at the account level: before S4 no code read a models value from `account_defaults` (the agents
# read `UserProfile.config` alone), so every account value of the group goes, equal or not, and the members resolve
# what their own level alone resolved.

from src.domain.config_resolution import resolve  # noqa: E402
from src.domain.setting_registry import Level  # noqa: E402


async def _with_a_pinning_account(w: ModelsWorld) -> None:
    await w.accounts.create_account(BillingAccount(account_id="acct-m03-long", account_defaults=UserBotConfig(
        model_overrides={"quick": "pinned-quick"}, agent_thinking={"smart": "high"},
        complexity_settings_overrides={TaskComplexity.DEEP_REASONING: ComplexitySettings(
            tier=PerformanceTier.ULTRA, thinking_effort="medium")})))


async def test_never_effective_dry_run_lists_every_account_value_and_plans_no_user(models_world):
    w = models_world
    await _with_a_pinning_account(w)
    w.store_raw(ACCOUNTS, "acct-m03-long", "account_defaults", lambda c: c["complexity_settings_overrides"][
        "deep_reasoning"].__setitem__("intent_remap", {"a": "b"}))                    # a deleted field's stored value
    before = w.snapshot()
    code, lines = await w.run(apply=False, level=Level.ACCOUNT, never_effective=True)
    assert code == 0 and w.snapshot() == before
    stale = block(lines, "account acct-m01")
    assert "  agent_tiers:smart: stored 'balanced', inherited 'performance' (built_in) -> strip (never effective)" \
        in stale
    assert "  agent_tiers:quick: stored 'eco', inherited 'eco' (built_in) -> strip (never effective)" in stale
    assert "  agent_tiers:email_card: stored 'eco', inherited None (no setting) -> strip (never effective)" in stale
    assert "  agent_providers:quick: stored 'claude', inherited 'claude' (built_in) -> strip (never effective)" in stale
    pinning = block(lines, "account acct-m03")
    assert "  model_overrides:quick: stored 'pinned-quick', inherited None (built_in) -> strip (never effective)" \
        in pinning
    assert any(line.startswith("  complexity_tier:deep_reasoning: stored 'ultra'") for line in pinning)
    assert not any("intent_remap" in line for line in lines)             # S6: deleted, neither listed nor planned
    assert not any(line.startswith("user ") for line in lines)


async def test_never_effective_apply_empties_the_accounts_and_members_resolve_their_own_level_alone(models_world):
    w = models_world
    await _with_a_pinning_account(w)
    users_before = {u: w.user_config(u) for u in ("user-m01-long", "user-m02-long")}
    code, _ = await w.run(level=Level.ACCOUNT, never_effective=True)
    assert code == 0
    stale = w.account_defaults("acct-m01-long")
    assert stale["agent_tiers"] == {} and stale["agent_providers"] == {}
    pinning = w.account_defaults("acct-m03-long")
    assert pinning["model_overrides"] == {} and pinning["agent_thinking"] == {}
    assert {k: v for k, v in pinning["complexity_settings_overrides"]["deep_reasoning"].items() if v} == {}
    assert {u: w.user_config(u) for u in users_before} == users_before                     # no user touched
    for user_id in users_before:
        own = (await w.users.get_user(user_id)).config
        alone = {ref: v.value for ref, v in resolve(MODELS_BUILT_IN, None, own).values.items()}
        assert (await w.resolved())[user_id] == alone


async def test_never_effective_is_refused_for_any_level_but_the_account(models_world):
    w = models_world
    before = w.snapshot()
    for level in (None, Level.USER):
        code, lines = await w.run(level=level, never_effective=True)
        assert code == 1 and "--level account" in lines[0]
    assert w.snapshot() == before


async def test_a_level_plans_only_that_level(models_world):
    w = models_world
    _, lines = await w.run(apply=False, level=Level.USER)
    assert any(line.startswith("user ") for line in lines) and not any(line.startswith("account ") for line in lines)


# ------------------------------------------------------------------------------------------- voice and limits (S5)
# Live shapes (the S5 dry run): users storing Lelik's old default list or nothing, a video cap of 15; accounts storing no
# voice value and no threshold. Plus an account storing the built-in threshold and one its own, and a user storing the
# current default list, for the verdicts.

async def voice_world() -> World:
    w = World()
    for account_id, threshold in (("acct-001-long", 5.0), ("acct-002-long", 9.0), ("acct-003-long", None)):
        await w.accounts.create_account(BillingAccount(account_id=account_id, daily_cost_limit=threshold,
                                                       account_defaults=UserBotConfig(semantic_search_limit=30)))
    from src.domain.user import DEFAULT_VOICE_FACT_DOMAINS
    configs = {
        "user-001-long": UserBotConfig(voice_fact_domains=["biographical", "preference"]),
        "user-002-long": UserBotConfig(voice_fact_domains=list(DEFAULT_VOICE_FACT_DOMAINS), max_video_duration_s=15),
        "user-003-long": UserBotConfig(voice_fact_domains=["work"]),
        "user-004-long": UserBotConfig(),
    }
    for user_id, config in configs.items():
        await w.users.create_user(UserProfile(user_id=user_id, account_id="acct-001-long" if user_id < "user-003"
                                              else "acct-003-long", email=f"{user_id}@example.com",
                                              display_name=user_id, config=config))
    return w


async def test_the_voice_group_dry_run_reads_an_old_list_as_the_default_and_plans_the_account_threshold():
    w = await voice_world()
    before = w.snapshot()
    code, lines = await w.run(group="voice_limits", apply=False)
    assert code == 0 and w.snapshot() == before
    text = "\n".join(lines)
    assert "group voice_limits: keys voice_provider, voice_fact_domains, max_video_duration_s, daily_cost_limit" in text
    user_1 = text[text.index("user user-001"):text.index("user user-002")]
    assert "voice_fact_domains: stored ['biographical', 'preference']" in user_1 and "-> strip" in user_1
    user_2 = text[text.index("user user-002"):]
    assert "max_video_duration_s: stored 15, inherited 10 (built_in) -> keep (a real override)" in user_2
    assert "voice_fact_domains: stored [" in user_2.split("user user-003")[0]
    assert "voice_fact_domains: stored ['work'], inherited" in text and "-> keep (a real override)" in text
    account_1 = text[text.index("account acct-001"):text.index("account acct-002")]
    assert "daily_cost_limit: stored 5.0, inherited 5.0 (built_in) -> strip" in account_1
    assert "daily_cost_limit: stored 9.0, inherited 5.0 (built_in) -> keep (a real override)" in text
    assert "\naccount acct-003" not in text and "user user-004" not in text


async def test_an_applied_strip_of_the_account_threshold_removes_the_entity_field_and_changes_no_resolution():
    w = await voice_world()
    before = await w.resolved()
    code, _ = await w.run(group="voice_limits", level=Level.ACCOUNT, only={"daily_cost_limit"})
    assert code == 0
    docs = w.db.collection(ACCOUNTS).docs
    assert "daily_cost_limit" not in docs["acct-001-long"] and docs["acct-002-long"]["daily_cost_limit"] == 9.0
    assert await w.resolved() == before
    assert (await w.configuration.effective_for_account("acct-001-long")).daily_cost_limit == 5.0
