"""The override rule for configuration (CONFIG_OVERRIDE_HIERARCHY_RFC §2, §4.4): per registry key
(`setting_registry.REGISTRY`) the effective value is taken from the most specific level that sets it — USER, else
ACCOUNT, else the stored SYSTEM level, else the built-in default in code — and carries the level it came from.

- The **built-in** (`BuiltInConfig`) is no level anyone edits: the code's defaults, built in composition from the code
  that owns them (the agent declarations for intent availability). A family's members are its built-in keys, so a member
  no built-in declares is not a setting and is ignored at every level.
- The **stored SYSTEM level** (`SystemLevel`) records per key its value and the built-in it was set over (`set_over`),
  so `drift` can tell when the code's default moved under an override (§4.6).
- ACCOUNT and USER are `UserBotConfig`s (`BillingAccount.account_defaults`, `UserProfile.config`), sparse: a value of
  None (or a missing family member) is not set and inherits.
- A stored value the declaration does not honour (`SettingDeclaration.honours`: an integer below its minimum) is
  invalid input and is skipped at every level, so the key inherits.

Resolution takes no lock: the levels are read separately, and a write between the reads is seen on the next resolve.
This module is the resolver's vocabulary: its value objects live together on purpose.
"""
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Tuple

from . import complexity_settings as _complexity
from .account_level import AccountLevel
from .complexity_settings import ComplexitySettings
from .model_settings import CodePin, as_name, as_tier, default_tier
from .provider_catalogue import ProviderCatalogue
from .setting_registry import (
    AGENT_PROVIDERS, AGENT_THINKING, AGENT_TIERS, BIOGRAPHICAL_CACHE_LIMIT, CHAT_HISTORY_WINDOW, COMPLEXITY_PROVIDER,
    COMPLEXITY_THINKING, COMPLEXITY_TIER, CONSOLIDATION_BATCH_SIZE, CONSOLIDATION_THRESHOLD, DAILY_COST_LIMIT, EXTERNAL_TASKS_ENABLED,
    FACT_LIFECYCLE_ENABLED, FACT_REVIEW_INTERVAL_DAYS, HISTORY_RECENT_FULL_TURNS, INTENT_ACCESS, MAX_VIDEO_DURATION_S,
    MEMORY_SEARCH_SUBJECT_CONFIDENCE, MODEL_PINS,
    PRINCIPLES_CACHE_LIMIT, REGISTRY, SEMANTIC_SEARCH_LIMIT, VOICE_FACT_DOMAINS, VOICE_PROVIDER, Level,
    SettingDeclaration, SettingKind, SettingRef, Source,
)
from .task_complexity import TaskComplexity
from .user import _DEFAULT_AGENT_TIERS, PerformanceTier, UserBotConfig, voice_domain_keys


def _no_members() -> Any:
    return field(default_factory=dict)


