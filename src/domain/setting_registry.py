"""The setting registry (CONFIG_OVERRIDE_HIERARCHY_RFC §4.2): one pure table declaring every setting the owner's
administration area knows. The resolver walks it (`config_resolution.resolve`), the write service validates against it
and computes its preview from it (`services/config_admin_service.py`); a key it does not declare is not a setting.

A declaration says what a setting is, never what it is worth: the built-in default of a family comes from
`BuiltInConfig` (built in composition from the code that owns it, e.g. the agent declarations for intent
availability), a scalar's from the constant next to its declaration; titles and hints are string keys of the Cabinet's
string table, rendered by the client.

Shape (what later slices add without changing it):
- **kind** — `SCALAR` (one value at `field`), `FAMILY` (one value per member at `field.<member>`, or
  `field.<member>.<subfield>` when the member's stored value is an object; the members and their built-ins are
  `BuiltInConfig.family(key)`, so a family keyed by agent type or by `TaskComplexity` is one more declaration plus one
  more `BuiltInConfig` field), `SET` (members added and removed, never inherited: the whitelist).
- **allowed values** — on the declaration when they are one closed set; per member when they are built-in data of that
  member (a provider from the agent's allowed providers, `BuiltInConfig.allowed`), or of the resolved configuration (a
  model pin from the catalogue of the agent's resolved provider, checked by the write service).
- **storage per level** — the level map (`UserProfile.config`, `BillingAccount.account_defaults`, the SYSTEM document),
  a field of the account entity itself (`ACCOUNT_ENTITY`), or the whitelist's own store.
- **value kind, minimum and maximum** — what a row edits (`ValueKind`: a boolean, an integer, a decimal amount, one
  choice, several choices, set membership) and, for a number, its lowest and highest valid value; a stored value outside
  them (or not of the declared form: not a list of names for several choices) is no setting (`honours`): the resolver
  skips it, the write service refuses it, the strip tool removes it.
- **value labels and reading** — what the choices are called in each UI language (`value_labels`, when they are data
  of another registry: the fact domains), and how the consumer reads a stored value when that differs from its stored
  form (`reads_as`: an old fact-domain value maps to the registry keys that replace it), so the area shows what applies.
- **effects**, **applies_when** and the **proof rule** (which direction of a change needs a fresh proof on the owner's
  session) are data the preview carries and the apply enforces.

This module is the registry's vocabulary: its enums and value objects live together on purpose (one public table, the
types it is written in).
"""
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
import math
from typing import Any, Callable, FrozenSet, Iterable, List, Mapping, Optional, Tuple

from .billing import DEFAULT_DAILY_COST_LIMIT
from .clock_text import format_hhmm, is_time_list, parse_time_range
from .fact_domains import FACT_DOMAINS, Domain
from .owner_inbox_policy import DEFAULT_QUIET_HOURS, InboxSchedule
from .user import DEFAULT_VOICE_FACT_DOMAINS, PerformanceTier, voice_domain_keys
from .search_moment import DEFAULT_DEPTH, DEPTH_MAX, DEPTH_MIN
from .settings import DEFAULT_FACT_REVIEW_INTERVAL_DAYS, ConsolidationSettings, SearchConfig
from .voice_provider_profile import DEFAULT_VOICE_PROVIDER, VOICE_PROVIDER_PROFILES


class Level(str, Enum):
    """An editable level, most general first."""
    SYSTEM = "system"
    ACCOUNT = "account"
    USER = "user"


class Source(str, Enum):
    """Where a resolved value came from."""
    USER = "user"
    ACCOUNT = "account"
    SYSTEM = "system"
    BUILT_IN = "built_in"


class Effect(str, Enum):
    """What a change must do to the running system beyond the write."""
    NONE = "none"
    EVICT_AGENT_SNAPSHOT = "evict_agent_snapshot"       # the affected users' agents rebuild on their next turn
    DROP_USER_PROMPTS = "drop_user_prompts"             # the affected users' assembled prompts are assembled again
    REBUILD_BIOGRAPHY = "rebuild_biography"             # the affected accounts' biographical caches are rebuilt


class AppliesWhen(str, Enum):
    """When a written change reaches its readers (RFC §4.2)."""
    IMMEDIATELY = "immediately"
    NEXT_TURN = "next_turn"
    NEXT_AGENT_BUILD = "next_agent_build"
    NEXT_CONSOLIDATION_CHECK = "next_consolidation_check"
    NEXT_SCHEDULED_RUN = "next_scheduled_run"
    NEXT_CALL = "next_call"                              # the next voice call
    NEXT_USAGE_INCREMENT = "next_usage_increment"        # the next recorded usage of the account


