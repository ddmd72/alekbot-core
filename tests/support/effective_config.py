"""`resolving(users)` — the `effective_config` callable the services take (`ConfigurationService.effective_for`), built
over the test's own user store with no stored SYSTEM level and no accounts, so a flag a test sets on the user's profile
resolves to itself, as the profile alone decided it before the resolver."""
from typing import Any, Awaitable, Callable, Optional

from src.domain.config_resolution import BuiltInConfig, EffectiveConfig
from src.services.configuration_service import ConfigurationService


class _NoAccounts:
    async def get_account(self, account_id: str) -> None:
        return None


def resolving(users: Any, accounts: Optional[Any] = None) -> Callable[[str], Awaitable[EffectiveConfig]]:
    return ConfigurationService(user_repo=users, account_repo=accounts if accounts is not None else _NoAccounts(),
                                built_in=BuiltInConfig(intent_access={})).effective_for


def built_in_only() -> Any:
    """An async `effective_for` that resolves every user to the built-in defaults, for a test whose `config_service` is a
    `Mock` of the limits it reads and that does not care about the flags."""
    from unittest.mock import AsyncMock
    return AsyncMock(return_value=EffectiveConfig({}))
