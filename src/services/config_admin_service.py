"""ConfigAdminService — the write service of the system owner's administration area (CONFIG_OVERRIDE_HIERARCHY_RFC §4.7,
§4.8): view, preview and apply a change set on one target (the system, one account, one user), and preview and apply
the area's actions (lock, unlock, reset user cache — the user's agent snapshot and assembled prompts —, reset prompt
cache, rebuild biography).

Public interface:
- `list_users()` / `list_accounts()` — the two lists the area opens cards from.
- `view(target)` — per registry setting: built-in, SYSTEM, ACCOUNT, USER, effective value and source, drift; the
  models group as its two tables (per agent: tier, provider, thinking, pin with the allowed providers, the catalogue of
  the provider it runs on and a stored pin outside it; Smart per complexity); plus the read-only blocks of a user card
  (user-decided settings, lock state) and an account card (spend, members, the stored but unapplied fields).
- `preview(target, changes)` — per change: stored old → new at the target, effective old → new with sources, who is
  affected (the users whose effective value actually changes), when, effects, revert, whether it needs a fresh proof;
  `expected` (what the apply must find stored).
- `apply(actor, target, changes, expected)` — refused as a whole, nothing written, when the actor is not the system
  owner, a change is invalid, the set spans two documents, a stored value moved since the preview (`STALE`), or a
  change needs a fresh proof the actor's session lacks (`PROOF_REQUIRED`); then one compare-and-set on the target's
  one document, the effects, and one log line per change (`level/key: old → new`, the owner's id as an 8-char prefix).
- `preview_action(target, action)` / `apply_action(actor, target, action, expected)` — the same for actions.

The fresh proof is the session's (`DeviceSessionPolicy.change_proof_fresh` over the stored session `actor.sid`: a
passkey assertion or a Google sign-in within the grace), the predicate channel linking uses without its facts-PIN half.
The system owner's user id comes from composition; the web layer's owner check (404) stays the gate, this service
refuses an apply from anyone else as a second line.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from ..domain.config_admin import (
    ACCOUNT_STORED_NOT_APPLIED, ACTION_LEVEL, USER_DECIDED_FIELDS, AccountSummary, ActionPreview, AdminAction,
    AdminActor, AdminRefusal, AdminTarget, AdminView, AffectedUsers, ApplyResult, ChangePreview, EffectPreview,
    LevelMember, Preview, RowOptions, SettingChange, SettingRow, UserSummary, expected_of, invalid_change,
    model_tables, preview_change, preview_set_change, row_options,
)
from ..domain.account_level import account_level
from ..domain.clock_text import is_time_list
from ..domain.config_resolution import (
    SystemEntry, SystemLevel, drift, level_value, resolve_one, with_level_value,
)
from ..domain.model_settings import catalogue_models, effective_provider
from ..domain.device_session_policy import DeviceSessionPolicy
from ..domain.field_update import UNSET
from ..domain.setting_registry import (
    AGENT_PROVIDERS, MODEL_PINS, MODELS_GROUP, REGISTRY, Effect, Invalid, Level, SettingDeclaration, SettingKind,
    SettingRef, Storage, ValueKind, declaration,
)
from ..domain.billing import BillingAccount
from ..domain.user import InactiveReason, UserBotConfig, UserProfile
from ..domain.whitelist import WhitelistEntry
from ..ports.account_repository import AccountRepository
from ..ports.agent_factory_port import AgentFactoryPort
from ..ports.biographical_cache_port import BiographicalCacheRefresher
from ..ports.device_session_repository import DeviceSessionRepository
from ..ports.facts_pin_repository import FactsPinRepository
from ..ports.system_config_store import SystemConfigStore
from ..ports.user_repository import UserRepository
from ..ports.whitelist_repository import WhitelistRepository
from ..utils.logger import logger

if TYPE_CHECKING:
    from .account_lock_service import AccountLockService
    from .configuration_service import ConfigurationService

_MISSING = object()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class _State:
    """The levels a preview of one target reads, loaded once."""
    system: SystemLevel
    user: Optional[UserProfile] = None
    account: Optional[BillingAccount] = None
    population: List[LevelMember] = field(default_factory=list)
    accounts: Dict[str, Optional[UserBotConfig]] = field(default_factory=dict)
    whitelist: Optional[WhitelistEntry] = None

    @property
    def account_level(self) -> Optional[UserBotConfig]:
        return account_level(self.account)

    @property
    def user_level(self) -> Optional[UserBotConfig]:
        return self.user.config if self.user else None


class ConfigAdminService:

    def __init__(self, *, users: UserRepository, accounts: AccountRepository, system_store: SystemConfigStore,
                 whitelist: WhitelistRepository, facts_pins: FactsPinRepository, agents: AgentFactoryPort,
                 biography: BiographicalCacheRefresher, account_lock: "AccountLockService",
                 sessions: DeviceSessionRepository, configuration: "ConfigurationService",
                 owner_user_id: Optional[str], clock: Callable[[], datetime] = _utcnow) -> None:
        self._users = users
        self._accounts = accounts
        self._system_store = system_store
        self._whitelist = whitelist
        self._facts_pins = facts_pins
        self._agents = agents
        self._biography = biography
        self._account_lock = account_lock
        self._sessions = sessions
        self._configuration = configuration
        self._owner = owner_user_id or None
        self._clock = clock

    # ------------------------------------------------------------------------------------------------- lists, view

    async def list_users(self) -> List[UserSummary]:
        users = await self._users.list_users()
        return sorted((UserSummary(u.user_id, u.display_name, u.email, u.account_id, u.is_active,
                                   u.inactive_reason.value if u.inactive_reason else None) for u in users),
                      key=lambda s: (s.display_name, s.user_id))

    async def list_accounts(self) -> List[AccountSummary]:
        accounts = await self._accounts.list_all_accounts()
        members: Dict[str, int] = {}
        for user in await self._users.list_users():
            if user.account_id:
                members[user.account_id] = members.get(user.account_id, 0) + 1
        return sorted((AccountSummary(a.account_id, members.get(a.account_id, 0), a.is_active) for a in accounts),
                      key=lambda s: s.account_id)

    async def view(self, target: AdminTarget) -> AdminView:
        state = await self._load(target, population=False, whitelist=target.level is Level.SYSTEM)
        if state is None:
            return AdminView(target, (), refusal=AdminRefusal.NOT_FOUND)
        built_in = self._configuration.built_in
        rows: List[SettingRow] = []
        model_rows: Dict[SettingRef, SettingRow] = {}
        options: Dict[str, RowOptions] = {}
        for decl in REGISTRY:
            if target.level not in decl.levels:
                continue
            if decl.kind is SettingKind.SET:
                rows.append(SettingRow(
                    SettingRef(decl.key), decl.title_key, decl.hint_key, decl.group, decl.applies_when,
                    built_in=None, system=None, account=None, user=None, effective=None, source=None,
                    members=tuple(sorted(self._members(decl, state.whitelist))), **self._edits(decl)))
                continue
            account = state.account_level if target.level is not Level.SYSTEM else None
            user = state.user_level if target.level is Level.USER else None
            for member in built_in.members(decl):
                effective = resolve_one(decl, member, built_in, state.system, account, user)
                row = SettingRow(
                    SettingRef(decl.key, member), decl.title_key, decl.hint_key, decl.group, decl.applies_when,
                    built_in=built_in.value(decl, member), system=state.system.value(decl.path(member)),
                    account=level_value(account, decl, member), user=level_value(user, decl, member),
                    effective=effective.value, source=effective.source,
                    drift=drift(decl, member, state.system, built_in), **self._edits(decl))
                if decl.group == MODELS_GROUP:
                    model_rows[row.ref] = row
                else:
                    rows.append(row)
                offered = row_options(decl, row)
                if offered is not None:
                    options[row.ref.token] = offered
        stored = state.user_level if target.level is Level.USER else (
            state.account_level if target.level is Level.ACCOUNT else None)
        models, complexity = model_tables(model_rows, built_in, stored.default_tier if stored is not None else None)
        return AdminView(target, tuple(rows), read_only=self._read_only(target, state), models=models,
                         complexity=complexity, options=options)

    # ------------------------------------------------------------------------------------------ preview, apply

    async def preview(self, target: AdminTarget, changes: Sequence[SettingChange]) -> Preview:
        normalized = [self._normalize(c) for c in changes]
        decls = [declaration(c.ref.key) for c in normalized]
        needs_population = any(d is not None and d.inherited for d in decls)
        needs_whitelist = any(d is not None and d.kind is SettingKind.SET for d in decls)
        state = await self._load(target, population=needs_population, whitelist=needs_whitelist)
        if state is None:
            return Preview(target, (), refusal=AdminRefusal.NOT_FOUND)
        built_in = self._configuration.built_in

        lines: List[ChangePreview] = []
        seen: Set[str] = set()
        whitelist_changes: Set[bool] = set()       # one change set writes one document: the target's, or the whitelist
        for change, decl in zip(normalized, decls):
            invalid = self._invalid(decl, target.level, change, seen, self._allowed(decl, change, target, state,
                                                                                    normalized))
            seen.add(change.ref.token)
            if invalid is not None or decl is None:
                lines.append(invalid_change(decl, change, invalid or Invalid.UNKNOWN_KEY))
                continue
            whitelist_changes.add(decl.storage[target.level] is Storage.WHITELIST)
            if decl.kind is SettingKind.SET:
                lines.append(preview_set_change(decl, change, frozenset(self._members(decl, state.whitelist))))
            else:
                lines.append(preview_change(decl, change, target, built_in, state.system, state.account_level,
                                            state.user_level, state.population, state.accounts))
        refusal = None
        if any(line.invalid is not None for line in lines):
            refusal = AdminRefusal.INVALID
        elif len(whitelist_changes) > 1:
            refusal = AdminRefusal.MIXED_DOCUMENTS
        return Preview(target, tuple(lines), expected=expected_of(lines), refusal=refusal)

    async def apply(self, actor: AdminActor, target: AdminTarget, changes: Sequence[SettingChange],
                    expected: Mapping[str, Any]) -> ApplyResult:
        if not self._is_owner(actor):
            return self._refused(actor, target, AdminRefusal.NOT_OWNER, None)
        preview = await self.preview(target, changes)
        if preview.refusal is not None:
            return self._refused(actor, target, preview.refusal, preview)
        if any(expected.get(c.ref.token, _MISSING) != c.stored_old for c in preview.changes):
            return self._refused(actor, target, AdminRefusal.STALE, preview)
        if preview.requires_proof and not await self._proof_fresh(actor):
            return self._refused(actor, target, AdminRefusal.PROOF_REQUIRED, preview)
        if preview.changes and not await self._write(target, preview.changes):
            return self._refused(actor, target, AdminRefusal.STALE, preview)
        for line in preview.changes:
            logger.info(f"⚙️ Admin {actor.user_id[:8]}: {self._where(target)}/{self._shown(line)}: "
                        f"{line.stored_old} → {line.stored_new}")
        await self._run_effects(target, preview.changes)
        return ApplyResult(True, None, preview)

    # ------------------------------------------------------------------------------------------------- actions

    async def preview_action(self, target: AdminTarget, action: AdminAction) -> ActionPreview:
        if ACTION_LEVEL[action] is not target.level:
            return ActionPreview(action, target, AffectedUsers(0), refusal=AdminRefusal.WRONG_TARGET)
        if action is AdminAction.RESET_PROMPT_CACHE:
            users = await self._users.list_users()
            return ActionPreview(action, target, AffectedUsers(len(users)))
        if action is AdminAction.REBUILD_BIOGRAPHY:
            account = await self._accounts.get_account(target.id or "")
            if account is None:
                return ActionPreview(action, target, AffectedUsers(0), refusal=AdminRefusal.NOT_FOUND)
            members = sorted(u.user_id for u in await self._users.list_users_of_account(account.account_id))
            return ActionPreview(action, target, AffectedUsers(len(members), tuple(members)),
                                 effects=(EffectPreview(Effect.REBUILD_BIOGRAPHY, accounts=1),))
        user = await self._users.get_user(target.id or "")
        if user is None:
            return ActionPreview(action, target, AffectedUsers(0), refusal=AdminRefusal.NOT_FOUND)
        one = AffectedUsers(1, (user.user_id,))
        evict = (EffectPreview(Effect.EVICT_AGENT_SNAPSHOT, users=1),)
        if action is AdminAction.RESET_USER_CACHE:
            return ActionPreview(action, target, one,
                                 effects=evict + (EffectPreview(Effect.DROP_USER_PROMPTS, users=1),))
        if action is AdminAction.LOCK:
            refusal = (AdminRefusal.OWNER_LOCK_REFUSED if user.user_id == self._owner
                       else AdminRefusal.ALREADY_LOCKED if not user.is_active else None)
            return ActionPreview(action, target, one, effects=evict, refusal=refusal,
                                 expected={"is_active": user.is_active,
                                           "inactive_reason": user.inactive_reason.value if user.inactive_reason
                                           else None})
        has_pin = await self._facts_pins.get(user.user_id) is not None
        return ActionPreview(action, target, one, expected={"is_active": user.is_active}, has_pin=has_pin,
                             refusal=AdminRefusal.NOT_LOCKED if user.is_active else None)

    async def apply_action(self, actor: AdminActor, target: AdminTarget, action: AdminAction,
                           expected: Mapping[str, Any]) -> ApplyResult:
        if not self._is_owner(actor):
            return self._refused(actor, target, AdminRefusal.NOT_OWNER, None)
        preview = await self.preview_action(target, action)
        if preview.refusal is not None:
            return self._refused(actor, target, preview.refusal, preview)
        if any(expected.get(key, _MISSING) != value for key, value in preview.expected.items()):
            return self._refused(actor, target, AdminRefusal.STALE, preview)
        user_id = target.id or ""
        if action is AdminAction.LOCK:
            locked = await self._users.compare_and_set_fields(user_id, {
                "is_active": (True, False),
                "inactive_reason": (preview.expected["inactive_reason"], InactiveReason.OPERATOR.value)})
            if not locked:
                return self._refused(actor, target, AdminRefusal.STALE, preview)
            self._evict([user_id])
            await self._account_lock.lock(user_id, InactiveReason.OPERATOR)
        elif action is AdminAction.UNLOCK:
            # An unlock readmits a locked user (and clears their facts PIN): as a settings change that widens access, it
            # needs the owner's fresh proof.
            if not await self._proof_fresh(actor):
                return self._refused(actor, target, AdminRefusal.PROOF_REQUIRED, preview)
            if not await self._facts_pins.operator_unlock(user_id, self._clock()):
                return self._refused(actor, target, AdminRefusal.STALE, preview)
        elif action is AdminAction.RESET_USER_CACHE:
            self._evict([user_id])
            self._drop_prompts(user_id)
        elif action is AdminAction.RESET_PROMPT_CACHE:
            self._agents.invalidate_prompt_cache()
        else:
            await self._biography.refresh_cache(user_id)
        logger.info(f"⚙️ Admin {actor.user_id[:8]}: {self._where(target)}: action {action.value}")
        return ApplyResult(True, None, preview)

    # --------------------------------------------------------------------------------------------- internals

    def _is_owner(self, actor: AdminActor) -> bool:
        return self._owner is not None and actor.user_id == self._owner

    def _refused(self, actor: AdminActor, target: AdminTarget, refusal: AdminRefusal, preview: Any) -> ApplyResult:
        logger.warning(f"⛔ Admin {actor.user_id[:8]}: {self._where(target)} refused: {refusal.value}")
        return ApplyResult(False, refusal, preview)

    @staticmethod
    def _where(target: AdminTarget) -> str:
        return target.level.value if target.id is None else f"{target.level.value}:{target.id[:8]}"

    @staticmethod
    def _shown(line: ChangePreview) -> str:
        """The key a log line names: a whitelist member is never logged (it is an address)."""
        decl = declaration(line.ref.key)
        return line.ref.key if decl is not None and decl.kind is SettingKind.SET else line.ref.token

    @staticmethod
    def _edits(decl: SettingDeclaration) -> Dict[str, Any]:
        """What a row of `decl` edits: its value kind, minimum, maximum and accepted levels (most general first)."""
        return {"value_kind": decl.value_kind, "minimum": decl.minimum, "maximum": decl.maximum,
                "levels": tuple(level for level in Level if level in decl.levels)}

    @staticmethod
    def _normalize(change: SettingChange) -> SettingChange:
        """A change in its stored form: a SET member lowercased and stripped; an amount as a float (a JSON whole
        number arrives as an int); a list of choices in the order of its allowed values; a valid time list ascending
        (so a stored list compares equal to an equal built-in). An invalid one is left for the validation to refuse."""
        decl = declaration(change.ref.key)
        if decl is None:
            return change
        value = change.value
        if decl.kind is SettingKind.SET and change.ref.member is not None:
            return SettingChange(SettingRef(change.ref.key, decl.normalize_member(change.ref.member)), value)
        if decl.value_type is float and type(value) is int:
            return SettingChange(change.ref, float(value))
        if decl.form is ValueKind.TIME_LIST and is_time_list(value):
            return SettingChange(change.ref, sorted(value))
        if decl.value_type is list and isinstance(value, list) and decl.allowed_values is not None \
                and all(v in decl.allowed_values for v in value):
            order = {v: i for i, v in enumerate(decl.allowed_values)}
            return SettingChange(change.ref, sorted(value, key=lambda v: order[v]))
        return change

    def _invalid(self, decl: Optional[SettingDeclaration], level: Level, change: SettingChange,
                 seen: Set[str], allowed: Optional[Tuple[Any, ...]] = None) -> Optional[Invalid]:
        if decl is None:
            return Invalid.UNKNOWN_KEY
        if change.ref.token in seen:
            return Invalid.DUPLICATE
        members = self._configuration.built_in.family(decl.key) if decl.kind is SettingKind.FAMILY else ()
        return decl.validate(level, change.ref.member, change.value, members, allowed)

    def _allowed(self, decl: Optional[SettingDeclaration], change: SettingChange, target: AdminTarget,
                 state: _State, changes: Sequence[SettingChange]) -> Optional[Tuple[Any, ...]]:
        """A member's own allowed values: the built-in data (an agent's providers), or for a model pin the catalogue
        of the provider the agent runs on at the target once this change set's provider change of the same agent is
        applied (no models known for any provider: no check)."""
        if decl is None or decl.kind is not SettingKind.FAMILY:
            return None
        built_in = self._configuration.built_in
        if decl.key != MODEL_PINS.key:
            return built_in.allowed(decl, change.ref.member)
        if not built_in.catalogue.models:
            return None
        agent = change.ref.member or ""
        system = state.system
        account = state.account_level if target.level is not Level.SYSTEM else None
        user = state.user_level if target.level is Level.USER else None
        moved = next((c for c in changes if c.ref == SettingRef(AGENT_PROVIDERS.key, agent)), None)
        if moved is not None:
            if target.level is Level.SYSTEM:
                system = system.with_entry(AGENT_PROVIDERS.path(agent), None if moved.value is None else SystemEntry(
                    moved.value, built_in.value(AGENT_PROVIDERS, agent)))
            elif target.level is Level.ACCOUNT:
                account = with_level_value(account, AGENT_PROVIDERS, agent, moved.value)
            else:
                user = with_level_value(user, AGENT_PROVIDERS, agent, moved.value)
        resolved = resolve_one(AGENT_PROVIDERS, agent, built_in, system, account, user).value
        provider = effective_provider(resolved, built_in.value(AGENT_PROVIDERS, agent),
                                      built_in.allowed(AGENT_PROVIDERS, agent))
        return catalogue_models(built_in.catalogue, provider)

    @staticmethod
    def _members(decl: SettingDeclaration, whitelist: Optional[WhitelistEntry]) -> Set[str]:
        if whitelist is None:
            return set()
        return set(getattr(whitelist, decl.field))

    async def _load(self, target: AdminTarget, *, population: bool, whitelist: bool) -> Optional[_State]:
        """The target's levels (None when the target user or account does not exist). `population`: also the users
        whose effective value a change may move, with their account levels."""
        state = _State(system=await self._system_store.get())
        if whitelist:
            state.whitelist = await self._whitelist.get_whitelist()
        if target.level is Level.USER:
            state.user = await self._users.get_user(target.id or "")
            if state.user is None:
                return None
            if state.user.account_id:
                state.account = await self._accounts.get_account(state.user.account_id)
                state.accounts[state.user.account_id] = state.account_level
            state.population = [LevelMember(state.user.user_id, state.user.account_id, state.user.config)]
        elif target.level is Level.ACCOUNT:
            state.account = await self._accounts.get_account(target.id or "")
            if state.account is None:
                return None
            state.accounts[state.account.account_id] = state.account_level
            if population:
                state.population = [LevelMember(u.user_id, u.account_id, u.config)
                                    for u in await self._users.list_users_of_account(state.account.account_id)]
        elif population:
            users = await self._users.list_users()
            state.accounts = {a.account_id: account_level(a) for a in await self._accounts.list_all_accounts()}
            for account_id in {u.account_id for u in users if u.account_id} - set(state.accounts):
                account = await self._accounts.get_account(account_id)      # an inactive account still resolves
                state.accounts[account_id] = account_level(account)
            state.population = [LevelMember(u.user_id, u.account_id, u.config) for u in users]
        return state

    async def _proof_fresh(self, actor: AdminActor) -> bool:
        now = self._clock()
        try:
            stored = await self._sessions.get(actor.sid)
        except Exception as exc:
            logger.error(f"💥 Admin {actor.user_id[:8]}: reading the session failed, no fresh proof: {exc}",
                         exc_info=True)
            return False
        return (stored is not None and stored.user_id == actor.user_id and DeviceSessionPolicy.is_live(stored, now)
                and DeviceSessionPolicy.change_proof_fresh(stored, now))

    async def _write(self, target: AdminTarget, lines: Sequence[ChangePreview]) -> bool:
        """One compare-and-set on the target's one document (the preview refused a set spanning two)."""
        decls = [(line, declaration(line.ref.key)) for line in lines]
        if any(d is not None and d.storage[target.level] is Storage.WHITELIST for _, d in decls):
            return await self._write_whitelist(lines)
        if target.level is Level.SYSTEM:
            built_in = self._configuration.built_in
            written = await self._system_store.compare_and_set({
                d.path(line.ref.member): (
                    line.stored_old,
                    UNSET if line.stored_new is None else SystemEntry(line.stored_new,
                                                                      built_in.value(d, line.ref.member)))
                for line, d in decls if d is not None})
            if written:
                self._configuration.invalidate_system_level()
            return written
        updates = {d.stored_path(target.level, line.ref.member): (
                       line.stored_old, UNSET if line.stored_new is None else line.stored_new)
                   for line, d in decls if d is not None}
        if target.level is Level.ACCOUNT:
            return await self._accounts.compare_and_set_fields(target.id or "", updates)
        return await self._users.compare_and_set_fields(target.id or "", updates)

    async def _write_whitelist(self, lines: Sequence[ChangePreview]) -> bool:
        current = await self._whitelist.get_whitelist()
        changes: Dict[Tuple[str, bool], List[str]] = {}
        for line in lines:
            decl = declaration(line.ref.key)
            if decl is not None and line.stored_new != line.stored_old:
                changes.setdefault((decl.field, line.stored_new is True), []).append(line.ref.member or "")
        return await self._whitelist.apply_changes(
            current,
            add_emails=changes.get(("allowed_emails", True), []),
            remove_emails=changes.get(("allowed_emails", False), []),
            add_domains=changes.get(("allowed_domains", True), []),
            remove_domains=changes.get(("allowed_domains", False), []))

    async def _run_effects(self, target: AdminTarget, lines: Sequence[ChangePreview]) -> None:
        """The biographical caches are rebuilt before any agent snapshot is evicted: an agent rebuilt on the next turn
        then reads the rebuilt cache."""
        evict: Set[str] = set()
        rebuild: Set[str] = set()
        for line in lines:
            decl = declaration(line.ref.key)
            if decl is None:
                continue
            if Effect.EVICT_AGENT_SNAPSHOT in decl.effects:
                evict.update(line.affected.user_ids)
            if Effect.REBUILD_BIOGRAPHY in decl.effects:
                rebuild.update(line.affected_accounts)
        for account_id in sorted(rebuild):
            await self._biography.refresh_cache(account_id)
        self._evict(sorted(evict))

    def _drop_prompts(self, user_id: str) -> None:
        try:
            self._agents.invalidate_user_prompt_cache(user_id)
        except Exception as exc:
            logger.error(f"💥 Admin: dropping the assembled prompts of {user_id[:8]} failed: {exc}", exc_info=True)

    def _evict(self, user_ids: Sequence[str]) -> None:
        for user_id in user_ids:
            try:
                self._agents.invalidate_user_cache(user_id)
            except Exception as exc:
                logger.error(f"💥 Admin: evicting the agent snapshot of {user_id[:8]} failed: {exc}", exc_info=True)

    @staticmethod
    def _read_only(target: AdminTarget, state: _State) -> Dict[str, Any]:
        if target.level is Level.USER and state.user is not None:
            config = state.user.config
            return {
                "user_decided": {name: _plain(getattr(config, name)) for name in USER_DECIDED_FIELDS},
                "is_active": state.user.is_active,
                "inactive_reason": state.user.inactive_reason.value if state.user.inactive_reason else None,
                "account_id": state.user.account_id,
            }
        if target.level is Level.ACCOUNT and state.account is not None:
            account = state.account
            return {
                "stored_not_applied": {name: _plain(getattr(account, name)) for name in ACCOUNT_STORED_NOT_APPLIED},
                "usage": account.usage.model_dump(mode="json"),
                "members": dict(account.iam_policy),
                "is_active": account.is_active,
            }
        return {}


def _plain(value: Any) -> Any:
    """An enum as its value; anything else as it is."""
    return getattr(value, "value", value)