class ValueKind(str, Enum):
    """What a row of the area edits: the client picks its control from it."""
    BOOLEAN = "boolean"
    INTEGER = "integer"
    DECIMAL = "decimal"                  # an amount (the cost alert threshold, in US dollars)
    CHOICE = "choice"                    # one of the allowed values (a tier, a provider, a model)
    CHOICES = "choices"                  # a list of allowed values, inherited as a whole (Lelik's fact domains)
    SET = "set"                          # members added and removed
    TIME_LIST = "time_list"              # one to four owner-local `HH:MM` times (the inbox's run times)
    TIME_RANGE = "time_range"            # one owner-local `HH:MM-HH:MM` range, may cross midnight (quiet hours)


class SettingKind(str, Enum):
    SCALAR = "scalar"
    FAMILY = "family"
    SET = "set"


class Storage(str, Enum):
    """Where a level stores a setting."""
    LEVEL_MAP = "level_map"              # UserProfile.config / BillingAccount.account_defaults / the SYSTEM document
    ACCOUNT_ENTITY = "account_entity"    # a field of BillingAccount itself (ACCOUNT level only)
    WHITELIST = "whitelist"              # the access whitelist's store (SYSTEM only)


class MemberFormat(str, Enum):
    """The form of a SET member; members are stored lowercased and stripped."""
    EMAIL = "email"
    DOMAIN = "domain"


class Invalid(str, Enum):
    """Why a change is not a valid change of the registry (the write service refuses it, nothing written)."""
    UNKNOWN_KEY = "unknown_key"
    LEVEL_NOT_ACCEPTED = "level_not_accepted"
    MEMBER_REQUIRED = "member_required"
    UNKNOWN_MEMBER = "unknown_member"
    BAD_MEMBER = "bad_member"
    BAD_VALUE = "bad_value"
    DUPLICATE = "duplicate"              # the same setting twice in one change set


@dataclass(frozen=True)
class ProofRule:
    """Which direction of a change needs a fresh proof on the owner's session (RFC §4.5a, §4.8): a change whose value
    at the target becomes `turned_to` from anything else. For a SET the value is membership, so `turned_to=True` is an
    add. `None` = no change of this setting needs a proof."""
    turned_to: Optional[Any] = None

    def required(self, old: Any, new: Any) -> bool:
        return self.turned_to is not None and new == self.turned_to and old != self.turned_to


@dataclass(frozen=True)
class SettingRef:
    """One setting address: a key, and for a FAMILY or a SET the member."""
    key: str
    member: Optional[str] = None

    @property
    def token(self) -> str:
        """A stable string form (`key` or `key:member`), the key of a preview's expected values."""
        return self.key if self.member is None else f"{self.key}:{self.member}"


