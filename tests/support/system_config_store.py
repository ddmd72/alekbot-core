"""FakeSystemConfigStore — the in-memory twin of `SystemConfigStore` (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3).

A fake with semantics, not a mock: `compare_and_set` compares every path's stored value (None when absent) with the
expected one and writes all paths or none, under one lock. `entries` is the stored level by path, for assertions and
seeding; `writes` counts the successful compare-and-sets.
"""
import asyncio
from typing import Dict, Mapping, Optional, Tuple, Union

from src.domain.config_resolution import SystemEntry, SystemLevel
from src.domain.field_update import UNSET, Unset
from src.ports.system_config_store import SystemConfigStore


class FakeSystemConfigStore(SystemConfigStore):

    def __init__(self, entries: Optional[Mapping[str, SystemEntry]] = None) -> None:
        self.entries: Dict[str, SystemEntry] = dict(entries or {})
        self.writes = 0
        self.reads = 0
        self._lock = asyncio.Lock()

    async def get(self) -> SystemLevel:
        self.reads += 1
        return SystemLevel(self.entries)

    async def compare_and_set(self, updates: Mapping[str, Tuple[object, Union[SystemEntry, Unset]]]) -> bool:
        async with self._lock:
            for path, (expected, _new) in updates.items():
                stored = self.entries.get(path)
                if (None if stored is None else stored.value) != expected:
                    return False
            for path, (_expected, new) in updates.items():
                if new is UNSET:
                    self.entries.pop(path, None)
                else:
                    assert isinstance(new, SystemEntry)
                    self.entries[path] = new
            self.writes += 1
            return True
