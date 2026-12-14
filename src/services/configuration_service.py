"""
Configuration Service: the user's, the account's and the SYSTEM configuration resolved over the levels
SYSTEM → ACCOUNT → USER (domain/config_resolution.py; CONFIG_OVERRIDE_HIERARCHY_RFC).
"""
import time
from typing import Callable, Optional

from ..domain.account_level import account_level
from ..domain.config_resolution import BuiltInConfig, EffectiveConfig, SystemLevel, resolve
from ..domain.owner_inbox_policy import InboxSettings
from ..domain.owner_inbox_settings import inbox_settings_of
from ..ports.account_repository import AccountRepository
from ..ports.system_config_store import SystemConfigStore
from ..ports.user_repository import UserRepository
from ..utils.logger import logger
from ..domain.account_log_id import short_account_id


# How long a process trusts its cached SYSTEM level (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3): the main service's write
# service invalidates the cache on every write; a process that never sees that write re-reads after this age.
SYSTEM_LEVEL_MAX_AGE_S = 60.0


class ConfigurationService:
    """The resolved configuration of a user, an account or the SYSTEM level alone: a setting stored at USER
    (UserProfile.config) beats ACCOUNT (BillingAccount.account_defaults), which beats the stored SYSTEM level, which
    beats the built-in (`resolve`). Every consumer reads the resolved value, never a stored level."""

    def __init__(self, *, user_repo: UserRepository, account_repo: AccountRepository, built_in: BuiltInConfig,
                 system_store: Optional[SystemConfigStore] = None,
                 monotonic: Callable[[], float] = time.monotonic) -> None:
        self._user_repo = user_repo
        self._account_repo = account_repo
        self._built_in = built_in
        # None: no stored SYSTEM level (a container built without the store resolves over the built-in alone).
        self._system_store = system_store
        self._monotonic = monotonic
        # The cached SYSTEM level and when it was read; never read before = older than any maximum age.
        self._system_cached = SystemLevel()
        self._system_read_at = float("-inf")
        # Bumped by every invalidation; a read that began before one does not write its result back (src/services/CLAUDE.md).
        self._system_epoch = 0

    @property
    def built_in(self) -> BuiltInConfig:
        """The built-in floor every resolution starts from."""
        return self._built_in

    def invalidate_system_level(self) -> None:
        """Forget the cached SYSTEM level; the next resolution reads the store (the admin service's write calls it)."""
        self._system_epoch += 1
        self._system_read_at = float("-inf")

    async def _system_level(self) -> SystemLevel:
        """The stored SYSTEM level, cached for `SYSTEM_LEVEL_MAX_AGE_S` or until invalidated; the store's errors
        propagate and are never cached."""
        if self._system_store is None:
            return SystemLevel()
        if self._monotonic() - self._system_read_at < SYSTEM_LEVEL_MAX_AGE_S:
            return self._system_cached
        epoch = self._system_epoch
        level = await self._system_store.get()
        if epoch == self._system_epoch:
            self._system_cached, self._system_read_at = level, self._monotonic()
        return level

    async def effective_for(self, user_id: str) -> EffectiveConfig:
        """The user's configuration resolved over USER, ACCOUNT, the stored SYSTEM level and the built-in
        (domain/config_resolution.py); the user and the account are read fresh on every call. A failed read is logged as
        a warning and never fails closed (owner decision): a failed SYSTEM read skips only the stored SYSTEM level (USER
        → ACCOUNT → built-in), so an outage of the system document never lifts a user's or an account's own setting; a
        failed user or account read resolves the SYSTEM level over the built-in."""
        try:
            system = await self._system_level()
        except Exception as e:
            logger.warning(f"⚙️ effective_for({user_id}): reading the SYSTEM level failed ({type(e).__name__}); "
                           f"resolving without it")
            system = SystemLevel()
        try:
            user = await self._user_repo.get_user(user_id)
            account = await self._account_repo.get_account(user.account_id) if user and user.account_id else None
        except Exception as e:
            logger.warning(f"⚙️ effective_for({user_id}): reading the configuration failed ({type(e).__name__}); "
                           f"the SYSTEM defaults apply")
            return resolve(self._built_in, None, None, system)
        return resolve(self._built_in, account_level(account), user.config if user else None, system)

    async def resolve(self, user_id: str, type_id: str) -> InboxSettings:
        """One owner inbox type's settings for the user, resolved field by field over the levels, read fresh on every
        call (`InboxSettingsPort`: an edit applies at the next tick). An unregistered type raises `LookupError`."""
        return inbox_settings_of(await self.effective_for(user_id), type_id)

    async def effective_for_system(self) -> EffectiveConfig:
        """The stored SYSTEM level over the built-in, with no account or user level: what a SYSTEM-only reader takes
        (the consolidation window of every session; the budget alert's threshold of an account without its own, which
        the usage increment reads from the account itself). Served from the cached SYSTEM level (`SYSTEM_LEVEL_MAX_AGE_S`,
        dropped by `invalidate_system_level`), so a caller per message reads the store at most once per maximum age.
        A failed read is logged as a warning and resolves the built-in."""
        try:
            system = await self._system_level()
        except Exception as e:
            logger.warning(f"⚙️ effective_for_system: reading the SYSTEM level failed ({type(e).__name__}); "
                           f"the built-in applies")
            system = SystemLevel()
        return resolve(self._built_in, None, None, system)

    async def effective_for_account(self, account_id: str) -> EffectiveConfig:
        """The account's configuration resolved over ACCOUNT, the stored SYSTEM level and the built-in, with no user
        level: what an account-wide reader takes (the biographical cache's limits, which only SYSTEM and ACCOUNT set).
        The account is read fresh; a failed read is logged as a warning and resolves the SYSTEM level over the
        built-in, as `effective_for` does."""
        try:
            system = await self._system_level()
        except Exception as e:
            logger.warning(f"⚙️ effective_for_account({short_account_id(account_id)}): reading the SYSTEM level failed "
                           f"({type(e).__name__}); resolving without it")
            system = SystemLevel()
        try:
            account = await self._account_repo.get_account(account_id)
        except Exception as e:
            logger.warning(f"⚙️ effective_for_account({short_account_id(account_id)}): reading the account failed "
                           f"({type(e).__name__}); the SYSTEM defaults apply")
            return resolve(self._built_in, None, None, system)
        return resolve(self._built_in, account_level(account), None, system)