@dataclass(frozen=True)
class SettingDeclaration:
    key: str
    kind: SettingKind
    field: str                                  # the field name in the level shape (UserBotConfig / the SYSTEM doc)
    value_type: type                            # of a value; of a member for a SET
    group: str                                  # the UI group's string key
    title_key: str
    hint_key: str
    levels: FrozenSet[Level]
    storage: Mapping[Level, Storage]
    effects: Tuple[Effect, ...]                 # run in order after a write; () = none
    applies_when: AppliesWhen
    built_in: Any = None                        # SCALAR: the code's default (BuiltInConfig may replace it per process);
                                                # a FAMILY's come from BuiltInConfig.family(field)
    allowed_values: Optional[Tuple[Any, ...]] = None
    member_format: Optional[MemberFormat] = None    # SET only
    proof: ProofRule = ProofRule()
    minimum: Optional[float] = None             # a number's lowest valid value
    maximum: Optional[float] = None             # a number's highest valid value
    subfield: Optional[str] = None              # FAMILY only: the field of the member's stored object
    value_labels: Optional[Mapping[str, Mapping[str, str]]] = None   # value -> UI language -> label
    reads_as: Optional[Callable[[Any], Any]] = None    # a stored value as its consumer reads it (None: as stored)
    form: Optional[ValueKind] = None            # TIME_LIST or TIME_RANGE only: the value's form, which `value_type` alone
                                                # cannot tell (a list of times is no list of choices)
    strict_choices: bool = False                # `honours` also refuses a stored value outside `allowed_values`

    @property
    def value_kind(self) -> ValueKind:
        if self.form is not None:
            return self.form
        if self.kind is SettingKind.SET:
            return ValueKind.SET
        if self.value_type is str:
            return ValueKind.CHOICE
        if self.value_type is list:
            return ValueKind.CHOICES
        if self.value_type is float:
            return ValueKind.DECIMAL
        return ValueKind.BOOLEAN if self.value_type is bool else ValueKind.INTEGER

    def honours(self, stored: Any) -> bool:
        """Whether a stored (not None) value is a setting the resolver takes. A list of choices must be a list of
        names; a number below the minimum or above the maximum, not an integer where one is declared, or not a finite
        number where an amount is, is invalid input: it is skipped and the key inherits (the strip tool removes it).
        Without a minimum and a maximum every other stored value is taken. A time list or range must be of its form; a
        declaration with `strict_choices` also refuses a value outside its allowed values (the others keep a stored name
        no list has, e.g. a voice provider no profile knows)."""
        if self.form is not None:
            return self._form_ok(stored)
        if self.strict_choices and self.allowed_values is not None and stored not in self.allowed_values:
            return False
        if self.value_type is list:
            return isinstance(stored, list) and all(isinstance(value, str) for value in stored)
        if self.minimum is None and self.maximum is None:
            return True
        if self.value_type is float:
            number = type(stored) in (int, float) and math.isfinite(stored)
        else:
            number = type(stored) is int
        return (number and (self.minimum is None or stored >= self.minimum)
                and (self.maximum is None or stored <= self.maximum))

    def _form_ok(self, value: Any) -> bool:
        if self.form is ValueKind.TIME_LIST:
            return is_time_list(value)
        return parse_time_range(value) is not None

    def read(self, stored: Any) -> Any:
        """A resolved value as its consumer reads it (`reads_as`), else as it is."""
        return stored if self.reads_as is None else self.reads_as(stored)

    @property
    def inherited(self) -> bool:
        """Resolved per user over the levels (a SET is one global value, never resolved)."""
        return self.kind is not SettingKind.SET

    def path(self, member: Optional[str] = None) -> str:
        """The path inside a level's shape: `field`, or `field.<member>` (`field.<member>.<subfield>`) for a FAMILY."""
        if self.kind is not SettingKind.FAMILY:
            return self.field
        return f"{self.field}.{member}" if self.subfield is None else f"{self.field}.{member}.{self.subfield}"

    def stored_path(self, level: Level, member: Optional[str] = None) -> str:
        """The dotted path a write at `level` uses on that level's document."""
        storage = self.storage[level]
        if storage is Storage.LEVEL_MAP and level is Level.USER:
            return f"config.{self.path(member)}"
        if storage is Storage.LEVEL_MAP and level is Level.ACCOUNT:
            return f"account_defaults.{self.path(member)}"
        return self.path(member)

    @staticmethod
    def normalize_member(member: str) -> str:
        return member.strip().lower()

    def validate(self, level: Level, member: Optional[str], value: Any,
                 family_members: Iterable[str] = (), allowed: Optional[Iterable[Any]] = None) -> Optional[Invalid]:
        """None when setting `value` (None = remove, inherit) at `level` is a valid change; otherwise why not. A SET
        change's value is membership: True adds the member, None removes it. `allowed`: the member's own allowed values,
        checked besides the declaration's (None = the member has none of its own)."""
        if level not in self.levels:
            return Invalid.LEVEL_NOT_ACCEPTED
        if self.kind is not SettingKind.SCALAR and not member:
            return Invalid.MEMBER_REQUIRED
        if self.kind is SettingKind.FAMILY and member not in set(family_members):
            return Invalid.UNKNOWN_MEMBER
        if self.kind is SettingKind.SET:
            if member is None or not _member_ok(self.member_format, member):
                return Invalid.BAD_MEMBER
            return None if value is True or value is None else Invalid.BAD_VALUE
        if value is None:
            return None
        if self.form is not None:
            return None if self._form_ok(value) else Invalid.BAD_VALUE
        if self.value_type is list:
            return _choices_invalid(value, self.allowed_values)
        if type(value) is not self.value_type:
            return Invalid.BAD_VALUE
        if self.allowed_values is not None and value not in self.allowed_values:
            return Invalid.BAD_VALUE
        if (self.minimum is not None or self.maximum is not None) and not self.honours(value):
            return Invalid.BAD_VALUE
        if allowed is not None and value not in set(allowed):
            return Invalid.BAD_VALUE
        return None


