"""The setting registry (src/domain/setting_registry.py, CONFIG_OVERRIDE_HIERARCHY_RFC §4.2): the table's invariants over
every declaration, the proof rule's directions, and change validation. (The four-language strings of the title and hint
keys are checked with the Cabinet's string table, where they live.)"""
import pytest

from src.domain.config_resolution import BuiltInConfig
from src.domain.setting_registry import (
    AGENT_THINKING, COMPLEXITY_THINKING, INBOX_SETTINGS, MEMORY_AND_CONTEXT, REGISTRY, THINKING_EFFORTS, VOICE_AND_LIMITS,
    AppliesWhen, Effect, Invalid, Level, MemberFormat, SettingKind, Storage, ValueKind, declaration,
)
from src.composition.owner_inbox_types import OWNER_INBOX_TYPES
from src.domain.billing import BillingAccount
from src.domain.settings import DEFAULT_FACT_REVIEW_INTERVAL_DAYS, ConsolidationSettings, SearchConfig
from src.domain.user import UserBotConfig
from src.infrastructure.agent_manifest import ALL_DESCRIPTORS
from src.infrastructure.agent_registry import system_intent_defaults
from tests.support.model_settings import floor

BUILT_IN = BuiltInConfig(intent_access=system_intent_defaults(ALL_DESCRIPTORS))
# The families whose members default to "none chosen" (None): thinking effort, model pin, Smart's complexity thinking
# and provider. Every other family's built-in names a value.
UNSET_BY_DEFAULT = {"agent_thinking", "model_overrides", "complexity_thinking", "complexity_provider"}
# The scalars whose built-in is "not set" (None): the chat history window, where no count means the whole session
# (decisions/chat_history_window_whole_session.md). Every other scalar's built-in is a value of its type.
SCALARS_UNSET_BY_DEFAULT = {"chat_history_window"}


@pytest.mark.parametrize("decl", REGISTRY, ids=lambda d: d.key)
class TestEveryDeclaration:

    def test_its_storage_covers_exactly_its_levels(self, decl):
        assert decl.levels and set(decl.storage) == set(decl.levels)

    def test_its_built_in_resolves(self, decl):
        if decl.kind is SettingKind.FAMILY:
            # S4: the model families' members come from composition's floor (the strategy's providers, the default
            # tiers, the agents that read thinking and pins); a member's built-in is unset only where "none chosen"
            # is the default (no thinking effort, no pin, Smart's provider per complexity)
            members = BUILT_IN.family(decl.key) if decl.key == "intent_access" else floor().family(decl.key)
            # VOICE_NOTES_RFC §9.10: an inbox family's members are the registered item types; until the first type's
            # slice adds its entry to OWNER_INBOX_TYPES the family has none. Once one is registered, every inbox family
            # must carry it, as every other family must carry its members.
            assert members or (decl in INBOX_SETTINGS and not OWNER_INBOX_TYPES)
            for member, value in members.items():
                if value is None:
                    # §9.10: a type has an interval built-in only when its built-in schedule is `interval` (memory 1,
                    # voice none); any other unset inbox built-in, or an unset interval of an interval type, is a defect
                    assert decl.key in UNSET_BY_DEFAULT or (
                        decl.key == "inbox_interval_days" and floor().family("inbox_schedule")[member] != "interval")
                else:
                    assert type(value) is decl.value_type
                    assert decl.allowed_values is None or value in decl.allowed_values
        elif decl.kind is SettingKind.SCALAR:
            if decl.key in SCALARS_UNSET_BY_DEFAULT:
                assert decl.built_in is None and BUILT_IN.value(decl) is None
            else:
                assert type(decl.built_in) is decl.value_type
        else:
            assert decl.built_in is None and decl.member_format is not None

    def test_an_inherited_level_map_field_defaults_to_unset_in_the_level_shape(self, decl):
        if not decl.inherited:
            return
        # S5: a setting the account stores on its entity (the cost alert threshold) has the account as its level shape
        shape = BillingAccount() if Storage.ACCOUNT_ENTITY in decl.storage.values() else UserBotConfig()
        default = getattr(shape, decl.field)
        assert default in (None, {}), f"{decl.field} must default to unset, not {default!r}"

    def test_a_set_is_system_only_in_the_whitelist_store(self, decl):
        if decl.kind is SettingKind.SET:
            assert dict(decl.storage) == {Level.SYSTEM: Storage.WHITELIST}

    def test_it_names_its_strings(self, decl):
        assert decl.title_key.startswith("admin.") and decl.hint_key.startswith("admin.")
        assert decl.group.startswith("admin.group.")


