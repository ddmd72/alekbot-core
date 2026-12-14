"""The owner inbox's delivery ledger for tests: the real `FirestoreInboxDeliveryLedger` over an evaluating database (H1),
its collection mapped to its declared group, so a query no declared index serves is refused as Firestore refuses it.

`owner_inbox_delivery_store(db=None)`: the kit passes `kit_db(indexes=INDEXES_FILE, groups=GROUPS)`; service tests pass
nothing and get a fresh `EvalDb` (the precedent: `tests/support/owner_inbox_store.py`).
"""
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Optional

from src.adapters.firestore_owner_inbox_delivery_ledger import FirestoreInboxDeliveryLedger
from tests.support.firestore_eval import EvalDb

INDEXES_FILE = Path(__file__).resolve().parents[2] / "config" / "firestore.indexes.json"
DELIVERIES = "eval_owner_inbox_deliveries"
GROUPS: Dict[str, str] = {DELIVERIES: "development_owner_inbox_deliveries"}


class OwnerInboxDeliveryStore:
    """The database and the ledger on it, with the raw stored documents."""

    def __init__(self, db: Any, ledger: FirestoreInboxDeliveryLedger) -> None:
        self.db = db
        self.ledger = ledger

    @property
    def docs(self) -> dict:
        return self.db.collection(DELIVERIES).docs


def owner_inbox_delivery_store(db: Optional[Any] = None) -> OwnerInboxDeliveryStore:
    db = db if db is not None else EvalDb(indexes=INDEXES_FILE, groups=GROUPS)
    env = SimpleNamespace(owner_inbox_delivery_collection=DELIVERIES)
    return OwnerInboxDeliveryStore(db, FirestoreInboxDeliveryLedger(db, env))
