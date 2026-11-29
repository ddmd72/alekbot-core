"""Remove dense residue of one registry group from the ACCOUNT and USER levels (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3).

Until a group's creation paths wrote sparse, every account and user stored that group's keys explicitly, so a SYSTEM or
ACCOUNT edit of such a key reached nobody. For every registry key of the group (`setting_registry.REGISTRY`, the
declarations whose `group` is `admin.group.<group>`) and every level that stores it in its level map, a stored value
is compared with the value the key would inherit without it:

- ACCOUNT (`BillingAccount.account_defaults`, and the settings stored on the account entity itself: the cost alert
  threshold `daily_cost_limit`): the stored SYSTEM level, else the built-in;
- USER (`UserProfile.config`): the user's account as it stands after its own strip, else SYSTEM, else the built-in.

An equal value is stripped (removing it changes no resolution); a differing one is a real override, kept and listed.
A setting whose consumer reads a stored value in another form (`SettingDeclaration.reads_as`: Lelik's fact domains, an
old fact-domain value read as the registry keys that replace it) compares by that reading, so the old default list
equals the default; an amount compares as a number.
Two more kinds of stored value change no resolution either, each named in its verdict: an invalid value
(`SettingDeclaration.honours`: an integer below its minimum, e.g. a stored 0, which the resolver skips) is stripped; a
value stored at a level the setting does not accept ("not a setting at this level": a user-level biographical cache
limit, an account- or user-level consolidation threshold, which only SYSTEM sets) is reported and removed only when
its token is named in `--only`. Accounts are planned before users. Run a group's strip only after every reader of its keys resolves absence through
the resolver (each slice that moves a group runs it for that group).

    python -m scripts.config.strip_inherited --group access                       # dry run: prints every verdict
    python -m scripts.config.strip_inherited --group memory                       # the memory and context group
    python -m scripts.config.strip_inherited --group models                       # the models group (S4)
    python -m scripts.config.strip_inherited --group voice_limits                 # voice and limits (S5)
    python -m scripts.config.strip_inherited --group access --apply               # strips every equal value
    python -m scripts.config.strip_inherited --group access --apply --only external_tasks_enabled
                                                                                  # strips only the approved keys

    python -m scripts.config.strip_inherited --group models --level account --never-effective
                                                                                  # every stored account value goes

`--level account|user` plans that level only. `--never-effective` (with `--level account`) removes EVERY value the
group stores at the account level, equal or not, each listed with what it will inherit: for a group no code read at the
account level before its slice (the models group before S4: the agents read `UserProfile.config` alone), an account
value was never effective, so keeping it would change members' settings the day the group gains its account level.
Members of a family no family has and an entry's dead `intent_remap` go too. It covers the families' maps only: a
scalar's account value is not touched (the voice group's account values were never read before S5, and the S5 dry run
found none stored; the cost alert threshold on the account entity was always read). Run it before the slice deploys.

Without `--apply` nothing is written. `--only` takes a setting token (`key`, or `key:member` for a family member) and
can repeat; with it, `--apply` strips only those tokens. Each document is one field-level compare-and-set over the
paths it strips (the repositories' `compare_and_set_fields`): a value that changed since the read refuses the whole
document, which is reported and left as it is. Values compare by their plain form (a tier enum as its value), so a
tier the model loaded equals the same tier the SYSTEM document stores as text.

Reported, never stripped (the owner decides; they retire in S6): every stored `provider_preference` (unread since S4:
move it into per-agent providers or drop it), a stored `default_tier` other than ECO (still the tier of an agent type
with no built-in tier), a stored `intent_remap` of a complexity entry (no setting). With the models group,
also every stored member of a family that is no member of it (an agent type no level reaches, or one that no longer
exists): it resolves nowhere. One exception is stripped: a dense tier map's entry for such an agent type that equals
its default tier (nothing reads it, and the dense maps of every document carry it). Only the first 8 characters of an id are printed.

Exit code: 0 done (or dry run), 1 an unknown group, 2 at least one document refused.
"""
import argparse
import asyncio
import sys
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from scripts._firestore import async_client
from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_system_config_store import FirestoreSystemConfigStore
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.config.environment import EnvironmentConfig
from src.composition.built_in_config import build_built_in_config
from src.config.settings import consolidation_settings
from src.domain.account_level import account_level
from src.domain.config_resolution import (
    BuiltInConfig, SystemLevel, level_value, resolve_one, with_level_value,
)
from src.domain.field_update import UNSET, FieldUpdates
from src.domain.model_settings import TIER_FALLBACK, default_tier
from src.domain.setting_registry import (
    AGENT_TIERS, COMPLEXITY_FIELD, MODELS_GROUP, REGISTRY, Level, SettingDeclaration, SettingKind, SettingRef, Storage, declaration,
)
from src.domain.user import UserBotConfig
from src.ports.account_repository import AccountRepository
from src.ports.system_config_store import SystemConfigStore
from src.ports.user_repository import UserRepository