@dataclass(frozen=True)
class BuiltInConfig:
    """The built-in floor: per FAMILY (by its key), its members and their defaults: the gated intents and their default
    availability, and the models group (`model_settings`). A SCALAR's built-in is on its declaration unless `scalars`
    replaces it by key for this process (the consolidation threshold and batch size, which differ per environment:
    composition passes the global consolidation settings in, the domain reads no environment). The model families
    default to no members (a floor built for the gated intents only resolves no model setting, and the accessors then
    read the domain's built-ins); composition passes them (`model_built_ins`: the strategy's providers, the default
    tiers, which agents read thinking and pins, the catalogue). `catalogue` carries the allowed providers per agent and
    the models per provider (empty: nothing is restricted); `code_pins` the models the code pins per agent (shown,
    applied by the agent's wiring)."""
    intent_access: Mapping[str, bool]
    scalars: Mapping[str, Any] = field(default_factory=dict)
    agent_tiers: Mapping[str, str] = _no_members()
    agent_providers: Mapping[str, Optional[str]] = _no_members()
    agent_thinking: Mapping[str, Optional[str]] = _no_members()
    model_overrides: Mapping[str, Optional[str]] = _no_members()
    complexity_tier: Mapping[str, Optional[str]] = _no_members()
    complexity_thinking: Mapping[str, Optional[str]] = _no_members()
    complexity_provider: Mapping[str, Optional[str]] = _no_members()
    inbox_schedule: Mapping[str, str] = _no_members()           # the owner inbox's per-type built-ins (the registered
    inbox_run_times: Mapping[str, Any] = _no_members()          # types' policies, `owner_inbox_settings.inbox_built_ins`)
    inbox_interval_days: Mapping[str, Optional[int]] = _no_members()
    inbox_to_cabinet_days: Mapping[str, int] = _no_members()
    inbox_expire_days: Mapping[str, int] = _no_members()
    catalogue: ProviderCatalogue = field(default_factory=ProviderCatalogue)
    code_pins: Mapping[str, CodePin] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("intent_access", "scalars", "agent_tiers", "agent_providers", "agent_thinking", "model_overrides",
                     "complexity_tier", "complexity_thinking", "complexity_provider", "inbox_schedule", "inbox_run_times",
                     "inbox_interval_days", "inbox_to_cabinet_days", "inbox_expire_days", "code_pins"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))

    def family(self, key: str) -> Mapping[str, Any]:
        """A FAMILY's members and their built-ins, by the declaration's key."""
        members: Mapping[str, Any] = getattr(self, key)
        return members

    def members(self, decl: SettingDeclaration) -> List[Optional[str]]:
        """The members a declaration resolves: a FAMILY's built-in keys, sorted; [None] for a SCALAR."""
        if decl.kind is not SettingKind.FAMILY:
            return [None]
        return [member for member in sorted(self.family(decl.key))]

    def value(self, decl: SettingDeclaration, member: Optional[str] = None) -> Any:
        """The built-in of one setting. A list's is a new list (the form a level stores it in), so it compares equal
        to the same list read from a document."""
        if decl.kind is SettingKind.FAMILY:
            return self.family(decl.key).get(member or "")
        if decl.kind is not SettingKind.SCALAR:
            return None
        value = self.scalars.get(decl.key, decl.built_in)
        return list(value) if decl.value_type is list and value is not None else value

    def allowed(self, decl: SettingDeclaration, member: Optional[str]) -> Optional[Tuple[str, ...]]:
        """A member's own allowed values (besides the declaration's), None when it has none: an agent's provider from
        its allowed providers, Smart's complexity provider from Smart's. A model pin's depend on the resolved provider
        (`EffectiveConfig.allowed_pins`)."""
        if decl.key == AGENT_PROVIDERS.key:
            return self.catalogue.allowed_providers.get(member or "")
        if decl.key == COMPLEXITY_PROVIDER.key:
            return self.catalogue.allowed_providers.get("smart")
        return None


@dataclass(frozen=True)
class SystemEntry:
    """One stored SYSTEM override: its value and the built-in value it was recorded over."""
    value: Any
    set_over: Any


@dataclass(frozen=True)
class SystemLevel:
    """The stored SYSTEM level: entries by the declaration's path (`field` or `field.<member>`)."""
    entries: Mapping[str, SystemEntry] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "entries", MappingProxyType(dict(self.entries)))

    def value(self, path: str) -> Any:
        entry = self.entries.get(path)
        return None if entry is None else entry.value

    def with_entry(self, path: str, entry: Optional[SystemEntry]) -> "SystemLevel":
        entries = dict(self.entries)
        if entry is None:
            entries.pop(path, None)
        else:
            entries[path] = entry
        return SystemLevel(entries)


@dataclass(frozen=True)
class ResolvedValue:
    value: Any
    source: Source


@dataclass(frozen=True)
class Drift:
    """The built-in recorded with a SYSTEM override differs from the current one."""
    recorded: Any
    current: Any


