"""The override rule (src/domain/config_resolution.py): per key the user's value, else the account's, else the SYSTEM
default; a key the SYSTEM level does not declare is not a setting."""
import itertools

import pytest

from src.domain.config_resolution import (
    BuiltInConfig, EffectiveConfig, ResolvedValue, SystemEntry, SystemLevel, drift, resolve,
)
from src.domain.setting_registry import MEMORY_AND_CONTEXT, Level, SettingRef, Source, declaration
from src.domain.user import UserBotConfig

SYSTEM = BuiltInConfig(intent_access={"tutor_chat": True, "generate_image": True, "generate_video": False})


def level(**access: bool) -> UserBotConfig:
    return UserBotConfig(intent_access=access)


class TestResolve:

    def test_without_levels_every_key_takes_the_system_default(self):
        assert dict(resolve(SYSTEM, None, None).intent_access) == {
            "tutor_chat": True, "generate_image": True, "generate_video": False}

    def test_empty_levels_inherit_the_system_default(self):
        assert dict(resolve(SYSTEM, level(), level()).intent_access) == dict(SYSTEM.intent_access)

    def test_the_user_wins_over_the_account_and_the_account_over_the_system_per_key(self):
        account = level(tutor_chat=False, generate_image=False, generate_video=True)
        user = level(tutor_chat=True)

        got = resolve(SYSTEM, account, user).intent_access

        assert dict(got) == {"tutor_chat": True, "generate_image": False, "generate_video": True}

    def test_a_key_only_the_account_sets_applies_to_a_user_without_it(self):
        got = resolve(SYSTEM, level(generate_image=False), level(tutor_chat=True)).intent_access
        assert got["generate_image"] is False and got["tutor_chat"] is True

    def test_the_user_level_alone_applies_without_an_account_level(self):
        got = resolve(SYSTEM, None, level(generate_video=True, tutor_chat=False)).intent_access
        assert dict(got) == {"tutor_chat": False, "generate_image": True, "generate_video": True}

    def test_a_key_the_system_level_does_not_declare_is_ignored_at_both_levels(self):
        got = resolve(SYSTEM, level(ask_alek=False), level(generate_docx_code=False)).intent_access
        assert set(got) == {"tutor_chat", "generate_image", "generate_video"}


class TestEffectiveConfig:

    def test_an_ungated_intent_is_available_and_a_gated_one_follows_its_value(self):
        effective = resolve(SYSTEM, None, level(tutor_chat=False))
        assert effective.is_intent_available("ask_alek") is True
        assert effective.is_intent_available("tutor_chat") is False
        assert effective.is_intent_available("generate_image") is True

    def test_the_resolved_map_is_read_only_and_detached_from_the_levels(self):
        user = level(tutor_chat=False)
        effective = resolve(SYSTEM, None, user)

        with pytest.raises(TypeError):
            effective.intent_access["tutor_chat"] = True  # type: ignore[index]
        user.intent_access["tutor_chat"] = True
        assert effective.is_intent_available("tutor_chat") is False

    def test_the_system_level_is_read_only_and_detached_from_its_source(self):
        source = {"tutor_chat": True}
        system = BuiltInConfig(intent_access=source)
        source["tutor_chat"] = False

        with pytest.raises(TypeError):
            system.intent_access["tutor_chat"] = False  # type: ignore[index]
        assert resolve(system, None, None).is_intent_available("tutor_chat") is True


# ------------------------------------------------------------------ the generalized resolver (CONFIG_OVERRIDE_HIERARCHY_RFC §4.4)

TUTOR = SettingRef("intent_access", "tutor_chat")
FLAG = SettingRef("external_tasks_enabled")
LEVEL_VALUES = {"user": False, "account": True, "system": False}      # each level sets a value the next one does not


