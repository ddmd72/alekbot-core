"""The data of the owner's administration area (CONFIG_OVERRIDE_HIERARCHY_RFC §4.7, §4.8): targets, change sets, the
server-computed preview of a change set or an action, and what an apply answered. Data only: the client renders every
text from the keys and values here, in the UI language.

`preview_change` is the pure computation of one change's preview from the loaded levels; the write service
(`services/config_admin_service.py`) loads them, calls it, and enforces what it says.

This module is the area's vocabulary: its value objects live together on purpose.
"""
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Any, Collection, Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple

from .channel_link import LinkRefusal
from .config_resolution import (
    BuiltInConfig, Drift, EffectiveConfig, ResolvedValue, SystemEntry, SystemLevel, level_value, resolve_one,
    with_level_value,
)
from .model_settings import CodePin, as_name, catalogue_models, effective_provider
from .setting_registry import (
    AGENT_PROVIDERS, AGENT_THINKING, AGENT_TIERS, COMPLEXITY_PROVIDER, COMPLEXITY_THINKING, COMPLEXITY_TIER, INBOX_SETTINGS,
    MODEL_PINS, AppliesWhen, Effect, Invalid, Level, SettingDeclaration, SettingKind, SettingRef, Source, ValueKind,
)
from .task_complexity import TaskComplexity
from .user import PerformanceTier, UserBotConfig


# The user-decided settings (RFC §2 "USER only, decided by the user"): the user card shows them read-only and the area
# never writes them. Drive transcription is per connection (DriveConnection.transcribe_enabled), outside the profile.
USER_DECIDED_FIELDS: Tuple[str, ...] = (
    "timezone", "location", "preferred_language", "agent_mirror", "voice_languages", "gmail_auto_index",
    "gmail_auto_index_hour", "gmail_daily_review", "gmail_daily_review_hour", "drive_copy_deep_research",
    "deep_research_second_pass", "memory_inbox_triage_interval_days",
)
# Stored on the account but applied nowhere (RFC §6.2 item 8): shown as "stored, not applied", kept untouched.
ACCOUNT_STORED_NOT_APPLIED: Tuple[str, ...] = ("tier", "daily_token_limit", "monthly_cost_limit")


class AdminRefusal(str, Enum):
    """Why a preview or an apply did nothing."""
    NOT_OWNER = "not_owner"                     # the actor is not the system owner
    NOT_FOUND = "not_found"                     # the target user or account does not exist
    INVALID = "invalid"                         # a change is not valid for the registry (per change: `invalid`)
    MIXED_DOCUMENTS = "mixed_documents"         # one change set must write one document (the whitelist goes alone)
    STALE = "stale"                             # a stored value differs from what the preview saw: preview again
    PROOF_REQUIRED = LinkRefusal.PROOF_REQUIRED.value   # the page's existing step-up answers this value
    WRONG_TARGET = "wrong_target"               # the action does not apply to this kind of target
    OWNER_LOCK_REFUSED = "owner_lock_refused"   # the system owner cannot lock himself
    ALREADY_LOCKED = "already_locked"
    NOT_LOCKED = "not_locked"


@dataclass(frozen=True)
class AdminTarget:
    """System, one account, or one user."""
    level: Level
    id: Optional[str] = None

    @classmethod
    def system(cls) -> "AdminTarget":
        return cls(Level.SYSTEM)

    @classmethod
    def account(cls, account_id: str) -> "AdminTarget":
        return cls(Level.ACCOUNT, account_id)

    @classmethod
    def user(cls, user_id: str) -> "AdminTarget":
        return cls(Level.USER, user_id)


@dataclass(frozen=True)
class AdminActor:
    """Who applies: the signed-in user and the Cabinet session that carries the fresh proof (if any)."""
    user_id: str
    sid: str


@dataclass(frozen=True)
class SettingChange:
    """Store `value` for `ref` at the target; None removes it (the key inherits again). For a SET, True adds the
    member and None removes it."""
    ref: SettingRef
    value: Any


@dataclass(frozen=True)
class AffectedUsers:
    count: int
    user_ids: Tuple[str, ...] = ()


