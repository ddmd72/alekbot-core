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
from typing import Any, Dict, List, Mapping, Optional

from .setting_registry import (
    BIOGRAPHICAL_CACHE_LIMIT, CONSOLIDATION_BATCH_SIZE, CONSOLIDATION_THRESHOLD, EXTERNAL_TASKS_ENABLED,
    FACT_REVIEW_INTERVAL_DAYS, HISTORY_RECENT_FULL_TURNS, INTENT_ACCESS, PRINCIPLES_CACHE_LIMIT, REGISTRY,
    SEMANTIC_SEARCH_LIMIT, Level, SettingDeclaration, SettingKind, SettingRef, Source,
)
from .user import UserBotConfig


@dataclass(frozen=True)
class BuiltInConfig:
    """The built-in floor: per FAMILY field, its members and their defaults (the gated intents and their default
    availability); a SCALAR's built-in is on its declaration unless `scalars` replaces it by key for this process (the
    consolidation threshold and batch size, which differ per environment: composition passes the global
    consolidation settings in, the domain reads no environment)."""
    intent_access: Mapping[str, bool]
    scalars: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "intent_access", MappingProxyType(dict(self.intent_access)))
        object.__setattr__(self, "scalars", MappingProxyType(dict(self.scalars)))

    def family(self, family_field: str) -> Mapping[str, Any]:
        members: Mapping[str, Any] = getattr(self, family_field)
        return members

    def members(self, decl: SettingDeclaration) -> List[Optional[str]]:
        """The members a declaration resolves: a FAMILY's built-in keys, sorted; [None] for a SCALAR."""
        if decl.kind is not SettingKind.FAMILY:
            return [None]
        return [member for member in sorted(self.family(decl.field))]

    def value(self, decl: SettingDeclaration, member: Optional[str] = None) -> Any:
        if decl.kind is SettingKind.FAMILY:
            return self.family(decl.field).get(member or "")
        return self.scalars.get(decl.key, decl.built_in) if decl.kind is SettingKind.SCALAR else None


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
    """The resolved configuration of one user: every inherited registry key, its value and its source."""
    values: Mapping[SettingRef, ResolvedValue]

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
    def fact_review_interval_days(self) -> int:
        """Owner-local days between memory reviews."""
        return self._count(FACT_REVIEW_INTERVAL_DAYS)


def level_value(config: Optional[UserBotConfig], decl: SettingDeclaration, member: Optional[str] = None) -> Any:
    """The value an ACCOUNT or USER level stores for the setting; None when it does not set it."""
    if config is None:
        return None
    stored = getattr(config, decl.field, None)
    if decl.kind is SettingKind.FAMILY:
        return stored.get(member) if isinstance(stored, Mapping) else None
    return stored


def with_level_value(config: Optional[UserBotConfig], decl: SettingDeclaration, member: Optional[str],
                     value: Any) -> UserBotConfig:
    """A copy of the level with the setting stored as `value` (None removes it); the level itself is untouched. A
    missing level starts empty (every inherited field's model default is "not set")."""
    base = config if config is not None else UserBotConfig()
    if decl.kind is SettingKind.FAMILY:
        members: Dict[str, Any] = dict(getattr(base, decl.field) or {})
        if value is None:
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
    return EffectiveConfig(values={
        SettingRef(decl.key, member): resolve_one(decl, member, built_in, level, account, user)
        for decl in REGISTRY if decl.inherited
        for member in built_in.members(decl)
    })


def drift(decl: SettingDeclaration, member: Optional[str], system: SystemLevel,
          built_in: BuiltInConfig) -> Optional[Drift]:
    """The drift of a SYSTEM override: None when the level does not override the key or the built-in it was recorded
    over is still the current one."""
    entry = system.entries.get(decl.path(member))
    if entry is None:
        return None
    current = built_in.value(decl, member)
    return None if entry.set_over == current else Drift(recorded=entry.set_over, current=current)
