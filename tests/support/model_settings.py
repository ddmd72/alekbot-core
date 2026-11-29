"""The models group as the context builder takes it (an `EffectiveConfig`, CONFIG_OVERRIDE_HIERARCHY_RFC §5 S4).

`resolved(user, account=None, system=None)` resolves the given levels over the production built-in floor
(`build_built_in_config()`: the strategy's providers, the default tiers, the thinking and pin members; no catalogue of
models, so no pin is restricted). A test that held a `UserBotConfig` for the builder passes `resolved(config)`: the
user's own level over the built-ins, which is what the builder read before the resolver. `resolving(users)` is the same
per user id, for a runner's `effective_config`.
"""
from functools import lru_cache
from typing import Any, Optional

from src.composition.built_in_config import build_built_in_config
from src.domain.config_resolution import BuiltInConfig, EffectiveConfig, EffectiveFor, SystemLevel, resolve
from src.domain.user import UserBotConfig
from src.services.configuration_service import ConfigurationService


@lru_cache(maxsize=1)
def floor() -> BuiltInConfig:
    return build_built_in_config()


def resolved(user: Optional[UserBotConfig] = None, account: Optional[UserBotConfig] = None,
             system: Optional[SystemLevel] = None) -> EffectiveConfig:
    return resolve(floor(), account, user, system)


class _NoAccounts:
    async def get_account(self, account_id: str) -> None:
        return None


def resolving(users: Any, accounts: Optional[Any] = None) -> EffectiveFor:
    """The `effective_config` a runner takes (`ConfigurationService.effective_for`) over the test's own user store,
    the production floor, no stored SYSTEM level and (by default) no accounts: the model settings a test stores on a
    user's profile resolve to themselves, as the profile alone decided them before the resolver."""
    return ConfigurationService(user_repo=users, account_repo=accounts if accounts is not None else _NoAccounts(),
                                built_in=floor()).effective_for