@dataclass(frozen=True)
class EffectPreview:
    effect: Effect
    users: int = 0
    accounts: int = 0


@dataclass(frozen=True)
class LevelMember:
    """One user as the preview sees them: their account and their own level."""
    user_id: str
    account_id: Optional[str]
    config: Optional[UserBotConfig]


@dataclass(frozen=True)
class ChangePreview:
    """One change: the stored value at the target before → after (what the apply compares and writes), the effective
    value at the target before → after with its source, who is affected, when it applies, its effects, how to revert,
    and whether it needs a fresh proof. For a SET, values are membership (True / None)."""
    ref: SettingRef
    title_key: str
    hint_key: str
    group: str
    stored_old: Any
    stored_new: Any
    old: Any
    new: Any
    source_old: Optional[Source]
    source_new: Optional[Source]
    affected: AffectedUsers
    applies_when: AppliesWhen
    effects: Tuple[EffectPreview, ...]
    revert: SettingChange
    requires_proof: bool
    invalid: Optional[Invalid] = None
    affected_accounts: FrozenSet[str] = frozenset()


@dataclass(frozen=True)
class Preview:
    """A change set on one target. `expected` (by `SettingRef.token`: the stored value each change saw, None = not
    stored) goes back with the apply, which refuses as a whole when any stored value moved since."""
    target: AdminTarget
    changes: Tuple[ChangePreview, ...]
    expected: Mapping[str, Any] = field(default_factory=dict)
    refusal: Optional[AdminRefusal] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "expected", MappingProxyType(dict(self.expected)))

    @property
    def requires_proof(self) -> bool:
        return any(c.requires_proof for c in self.changes)


class AdminAction(str, Enum):
    LOCK = "lock"                                   # a user
    UNLOCK = "unlock"                               # a user
    RESET_USER_CACHE = "reset_user_cache"           # a user: the agent snapshot and the assembled prompts
    RESET_PROMPT_CACHE = "reset_prompt_cache"       # the system (this process)
    REBUILD_BIOGRAPHY = "rebuild_biography"         # an account


ACTION_LEVEL: Mapping[AdminAction, Level] = MappingProxyType({
    AdminAction.LOCK: Level.USER,
    AdminAction.UNLOCK: Level.USER,
    AdminAction.RESET_USER_CACHE: Level.USER,
    AdminAction.RESET_PROMPT_CACHE: Level.SYSTEM,
    AdminAction.REBUILD_BIOGRAPHY: Level.ACCOUNT,
})


@dataclass(frozen=True)
class ActionPreview:
    """An action on one target: who it reaches, what it does (`effects`), and the state it expects (`expected`:
    `is_active` for lock and unlock). `has_pin` tells the unlock's confirmation whether a facts PIN counter is reset
    (the PIN and the duress code stay either way)."""
    action: AdminAction
    target: AdminTarget
    affected: AffectedUsers
    effects: Tuple[EffectPreview, ...] = ()
    expected: Mapping[str, Any] = field(default_factory=dict)
    refusal: Optional[AdminRefusal] = None
    has_pin: Optional[bool] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "expected", MappingProxyType(dict(self.expected)))


@dataclass(frozen=True)
class ApplyResult:
    applied: bool
    refusal: Optional[AdminRefusal]
    preview: Any            # the Preview or ActionPreview the apply decided on


@dataclass(frozen=True)
class SettingRow:
    """One setting as the area shows it at a target: every level's stored value (None = not set there), the effective
    value with its source, and the drift of a SYSTEM override. For a SET: `members` (system only).

    What the row edits: `value_kind` (a boolean, an integer, a decimal amount, one choice, several choices, set
    membership), for a number its `minimum` and `maximum` (the editor refuses a value outside them; None for the other
    kinds and for a bound the setting has not), and `levels`, the levels that accept the setting (most general first:
    the levels a row's hint may name). A stored value outside the bounds is shown at its level as stored and is not the
    effective value (the resolver skips it). What a choice row
    offers is in `AdminView.options`."""
    ref: SettingRef
    title_key: str
    hint_key: str
    group: str
    applies_when: AppliesWhen
    built_in: Any
    system: Any
    account: Any
    user: Any
    effective: Any
    source: Optional[Source]
    drift: Optional[Drift] = None
    members: Tuple[str, ...] = ()
    value_kind: ValueKind = ValueKind.BOOLEAN
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    levels: Tuple[Level, ...] = ()