GROUP_PREFIX = "admin.group."
# Stored fields listed for the owner by every run and never stripped here (RFC §5 S6: retired with the owner).
REPORTED_FIELDS = ("provider_preference",)
INVALID = "invalid"
LEVEL_NOT_ACCEPTED = "not a setting at this level"
NEVER_EFFECTIVE = "never effective"


def _plain(value: Any) -> Any:
    """An enum as its value; anything else as it is."""
    return value.value if isinstance(value, Enum) else value


@dataclass(frozen=True)
class KeyVerdict:
    """One stored value of the group at one level: what it would inherit without it, and whether it goes (a `reason`
    makes it go whatever it equals: an invalid value, a level the setting does not accept, a value never effective)."""
    ref: SettingRef
    path: str                   # the dotted path on the stored document
    stored: Any
    inherited: Any
    inherited_from: str         # the Source the inherited value comes from
    reason: Optional[str] = None    # "invalid" / "level not accepted" / "never effective": stripped whatever it equals

    @property
    def strip(self) -> bool:
        if self.reason is not None:
            return True
        decl = declaration(self.ref.key)
        if decl is not None and decl.reads_as is not None:
            return decl.read(self.stored) == decl.read(self.inherited)
        stored, inherited = _plain(self.stored), _plain(self.inherited)
        if decl is not None and decl.value_type is float and _amount(stored) and _amount(inherited):
            return float(stored) == float(inherited)
        return type(stored) is type(inherited) and stored == inherited


def _amount(value: Any) -> bool:
    return type(value) in (int, float)


@dataclass
class DocumentPlan:
    level: Level
    doc_id: str
    account_id: Optional[str]
    verdicts: List[KeyVerdict] = field(default_factory=list)
    reported: List[Tuple[str, Any]] = field(default_factory=list)


@dataclass
class Summary:
    accounts: int = 0
    users: int = 0
    documents_storing: int = 0
    to_strip: int = 0
    kept: int = 0
    reported: int = 0
    unaccepted: int = 0
    stripped: int = 0
    documents_written: int = 0
    refused: int = 0


def declarations_of(group: str) -> List[SettingDeclaration]:
    """The inherited registry keys of `group` (e.g. "access"); empty for a group the registry does not have."""
    return [d for d in REGISTRY if d.inherited and d.group == GROUP_PREFIX + group]


def _stored_in_level_map(decl: SettingDeclaration, level: Level) -> bool:
    return level in decl.levels and decl.storage.get(level) is Storage.LEVEL_MAP


def _stored_at(decl: SettingDeclaration, level: Level) -> bool:
    """The level accepts the setting and keeps it on its document: in its level map or, for an account, on the account
    entity itself."""
    return level in decl.levels and decl.storage.get(level) in (Storage.LEVEL_MAP, Storage.ACCOUNT_ENTITY)


def plan_level(decls: Sequence[SettingDeclaration], level: Level, config: Optional[UserBotConfig],
               built_in: BuiltInConfig, system: SystemLevel,
               account_after: Optional[UserBotConfig] = None) -> List[KeyVerdict]:
    """The verdict of every value `config` stores for `decls` at `level`. What it inherits is resolved without the
    level itself: an account over SYSTEM and the built-in, a user over `account_after` (its account after the
    account's strip) too."""
    verdicts: List[KeyVerdict] = []
    for decl in decls:
        accepted = _stored_at(decl, level)
        if not accepted and not _in_level_shape(decl, level):
            continue
        for member in built_in.members(decl):
            stored = level_value(config, decl, member)
            if stored is None:
                continue
            below = resolve_one(decl, member, built_in, system,
                                account_after if level is Level.USER else None, None)
            reason = LEVEL_NOT_ACCEPTED if not accepted else None if decl.honours(stored) else INVALID
            verdicts.append(KeyVerdict(SettingRef(decl.key, member), _path(decl, level, member), stored,
                                       below.value, below.source.value, reason))
        if decl.key == AGENT_TIERS.key:
            verdicts.extend(_dead_tiers(decl, level, config, built_in))
    return verdicts