@dataclass(frozen=True)
class EffectiveConfig:
    """The resolved configuration of one user: every inherited registry key, its value and its source.
    `stored_default_tier`: the `UserBotConfig.default_tier` the user's level stores (else the account's), the tier of
    an agent type with no built-in tier that no level sets (`agent_tier`; the getter's fallback before the registry,
    kept so the move changes no user's tier)."""
    values: Mapping[SettingRef, ResolvedValue]
    stored_default_tier: Optional[PerformanceTier] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "values", MappingProxyType(dict(self.values)))

    def get(self, ref: SettingRef) -> Optional[ResolvedValue]:
        return self.values.get(ref)

    @property
    def intent_access(self) -> Mapping[str, bool]:
        """Every gated intent and its resolved availability."""
        return MappingProxyType({ref.member: v.value for ref, v in self.values.items()
                                 if ref.key == INTENT_ACCESS.key and ref.member is not None})

    def is_intent_available(self, intent: str) -> bool:
        """An intent the built-in does not gate is always available."""
        resolved = self.values.get(SettingRef(INTENT_ACCESS.key, intent))
        return True if resolved is None else bool(resolved.value)

    @property
    def external_tasks_enabled(self) -> bool:
        """Whether the external task queue is on for the user (EXTERNAL_TASK_QUEUE_RFC §5.10)."""
        resolved = self.values.get(SettingRef(EXTERNAL_TASKS_ENABLED.key))
        return bool(EXTERNAL_TASKS_ENABLED.built_in if resolved is None else resolved.value)

    # Memory and context. A key missing from `values` (a configuration resolved without the registry's keys) reads the
    # declaration's own built-in.

    def _count(self, decl: SettingDeclaration) -> int:
        resolved = self.values.get(SettingRef(decl.key))
        return int(decl.built_in if resolved is None else resolved.value)

    @property
    def semantic_search_limit(self) -> int:
        """The cap of the search enrichment and of the router's prefetch."""
        return self._count(SEMANTIC_SEARCH_LIMIT)

    @property
    def memory_search_subject_confidence(self) -> int:
        """The memory search ranking's depth: how sure, in percent, the ranker must be that a fact is on the subject
        before a ranked search keeps it (50..100)."""
        return self._count(MEMORY_SEARCH_SUBJECT_CONFIDENCE)

    @property
    def biographical_cache_limit(self) -> int:
        """Facts the account's biographical cache holds (ACCOUNT-level: the user's level is not read)."""
        return self._count(BIOGRAPHICAL_CACHE_LIMIT)

    @property
    def principles_cache_limit(self) -> int:
        """Principles the account's biographical cache holds (ACCOUNT-level)."""
        return self._count(PRINCIPLES_CACHE_LIMIT)

    @property
    def history_recent_full_turns(self) -> int:
        """Recent model turns loaded with their full text; older ones with their summary."""
        return self._count(HISTORY_RECENT_FULL_TURNS)

    @property
    def consolidation_threshold(self) -> int:
        return self._count(CONSOLIDATION_THRESHOLD)

    @property
    def consolidation_batch_size(self) -> int:
        return self._count(CONSOLIDATION_BATCH_SIZE)

    @property
    def chat_history_window(self) -> Optional[int]:
        """How many of the session's latest messages Smart and Quick send; None = the whole session (SYSTEM-only)."""
        value = self._scalar(CHAT_HISTORY_WINDOW)
        return None if value is None else int(value)

    @property
    def fact_review_interval_days(self) -> int:
        """Owner-local days between memory reviews."""
        return self._count(FACT_REVIEW_INTERVAL_DAYS)

    @property
    def fact_lifecycle_enabled(self) -> bool:
        """Whether the daily fact lifecycle sweep visits the account (False = it changes none of its facts)."""
        resolved = self.values.get(SettingRef(FACT_LIFECYCLE_ENABLED.key))
        return bool(FACT_LIFECYCLE_ENABLED.built_in if resolved is None else resolved.value)

    # -- the models group (reading rules: domain/model_settings.py) ----------------------------------------------

    def _value(self, decl: SettingDeclaration, member: str) -> Any:
        resolved = self.values.get(SettingRef(decl.key, member))
        return None if resolved is None else resolved.value

    def agent_tier(self, agent_type: str) -> PerformanceTier:
        """The tier the agent runs at: the value a level sets, else the built-in `_DEFAULT_AGENT_TIERS` entry, else
        (an agent type with none) the stored `default_tier`, else ECO."""
        fallback = (_DEFAULT_AGENT_TIERS[agent_type] if agent_type in _DEFAULT_AGENT_TIERS
                    else self.stored_default_tier or default_tier(agent_type))
        resolved = self.values.get(SettingRef(AGENT_TIERS.key, agent_type))
        if resolved is None or resolved.source is Source.BUILT_IN or resolved.value is None:
            return fallback
        return as_tier(resolved.value, fallback)

    def agent_provider(self, agent_type: str) -> Optional[str]:
        """The provider the levels or the strategy name for the agent, lowercased; None = the strategy's default."""
        name = as_name(self._value(AGENT_PROVIDERS, agent_type))
        return name.lower() if name else None

    def agent_thinking(self, agent_type: str) -> Optional[str]:
        """The agent's thinking effort as stored (an empty string too: the agents tell it from None); None = its own
        default."""
        value = self._value(AGENT_THINKING, agent_type)
        return None if value is None else str(value)

    def model_pin(self, agent_type: str) -> Optional[str]:
        """The model pinned for the agent at a level, as stored; None (or empty) = its provider's model for its tier
        (or a code pin)."""
        value = self._value(MODEL_PINS, agent_type)
        return str(value) if value else None

    def complexity_settings(self, complexity: TaskComplexity) -> Optional[ComplexitySettings]:
        """Smart's settings for one router complexity, field by field over the levels and the built-in table (a level
        that sets only the tier keeps the inherited thinking effort); None for a complexity with no built-in entry."""
        default = _complexity.DEFAULT_COMPLEXITY_SETTINGS.get(complexity)    # read at call time: the table's module owns it
        if default is None:
            return None
        member = complexity.value
        tier = self._value(COMPLEXITY_TIER, member)
        thinking = self._value(COMPLEXITY_THINKING, member)
        provider = self._value(COMPLEXITY_PROVIDER, member)
        fallback_tier = default.tier or PerformanceTier.ECO
        return ComplexitySettings(
            tier=fallback_tier if tier is None else as_tier(tier, fallback_tier),
            thinking_effort=default.thinking_effort if thinking is None else thinking,
            provider_override=default.provider_override if provider is None else provider)

    # -- voice and limits (S5) ------------------------------------------------------------------------------------

    def _scalar(self, decl: SettingDeclaration) -> Any:
        resolved = self.values.get(SettingRef(decl.key))
        return decl.built_in if resolved is None else resolved.value

    @property
    def voice_provider(self) -> Optional[str]:
        """The realtime provider of the user's calls as resolved (a name no profile has stays: the factory logs it and
        the call runs on the default provider, as before)."""
        value = self._scalar(VOICE_PROVIDER)
        return None if value is None else str(value)

    def voice_domain_keys(self) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
        """Lelik's call-start fact domains as registry keys, and the resolved values that map to none
        (`user.voice_domain_keys`: an old fact-domain value mapped, the old default list read as the default)."""
        return voice_domain_keys(self._scalar(VOICE_FACT_DOMAINS))

    @property
    def max_video_duration_s(self) -> int:
        """The video agent's duration hard cap, in seconds."""
        return self._count(MAX_VIDEO_DURATION_S)

    @property
    def daily_cost_limit(self) -> float:
        """The account's budget alert threshold in US dollars (ACCOUNT-level; advisory: crossing it alerts)."""
        return float(self._scalar(DAILY_COST_LIMIT))