@dataclass(frozen=True)
class RowOptions:
    """What a choice row of a scalar setting offers (the voice provider, Lelik's fact domains): its `allowed` values
    in order, their `labels` per UI language (value -> language -> label; empty: the client names them), and, for a
    setting whose consumer reads a stored value in another form (`SettingDeclaration.reads_as`: an old fact-domain value
    as the registry keys that replace it), `reads_as`: by "built_in", "system", "account", "user" and "effective", the
    value of the row there as its consumer reads it (a level that stores nothing is absent)."""
    allowed: Tuple[Any, ...] = ()
    labels: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    reads_as: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "labels", MappingProxyType({k: MappingProxyType(dict(v))
                                                             for k, v in self.labels.items()}))
        object.__setattr__(self, "reads_as", MappingProxyType(dict(self.reads_as)))


@dataclass(frozen=True)
class AgentModelRow:
    """One agent of the models table (RFC §4.9): its tier, provider, thinking effort and model pin as setting rows
    (`thinking` / `model` None: the agent's wiring reads none, so it is no setting), and what the table shows beside
    them: the providers the agent may run on, the provider it runs on (`provider`, the resolved one when allowed, else
    the strategy's default; `provider_not_allowed` when the resolved one is outside the allowed set and so skipped),
    the tier it runs at (`effective_tier`: the tier row's value, or for an agent type with no built-in tier the target's
    stored `default_tier` when no level sets one, as `EffectiveConfig.agent_tier` reads it),
    the models a pin may choose (the catalogue of that provider), the model that runs (`effective_model`: the pin, else
    a code pin on its provider, else the provider's model for the tier; None when the catalogue does not know it), a
    code pin shown as the built-in, and `pin_outside_catalogue` for a stored pin the catalogue does not hold (kept and
    applied, never dropped)."""
    agent_type: str
    tier: SettingRow
    provider: SettingRow
    thinking: Optional[SettingRow]
    model: Optional[SettingRow]
    allowed_providers: Tuple[str, ...]
    effective_tier: str
    effective_provider: Optional[str]
    provider_not_allowed: bool
    catalogue: Tuple[str, ...]
    effective_model: Optional[str]
    code_pin: Optional[CodePin]
    pin_outside_catalogue: bool


@dataclass(frozen=True)
class ComplexityRow:
    """Smart's settings for one router complexity (the second models table): tier, thinking effort, provider override."""
    complexity: str
    tier: SettingRow
    thinking: SettingRow
    provider: SettingRow


@dataclass(frozen=True)
class AdminView:
    """`rows`: every registry setting at the target except the models group, which comes as its two tables (`models`
    per agent, `complexity` per router complexity), built from the same rows. `options`: by row token, what each choice
    row of a scalar offers (`RowOptions`)."""
    target: AdminTarget
    rows: Tuple[SettingRow, ...]
    read_only: Mapping[str, Any] = field(default_factory=dict)
    refusal: Optional[AdminRefusal] = None
    models: Tuple[AgentModelRow, ...] = ()
    complexity: Tuple[ComplexityRow, ...] = ()
    options: Mapping[str, RowOptions] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "read_only", MappingProxyType(dict(self.read_only)))
        object.__setattr__(self, "options", MappingProxyType(dict(self.options)))


@dataclass(frozen=True)
class UserSummary:
    user_id: str
    display_name: str
    email: Optional[str]
    account_id: Optional[str]
    is_active: bool
    inactive_reason: Optional[str]


@dataclass(frozen=True)
class AccountSummary:
    account_id: str
    members: int
    is_active: bool