def _dead_tiers(decl: SettingDeclaration, level: Level, config: Optional[UserBotConfig],
                built_in: BuiltInConfig) -> List[KeyVerdict]:
    """A dense tier map's entries for agent types no family has (built with no user's settings, or gone): equal to
    the agent type's default tier, they go (nothing reads them); a differing one is reported by `_reported`."""
    stored = getattr(config, decl.field, None) if config is not None else None
    members = set(built_in.family(decl.key))
    return [KeyVerdict(SettingRef(decl.key, agent), decl.stored_path(level, agent), value,
                       default_tier(agent).value, "no setting")
            for agent, value in sorted((stored or {}).items())
            if agent not in members and _plain(value) == default_tier(agent).value]


def plan_never_effective(decls: Sequence[SettingDeclaration], config: Optional[UserBotConfig],
                         built_in: BuiltInConfig, system: SystemLevel) -> List[KeyVerdict]:
    """Every value an account stores for the group's level-map fields, each stripped with what it will inherit (the
    SYSTEM level, else the built-in; "no setting" for a member no family has and an entry's `intent_remap`). Object
    entries (Smart's per-complexity settings) go field by field, each path compared with its own stored value."""
    if config is None:
        return []
    verdicts: List[KeyVerdict] = []
    stored_decls = [d for d in decls if _stored_in_level_map(d, Level.ACCOUNT)]
    for field_name in sorted({d.field for d in stored_decls}):
        stored = getattr(config, field_name, None)
        if not isinstance(stored, Mapping):
            continue
        by_sub = {d.subfield: d for d in stored_decls if d.field == field_name}
        for raw_member, entry in sorted(stored.items(), key=lambda kv: str(_plain(kv[0]))):
            member = str(_plain(raw_member))
            subs = [(sub, getattr(entry, sub, None)) for sub in ("tier", "thinking_effort", "provider_override",
                                                                 "intent_remap")] if None not in by_sub else [(None, entry)]
            for sub, value in subs:
                if value is None or value == {}:
                    continue
                decl = by_sub.get(sub)
                path = f"account_defaults.{field_name}.{member}" + (f".{sub}" if sub else "")
                if decl is not None and member in built_in.family(decl.key):
                    below = resolve_one(decl, member, built_in, system, None, None)
                    verdicts.append(KeyVerdict(SettingRef(decl.key, member), path, value, below.value,
                                               below.source.value, reason=NEVER_EFFECTIVE))
                else:                    # no member of a family, or no setting at all (`intent_remap`)
                    ref = SettingRef(decl.key, member) if decl is not None else SettingRef(field_name, f"{member}.{sub}")
                    verdicts.append(KeyVerdict(ref, path, value, None, "no setting", reason=NEVER_EFFECTIVE))
    return verdicts


def _in_level_shape(decl: SettingDeclaration, level: Level) -> bool:
    """A key some level keeps in its level map is a field of the shape every level map shares (UserBotConfig)."""
    return level in (Level.ACCOUNT, Level.USER) and Storage.LEVEL_MAP in decl.storage.values()


def _path(decl: SettingDeclaration, level: Level, member: Optional[str]) -> str:
    if level in decl.storage:
        return decl.stored_path(level, member)
    return f"{'config' if level is Level.USER else 'account_defaults'}.{decl.path(member)}"


def after_strip(config: Optional[UserBotConfig], verdicts: Sequence[KeyVerdict],
                approved: Callable[[KeyVerdict], bool]) -> Optional[UserBotConfig]:
    """The level as it stands once its approved strips are written; None stays None."""
    if config is None:
        return None
    result = config
    for verdict in verdicts:
        decl = declaration(verdict.ref.key)
        if verdict.strip and approved(verdict) and decl is not None:      # a path no setting reads resolves nowhere
            result = with_level_value(result, decl, verdict.ref.member, None)
    return result