def levels_setting(ref: SettingRef, which: tuple):
    """(system, account, user) where only the levels in `which` set `ref`, each to its LEVEL_VALUES value."""
    def config(name):
        if name not in which:
            return UserBotConfig()
        if ref.member is None:
            return UserBotConfig(external_tasks_enabled=LEVEL_VALUES[name])
        return UserBotConfig(intent_access={ref.member: LEVEL_VALUES[name]})
    path = ref.key if ref.member is None else f"{ref.key}.{ref.member}"
    system = SystemLevel({path: SystemEntry(LEVEL_VALUES["system"], set_over=True)} if "system" in which else {})
    return system, config("account"), config("user")


COMBINATIONS = [combo for n in range(4) for combo in itertools.combinations(("user", "account", "system"), n)]


class TestResolveEveryLevel:

    @pytest.mark.parametrize("ref, built_in", [(TUTOR, True), (FLAG, False)], ids=["family", "scalar"])
    @pytest.mark.parametrize("which", COMBINATIONS, ids=lambda c: "+".join(c) or "none")
    def test_the_most_specific_setting_level_wins_and_is_named(self, ref, built_in, which):
        system, account, user = levels_setting(ref, which)
        got = resolve(SYSTEM, account, user, system).get(ref)
        winner = next((name for name in ("user", "account", "system") if name in which), None)
        if winner is None:
            assert (got.value, got.source) == (built_in, Source.BUILT_IN)
        else:
            assert (got.value, got.source) == (LEVEL_VALUES[winner], Source(winner))

    def test_a_member_the_built_in_does_not_declare_is_ignored_at_the_system_level_too(self):
        system = SystemLevel({"intent_access.ask_alek": SystemEntry(False, True)})
        assert set(resolve(SYSTEM, None, None, system).intent_access) == {"tutor_chat", "generate_image",
                                                                          "generate_video"}

    def test_the_flag_accessor_reads_the_resolved_value_and_unset_is_off(self):
        assert resolve(SYSTEM, None, UserBotConfig()).external_tasks_enabled is False
        on = SystemLevel({"external_tasks_enabled": SystemEntry(True, False)})
        assert resolve(SYSTEM, UserBotConfig(), UserBotConfig(), on).external_tasks_enabled is True
        assert resolve(SYSTEM, UserBotConfig(), UserBotConfig(external_tasks_enabled=False), on) \
            .external_tasks_enabled is False


class TestDrift:

    def test_no_override_and_an_override_over_the_current_built_in_have_no_drift(self):
        decl = declaration("intent_access")
        assert drift(decl, "tutor_chat", SystemLevel(), SYSTEM) is None
        assert drift(decl, "tutor_chat", SystemLevel({"intent_access.tutor_chat": SystemEntry(False, True)}),
                     SYSTEM) is None

    def test_an_override_recorded_over_another_built_in_drifted(self):
        level = SystemLevel({"intent_access.generate_video": SystemEntry(True, set_over=True)})
        got = drift(declaration("intent_access"), "generate_video", level, SYSTEM)
        assert (got.recorded, got.current) == (True, False)


# ------------------------------------------------------------------------------------- memory and context (S3)

COUNT_LEVELS = {"system": 11, "account": 22, "user": 33}


def count_levels(key: str, values: dict) -> tuple:
    """(system, account, user) storing `values[level]` for `key` at each level named in `values`."""
    system = SystemLevel({key: SystemEntry(values["system"], set_over=1)} if "system" in values else {})
    account = UserBotConfig(**{key: values["account"]}) if "account" in values else UserBotConfig()
    user = UserBotConfig(**{key: values["user"]}) if "user" in values else UserBotConfig()
    return system, account, user