def _choices_invalid(value: Any, allowed: Optional[Tuple[Any, ...]]) -> Optional[Invalid]:
    """A list of choices: names, none twice, each allowed (an empty list is a value: no choice)."""
    if not isinstance(value, list) or not all(type(v) is str for v in value) or len(set(value)) != len(value):
        return Invalid.BAD_VALUE
    if allowed is not None and any(v not in allowed for v in value):
        return Invalid.BAD_VALUE
    return None


def _member_ok(member_format: Optional[MemberFormat], member: str) -> bool:
    if member != SettingDeclaration.normalize_member(member) or not member or any(c.isspace() for c in member) \
            or ":" in member:
        return False
    if member_format is MemberFormat.EMAIL:
        local, at, domain = member.partition("@")
        return bool(local) and bool(at) and "@" not in domain and "." in domain.strip(".")
    if member_format is MemberFormat.DOMAIN:
        return "@" not in member and "." in member.strip(".")
    return True


_ALL_LEVELS = frozenset(Level)
_IN_LEVEL_MAPS = MappingProxyType({level: Storage.LEVEL_MAP for level in Level})

# The external task queue is off unless the operator turns it on (EXTERNAL_TASK_QUEUE_RFC D12).
EXTERNAL_TASKS_BUILT_IN = False

INTENT_ACCESS = SettingDeclaration(
    key="intent_access", kind=SettingKind.FAMILY, field="intent_access", value_type=bool,
    group="admin.group.access", title_key="admin.intent_access.title", hint_key="admin.intent_access.hint",
    levels=_ALL_LEVELS, storage=_IN_LEVEL_MAPS,
    # The gate asks a fresh effective_for on every delegation, and the declaration filter is built per turn.
    effects=(), applies_when=AppliesWhen.NEXT_TURN,
    # Turning an intent on hands the model a specialist (mail, drive, tasks) that was off for the user.
    proof=ProofRule(turned_to=True))

EXTERNAL_TASKS_ENABLED = SettingDeclaration(
    key="external_tasks_enabled", kind=SettingKind.SCALAR, field="external_tasks_enabled", value_type=bool,
    group="admin.group.access", title_key="admin.external_tasks_enabled.title",
    hint_key="admin.external_tasks_enabled.hint",
    levels=_ALL_LEVELS, storage=_IN_LEVEL_MAPS, built_in=EXTERNAL_TASKS_BUILT_IN,
    # Smart offers the task specialist from its agent snapshot; the eviction makes that the next turn.
    effects=(Effect.EVICT_AGENT_SNAPSHOT,), applies_when=AppliesWhen.NEXT_TURN,
    # Turning it on starts sending a user's tasks, quotes and files to outside workers.
    proof=ProofRule(turned_to=True))

WHITELIST_EMAILS = SettingDeclaration(
    key="whitelist_emails", kind=SettingKind.SET, field="allowed_emails", value_type=str,
    group="admin.group.system_access", title_key="admin.whitelist_emails.title",
    hint_key="admin.whitelist_emails.hint",
    levels=frozenset({Level.SYSTEM}), storage=MappingProxyType({Level.SYSTEM: Storage.WHITELIST}),
    effects=(), applies_when=AppliesWhen.IMMEDIATELY, member_format=MemberFormat.EMAIL,
    # An added address admits a person who then spends the system's keys.
    proof=ProofRule(turned_to=True))

WHITELIST_DOMAINS = SettingDeclaration(
    key="whitelist_domains", kind=SettingKind.SET, field="allowed_domains", value_type=str,
    group="admin.group.system_access", title_key="admin.whitelist_domains.title",
    hint_key="admin.whitelist_domains.hint",
    levels=frozenset({Level.SYSTEM}), storage=MappingProxyType({Level.SYSTEM: Storage.WHITELIST}),
    effects=(), applies_when=AppliesWhen.IMMEDIATELY, member_format=MemberFormat.DOMAIN,
    proof=ProofRule(turned_to=True))

# ------------------------------------------------------------------------------------- memory and context (S3)

_MEMORY_GROUP = "admin.group.memory"
_SYSTEM_AND_ACCOUNT = frozenset({Level.SYSTEM, Level.ACCOUNT})