def _reported(config: Optional[UserBotConfig], decls: Sequence[SettingDeclaration] = (),
              built_in: Optional[BuiltInConfig] = None) -> List[Tuple[str, Any]]:
    """What a level stores that no strip decides: the retired fields (every run), and with the models group a
    `default_tier` other than ECO, the stored members no family has, and the dead `intent_remap` of a complexity
    entry."""
    if config is None:
        return []
    found = [(name, getattr(config, name, None)) for name in REPORTED_FIELDS if getattr(config, name, None) is not None]
    families = [d for d in decls if d.kind is SettingKind.FAMILY and d.group == MODELS_GROUP]
    if not families or built_in is None:
        return found
    if config.default_tier is not TIER_FALLBACK:
        found.append(("default_tier", _plain(config.default_tier)))
    for field_name in sorted({d.field for d in families}):
        stored = getattr(config, field_name, None)
        if not isinstance(stored, Mapping):
            continue
        members = set().union(*(set(built_in.family(d.key)) for d in families if d.field == field_name))
        for member in sorted(str(_plain(m)) for m in stored if str(_plain(m)) not in members):
            value = _plain_entry(stored, member)
            if field_name == AGENT_TIERS.field and value == default_tier(member).value:
                continue                                         # a dead default: stripped (`_dead_tiers`)
            found.append((f"{field_name}.{member}", value))
        if field_name == COMPLEXITY_FIELD:
            for member, entry in sorted(stored.items(), key=lambda kv: str(_plain(kv[0]))):
                remap = getattr(entry, "intent_remap", None)
                if remap:
                    found.append((f"{field_name}.{_plain(member)}.intent_remap", dict(remap)))
    return found


def _plain_entry(stored: Mapping[Any, Any], member: str) -> Any:
    value = next(v for k, v in stored.items() if str(_plain(k)) == member)
    dump = getattr(value, "model_dump", None)
    return dump(mode="json", exclude_none=True) if callable(dump) else _plain(value)


async def strip_inherited(users: UserRepository, accounts: AccountRepository, system_store: SystemConfigStore,
                          built_in: BuiltInConfig, *, group: str, apply: bool, only: Optional[Set[str]] = None,
                          out: Callable[[str], Any] = print, level: Optional[Level] = None,
                          never_effective: bool = False) -> int:
    decls = declarations_of(group)
    if not decls:
        known = sorted({d.group[len(GROUP_PREFIX):] for d in REGISTRY if d.inherited})
        out(f"unknown group {group!r}; the registry's inherited groups: {', '.join(known)}")
        return 1
    if never_effective and level is not Level.ACCOUNT:
        out("--never-effective removes account values only: pass --level account")
        return 1

    def approved(verdict: KeyVerdict) -> bool:
        # A value stored at a level the setting does not accept is removed only when named in --only.
        if verdict.reason == LEVEL_NOT_ACCEPTED:
            return only is not None and verdict.ref.token in only
        return only is None or verdict.ref.token in only

    system = await system_store.get()
    stored_users = sorted(await users.list_users(), key=lambda u: u.user_id)
    # Every account is read by the id it is written under: the active listing (an account's `account_id` field) and
    # the accounts users point at (an inactive one too: its users still inherit from it). A listed account no read by
    # that id finds is stored under another document id, so neither the resolver nor a write reaches it by this id.
    listed = {a.account_id for a in await accounts.list_all_accounts()}
    by_id: Dict[str, Any] = {}
    unaddressable: List[str] = []
    for account_id in sorted(listed | {u.account_id for u in stored_users if u.account_id}):
        account = await accounts.get_account(account_id)
        if account is not None:
            by_id[account_id] = account
        elif account_id in listed:
            unaddressable.append(account_id)

    summary = Summary(accounts=len(by_id), users=len(stored_users))
    out(f"group {group}: keys {', '.join(d.key for d in decls)}; "
        f"{'APPLY' if apply else 'dry run'}{'' if only is None else ', only ' + ', '.join(sorted(only))}"
        f"{'' if level is None else ', level ' + level.value}{', never effective: every stored value goes' if never_effective else ''}")
    out(f"SYSTEM level stores {len(system.entries)} entr{'y' if len(system.entries) == 1 else 'ies'}")
    for account_id in unaddressable:
        out(f"account {account_id[:8]}: listed, but its document is stored under another id; skipped")

    plans: List[Tuple[DocumentPlan, Callable[[FieldUpdates], Any]]] = []
    account_after: Dict[str, Optional[UserBotConfig]] = {}
    for account_id in sorted(by_id):
        defaults = account_level(by_id[account_id])
        verdicts = (plan_never_effective(decls, defaults, built_in, system) if never_effective
                    else plan_level(decls, Level.ACCOUNT, defaults, built_in, system))
        plan = DocumentPlan(Level.ACCOUNT, account_id, account_id, verdicts,
                            [] if never_effective else _reported(defaults, decls, built_in))
        account_after[account_id] = after_strip(defaults, plan.verdicts, approved)
        if level is not Level.USER:
            plans.append((plan, lambda updates, a=account_id: accounts.compare_and_set_fields(a, updates)))
    for user in stored_users if level is not Level.ACCOUNT else []:
        after = account_after.get(user.account_id) if user.account_id else None
        plan = DocumentPlan(Level.USER, user.user_id, user.account_id,
                            plan_level(decls, Level.USER, user.config, built_in, system, after),
                            _reported(user.config, decls, built_in))
        plans.append((plan, lambda updates, u=user.user_id: users.compare_and_set_fields(u, updates)))

    for plan, write in plans:
        await _run_document(plan, write, apply=apply, approved=approved, summary=summary, out=out)

    out(f"summary: {summary.accounts} accounts ({len(unaddressable)} more listed under another document id, "
        f"skipped), {summary.users} users read; {summary.documents_storing} documents "
        f"store a value of the group; {summary.to_strip} keys to strip, {summary.kept} kept as real overrides; "
        f"{summary.reported} reported fields; {summary.unaccepted} values stored at a level the setting does not accept "
        f"(removed only with --only)")
    if apply:
        out(f"applied: {summary.stripped} keys stripped in {summary.documents_written} documents; "
            f"{summary.refused} documents refused")
    else:
        out("dry run: nothing written; pass --apply to write")
    return 2 if summary.refused else 0