class TestMemoryAndContext:

    @pytest.mark.parametrize("decl", MEMORY_AND_CONTEXT, ids=lambda d: d.key)
    @pytest.mark.parametrize("which", COMBINATIONS, ids=lambda c: "+".join(c) or "none")
    def test_the_most_specific_accepting_level_wins_and_the_accessor_reads_it(self, decl, which):
        system, account, user = count_levels(decl.key, {name: COUNT_LEVELS[name] for name in which})
        effective = resolve(SYSTEM, account, user, system)
        got = effective.get(SettingRef(decl.key))
        accepted = [name for name in ("user", "account", "system") if name in which and Level(name) in decl.levels]
        if accepted:
            assert (got.value, got.source) == (COUNT_LEVELS[accepted[0]], Source(accepted[0]))
        else:
            assert (got.value, got.source) == (decl.built_in, Source.BUILT_IN)
        assert getattr(effective, decl.key) == got.value

    @pytest.mark.parametrize("key", ["biographical_cache_limit", "principles_cache_limit"])
    def test_a_biography_limit_the_user_stores_is_not_read(self, key):
        got = resolve(SYSTEM, UserBotConfig(**{key: 40}), UserBotConfig(**{key: 90})).get(SettingRef(key))
        assert (got.value, got.source) == (40, Source.ACCOUNT)

    @pytest.mark.parametrize("decl", MEMORY_AND_CONTEXT, ids=lambda d: d.key)
    @pytest.mark.parametrize("bad", [0, -1])
    def test_a_stored_value_below_one_is_skipped_at_every_level_and_the_key_inherits(self, decl, bad):
        system, account, user = count_levels(decl.key, {"system": bad, "account": bad, "user": bad})
        got = resolve(SYSTEM, account, user, system).get(SettingRef(decl.key))
        assert (got.value, got.source) == (decl.built_in, Source.BUILT_IN)

        system, account, user = count_levels(decl.key, {"system": 7, "account": bad, "user": bad})
        got = resolve(SYSTEM, account, user, system).get(SettingRef(decl.key))
        assert (got.value, got.source) == (7, Source.SYSTEM)

    def test_a_stored_one_is_a_setting(self):
        got = resolve(SYSTEM, None, UserBotConfig(history_recent_full_turns=1)).get(SettingRef("history_recent_full_turns"))
        assert (got.value, got.source) == (1, Source.USER)

    @pytest.mark.parametrize("key", ["consolidation_threshold", "consolidation_batch_size"])
    def test_a_consolidation_setting_is_read_at_the_system_level_only(self, key):
        system = SystemLevel({key: SystemEntry(40, set_over=70)})
        got = resolve(SYSTEM, UserBotConfig(**{key: 20}), UserBotConfig(**{key: 10}), system).get(SettingRef(key))
        assert (got.value, got.source) == (40, Source.SYSTEM)

    def test_the_chat_history_window_is_the_whole_session_unless_the_system_level_sets_a_count(self):
        lower = (UserBotConfig(chat_history_window=5), UserBotConfig(chat_history_window=3))   # not read: SYSTEM-only
        unset = resolve(SYSTEM, *lower)
        assert unset.chat_history_window is None
        assert unset.get(SettingRef("chat_history_window")) == ResolvedValue(None, Source.BUILT_IN)

        counted = resolve(SYSTEM, *lower, SystemLevel({"chat_history_window": SystemEntry(40, set_over=None)}))
        assert counted.chat_history_window == 40

        below_minimum = resolve(SYSTEM, None, None, SystemLevel({"chat_history_window": SystemEntry(0, set_over=None)}))
        assert below_minimum.chat_history_window is None                    # skipped: the built-in applies

    def test_the_consolidation_built_ins_are_the_processs_and_drift_follows_them(self):
        production = BuiltInConfig(intent_access={}, scalars={"consolidation_threshold": 50,
                                                              "consolidation_batch_size": 30})
        effective = resolve(production, None, None)
        assert (effective.consolidation_threshold, effective.consolidation_batch_size) == (50, 30)
        assert effective.get(SettingRef("consolidation_threshold")).source is Source.BUILT_IN

        recorded_over_dev = SystemLevel({"consolidation_threshold": SystemEntry(60, set_over=70)})
        threshold = declaration("consolidation_threshold")
        assert drift(threshold, None, recorded_over_dev, SYSTEM) is None
        moved = drift(threshold, None, recorded_over_dev, production)
        assert (moved.recorded, moved.current) == (70, 50)

    def test_a_configuration_without_the_keys_reads_the_declarations_built_ins(self):
        empty = EffectiveConfig({})
        assert {d.key: getattr(empty, d.key) for d in MEMORY_AND_CONTEXT} == {
            d.key: d.built_in for d in MEMORY_AND_CONTEXT}


