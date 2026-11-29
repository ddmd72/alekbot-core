"""The override rule (src/domain/config_resolution.py): per key the user's value, else the account's, else the SYSTEM
default; a key the SYSTEM level does not declare is not a setting."""
import itertools

import pytest

from src.domain.config_resolution import BuiltInConfig, EffectiveConfig, SystemEntry, SystemLevel, drift, resolve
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