# The resolver's entry point as its consumers take it (`ConfigurationService.effective_for`).
EffectiveFor = Callable[[str], Awaitable[EffectiveConfig]]


def level_value(config: Optional[UserBotConfig], decl: SettingDeclaration, member: Optional[str] = None) -> Any:
    """The value an ACCOUNT or USER level stores for the setting; None when it does not set it."""
    if config is None:
        return None
    stored = getattr(config, decl.field, None)
    if decl.kind is SettingKind.FAMILY:
        entry = stored.get(member) if isinstance(stored, Mapping) else None
        if decl.subfield is None or entry is None:
            return entry
        return entry.get(decl.subfield) if isinstance(entry, Mapping) else getattr(entry, decl.subfield, None)
    return stored


def with_level_value(config: Optional[UserBotConfig], decl: SettingDeclaration, member: Optional[str],
                     value: Any) -> UserBotConfig:
    """A copy of the level with the setting stored as `value` (None removes it); the level itself is untouched. A
    missing level starts empty (every inherited field's model default is "not set"); a setting of the account entity
    makes it the account's level shape (`AccountLevel`)."""
    base = config if config is not None else UserBotConfig()
    if decl.field not in type(base).model_fields:
        base = AccountLevel.model_validate(base.model_dump())
    if decl.kind is SettingKind.FAMILY:
        members: Dict[str, Any] = dict(getattr(base, decl.field) or {})
        if decl.subfield is not None:
            entry = members.get(member or "")
            fields = dict(entry) if isinstance(entry, Mapping) else (entry.model_dump() if entry is not None else {})
            fields[decl.subfield] = value
            # The one object-valued family today: Smart's per-complexity entry (`ComplexitySettings`, sparse).
            members[member or ""] = ComplexitySettings.model_validate(fields)
        elif value is None:
            members.pop(member or "", None)
        else:
            members[member or ""] = value
        return base.model_copy(update={decl.field: members})
    return base.model_copy(update={decl.field: value})


