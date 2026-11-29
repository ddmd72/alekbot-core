"""Remove dense residue of one registry group from the ACCOUNT and USER levels (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3).

Until a group's creation paths wrote sparse, every account and user stored that group's keys explicitly, so a SYSTEM or
ACCOUNT edit of such a key reached nobody. For every registry key of the group (`setting_registry.REGISTRY`, the
declarations whose `group` is `admin.group.<group>`) and every level that stores it in its level map, a stored value
is compared with the value the key would inherit without it:

- ACCOUNT (`BillingAccount.account_defaults`): the stored SYSTEM level, else the built-in;
- USER (`UserProfile.config`): the user's account as it stands after its own strip, else SYSTEM, else the built-in.

An equal value is stripped (removing it changes no resolution); a differing one is a real override, kept and listed.
Two more kinds of stored value change no resolution either, each named in its verdict: an invalid value
(`SettingDeclaration.honours`: an integer below its minimum, e.g. a stored 0, which the resolver skips) is stripped; a
value stored at a level the setting does not accept ("not a setting at this level": a user-level biographical cache
limit, an account- or user-level consolidation threshold, which only SYSTEM sets) is reported and removed only when
its token is named in `--only`. Accounts are planned before users. Run a group's strip only after every reader of its keys resolves absence through
the resolver (each slice that moves a group runs it for that group).

    python -m scripts.config.strip_inherited --group access                       # dry run: prints every verdict
    python -m scripts.config.strip_inherited --group memory                       # the memory and context group
    python -m scripts.config.strip_inherited --group access --apply               # strips every equal value
    python -m scripts.config.strip_inherited --group access --apply --only external_tasks_enabled
                                                                                  # strips only the approved keys

Without `--apply` nothing is written. `--only` takes a setting token (`key`, or `key:member` for a family member) and
can repeat; with it, `--apply` strips only those tokens. Each document is one field-level compare-and-set over the
paths it strips (the repositories' `compare_and_set_fields`): a value that changed since the read refuses the whole
document, which is reported and left as it is. The same run lists every stored `provider_preference` (reported only,
never stripped here: it retires in S4/S6). Only the first 8 characters of an id are printed.

Exit code: 0 done (or dry run), 1 an unknown group, 2 at least one document refused.
"""
import argparse
import asyncio
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from scripts._firestore import async_client
from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_system_config_store import FirestoreSystemConfigStore
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.config.environment import EnvironmentConfig
from src.composition.built_in_config import build_built_in_config
from src.config.settings import consolidation_settings
from src.domain.config_resolution import (
    BuiltInConfig, SystemLevel, level_value, resolve_one, with_level_value,
)
from src.domain.field_update import UNSET, FieldUpdates
from src.domain.setting_registry import REGISTRY, Level, SettingDeclaration, SettingRef, Storage, declaration
from src.domain.user import UserBotConfig
from src.ports.account_repository import AccountRepository
from src.ports.system_config_store import SystemConfigStore
from src.ports.user_repository import UserRepository

GROUP_PREFIX = "admin.group."
# Stored fields listed for the owner by every run and never stripped here (RFC §5 S6: retired with the owner).
REPORTED_FIELDS = ("provider_preference",)
INVALID = "invalid"
LEVEL_NOT_ACCEPTED = "not a setting at this level"


@dataclass(frozen=True)
class KeyVerdict:
    """One stored value of the group at one level: what it would inherit without it, and whether it goes."""
    ref: SettingRef
    path: str                   # the dotted path on the stored document
    stored: Any
    inherited: Any
    inherited_from: str         # the Source the inherited value comes from
    reason: Optional[str] = None    # "invalid" / "level not accepted": stripped whatever it equals

    @property
    def strip(self) -> bool:
        if self.reason is not None:
            return True
        return type(self.stored) is type(self.inherited) and self.stored == self.inherited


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