# ------------------------------------------------------------------------------------------------ the models group
# (CONFIG_OVERRIDE_HIERARCHY_RFC §5 S4) Each family at each level through the typed accessors the context builder reads.

from src.domain import complexity_settings  # noqa: E402
from src.domain.complexity_settings import DEFAULT_COMPLEXITY_SETTINGS, ComplexitySettings  # noqa: E402
from src.domain.config_resolution import with_level_value  # noqa: E402
from src.domain.model_settings import model_built_ins  # noqa: E402
from src.domain.provider_catalogue import ProviderCatalogue  # noqa: E402
from src.domain.setting_registry import (  # noqa: E402
    AGENT_PROVIDERS, AGENT_THINKING, AGENT_TIERS, COMPLEXITY_PROVIDER, COMPLEXITY_THINKING, COMPLEXITY_TIER, MODEL_PINS,
)
from src.domain.task_complexity import TaskComplexity  # noqa: E402
from src.domain.user import PerformanceTier, _DEFAULT_AGENT_TIERS  # noqa: E402

# A floor as composition builds it, over a two-entry strategy: `smart` and `wiki_digest` (an agent type with no default
# tier); thinking read by `smart` only, pins applied to both.
FLOOR = BuiltInConfig(intent_access={}, **model_built_ins(
    agent_types=("smart", "wiki_digest"), default_providers={"smart": "gemini", "wiki_digest": "claude"},
    thinking_agents=("smart",), pinned_agents=("smart", "wiki_digest"),
    catalogue=ProviderCatalogue(allowed_providers={"smart": ("claude", "gemini")})))
DEEP, SIMPLE, SMALL = TaskComplexity.DEEP_REASONING, TaskComplexity.SIMPLE_ANALYTICS, TaskComplexity.SMALL_TALK

# (declaration, member, a value each level stores, how the context builder reads it back)
FAMILIES = [
    (AGENT_TIERS, "smart", ("balanced", "ultra", "tier1"), lambda e: e.agent_tier("smart")),
    (AGENT_PROVIDERS, "smart", ("claude", "openai", "grok"), lambda e: e.agent_provider("smart")),
    (AGENT_THINKING, "smart", ("low", "medium", "xhigh"), lambda e: e.agent_thinking("smart")),
    (MODEL_PINS, "smart", ("model-a", "model-b", "model-c"), lambda e: e.model_pin("smart")),
    (COMPLEXITY_TIER, DEEP.value, ("eco", "balanced", "ultra"), lambda e: e.complexity_settings(DEEP).tier),
    (COMPLEXITY_THINKING, DEEP.value, ("low", "medium", "none"), lambda e: e.complexity_settings(DEEP).thinking_effort),
    (COMPLEXITY_PROVIDER, DEEP.value, ("grok", "openai", "claude"),
     lambda e: e.complexity_settings(DEEP).provider_override),
]


def _levels(decl, member, system=None, account=None, user=None):
    """The three levels storing `system` / `account` / `user` (None: the level does not set it) for one setting."""
    sys_level = SystemLevel() if system is None else SystemLevel(
        {decl.path(member): SystemEntry(system, FLOOR.value(decl, member))})
    acct = None if account is None else with_level_value(None, decl, member, account)
    own = None if user is None else with_level_value(None, decl, member, user)
    return sys_level, acct, own


@pytest.mark.parametrize("decl, member, values, read", FAMILIES, ids=lambda x: getattr(x, "key", None))
class TestModelFamilies:

    def test_the_most_specific_level_that_sets_it_wins(self, decl, member, values, read):
        system_value, account_value, user_value = values
        sys_level, acct, own = _levels(decl, member, system_value, account_value, user_value)
        assert read(resolve(FLOOR, acct, own, sys_level)) == user_value
        assert read(resolve(FLOOR, acct, None, sys_level)) == account_value
        assert read(resolve(FLOOR, None, None, sys_level)) == system_value

    def test_each_level_alone_reaches_the_reader_with_its_source(self, decl, member, values, read):
        for index, source in enumerate((Source.SYSTEM, Source.ACCOUNT, Source.USER)):
            stored = [None, None, None]
            stored[index] = values[index]
            effective = resolve(FLOOR, *(_levels(decl, member, *stored)[1:]), _levels(decl, member, *stored)[0])
            assert read(effective) == values[index]
            assert effective.get(SettingRef(decl.key, member)).source is source