def _count(key: str, *, levels: FrozenSet[Level], built_in: Optional[int], effects: Tuple[Effect, ...],
           applies_when: AppliesWhen) -> SettingDeclaration:
    """An integer setting of the memory group, stored under its own key in the level maps; at least 1. A built-in of
    None means no count applies until a level sets one (the chat history window: the whole session)."""
    return SettingDeclaration(
        key=key, kind=SettingKind.SCALAR, field=key, value_type=int, group=_MEMORY_GROUP,
        title_key=f"admin.{key}.title", hint_key=f"admin.{key}.hint",
        levels=levels, storage=MappingProxyType({level: Storage.LEVEL_MAP for level in levels}),
        effects=effects, applies_when=applies_when, built_in=built_in, minimum=1)


_SEARCH = SearchConfig()
_CONSOLIDATION = ConsolidationSettings()

# Read once per agent build (the search enrichment cap and the router's prefetch): the eviction makes it the next turn.
SEMANTIC_SEARCH_LIMIT = _count(
    "semantic_search_limit", levels=_ALL_LEVELS, built_in=_SEARCH.DEFAULT_SEMANTIC_SEARCH_LIMIT,
    effects=(Effect.EVICT_AGENT_SNAPSHOT,), applies_when=AppliesWhen.NEXT_AGENT_BUILD)

# The biographical cache is one per account, so its limits are ACCOUNT-level (RFC §4.4). Every rebuild resolves them
# fresh, and the consolidator passes them from its agent snapshot: the cache is rebuilt, then the snapshot evicted.
BIOGRAPHICAL_CACHE_LIMIT = _count(
    "biographical_cache_limit", levels=_SYSTEM_AND_ACCOUNT, built_in=_SEARCH.DEFAULT_BIOGRAPHICAL_CACHE_LIMIT,
    effects=(Effect.REBUILD_BIOGRAPHY, Effect.EVICT_AGENT_SNAPSHOT), applies_when=AppliesWhen.NEXT_TURN)
PRINCIPLES_CACHE_LIMIT = _count(
    "principles_cache_limit", levels=_SYSTEM_AND_ACCOUNT, built_in=_SEARCH.DEFAULT_PRINCIPLES_CACHE_LIMIT,
    effects=(Effect.REBUILD_BIOGRAPHY, Effect.EVICT_AGENT_SNAPSHOT), applies_when=AppliesWhen.NEXT_TURN)

# How sure the memory search ranker must be, in percent, that a fact is on the subject the moment implies before a
# ranked search keeps it (MEMORY_SEARCH_RANKING_RFC §3.4): 50 keeps every fact more likely on the subject than not, 100
# the direct answers only. Read once per agent build by the Router and the memory search agent: the eviction makes it
# the next turn. A percent, not a count: it is no member of the counts of MEMORY_AND_CONTEXT, though in their group.
MEMORY_SEARCH_SUBJECT_CONFIDENCE = SettingDeclaration(
    key="memory_search_subject_confidence", kind=SettingKind.SCALAR, field="memory_search_subject_confidence",
    value_type=int, group=_MEMORY_GROUP, title_key="admin.memory_search_subject_confidence.title",
    hint_key="admin.memory_search_subject_confidence.hint", levels=_ALL_LEVELS, storage=_IN_LEVEL_MAPS,
    effects=(Effect.EVICT_AGENT_SNAPSHOT,), applies_when=AppliesWhen.NEXT_AGENT_BUILD, built_in=DEFAULT_DEPTH,
    minimum=DEPTH_MIN, maximum=DEPTH_MAX)

HISTORY_RECENT_FULL_TURNS = _count(
    "history_recent_full_turns", levels=_ALL_LEVELS, built_in=_SEARCH.DEFAULT_HISTORY_RECENT_FULL_TURNS,
    effects=(Effect.EVICT_AGENT_SNAPSHOT,), applies_when=AppliesWhen.NEXT_AGENT_BUILD)

# SYSTEM-only: the sliding window of every session (`FirestoreSessionStore`'s threshold resolver) and `$consolidate` read
# the resolved SYSTEM level, the one `ConfigurationService` caches per process, so a message costs no read of its own.
# The built-in differs per environment: composition passes the process's global consolidation settings in through
# BuiltInConfig.scalars; the constant here is the code's own default.
_SYSTEM_ONLY = frozenset({Level.SYSTEM})
CONSOLIDATION_THRESHOLD = _count(
    "consolidation_threshold", levels=_SYSTEM_ONLY, built_in=_CONSOLIDATION.threshold,
    effects=(), applies_when=AppliesWhen.NEXT_CONSOLIDATION_CHECK)