def test_keys_are_unique_and_found():
    assert len({d.key for d in REGISTRY}) == len(REGISTRY)
    assert all(declaration(d.key) is d for d in REGISTRY) and declaration("no_such_key") is None


@pytest.mark.parametrize("key, old, new, required", [
    ("external_tasks_enabled", False, True, True),
    ("external_tasks_enabled", None, True, True),
    ("external_tasks_enabled", True, True, False),
    ("external_tasks_enabled", True, False, False),
    ("whitelist_emails", None, True, True),        # an add
    ("whitelist_emails", True, None, False),       # a removal
    ("intent_access", False, True, True),          # turning an intent on hands the model a specialist
    ("intent_access", None, True, True),
    ("intent_access", True, True, False),
    ("intent_access", True, False, False),
    ("intent_access", None, False, False),
])
def test_only_a_change_that_widens_access_or_sends_data_out_needs_a_proof(key, old, new, required):
    assert declaration(key).proof.required(old, new) is required


@pytest.mark.parametrize("key, level, member, value, invalid", [
    ("intent_access", Level.USER, "domain_research", False, None),
    ("intent_access", Level.SYSTEM, "domain_research", None, None),
    ("intent_access", Level.USER, None, False, Invalid.MEMBER_REQUIRED),
    ("intent_access", Level.USER, "ask_alek", False, Invalid.UNKNOWN_MEMBER),
    ("intent_access", Level.USER, "domain_research", 1, Invalid.BAD_VALUE),
    ("external_tasks_enabled", Level.ACCOUNT, None, True, None),
    ("external_tasks_enabled", Level.ACCOUNT, None, "true", Invalid.BAD_VALUE),
    ("whitelist_emails", Level.SYSTEM, "robin@example.net", True, None),
    ("whitelist_emails", Level.SYSTEM, "robin@example.net", None, None),
    ("whitelist_emails", Level.SYSTEM, "robin@example.net", False, Invalid.BAD_VALUE),
    ("whitelist_emails", Level.ACCOUNT, "robin@example.net", True, Invalid.LEVEL_NOT_ACCEPTED),
    ("whitelist_emails", Level.SYSTEM, "example.com", True, Invalid.BAD_MEMBER),
    ("whitelist_emails", Level.SYSTEM, "Robin@example.net", True, Invalid.BAD_MEMBER),
    ("whitelist_domains", Level.SYSTEM, "example.org", True, None),
    ("whitelist_domains", Level.SYSTEM, "robin@example.net", True, Invalid.BAD_MEMBER),
    ("whitelist_domains", Level.SYSTEM, "localhost", True, Invalid.BAD_MEMBER),
])
def test_validation(key, level, member, value, invalid):
    assert declaration(key).validate(level, member, value, BUILT_IN.family("intent_access")) is invalid


def test_set_members_are_normalized_and_paths_follow_the_storage():
    emails, intents = declaration("whitelist_emails"), declaration("intent_access")
    assert emails.member_format is MemberFormat.EMAIL and emails.normalize_member(" Robin@Example.net ") == "robin@example.net"
    assert [intents.stored_path(level, "domain_research") for level in Level] == [
        "intent_access.domain_research", "account_defaults.intent_access.domain_research", "config.intent_access.domain_research"]
    assert declaration("external_tasks_enabled").stored_path(Level.USER) == "config.external_tasks_enabled"


# ------------------------------------------------------------------------------------- memory and context (S3)

ACCOUNT_RESOURCE = {"biographical_cache_limit", "principles_cache_limit"}
SYSTEM_ONLY = {"consolidation_threshold", "consolidation_batch_size", "chat_history_window"}


def test_the_memory_group_declares_the_eight_settings_of_its_slice():
    assert [d.key for d in MEMORY_AND_CONTEXT] == [
        "semantic_search_limit", "biographical_cache_limit", "principles_cache_limit", "history_recent_full_turns",
        "consolidation_threshold", "consolidation_batch_size", "chat_history_window", "fact_review_interval_days"]
    assert all(d in REGISTRY and d.group == "admin.group.memory" for d in MEMORY_AND_CONTEXT)