def resolve_one(decl: SettingDeclaration, member: Optional[str], built_in: BuiltInConfig,
                system: SystemLevel, account: Optional[UserBotConfig],
                user: Optional[UserBotConfig]) -> ResolvedValue:
    """One setting: the first level (USER, ACCOUNT, SYSTEM) that accepts and sets it with a value the declaration
    honours, else the built-in."""
    if Level.USER in decl.levels:
        value = level_value(user, decl, member)
        if value is not None and decl.honours(value):
            return ResolvedValue(value, Source.USER)
    if Level.ACCOUNT in decl.levels:
        value = level_value(account, decl, member)
        if value is not None and decl.honours(value):
            return ResolvedValue(value, Source.ACCOUNT)
    if Level.SYSTEM in decl.levels:
        value = system.value(decl.path(member))
        if value is not None and decl.honours(value):
            return ResolvedValue(value, Source.SYSTEM)
    return ResolvedValue(built_in.value(decl, member), Source.BUILT_IN)


def resolve(built_in: BuiltInConfig, account: Optional[UserBotConfig], user: Optional[UserBotConfig],
            system: Optional[SystemLevel] = None) -> EffectiveConfig:
    """Every inherited registry key resolved over USER → ACCOUNT → SYSTEM → built-in. A level that is None is absent."""
    level = system if system is not None else SystemLevel()
    stored_default_tier = user.default_tier if user is not None else account.default_tier if account is not None \
        else None
    return EffectiveConfig(values={
        SettingRef(decl.key, member): resolve_one(decl, member, built_in, level, account, user)
        for decl in REGISTRY if decl.inherited
        for member in built_in.members(decl)
    }, stored_default_tier=stored_default_tier)


def drift(decl: SettingDeclaration, member: Optional[str], system: SystemLevel,
          built_in: BuiltInConfig) -> Optional[Drift]:
    """The drift of a SYSTEM override: None when the level does not override the key or the built-in it was recorded
    over is still the current one."""
    entry = system.entries.get(decl.path(member))
    if entry is None:
        return None
    current = built_in.value(decl, member)
    return None if entry.set_over == current else Drift(recorded=entry.set_over, current=current)