CONSOLIDATION_BATCH_SIZE = _count(
    "consolidation_batch_size", levels=_SYSTEM_ONLY, built_in=_CONSOLIDATION.batch_size,
    effects=(), applies_when=AppliesWhen.NEXT_CONSOLIDATION_CHECK)

# SYSTEM-only: how many of the session's latest messages Smart and Quick send with each turn. The built-in is None, no
# count: the whole session, so every message not yet handed to consolidation stays in view (the session itself is
# bounded by the consolidation threshold). A value N sends the last N. Read once per agent build from the user's resolved
# configuration (which carries the SYSTEM level), like `history_recent_full_turns`: the eviction makes it the next turn.
CHAT_HISTORY_WINDOW = _count(
    "chat_history_window", levels=_SYSTEM_ONLY, built_in=None,
    effects=(Effect.EVICT_AGENT_SNAPSHOT,), applies_when=AppliesWhen.NEXT_AGENT_BUILD)

# Read fresh by the janitor's run for the account's owner.
FACT_REVIEW_INTERVAL_DAYS = _count(
    "fact_review_interval_days", levels=_ALL_LEVELS, built_in=DEFAULT_FACT_REVIEW_INTERVAL_DAYS,
    effects=(), applies_when=AppliesWhen.NEXT_SCHEDULED_RUN)

# The daily fact lifecycle sweep (expiry, review enqueue, profiling, review questions) skips an account whose resolved
# value is False: its facts stay exactly as they are (a fixed fact base kept for search evaluation). On by default.
FACT_LIFECYCLE_ENABLED = SettingDeclaration(
    key="fact_lifecycle_enabled", kind=SettingKind.SCALAR, field="fact_lifecycle_enabled", value_type=bool,
    group=_MEMORY_GROUP, title_key="admin.fact_lifecycle_enabled.title", hint_key="admin.fact_lifecycle_enabled.hint",
    levels=_ALL_LEVELS, storage=_IN_LEVEL_MAPS, built_in=True,
    effects=(), applies_when=AppliesWhen.NEXT_SCHEDULED_RUN)

MEMORY_AND_CONTEXT: Tuple[SettingDeclaration, ...] = (
    SEMANTIC_SEARCH_LIMIT, BIOGRAPHICAL_CACHE_LIMIT, PRINCIPLES_CACHE_LIMIT, HISTORY_RECENT_FULL_TURNS,
    CONSOLIDATION_THRESHOLD, CONSOLIDATION_BATCH_SIZE, CHAT_HISTORY_WINDOW, FACT_REVIEW_INTERVAL_DAYS,
)


# ------------------------------------------------------------------------------------------------ the models group
# (CONFIG_OVERRIDE_HIERARCHY_RFC §5 S4) Per agent type: tier, provider, thinking effort, model pin; Smart per router
# complexity: tier, thinking effort, provider override. Every one is read by the agent snapshot (and by the consumers
# that build an agent per call: the drive indexer, the email classifier, the companion extractor, the reminder's SLA),
# so a change evicts the affected users' snapshots and reaches them on their next turn. The members and built-ins come
# from `BuiltInConfig` (`model_settings.model_built_ins`, fed by composition from the provider strategy and the
# adapters' tier maps); the catalogue and the allowed providers stay in code (§6.2 item 7).
MODELS_GROUP = "admin.group.models"
TIER_VALUES: Tuple[str, ...] = tuple(tier.value for tier in PerformanceTier)
# What every adapter maps to its model (UserBotConfig.agent_thinking).
THINKING_EFFORTS: Tuple[str, ...] = ("none", "low", "medium", "high", "xhigh", "max")
COMPLEXITY_FIELD = "complexity_settings_overrides"


def _model_family(key: str, *, allowed: Optional[Tuple[str, ...]] = None, field_name: Optional[str] = None,
                  subfield: Optional[str] = None) -> SettingDeclaration:
    return SettingDeclaration(
        key=key, kind=SettingKind.FAMILY, field=field_name or key, value_type=str, group=MODELS_GROUP,
        title_key=f"admin.{key}.title", hint_key=f"admin.{key}.hint", levels=_ALL_LEVELS, storage=_IN_LEVEL_MAPS,
        effects=(Effect.EVICT_AGENT_SNAPSHOT,), applies_when=AppliesWhen.NEXT_TURN, allowed_values=allowed,
        subfield=subfield)


