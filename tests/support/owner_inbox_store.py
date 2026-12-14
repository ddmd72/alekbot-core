"""The owner inbox store for tests: the real `FirestoreOwnerInboxRepository` over an evaluating database (H1), its three
collections mapped to their declared groups, so a query no declared index serves is refused as Firestore refuses it.

`owner_inbox_store(db=None)`: `db` is the database to build on: the kit passes `kit_db(indexes=INDEXES_FILE,
groups=GROUPS)` (the test database in the cloud gate); service tests pass nothing and get a fresh `EvalDb` with the index
refusal on. One implementation, no hand-written fake (`tests/CLAUDE.md` "Fakes with semantics"; the memory inbox's
`memory_inbox_store.py` precedent).
"""
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Optional

from src.adapters.firestore_owner_inbox_repository import FirestoreOwnerInboxRepository
from tests.support.firestore_eval import EvalDb

INDEXES_FILE = Path(__file__).resolve().parents[2] / "config" / "firestore.indexes.json"
ITEMS = "eval_owner_inbox"
TOMBSTONES = "eval_owner_inbox_tombstones"
SCHEDULES = "eval_owner_inbox_schedules"
GROUPS: Dict[str, str] = {ITEMS: "development_owner_inbox", TOMBSTONES: "development_owner_inbox_tombstones",
                          SCHEDULES: "development_owner_inbox_schedules"}


def owner_inbox_env() -> SimpleNamespace:
    return SimpleNamespace(owner_inbox_collection=ITEMS, owner_inbox_tombstone_collection=TOMBSTONES,
                           owner_inbox_schedule_collection=SCHEDULES)


class OwnerInboxStore:
    """The database and the repository on it, with the raw stored documents of the three collections."""

    def __init__(self, db: Any, repo: FirestoreOwnerInboxRepository) -> None:
        self.db = db
        self.repo = repo

    @property
    def items(self) -> dict:
        return self.db.collection(ITEMS).docs

    @property
    def tombstones(self) -> dict:
        return self.db.collection(TOMBSTONES).docs

    @property
    def schedules(self) -> dict:
        return self.db.collection(SCHEDULES).docs


def owner_inbox_store(db: Optional[Any] = None) -> OwnerInboxStore:
    db = db if db is not None else EvalDb(indexes=INDEXES_FILE, groups=GROUPS)
    return OwnerInboxStore(db, FirestoreOwnerInboxRepository(db, owner_inbox_env()))
