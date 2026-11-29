"""The ACCOUNT level as the resolver reads it (CONFIG_OVERRIDE_HIERARCHY_RFC §4.2, §4.3): the account's
`account_defaults` (a sparse `UserBotConfig`) together with the settings the registry stores on the account entity
itself (`Storage.ACCOUNT_ENTITY`: the cost alert threshold, `BillingAccount.daily_cost_limit`).

The resolver reads a level by field name (`config_resolution.level_value`), so the account level is one object of the
level shape that also carries the entity's fields: `AccountLevel`, built by `account_level(account)`. It is only read,
never stored: a write of an entity setting goes to its own path on the account document
(`SettingDeclaration.stored_path`), a write of a level-map setting to `account_defaults.<field>`.
"""
from typing import Any, Dict, Optional

from .billing import BillingAccount
from .setting_registry import REGISTRY, Level, Storage
from .user import UserBotConfig

# The registry fields stored on the account entity (not in its level map).
ENTITY_FIELDS = tuple(d.field for d in REGISTRY if d.storage.get(Level.ACCOUNT) is Storage.ACCOUNT_ENTITY)


class AccountLevel(UserBotConfig):
    """`account_defaults` plus the account entity's settings; each None = not set on this account."""
    daily_cost_limit: Optional[float] = None


def account_level(account: Optional[BillingAccount]) -> Optional[UserBotConfig]:
    """The account's level for the resolver: None for no account, and for an account that stores neither
    `account_defaults` nor an entity setting (no account level, RFC §6.1)."""
    if account is None:
        return None
    entity: Dict[str, Any] = {name: getattr(account, name, None) for name in ENTITY_FIELDS}
    defaults = account.account_defaults
    if all(value is None for value in entity.values()):
        return defaults
    base = defaults.model_dump() if defaults is not None else {}
    return AccountLevel.model_validate({**base, **entity})