@pytest.mark.parametrize("decl", MEMORY_AND_CONTEXT, ids=lambda d: d.key)
def test_a_memory_setting_is_an_integer_of_at_least_one_at_the_levels_of_its_resource(decl):
    assert (decl.value_kind, decl.minimum, decl.value_type) == (ValueKind.INTEGER, 1, int)
    expected = ({Level.SYSTEM, Level.ACCOUNT} if decl.key in ACCOUNT_RESOURCE else {Level.SYSTEM} if decl.key in SYSTEM_ONLY
                else set(Level))
    assert set(decl.levels) == expected


def test_the_other_kinds_carry_no_minimum_but_the_subject_confidence():
    # S5: the voice and limits group carries its own minimums, pinned by its group test below
    assert [(d.key, d.value_kind, d.minimum) for d in REGISTRY
            if d not in MEMORY_AND_CONTEXT and d not in VOICE_AND_LIMITS] == [
        ("intent_access", ValueKind.BOOLEAN, None), ("external_tasks_enabled", ValueKind.BOOLEAN, None),
        ("whitelist_emails", ValueKind.SET, None), ("whitelist_domains", ValueKind.SET, None),
        # the memory group's bounded percent, no count of S3 (MEMORY_SEARCH_RANKING_RFC §3.4); its maximum is pinned
        # by its own test below
        ("memory_search_subject_confidence", ValueKind.INTEGER, 50),
        # the memory group's on/off switch, declared beside the S3 counts
        ("fact_lifecycle_enabled", ValueKind.BOOLEAN, None),
        # S4: the models group
        ("agent_tiers", ValueKind.CHOICE, None), ("agent_providers", ValueKind.CHOICE, None),
        ("agent_thinking", ValueKind.CHOICE, None), ("model_overrides", ValueKind.CHOICE, None),
        ("complexity_tier", ValueKind.CHOICE, None), ("complexity_thinking", ValueKind.CHOICE, None),
        ("complexity_provider", ValueKind.CHOICE, None),
        # the owner inbox group (VOICE_NOTES_RFC §9.10): its day counts and digest size are bounded from below, their
        # maximums pinned by its own test below
        ("inbox_schedule", ValueKind.CHOICE, None), ("inbox_run_times", ValueKind.TIME_LIST, None),
        ("inbox_interval_days", ValueKind.INTEGER, 1), ("inbox_to_cabinet_days", ValueKind.INTEGER, 1),
        ("inbox_expire_days", ValueKind.INTEGER, 7), ("inbox_quiet_hours", ValueKind.TIME_RANGE, None),
        ("inbox_digest_max_items", ValueKind.INTEGER, 3)]


def test_the_memory_built_ins_are_the_codes_constants():
    search = SearchConfig()
    assert {d.key: BUILT_IN.value(d) for d in MEMORY_AND_CONTEXT} == {
        "semantic_search_limit": search.DEFAULT_SEMANTIC_SEARCH_LIMIT,
        "biographical_cache_limit": search.DEFAULT_BIOGRAPHICAL_CACHE_LIMIT,
        "principles_cache_limit": search.DEFAULT_PRINCIPLES_CACHE_LIMIT,
        "history_recent_full_turns": search.DEFAULT_HISTORY_RECENT_FULL_TURNS,
        "consolidation_threshold": ConsolidationSettings().threshold,
        "consolidation_batch_size": ConsolidationSettings().batch_size,
        "chat_history_window": None,                                    # no count: the whole session
        "fact_review_interval_days": DEFAULT_FACT_REVIEW_INTERVAL_DAYS,
    }


@pytest.mark.parametrize("decl", MEMORY_AND_CONTEXT, ids=lambda d: d.key)
@pytest.mark.parametrize("value, invalid", [
    (1, None), (250, None), (None, None),
    (0, Invalid.BAD_VALUE), (-3, Invalid.BAD_VALUE), (2.5, Invalid.BAD_VALUE), (3.0, Invalid.BAD_VALUE),
    (True, Invalid.BAD_VALUE), ("5", Invalid.BAD_VALUE),
])
def test_the_editor_accepts_integers_of_at_least_one_and_removal(decl, value, invalid):
    for level in decl.levels:
        assert decl.validate(level, None, value) is invalid