class TestModelBuiltIns:

    def test_without_levels_the_agent_reads_its_built_ins(self):
        effective = resolve(FLOOR, None, None)
        assert effective.agent_tier("smart") is PerformanceTier.PERFORMANCE
        assert effective.agent_provider("smart") == "gemini"                 # the strategy default, as a built-in
        assert effective.agent_thinking("smart") is None and effective.model_pin("smart") is None
        assert effective.get(SettingRef("agent_tiers", "smart")).source is Source.BUILT_IN

    def test_an_agent_type_without_a_default_tier_runs_at_eco(self):
        assert "wiki_digest" not in _DEFAULT_AGENT_TIERS
        assert resolve(FLOOR, None, None).agent_tier("wiki_digest") is PerformanceTier.ECO
        assert FLOOR.value(AGENT_TIERS, "wiki_digest") == "eco"
        assert resolve(FLOOR, None, None).agent_tier("no_such_agent") is PerformanceTier.ECO

    def test_a_stored_member_no_family_has_is_no_setting(self):
        own = UserBotConfig(agent_tiers={"email_card": PerformanceTier.ULTRA},
                            agent_thinking={"wiki_digest": "high"})      # wiki_digest reads no thinking
        effective = resolve(FLOOR, None, own)
        assert effective.agent_tier("email_card") is PerformanceTier.ECO
        assert effective.agent_thinking("wiki_digest") is None

    def test_a_tier_loaded_by_the_model_and_one_stored_as_text_read_alike(self):
        own = UserBotConfig.model_validate({"agent_tiers": {"smart": "ultra"}})
        assert resolve(FLOOR, None, own).agent_tier("smart") is PerformanceTier.ULTRA
        text = SystemLevel({"agent_tiers.smart": SystemEntry("balanced", "performance")})
        assert resolve(FLOOR, None, None, text).agent_tier("smart") is PerformanceTier.BALANCED

    def test_an_agent_type_without_a_default_tier_falls_back_to_the_stored_default_tier(self):
        """The getter's fallback before the registry (2 live users store BALANCED): kept, so no tier moves."""
        own = UserBotConfig(default_tier=PerformanceTier.BALANCED)
        assert resolve(FLOOR, None, own).agent_tier("wiki_digest") is PerformanceTier.BALANCED
        assert resolve(FLOOR, None, own).agent_tier("no_such_agent") is PerformanceTier.BALANCED
        assert resolve(FLOOR, None, own).agent_tier("smart") is PerformanceTier.PERFORMANCE      # a built-in wins
        set_tier = with_level_value(own, AGENT_TIERS, "wiki_digest", "ultra")
        assert resolve(FLOOR, None, set_tier).agent_tier("wiki_digest") is PerformanceTier.ULTRA  # a level wins
        account = UserBotConfig(default_tier=PerformanceTier.TIER3)
        assert resolve(FLOOR, account, None).agent_tier("wiki_digest") is PerformanceTier.TIER3   # no user level
        assert resolve(FLOOR, account, UserBotConfig()).agent_tier("wiki_digest") is PerformanceTier.ECO

    def test_a_thinking_effort_and_a_pin_read_as_stored(self):
        """An empty effort stays empty (the drive and task agents tell it from None); a pin keeps its text, an empty
        one is no pin."""
        own = UserBotConfig(agent_thinking={"smart": ""}, model_overrides={"smart": " model-a "})
        assert resolve(FLOOR, None, own).agent_thinking("smart") == ""
        assert resolve(FLOOR, None, own).model_pin("smart") == " model-a "
        assert resolve(FLOOR, None, UserBotConfig(model_overrides={"smart": ""})).model_pin("smart") is None

    def test_a_system_tier_that_names_no_tier_reads_the_built_in(self):
        bad = SystemLevel({"agent_tiers.smart": SystemEntry("warp", "performance")})
        assert resolve(FLOOR, None, None, bad).agent_tier("smart") is PerformanceTier.PERFORMANCE

    def test_a_provider_name_is_folded_and_an_empty_one_is_unset(self):
        """An empty stored name reads as no provider (the context builder then takes the strategy's default)."""
        assert resolve(FLOOR, None, UserBotConfig(agent_providers={"smart": " OpenAI "})).agent_provider("smart") \
            == "openai"
        assert resolve(FLOOR, None, UserBotConfig(agent_providers={"smart": ""})).agent_provider("smart") is None

    def test_an_empty_resolution_reads_the_domain_built_ins(self):
        """A consumer handed no resolution at all (`EffectiveConfig({})`: the card writer, the fact profiler)."""
        empty = EffectiveConfig({})
        assert empty.agent_tier("smart") is PerformanceTier.PERFORMANCE and empty.agent_tier("wiki_digest") \
            is PerformanceTier.ECO
        assert empty.agent_provider("smart") is None and empty.model_pin("smart") is None
        assert empty.complexity_settings(SIMPLE) == DEFAULT_COMPLEXITY_SETTINGS[SIMPLE]

    def test_the_provider_family_allows_the_strategy_providers_per_agent(self):
        assert FLOOR.allowed(AGENT_PROVIDERS, "smart") == ("claude", "gemini")
        assert FLOOR.allowed(COMPLEXITY_PROVIDER, DEEP.value) == ("claude", "gemini")      # Smart's
        assert FLOOR.allowed(AGENT_TIERS, "smart") is None
        assert declaration("agent_providers").validate(
            level=list(declaration("agent_providers").levels)[0], member="smart", value="grok",
            family_members=FLOOR.family("agent_providers"), allowed=FLOOR.allowed(AGENT_PROVIDERS, "smart")) \
            is not None


