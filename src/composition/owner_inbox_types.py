"""The owner inbox's type registry: THE registration point a later slice adds one entry to (VOICE_NOTES_RFC §9.2, §9.10).

A declarative tuple, not a `register_type(...)` call, for two reasons. First, the settings floor is built in
`ServiceContainer` long before a type's dependencies exist, so a type's policy must be plain data readable at that
moment; the instance is built later, from `build`. Second, the late-wiring ratchet refuses `register_*`, `attach_*` and
`set_*` calls in composition. One place holds both halves, so a type cannot have settings without an instance definition
or the reverse.

`OWNER_INBOX_TYPES` is empty until a type's slice adds its entry.
"""
from dataclasses import dataclass
from typing import Any, Callable, Optional, Tuple

from ..config.environment import EnvironmentConfig
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..ports.owner_inbox_item_type_port import InboxItemTypePort


@dataclass(frozen=True)
class InboxTypeDeps:
    """What a type's `build` may take; a later slice adds the fields its type needs."""
    db_client: Any
    env_config: EnvironmentConfig


@dataclass(frozen=True)
class InboxTypeRegistration:
    """`policy` is a domain constant of the type (its built-in settings feed the settings floor); `build` makes the type
    from `InboxTypeDeps`, or None when its dependencies are absent in this process."""
    type_id: str
    policy: InboxTypePolicy
    build: Callable[[InboxTypeDeps], Optional[InboxItemTypePort]]


OWNER_INBOX_TYPES: Tuple[InboxTypeRegistration, ...] = ()