@pytest.mark.parametrize("key", sorted(ACCOUNT_RESOURCE))
def test_a_biography_limit_is_refused_at_the_user_level(key):
    assert declaration(key).validate(Level.USER, None, 40) is Invalid.LEVEL_NOT_ACCEPTED


def test_the_chat_history_window_is_a_system_only_count_whose_built_in_is_no_count():
    # Unset = the whole session (no cut by count); a value N = the last N messages, at least one.
    window = declaration("chat_history_window")
    assert window in MEMORY_AND_CONTEXT and window.group == "admin.group.memory"
    assert (window.value_kind, window.minimum, set(window.levels)) == (ValueKind.INTEGER, 1, {Level.SYSTEM})
    assert window.built_in is None and BUILT_IN.value(window) is None
    assert window.effects == (Effect.EVICT_AGENT_SNAPSHOT,) and window.applies_when is AppliesWhen.NEXT_AGENT_BUILD
    assert [window.validate(Level.SYSTEM, None, v) for v in (1, 40, None, 0)] == [None, None, None, Invalid.BAD_VALUE]
    assert {window.validate(level, None, 40) for level in (Level.ACCOUNT, Level.USER)} == {Invalid.LEVEL_NOT_ACCEPTED}


@pytest.mark.parametrize("key", sorted(SYSTEM_ONLY))
@pytest.mark.parametrize("level", [Level.ACCOUNT, Level.USER])
def test_a_consolidation_setting_is_refused_below_the_system_level(key, level):
    assert declaration(key).validate(level, None, 40) is Invalid.LEVEL_NOT_ACCEPTED


@pytest.mark.parametrize("stored, honoured", [(1, True), (30, True), (0, False), (-1, False), (2.0, False),
                                              (True, False), ("3", False)])
def test_only_an_integer_of_at_least_the_minimum_is_honoured(stored, honoured):
    assert declaration("semantic_search_limit").honours(stored) is honoured
    assert declaration("external_tasks_enabled").honours(stored) is True       # no minimum: every stored value


# ------------------------------------------------------------------------------------------- voice and limits (S5)

from src.domain.setting_registry import Effect  # noqa: E402

def test_the_voice_and_limits_group_declares_its_kinds_levels_and_storage():
    by_key = {d.key: d for d in REGISTRY if d.group == "admin.group.voice_limits"}
    assert {k: (d.value_kind, d.minimum, d.levels) for k, d in by_key.items()} == {
        "voice_provider": (ValueKind.CHOICE, None, frozenset(Level)),
        "voice_fact_domains": (ValueKind.CHOICES, None, frozenset(Level)),
        "max_video_duration_s": (ValueKind.INTEGER, 1, frozenset(Level)),
        "daily_cost_limit": (ValueKind.DECIMAL, 0.01, frozenset({Level.SYSTEM, Level.ACCOUNT})),
    }
    assert dict(by_key["daily_cost_limit"].storage) == {Level.SYSTEM: Storage.LEVEL_MAP,
                                                        Level.ACCOUNT: Storage.ACCOUNT_ENTITY}
    assert by_key["daily_cost_limit"].effects == () and all(
        d.effects == (Effect.EVICT_AGENT_SNAPSHOT,) for k, d in by_key.items() if k != "daily_cost_limit")


@pytest.mark.parametrize("key, stored, honoured", [
    ("voice_fact_domains", [], True), ("voice_fact_domains", ["work", "anything"], True),
    ("voice_fact_domains", ("work",), False), ("voice_fact_domains", ["work", 3], False),
    ("voice_fact_domains", "work", False),
    ("daily_cost_limit", 5, True), ("daily_cost_limit", 0.01, True), ("daily_cost_limit", 0.005, False),
    ("daily_cost_limit", 0, False), ("daily_cost_limit", float("nan"), False), ("daily_cost_limit", float("inf"), False),
    ("daily_cost_limit", True, False), ("daily_cost_limit", "5", False),
    ("max_video_duration_s", 1, True), ("max_video_duration_s", 0, False), ("max_video_duration_s", 2.0, False),
    ("voice_provider", "no-such-provider", True),
])
def test_what_a_voice_and_limits_value_honours(key, stored, honoured):
    assert declaration(key).honours(stored) is honoured