class TestComplexitySettings:
    """Smart's settings per router complexity, field by field over the levels and the built-in table (the merge
    `resolve_complexity_settings` did for one stored level, now over three)."""

    @pytest.mark.parametrize("complexity", list(TaskComplexity))
    def test_without_levels_every_complexity_takes_its_built_in_entry(self, complexity):
        assert resolve(FLOOR, None, None).complexity_settings(complexity) == DEFAULT_COMPLEXITY_SETTINGS[complexity]

    def test_a_full_override_wins_on_every_field(self):
        own = UserBotConfig(complexity_settings_overrides={SIMPLE: ComplexitySettings(
            tier=PerformanceTier.PERFORMANCE, thinking_effort="medium", provider_override="grok")})
        got = resolve(FLOOR, None, own).complexity_settings(SIMPLE)
        assert (got.tier, got.thinking_effort, got.provider_override) == (PerformanceTier.PERFORMANCE, "medium", "grok")

    def test_a_partial_override_keeps_the_other_fields(self):
        """tier only: the built-in thinking effort ("low") survives."""
        own = UserBotConfig(complexity_settings_overrides={SIMPLE: ComplexitySettings(tier=PerformanceTier.ULTRA)})
        got = resolve(FLOOR, None, own).complexity_settings(SIMPLE)
        assert (got.tier, got.thinking_effort, got.provider_override) == (PerformanceTier.ULTRA, "low", None)

    def test_fields_of_one_complexity_come_from_different_levels(self):
        system = SystemLevel({"complexity_settings_overrides.deep_reasoning.tier": SystemEntry("ultra", "performance")})
        account = UserBotConfig(complexity_settings_overrides={DEEP: ComplexitySettings(thinking_effort="medium")})
        own = UserBotConfig(complexity_settings_overrides={DEEP: ComplexitySettings(provider_override="claude")})
        got = resolve(FLOOR, account, own, system).complexity_settings(DEEP)
        assert (got.tier, got.thinking_effort, got.provider_override) == (PerformanceTier.ULTRA, "medium", "claude")

    def test_an_override_of_another_complexity_does_not_leak(self):
        own = UserBotConfig(complexity_settings_overrides={DEEP: ComplexitySettings(
            tier=PerformanceTier.ULTRA, provider_override="grok")})
        got = resolve(FLOOR, None, own).complexity_settings(SIMPLE)
        assert got.tier is PerformanceTier.BALANCED and got.provider_override is None

    def test_resolving_does_not_mutate_the_built_in_table(self):
        own = UserBotConfig(complexity_settings_overrides={SMALL: ComplexitySettings(tier=PerformanceTier.ULTRA)})
        resolve(FLOOR, None, own).complexity_settings(SMALL)
        assert DEFAULT_COMPLEXITY_SETTINGS[SMALL].tier is PerformanceTier.ECO

    def test_a_complexity_absent_from_the_built_in_table_resolves_to_none(self, monkeypatch):
        monkeypatch.setattr(complexity_settings, "DEFAULT_COMPLEXITY_SETTINGS", {})
        assert resolve(FLOOR, None, None).complexity_settings(SMALL) is None

    def test_a_level_written_field_by_field_keeps_the_entry_sparse(self):
        """The area writes one field of an entry; the others stay unset at that level."""
        one = with_level_value(None, COMPLEXITY_THINKING, DEEP.value, "medium")
        entry = one.complexity_settings_overrides[DEEP.value]
        assert (entry.tier, entry.thinking_effort, entry.provider_override) == (None, "medium", None)
        both = with_level_value(one, COMPLEXITY_TIER, DEEP.value, "eco")
        assert both.complexity_settings_overrides[DEEP.value].thinking_effort == "medium"
        cleared = with_level_value(both, COMPLEXITY_THINKING, DEEP.value, None)
        got = resolve(FLOOR, None, cleared).complexity_settings(DEEP)
        assert (got.tier, got.thinking_effort) == (PerformanceTier.ECO, "high")