AGENT_TIERS = _model_family("agent_tiers", allowed=TIER_VALUES)
AGENT_PROVIDERS = _model_family("agent_providers")          # allowed per agent: its strategy's allowed providers
AGENT_THINKING = _model_family("agent_thinking", allowed=THINKING_EFFORTS)
MODEL_PINS = _model_family("model_overrides")              # allowed: the catalogue of the agent's resolved provider
COMPLEXITY_TIER = _model_family("complexity_tier", allowed=TIER_VALUES, field_name=COMPLEXITY_FIELD, subfield="tier")
COMPLEXITY_THINKING = _model_family("complexity_thinking", allowed=THINKING_EFFORTS, field_name=COMPLEXITY_FIELD,
                                    subfield="thinking_effort")
COMPLEXITY_PROVIDER = _model_family("complexity_provider", field_name=COMPLEXITY_FIELD,  # allowed: Smart's providers
                                    subfield="provider_override")
MODEL_SETTINGS: Tuple[SettingDeclaration, ...] = (
    AGENT_TIERS, AGENT_PROVIDERS, AGENT_THINKING, MODEL_PINS, COMPLEXITY_TIER, COMPLEXITY_THINKING, COMPLEXITY_PROVIDER)

# ---------------------------------------------------------------------------------------- voice and limits (S5)
# Lelik's voice provider and call-start fact domains (read when the user's Lelik is built: the eviction makes it the
# next call), the video duration cap (read when the video agent is built), and the cost alert threshold, a field of the
# account entity (SYSTEM + ACCOUNT; read by the usage increment, advisory: crossing it alerts, never blocks).
VOICE_GROUP = "admin.group.voice_limits"
# The video agent's duration cap without a setting (VIDEO_GENERATION_RFC §3.11 decision #10).
DEFAULT_MAX_VIDEO_DURATION_S = 10
VOICE_PROVIDERS: Tuple[str, ...] = tuple(VOICE_PROVIDER_PROFILES)
# The registry keys a voice list may name, in the registry's order: every life area but the standing directives, which
# Lelik's call-start context never carries (decisions/lelik_warm_context.md).
VOICE_DOMAIN_CHOICES: Tuple[str, ...] = tuple(e.key for e in FACT_DOMAINS if e.key != Domain.AGENT_DIRECTIVES)


def _voice_keys(stored: Any) -> List[str]:
    """A resolved voice list as Lelik reads it: registry keys (an old value mapped, an unknown one dropped)."""
    return list(voice_domain_keys(stored)[0])


def _voice_setting(key: str, *, value_type: type, built_in: Any, applies_when: AppliesWhen,
                   levels: FrozenSet[Level] = _ALL_LEVELS, effects: Tuple[Effect, ...] = (Effect.EVICT_AGENT_SNAPSHOT,),
                   storage: Optional[Mapping[Level, Storage]] = None, **extra: Any) -> SettingDeclaration:
    return SettingDeclaration(
        key=key, kind=SettingKind.SCALAR, field=key, value_type=value_type, group=VOICE_GROUP,
        title_key=f"admin.{key}.title", hint_key=f"admin.{key}.hint", levels=levels,
        storage=storage or MappingProxyType({level: Storage.LEVEL_MAP for level in levels}), effects=effects,
        applies_when=applies_when, built_in=built_in, **extra)


# A stored name no profile has keeps today's reading: the call runs on the default provider (the factory logs it).
VOICE_PROVIDER = _voice_setting(
    "voice_provider", value_type=str, built_in=DEFAULT_VOICE_PROVIDER, applies_when=AppliesWhen.NEXT_CALL,
    allowed_values=VOICE_PROVIDERS)
VOICE_FACT_DOMAINS = _voice_setting(
    "voice_fact_domains", value_type=list, built_in=list(DEFAULT_VOICE_FACT_DOMAINS), applies_when=AppliesWhen.NEXT_CALL,
    allowed_values=VOICE_DOMAIN_CHOICES, reads_as=_voice_keys,
    value_labels=MappingProxyType({e.key: e.labels for e in FACT_DOMAINS if e.key in VOICE_DOMAIN_CHOICES}))
MAX_VIDEO_DURATION_S = _voice_setting(
    "max_video_duration_s", value_type=int, built_in=DEFAULT_MAX_VIDEO_DURATION_S, applies_when=AppliesWhen.NEXT_TURN,
    minimum=1)