@pytest.mark.parametrize("key, level, value, invalid", [
    ("voice_provider", Level.USER, "openai", None), ("voice_provider", Level.SYSTEM, "grok", Invalid.BAD_VALUE),
    ("voice_fact_domains", Level.ACCOUNT, ["work", "food"], None), ("voice_fact_domains", Level.USER, [], None),
    ("voice_fact_domains", Level.USER, ["work", "work"], Invalid.BAD_VALUE),
    ("voice_fact_domains", Level.USER, ["agent_directives"], Invalid.BAD_VALUE),
    ("voice_fact_domains", Level.USER, ["biographical"], Invalid.BAD_VALUE),     # an old value is read, never written
    ("voice_fact_domains", Level.USER, "work", Invalid.BAD_VALUE),
    ("daily_cost_limit", Level.ACCOUNT, 7.5, None), ("daily_cost_limit", Level.ACCOUNT, 7, Invalid.BAD_VALUE),
    ("daily_cost_limit", Level.SYSTEM, 0.0, Invalid.BAD_VALUE),
    ("daily_cost_limit", Level.USER, 7.5, Invalid.LEVEL_NOT_ACCEPTED),
    ("max_video_duration_s", Level.ACCOUNT, 0, Invalid.BAD_VALUE),
])
def test_a_voice_and_limits_change_is_validated(key, level, value, invalid):
    assert declaration(key).validate(level, None, value) is invalid


def test_lelik_reads_an_old_stored_list_as_the_registry_keys_and_every_choice_is_labelled():
    from src.domain.fact_domains import voice_open_default
    decl = declaration("voice_fact_domains")
    assert decl.read(["preference", "biographical"]) == list(voice_open_default())
    assert decl.read(["medical_records", "typo"]) == ["health"]
    assert set(decl.value_labels) == set(decl.allowed_values)
    assert all(set(labels) == {"en", "uk", "fr", "es"} for labels in decl.value_labels.values())
    assert declaration("voice_provider").read("xai") == "xai"


# ------------------------------------------------------------------------------------------------ the fact lifecycle switch

def test_the_fact_lifecycle_switch_is_a_boolean_on_by_default_at_every_level_read_at_the_next_scheduled_run():
    switch = declaration("fact_lifecycle_enabled")
    assert (switch.kind, switch.value_kind, switch.value_type) == (SettingKind.SCALAR, ValueKind.BOOLEAN, bool)
    assert switch.built_in is True and BUILT_IN.value(switch) is True
    assert set(switch.levels) == set(Level) and switch.group == "admin.group.memory"
    assert (switch.effects, switch.applies_when) == ((), AppliesWhen.NEXT_SCHEDULED_RUN)
    assert switch in REGISTRY and switch not in MEMORY_AND_CONTEXT
    assert switch.stored_path(Level.ACCOUNT) == "account_defaults.fact_lifecycle_enabled"
    assert switch.stored_path(Level.USER) == "config.fact_lifecycle_enabled"
    assert [switch.validate(Level.ACCOUNT, None, value) for value in (True, False, None, "false", 0)] == [
        None, None, None, Invalid.BAD_VALUE, Invalid.BAD_VALUE]


def test_the_resolved_fact_lifecycle_switch_follows_user_then_account_then_the_built_in():
    from src.domain.config_resolution import resolve
    off, on = UserBotConfig(fact_lifecycle_enabled=False), UserBotConfig(fact_lifecycle_enabled=True)
    assert resolve(BUILT_IN, None, None).fact_lifecycle_enabled is True
    assert resolve(BUILT_IN, off, None).fact_lifecycle_enabled is False
    assert resolve(BUILT_IN, off, on).fact_lifecycle_enabled is True
    assert resolve(BUILT_IN, on, off).fact_lifecycle_enabled is False


def test_registry_accepts_max_above_xhigh():
    assert THINKING_EFFORTS[-2:] == ("xhigh", "max")
    assert "max" in AGENT_THINKING.allowed_values
    assert "max" in COMPLEXITY_THINKING.allowed_values


# ------------------------------------------------------------------------------------------------ a number's maximum
# (MEMORY_SEARCH_RANKING_RFC §3.4) The memory search ranking's depth is the registry's first bounded number.