def preview_change(decl: SettingDeclaration, change: SettingChange, target: AdminTarget, built_in: BuiltInConfig,
                   system: SystemLevel, account: Optional[UserBotConfig], user: Optional[UserBotConfig],
                   population: Sequence[LevelMember], accounts: Mapping[str, Optional[UserBotConfig]]) -> ChangePreview:
    """The preview of one valid inherited change at `target`. `account` / `user` are the target's own levels (the
    user's account for a user target); `population` the users whose effective value may move (everyone for SYSTEM,
    the members for ACCOUNT, the user for USER) and `accounts` their account levels by id. Affected = the users whose
    effective value actually changes."""
    member = change.ref.member
    level = target.level
    path = decl.path(member)
    if level is Level.SYSTEM:
        stored_old = system.value(path)
        after_system = system.with_entry(
            path, None if change.value is None else SystemEntry(change.value, built_in.value(decl, member)))
        old = resolve_one(decl, member, built_in, system, None, None)
        new = resolve_one(decl, member, built_in, after_system, None, None)
    elif level is Level.ACCOUNT:
        stored_old = level_value(account, decl, member)
        after_system = system
        after_account = with_level_value(account, decl, member, change.value)
        old = resolve_one(decl, member, built_in, system, account, None)
        new = resolve_one(decl, member, built_in, system, after_account, None)
    else:
        stored_old = level_value(user, decl, member)
        after_system = system
        after_user = with_level_value(user, decl, member, change.value)
        old = resolve_one(decl, member, built_in, system, account, user)
        new = resolve_one(decl, member, built_in, system, account, after_user)

    moved: List[str] = []
    moved_accounts: Set[str] = set()
    for person in population:
        person_account = accounts.get(person.account_id) if person.account_id else None
        before = resolve_one(decl, member, built_in, system, person_account, person.config)
        if level is Level.SYSTEM:
            after = resolve_one(decl, member, built_in, after_system, person_account, person.config)
        elif level is Level.ACCOUNT:
            after = resolve_one(decl, member, built_in, system,
                                with_level_value(person_account, decl, member, change.value), person.config)
        else:
            after = resolve_one(decl, member, built_in, system, person_account,
                                with_level_value(person.config, decl, member, change.value))
        if before.value != after.value:
            moved.append(person.user_id)
            if person.account_id:
                moved_accounts.add(person.account_id)
    affected = AffectedUsers(len(moved), tuple(sorted(moved)))
    return ChangePreview(
        ref=change.ref, title_key=decl.title_key, hint_key=decl.hint_key, group=decl.group,
        stored_old=stored_old, stored_new=change.value, old=old.value, new=new.value,
        source_old=old.source, source_new=new.source, affected=affected, applies_when=decl.applies_when,
        effects=_effects(decl.effects, affected, moved_accounts), revert=SettingChange(change.ref, stored_old),
        requires_proof=decl.proof.required(old.value, new.value), affected_accounts=frozenset(moved_accounts))


def row_options(decl: SettingDeclaration, row: SettingRow) -> Optional[RowOptions]:
    """The options of a choice row with closed allowed values: a scalar's, or a member of an owner inbox family (the
    models families render through their own tables and carry none); None for every other row."""
    if (decl.kind is not SettingKind.SCALAR and decl not in INBOX_SETTINGS) \
            or decl.value_kind not in (ValueKind.CHOICE, ValueKind.CHOICES) or decl.allowed_values is None:
        return None
    reads_as: Dict[str, Any] = {}
    if decl.reads_as is not None:
        for name, value in (("built_in", row.built_in), ("system", row.system), ("account", row.account),
                            ("user", row.user), ("effective", row.effective)):
            if value is not None:
                reads_as[name] = decl.read(value)
    return RowOptions(allowed=tuple(decl.allowed_values), labels=dict(decl.value_labels or {}), reads_as=reads_as)


def preview_set_change(decl: SettingDeclaration, change: SettingChange, members: FrozenSet[str]) -> ChangePreview:
    """The preview of one SET change (the whitelist): membership before → after; nobody is resolved, so no one is
    counted as affected."""
    member = change.ref.member or ""
    stored_old = True if member in members else None
    new = True if change.value is True else None
    return ChangePreview(
        ref=change.ref, title_key=decl.title_key, hint_key=decl.hint_key, group=decl.group,
        stored_old=stored_old, stored_new=new, old=stored_old, new=new, source_old=None, source_new=None,
        affected=AffectedUsers(0), applies_when=decl.applies_when, effects=(),
        revert=SettingChange(change.ref, stored_old), requires_proof=decl.proof.required(stored_old, new))