# ------------------------------------------------------------------------------------------- voice and limits (S5)

from src.domain.account_level import AccountLevel, account_level  # noqa: E402
from src.domain.billing import BillingAccount  # noqa: E402
from src.domain.fact_domains import voice_open_default  # noqa: E402
from src.domain.setting_registry import VOICE_AND_LIMITS  # noqa: E402

# Per key: a value per level (a stored voice provider is honoured as stored; the factory falls back on a name no
# profile has) and how the accessor reads the resolved value.
VOICE_VALUES = {
    "voice_provider": ({"system": "s-name", "account": "a-name", "user": "u-name"}, lambda e: e.voice_provider),
    "voice_fact_domains": ({"system": ["work"], "account": ["food"], "user": ["sport"]},
                           lambda e: list(e.voice_domain_keys()[0])),
    "max_video_duration_s": ({"system": 11, "account": 22, "user": 33}, lambda e: e.max_video_duration_s),
    "daily_cost_limit": ({"system": 1.5, "account": 2.5, "user": 3.5}, lambda e: e.daily_cost_limit),
}


def voice_levels(key: str, values: dict, which) -> tuple:
    system = SystemLevel({key: SystemEntry(values["system"], None)} if "system" in which else {})
    account = (AccountLevel if key == "daily_cost_limit" else UserBotConfig)(
        **({key: values["account"]} if "account" in which else {}))
    user = UserBotConfig(**({key: values["user"]} if "user" in which and key != "daily_cost_limit" else {}))
    return system, account, user