def plan_level(decls: Sequence[SettingDeclaration], level: Level, config: Optional[UserBotConfig],
               built_in: BuiltInConfig, system: SystemLevel,
               account_after: Optional[UserBotConfig] = None) -> List[KeyVerdict]:
    """The verdict of every value `config` stores for `decls` at `level`. What it inherits is resolved without the
    level itself: an account over SYSTEM and the built-in, a user over `account_after` (its account after the
    account's strip) too."""
    verdicts: List[KeyVerdict] = []
    for decl in decls:
        accepted = _stored_in_level_map(decl, level)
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
        if verdict.strip and approved(verdict):
            decl = declaration(verdict.ref.key)
            assert decl is not None
            result = with_level_value(result, decl, verdict.ref.member, None)
    return result


def _reported(config: Optional[UserBotConfig]) -> List[Tuple[str, Any]]:
    if config is None:
        return []
    return [(name, getattr(config, name, None)) for name in REPORTED_FIELDS if getattr(config, name, None) is not None]


async def strip_inherited(users: UserRepository, accounts: AccountRepository, system_store: SystemConfigStore,
                          built_in: BuiltInConfig, *, group: str, apply: bool, only: Optional[Set[str]] = None,
                          out: Callable[[str], Any] = print) -> int:
    decls = declarations_of(group)
    if not decls:
        known = sorted({d.group[len(GROUP_PREFIX):] for d in REGISTRY if d.inherited})
        out(f"unknown group {group!r}; the registry's inherited groups: {', '.join(known)}")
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
        f"{'APPLY' if apply else 'dry run'}{'' if only is None else ', only ' + ', '.join(sorted(only))}")
    out(f"SYSTEM level stores {len(system.entries)} entr{'y' if len(system.entries) == 1 else 'ies'}")
    for account_id in unaddressable:
        out(f"account {account_id[:8]}: listed, but its document is stored under another id; skipped")

    plans: List[Tuple[DocumentPlan, Callable[[FieldUpdates], Any]]] = []
    account_after: Dict[str, Optional[UserBotConfig]] = {}
    for account_id in sorted(by_id):
        defaults = by_id[account_id].account_defaults
        plan = DocumentPlan(Level.ACCOUNT, account_id, account_id,
                            plan_level(decls, Level.ACCOUNT, defaults, built_in, system), _reported(defaults))
        account_after[account_id] = after_strip(defaults, plan.verdicts, approved)
        plans.append((plan, lambda updates, a=account_id: accounts.compare_and_set_fields(a, updates)))
    for user in stored_users:
        after = account_after.get(user.account_id) if user.account_id else None
        plan = DocumentPlan(Level.USER, user.user_id, user.account_id,
                            plan_level(decls, Level.USER, user.config, built_in, system, after), _reported(user.config))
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
            word = "strip (not in --only: left)"
        out(f"  {verdict.ref.token}: stored {verdict.stored!r}, inherited {verdict.inherited!r} "
            f"({verdict.inherited_from}) -> {word}")
    for name, value in plan.reported:
        summary.reported += 1
        out(f"  {name}: stored {value!r} -> reported (not stripped here)")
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


async def _main(group: str, apply: bool, only: Optional[Set[str]]) -> int:
    env_config = EnvironmentConfig()
    db = async_client()
    account_repo = FirestoreAccountRepository(db_client=db, collection_name=env_config.account_collection_name)
    return await strip_inherited(
        FirestoreUserRepository(db, env_config, account_repo), account_repo,
        FirestoreSystemConfigStore(db, env_config.system_config_collection),
        build_built_in_config(consolidation_settings(env_config)),
        group=group, apply=apply, only=only)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--group", required=True, help="the registry group, e.g. access")
    parser.add_argument("--apply", action="store_true", help="write; without it the script only prints")
    parser.add_argument("--only", action="append", metavar="TOKEN",
                        help="strip only this setting (key or key:member); repeatable")
    args = parser.parse_args()
    sys.exit(asyncio.run(_main(args.group, args.apply, set(args.only) if args.only else None)))
