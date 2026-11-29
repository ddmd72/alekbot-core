"""SystemConfigStore — the stored SYSTEM level of configuration (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3): one document whose
entries are the settings the system owner set over the built-in defaults, each with the built-in it was set over.

Holds for every method:
- Tenancy: one global document; no account or user scope.
- Paths: an entry's path is its declaration's path (`setting_registry.SettingDeclaration.path`: `field` or
  `field.<member>`); a member never contains a dot.
- Errors: backend errors propagate (the resolver reads a raise as "no SYSTEM level", RFC §4.4).
"""
from abc import ABC, abstractmethod
from typing import Mapping, Tuple, Union

from ..domain.config_resolution import SystemEntry, SystemLevel
from ..domain.field_update import Unset


class SystemConfigStore(ABC):

    @abstractmethod
    async def get(self) -> SystemLevel:
        """The level as stored now. A missing document is an empty level, never an error."""

    @abstractmethod
    async def compare_and_set(self, updates: Mapping[str, Tuple[object, Union[SystemEntry, Unset]]]) -> bool:
        """In one transaction: for every path, the stored entry's value (None when the path holds no entry) must equal
        the expected value; then each path is written with its new entry, or removed for `UNSET`. False, and nothing
        written, when any stored value differs. A first write creates the document."""