class TestVoiceAndLimits:

    @pytest.mark.parametrize("decl", VOICE_AND_LIMITS, ids=lambda d: d.key)
    @pytest.mark.parametrize("which", COMBINATIONS, ids=lambda c: "+".join(c) or "none")
    def test_the_most_specific_accepting_level_wins_and_the_accessor_reads_it(self, decl, which):
        values, read = VOICE_VALUES[decl.key]
        system, account, user = voice_levels(decl.key, values, which)
        effective = resolve(SYSTEM, account, user, system)
        got = effective.get(SettingRef(decl.key))
        accepted = [n for n in ("user", "account", "system") if n in which and Level(n) in decl.levels]
        expected = values[accepted[0]] if accepted else decl.built_in
        assert (got.value, got.source) == (expected, Source(accepted[0]) if accepted else Source.BUILT_IN)
        assert read(effective) == read(EffectiveConfig({SettingRef(decl.key): got}))

    def test_without_levels_the_built_ins_apply(self):
        effective = EffectiveConfig({})
        assert (effective.voice_provider, effective.max_video_duration_s, effective.daily_cost_limit) == ("xai", 10, 5.0)
        assert effective.voice_domain_keys()[0] == voice_open_default()
        resolved_ = resolve(SYSTEM, None, None)
        assert resolved_.voice_domain_keys() == effective.voice_domain_keys()

    @pytest.mark.parametrize("key, bad", [("max_video_duration_s", 0), ("max_video_duration_s", -5),
                                          ("daily_cost_limit", 0.0), ("daily_cost_limit", -1.0),
                                          ("daily_cost_limit", float("nan")), ("daily_cost_limit", float("inf")),
                                          ("voice_fact_domains", "work"), ("voice_fact_domains", [1])])
    def test_a_stored_value_the_registry_does_not_honour_inherits(self, key, bad):
        system = SystemLevel({key: SystemEntry(bad, None)})
        got = resolve(SYSTEM, None, None, system).get(SettingRef(key))
        assert got.source is Source.BUILT_IN

    def test_a_list_built_in_is_a_fresh_list_so_a_stored_override_shows_no_drift(self):
        decl = declaration("voice_fact_domains")
        first = SYSTEM.value(decl)
        first.append("work")
        assert SYSTEM.value(decl) == list(voice_open_default())
        over = SystemLevel({"voice_fact_domains": SystemEntry(["work"], list(voice_open_default()))})
        assert drift(decl, None, over, SYSTEM) is None

    def test_the_account_level_carries_the_account_entitys_threshold(self):
        assert account_level(None) is None
        defaults = UserBotConfig(max_video_duration_s=7)
        assert account_level(BillingAccount(account_defaults=defaults)) is defaults
        assert account_level(BillingAccount()) is None
        level = account_level(BillingAccount(account_defaults=defaults, daily_cost_limit=4.0))
        assert (level.daily_cost_limit, level.max_video_duration_s) == (4.0, 7)
        alone = account_level(BillingAccount(daily_cost_limit=4.0))
        assert resolve(SYSTEM, alone, None).daily_cost_limit == 4.0
        assert resolve(SYSTEM, alone, UserBotConfig()).get(SettingRef("max_video_duration_s")).source is Source.BUILT_IN


# ------------------------------------------------------------------------------------------------ the ranking's depth
# (MEMORY_SEARCH_RANKING_RFC §3.4) memory_search_subject_confidence: every level, 50..100, built-in 80.

DEPTHS = {"system": 60, "account": 70, "user": 90}


@pytest.mark.parametrize("which", COMBINATIONS, ids=lambda c: "+".join(c) or "none")
def test_the_subject_confidence_follows_user_then_account_then_system_then_the_built_in(which):
    system, account, user = count_levels("memory_search_subject_confidence", {name: DEPTHS[name] for name in which})
    effective = resolve(SYSTEM, account, user, system)
    got = effective.get(SettingRef("memory_search_subject_confidence"))
    named = [name for name in ("user", "account", "system") if name in which]
    expected = (DEPTHS[named[0]], Source(named[0])) if named else (80, Source.BUILT_IN)
    assert (got.value, got.source) == expected
    assert effective.memory_search_subject_confidence == expected[0]


@pytest.mark.parametrize("bad", [49, 101, 0])
def test_a_stored_depth_outside_50_to_100_is_skipped_and_the_key_inherits(bad):
    system, account, user = count_levels("memory_search_subject_confidence", {"system": 60, "account": bad, "user": bad})
    assert resolve(SYSTEM, account, user, system).memory_search_subject_confidence == 60
    system, account, user = count_levels("memory_search_subject_confidence", {"system": bad, "account": bad})
    assert resolve(SYSTEM, account, user, system).memory_search_subject_confidence == 80


def test_a_configuration_without_the_key_reads_the_built_in_depth():
    assert EffectiveConfig({}).memory_search_subject_confidence == 80