async def _run_document(plan: DocumentPlan, write: Callable[[FieldUpdates], Any], *, apply: bool,
                        approved: Callable[[KeyVerdict], bool], summary: Summary, out: Callable[[str], Any]) -> None:
    if not plan.verdicts and not plan.reported:
        return
    who = f"{plan.level.value} {plan.doc_id[:8]}"
    if plan.level is Level.USER:
        who += f" (account {plan.account_id[:8] if plan.account_id else '-'})"
    out(who)
    if plan.verdicts:
        summary.documents_storing += 1
    for verdict in plan.verdicts:
        if verdict.reason == LEVEL_NOT_ACCEPTED:
            summary.unaccepted += 1
            word = "remove (named in --only)" if approved(verdict) else "reported (removed only with --only)"
            out(f"  {verdict.ref.token}: stored {verdict.stored!r}, {LEVEL_NOT_ACCEPTED} -> {word}")
            continue
        summary.to_strip += int(verdict.strip)
        summary.kept += int(not verdict.strip)
        word = "strip" if verdict.strip else "keep (a real override)"
        if verdict.reason is not None:
            word = f"strip ({verdict.reason})"
        if verdict.strip and not approved(verdict):
            word = f"{word} (not in --only: left)"
        out(f"  {verdict.ref.token}: stored {_plain(verdict.stored)!r}, inherited {_plain(verdict.inherited)!r} "
            f"({verdict.inherited_from}) -> {word}")
    for name, value in plan.reported:
        summary.reported += 1
        out(f"  {name}: stored {_plain(value)!r} -> reported (not stripped here)")
    updates = {v.path: (v.stored, UNSET) for v in plan.verdicts if v.strip and approved(v)}
    if not apply or not updates:
        return
    if await write(updates):
        summary.stripped += len(updates)
        summary.documents_written += 1
        out(f"  written: {len(updates)} removed")
    else:
        summary.refused += 1
        out("  refused: a value changed since it was read; nothing written for this document")


async def _main(group: str, apply: bool, only: Optional[Set[str]], level: Optional[Level] = None,
                never_effective: bool = False) -> int:
    env_config = EnvironmentConfig()
    db = async_client()
    account_repo = FirestoreAccountRepository(db_client=db, collection_name=env_config.account_collection_name)
    return await strip_inherited(
        FirestoreUserRepository(db, env_config, account_repo), account_repo,
        FirestoreSystemConfigStore(db, env_config.system_config_collection),
        build_built_in_config(consolidation_settings(env_config)),
        group=group, apply=apply, only=only, level=level, never_effective=never_effective)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--group", required=True, help="the registry group, e.g. access or models")
    parser.add_argument("--apply", action="store_true", help="write; without it the script only prints")
    parser.add_argument("--only", action="append", metavar="TOKEN",
                        help="strip only this setting (key or key:member); repeatable")
    parser.add_argument("--level", choices=[Level.ACCOUNT.value, Level.USER.value],
                        help="plan this level only (default: accounts, then users)")
    parser.add_argument("--never-effective", action="store_true",
                        help="with --level account: remove every stored value of the group, equal or not")
    args = parser.parse_args()
    sys.exit(asyncio.run(_main(args.group, args.apply, set(args.only) if args.only else None,
                               Level(args.level) if args.level else None, args.never_effective)))