def invalid_change(decl: Optional[SettingDeclaration], change: SettingChange, invalid: Invalid) -> ChangePreview:
    """The preview line of a change the registry refuses (the whole set is refused)."""
    return ChangePreview(
        ref=change.ref, title_key=decl.title_key if decl else "", hint_key=decl.hint_key if decl else "",
        group=decl.group if decl else "", stored_old=None, stored_new=change.value, old=None, new=None,
        source_old=None, source_new=None, affected=AffectedUsers(0),
        applies_when=decl.applies_when if decl else AppliesWhen.IMMEDIATELY, effects=(),
        revert=SettingChange(change.ref, None), requires_proof=False, invalid=invalid)


def _effects(effects: Sequence[Effect], affected: AffectedUsers,
             accounts: Collection[str]) -> Tuple[EffectPreview, ...]:
    previews: List[EffectPreview] = []
    for effect in effects:
        if effect is Effect.EVICT_AGENT_SNAPSHOT:
            previews.append(EffectPreview(effect, users=affected.count))
        elif effect is Effect.REBUILD_BIOGRAPHY:
            previews.append(EffectPreview(effect, accounts=len(accounts)))
    return tuple(previews)


def model_tables(rows: Mapping[SettingRef, SettingRow], built_in: BuiltInConfig,
                 stored_default_tier: Optional[PerformanceTier] = None,
                 ) -> Tuple[Tuple[AgentModelRow, ...], Tuple[ComplexityRow, ...]]:
    """The two models tables from the target's setting rows of the models group (`rows`, by ref); `stored_default_tier`
    is the target's stored `default_tier` (the user's, else the account's)."""
    catalogue = built_in.catalogue
    agents: List[AgentModelRow] = []
    for agent in sorted(built_in.family(AGENT_TIERS.key)):
        tier = rows[SettingRef(AGENT_TIERS.key, agent)]
        provider = rows[SettingRef(AGENT_PROVIDERS.key, agent)]
        thinking = rows.get(SettingRef(AGENT_THINKING.key, agent))
        model = rows.get(SettingRef(MODEL_PINS.key, agent))
        allowed = built_in.allowed(AGENT_PROVIDERS, agent)
        runs_on = effective_provider(provider.effective, built_in.value(AGENT_PROVIDERS, agent), allowed)
        resolved = as_name(provider.effective)
        models = catalogue_models(catalogue, runs_on)
        pin = str(model.effective) if model is not None and model.effective else None   # as applied
        code_pin = built_in.code_pins.get(agent)
        tier_value = EffectiveConfig({tier.ref: ResolvedValue(tier.effective, tier.source or Source.BUILT_IN)},
                                     stored_default_tier=stored_default_tier).agent_tier(agent).value
        if pin is not None:
            effective_model: Optional[str] = pin
        elif code_pin is not None and code_pin.provider == runs_on:
            effective_model = code_pin.model
        else:
            effective_model = (catalogue.models.get(runs_on or "") or {}).get(tier_value)
        agents.append(AgentModelRow(
            agent_type=agent, tier=tier, provider=provider, thinking=thinking, model=model,
            allowed_providers=tuple(allowed or ()), effective_tier=tier_value, effective_provider=runs_on,
            provider_not_allowed=bool(resolved) and (resolved or "").lower() != runs_on,
            catalogue=models, effective_model=effective_model, code_pin=code_pin,
            pin_outside_catalogue=pin is not None and bool(catalogue.models) and pin not in models))
    complexity = tuple(
        ComplexityRow(member, rows[SettingRef(COMPLEXITY_TIER.key, member)],
                      rows[SettingRef(COMPLEXITY_THINKING.key, member)],
                      rows[SettingRef(COMPLEXITY_PROVIDER.key, member)])
        for member in (c.value for c in TaskComplexity) if member in built_in.family(COMPLEXITY_TIER.key))
    return tuple(agents), complexity


def expected_of(changes: Sequence[ChangePreview]) -> Dict[str, Any]:
    return {c.ref.token: c.stored_old for c in changes}
