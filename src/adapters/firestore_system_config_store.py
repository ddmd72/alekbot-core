"""Firestore implementation of SystemConfigStore (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3).

Collection `{prefix}system_config_v1` (`EnvironmentConfig.system_config_collection`), one document `system`:
`{"entries": {<path>: {"value": ..., "set_over": ...}}}`. An entry's path is the declaration's path (`field` or
`field.<member>`); it is one key of the `entries` map, escaped by `FieldPath`, so the dot inside a family path never
becomes a nesting level. A missing document is an empty level.

`compare_and_set` reads the document and writes in one transaction: every path's stored value must equal the expected
one, else nothing is written. `UNSET` deletes the entry's field; the first write creates the document.
"""
from typing import Any, Dict, Mapping, Tuple, Union

from google.cloud import firestore
from google.cloud.firestore_v1.field_path import FieldPath

from ..domain.config_resolution import SystemEntry, SystemLevel
from ..domain.field_update import UNSET, Unset
from ..ports.system_config_store import SystemConfigStore
from ..utils.firestore_transaction import run_transaction

DOCUMENT_ID = "system"
ENTRIES = "entries"


class FirestoreSystemConfigStore(SystemConfigStore):

    def __init__(self, db_client: Any, collection_name: str) -> None:
        self.db_client = db_client
        self._ref = db_client.collection(collection_name).document(DOCUMENT_ID)

    async def get(self) -> SystemLevel:
        snapshot = await self._ref.get()
        return _level_of(snapshot.to_dict() if snapshot.exists else None)

    async def compare_and_set(self, updates: Mapping[str, Tuple[object, Union[SystemEntry, Unset]]]) -> bool:
        ref = self._ref

        async def _cas(transaction: Any) -> bool:
            snapshot = await ref.get(transaction=transaction)
            stored = _level_of(snapshot.to_dict() if snapshot.exists else None)
            if any(stored.value(path) != expected for path, (expected, _new) in updates.items()):
                return False
            if snapshot.exists:
                transaction.update(ref, {
                    FieldPath(ENTRIES, path).to_api_repr(): (
                        firestore.DELETE_FIELD if new is UNSET else _stored(new))
                    for path, (_expected, new) in updates.items()})
            else:
                transaction.set(ref, {ENTRIES: {path: _stored(new) for path, (_expected, new) in updates.items()
                                                if new is not UNSET}})
            return True

        written: bool = await run_transaction(self.db_client, _cas, what="system config cas")
        return written


def _stored(entry: Any) -> Dict[str, Any]:
    if not isinstance(entry, SystemEntry):
        raise TypeError(f"a SYSTEM level entry is a SystemEntry, not {type(entry).__name__}")
    return {"value": entry.value, "set_over": entry.set_over}


def _level_of(data: Any) -> SystemLevel:
    entries = (data or {}).get(ENTRIES) or {}
    return SystemLevel({path: SystemEntry(raw.get("value"), raw.get("set_over"))
                        for path, raw in entries.items() if isinstance(raw, Mapping)})