def test_the_subject_confidence_is_a_percent_from_50_to_100_built_in_80_at_every_level_read_at_the_next_agent_build():
    depth = declaration("memory_search_subject_confidence")
    assert (depth.kind, depth.value_kind, depth.value_type) == (SettingKind.SCALAR, ValueKind.INTEGER, int)
    assert (depth.minimum, depth.maximum, depth.built_in, BUILT_IN.value(depth)) == (50, 100, 80, 80)
    assert set(depth.levels) == set(Level) and depth.group == "admin.group.memory"
    assert (depth.effects, depth.applies_when) == ((Effect.EVICT_AGENT_SNAPSHOT,), AppliesWhen.NEXT_AGENT_BUILD)
    assert depth in REGISTRY and depth not in MEMORY_AND_CONTEXT
    assert depth.stored_path(Level.USER) == "config.memory_search_subject_confidence"


@pytest.mark.parametrize("stored, honoured", [(50, True), (80, True), (100, True), (49, False), (101, False),
                                              (80.0, False), (True, False), ("80", False)])
def test_a_stored_number_outside_its_minimum_and_maximum_is_not_honoured(stored, honoured):
    assert declaration("memory_search_subject_confidence").honours(stored) is honoured


@pytest.mark.parametrize("value, invalid", [(50, None), (100, None), (None, None), (49, Invalid.BAD_VALUE),
                                            (101, Invalid.BAD_VALUE), (90.5, Invalid.BAD_VALUE)])
def test_the_editor_refuses_a_number_above_the_maximum_as_below_the_minimum(value, invalid):
    for level in Level:
        assert declaration("memory_search_subject_confidence").validate(level, None, value) is invalid


def test_a_maximum_alone_bounds_a_number_from_above_only():
    from dataclasses import replace
    capped = replace(declaration("semantic_search_limit"), minimum=None, maximum=40)
    assert [capped.honours(v) for v in (0, 40, 41)] == [True, True, False]
    assert capped.validate(Level.SYSTEM, None, 41) is Invalid.BAD_VALUE
    assert capped.validate(Level.SYSTEM, None, -5) is None


# ------------------------------------------------------------------------------------------------ the owner inbox
# (VOICE_NOTES_RFC §9.10) five per-type families and two inbox-wide scalars, SYSTEM and USER only; the two time forms
# and the opt-in strict choices are declared here.
from src.domain.setting_registry import (  # noqa: E402
    INBOX_DIGEST_MAX_ITEMS, INBOX_EXPIRE_DAYS, INBOX_GROUP, INBOX_INTERVAL_DAYS, INBOX_QUIET_HOURS, INBOX_RUN_TIMES,
    INBOX_SCHEDULE, INBOX_TO_CABINET_DAYS, VOICE_PROVIDER,
)

_SYSTEM_AND_USER = {Level.SYSTEM, Level.USER}


def test_the_inbox_group_declares_its_seven_settings_at_system_and_user_in_the_level_maps():
    assert [d.key for d in INBOX_SETTINGS] == [
        "inbox_schedule", "inbox_run_times", "inbox_interval_days", "inbox_to_cabinet_days", "inbox_expire_days",
        "inbox_quiet_hours", "inbox_digest_max_items"]
    for decl in INBOX_SETTINGS:
        assert decl in REGISTRY and decl.group == INBOX_GROUP == "admin.group.inbox"
        assert set(decl.levels) == _SYSTEM_AND_USER
        assert dict(decl.storage) == {Level.SYSTEM: Storage.LEVEL_MAP, Level.USER: Storage.LEVEL_MAP}
        assert decl.effects == () and decl.applies_when is AppliesWhen.NEXT_SCHEDULED_RUN
        assert decl.title_key == f"admin.{decl.key}.title" and decl.hint_key == f"admin.{decl.key}.hint"


def test_the_inbox_families_and_scalars_carry_their_kinds_forms_and_bounds():
    families = [INBOX_SCHEDULE, INBOX_RUN_TIMES, INBOX_INTERVAL_DAYS, INBOX_TO_CABINET_DAYS, INBOX_EXPIRE_DAYS]
    assert all(d.kind is SettingKind.FAMILY for d in families)
    assert INBOX_QUIET_HOURS.kind is INBOX_DIGEST_MAX_ITEMS.kind is SettingKind.SCALAR
    assert INBOX_SCHEDULE.allowed_values == ("immediate", "daily", "interval", "on_demand") and INBOX_SCHEDULE.strict_choices
    assert INBOX_RUN_TIMES.value_kind is ValueKind.TIME_LIST and INBOX_QUIET_HOURS.value_kind is ValueKind.TIME_RANGE
    assert [(d.minimum, d.maximum) for d in (INBOX_INTERVAL_DAYS, INBOX_TO_CABINET_DAYS, INBOX_EXPIRE_DAYS,
                                              INBOX_DIGEST_MAX_ITEMS)] == [(1, 30), (1, 30), (7, 365), (3, 10)]
    assert INBOX_QUIET_HOURS.built_in == "23:00-08:00" and INBOX_DIGEST_MAX_ITEMS.built_in == 10