# An amount in US dollars, at least one cent: a stored 0 or less is no setting (the key inherits).
DAILY_COST_LIMIT = _voice_setting(
    "daily_cost_limit", value_type=float, built_in=DEFAULT_DAILY_COST_LIMIT,
    applies_when=AppliesWhen.NEXT_USAGE_INCREMENT, levels=_SYSTEM_AND_ACCOUNT, effects=(),
    storage=MappingProxyType({Level.SYSTEM: Storage.LEVEL_MAP, Level.ACCOUNT: Storage.ACCOUNT_ENTITY}), minimum=0.01)
VOICE_AND_LIMITS: Tuple[SettingDeclaration, ...] = (VOICE_PROVIDER, VOICE_FACT_DOMAINS, MAX_VIDEO_DURATION_S,
                                                     DAILY_COST_LIMIT)

# ------------------------------------------------------------------------------------------------ the owner inbox
# (VOICE_NOTES_RFC §9.10) Five per-type families keyed by the item type's id (the members and built-ins are the
# registered types' policies, `owner_inbox_settings.inbox_built_ins`) and two inbox-wide scalars. SYSTEM and USER only.
# The tick reads them fresh, so a change applies at the next tick. What only the combination can break (expire above
# to_cabinet, interval needs interval_days) is checked after resolution by the core, not here; chat detail, the Cabinet
# gate, execution, options and purge are the type's code, never settings.
INBOX_GROUP = "admin.group.inbox"
_SYSTEM_AND_USER = frozenset({Level.SYSTEM, Level.USER})


def _inbox_setting(key: str, kind: SettingKind, *, value_type: type, **extra: Any) -> SettingDeclaration:
    return SettingDeclaration(
        key=key, kind=kind, field=key, value_type=value_type, group=INBOX_GROUP,
        title_key=f"admin.{key}.title", hint_key=f"admin.{key}.hint", levels=_SYSTEM_AND_USER,
        storage=MappingProxyType({level: Storage.LEVEL_MAP for level in _SYSTEM_AND_USER}), effects=(),
        applies_when=AppliesWhen.NEXT_SCHEDULED_RUN, **extra)


INBOX_SCHEDULE = _inbox_setting(
    "inbox_schedule", SettingKind.FAMILY, value_type=str, allowed_values=tuple(s.value for s in InboxSchedule),
    strict_choices=True)
INBOX_RUN_TIMES = _inbox_setting("inbox_run_times", SettingKind.FAMILY, value_type=list, form=ValueKind.TIME_LIST)
INBOX_INTERVAL_DAYS = _inbox_setting(
    "inbox_interval_days", SettingKind.FAMILY, value_type=int, minimum=1, maximum=30)
INBOX_TO_CABINET_DAYS = _inbox_setting(
    "inbox_to_cabinet_days", SettingKind.FAMILY, value_type=int, minimum=1, maximum=30)
INBOX_EXPIRE_DAYS = _inbox_setting("inbox_expire_days", SettingKind.FAMILY, value_type=int, minimum=7, maximum=365)
INBOX_QUIET_HOURS = _inbox_setting(
    "inbox_quiet_hours", SettingKind.SCALAR, value_type=str, form=ValueKind.TIME_RANGE,
    built_in=f"{format_hhmm(DEFAULT_QUIET_HOURS.start)}-{format_hhmm(DEFAULT_QUIET_HOURS.end)}")
INBOX_DIGEST_MAX_ITEMS = _inbox_setting(
    "inbox_digest_max_items", SettingKind.SCALAR, value_type=int, minimum=3, maximum=10, built_in=10)
INBOX_SETTINGS: Tuple[SettingDeclaration, ...] = (
    INBOX_SCHEDULE, INBOX_RUN_TIMES, INBOX_INTERVAL_DAYS, INBOX_TO_CABINET_DAYS, INBOX_EXPIRE_DAYS, INBOX_QUIET_HOURS,
    INBOX_DIGEST_MAX_ITEMS)

REGISTRY: Tuple[SettingDeclaration, ...] = (
    INTENT_ACCESS, EXTERNAL_TASKS_ENABLED, WHITELIST_EMAILS, WHITELIST_DOMAINS, *MEMORY_AND_CONTEXT, MEMORY_SEARCH_SUBJECT_CONFIDENCE, FACT_LIFECYCLE_ENABLED, *MODEL_SETTINGS,
    *VOICE_AND_LIMITS, *INBOX_SETTINGS,
)

_BY_KEY = {d.key: d for d in REGISTRY}


def declaration(key: str) -> Optional[SettingDeclaration]:
    """The declaration of `key`; None for a key that is not a setting."""
    return _BY_KEY.get(key)