def test_a_declaration_without_a_form_reads_its_kind_from_its_value_type():
    # a list or a string without a form still reads as before: the form field is the only thing that changes the kind
    assert VOICE_PROVIDER.value_kind is ValueKind.CHOICE and VOICE_PROVIDER.form is None


@pytest.mark.parametrize("decl, stored, honoured", [
    (INBOX_RUN_TIMES, ["08:30"], True), (INBOX_RUN_TIMES, ["08:30", "20:00"], True),
    (INBOX_RUN_TIMES, [], False), (INBOX_RUN_TIMES, ["8:30"], False), (INBOX_RUN_TIMES, ["08:30", "08:30"], False),
    (INBOX_RUN_TIMES, "08:30", False), (INBOX_RUN_TIMES, ["08:30", "09:00", "10:00", "11:00", "12:00"], False),
    (INBOX_QUIET_HOURS, "23:00-08:00", True), (INBOX_QUIET_HOURS, "08:00-08:00", True),
    (INBOX_QUIET_HOURS, "23:00", False), (INBOX_QUIET_HOURS, "23:00-24:00", False), (INBOX_QUIET_HOURS, 2300, False),
    (INBOX_SCHEDULE, "daily", True), (INBOX_SCHEDULE, "weekly", False), (INBOX_SCHEDULE, 3, False),
    (INBOX_EXPIRE_DAYS, 7, True), (INBOX_EXPIRE_DAYS, 6, False), (INBOX_EXPIRE_DAYS, 366, False),
    (INBOX_EXPIRE_DAYS, True, False),
    (INBOX_DIGEST_MAX_ITEMS, 3, True), (INBOX_DIGEST_MAX_ITEMS, 11, False),
])
def test_a_stored_inbox_value_outside_its_declaration_is_not_a_setting(decl, stored, honoured):
    assert decl.honours(stored) is honoured


def test_strict_choices_is_opt_in_so_a_voice_provider_no_profile_knows_is_still_honoured():
    assert VOICE_PROVIDER.allowed_values and not VOICE_PROVIDER.strict_choices
    assert VOICE_PROVIDER.honours("a-provider-no-profile-has") is True
    assert INBOX_SCHEDULE.honours("a-schedule-no-type-has") is False


@pytest.mark.parametrize("decl, member, value, invalid", [
    (INBOX_RUN_TIMES, "voice_note", ["08:30", "20:00"], None),
    (INBOX_RUN_TIMES, "voice_note", ["20:00", "08:30"], None),
    (INBOX_RUN_TIMES, "voice_note", ["25:00"], Invalid.BAD_VALUE),
    (INBOX_RUN_TIMES, "voice_note", [], Invalid.BAD_VALUE),
    (INBOX_RUN_TIMES, "voice_note", "08:30", Invalid.BAD_VALUE),
    (INBOX_RUN_TIMES, "voice_note", None, None),                    # None removes: inherit
    (INBOX_QUIET_HOURS, None, "22:00-07:30", None),
    (INBOX_QUIET_HOURS, None, "22:00", Invalid.BAD_VALUE),
    (INBOX_QUIET_HOURS, None, ["22:00", "07:30"], Invalid.BAD_VALUE),
    (INBOX_SCHEDULE, "voice_note", "weekly", Invalid.BAD_VALUE),
    (INBOX_SCHEDULE, "voice_note", "on_demand", None),
    (INBOX_EXPIRE_DAYS, "voice_note", 5, Invalid.BAD_VALUE),
])
def test_validate_checks_an_inbox_value_against_its_form(decl, member, value, invalid):
    assert decl.validate(Level.USER, member, value, family_members=["voice_note"]) is invalid


def test_the_account_level_is_not_declared_for_the_inbox():
    assert INBOX_SCHEDULE.validate(Level.ACCOUNT, "voice_note", "daily", family_members=["voice_note"]) \
        is Invalid.LEVEL_NOT_ACCEPTED
