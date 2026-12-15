"""InboxKeyStore kit: the docstring of `src/ports/inbox_key_store.py` checked against `FirestoreInboxKeyStore` over
`kit_db` (the evaluating Firestore fake with index refusal on in the unit suite, the test database in the cloud gate).
Assertions are on what readers return and on the raw stored documents. Labels are neutral technical words.
"""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.api_core.exceptions import AlreadyExists

from src.adapters.firestore_inbox_key_store import FirestoreInboxKeyStore
from src.domain.inbox_key import InboxKey
from tests.support.clock_instants import UTC_MIDNIGHT

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
KEYS = "eval_owner_inbox_keys"
T0 = UTC_MIDNIGHT.utc


def key(digest: str = "k" * 64, **changes) -> InboxKey:
    base = dict(key_digest=digest, connection_id="conn-1", user_id="usr-1", account_id="acc-1",
                box="money_transaction", label="bank-sync", created_at=T0)
    base.update(changes)
    return InboxKey(**base)


@pytest.fixture
def db(kit_db):
    return kit_db(indexes=INDEXES_FILE, groups={KEYS: "development_owner_inbox_keys"})


@pytest.fixture
def store(db) -> FirestoreInboxKeyStore:
    return FirestoreInboxKeyStore(db, SimpleNamespace(inbox_keys_collection=KEYS))


async def test_a_key_is_stored_under_its_digest_without_the_digest_or_any_raw_key(store, db):
    await store.create(key())
    assert db.collection(KEYS).docs == {"k" * 64: {
        "connection_id": "conn-1", "user_id": "usr-1", "account_id": "acc-1", "box": "money_transaction",
        "label": "bank-sync", "created_at": T0, "last_used_at": None}}
    assert await store.get("k" * 64) == key()
    assert await store.get("m" * 64) is None and await store.get("") is None


async def test_a_digest_is_never_overwritten(store):
    await store.create(key())
    with pytest.raises(AlreadyExists):
        await store.create(key(label="sms-forward"))
    assert (await store.get("k" * 64)).label == "bank-sync"


async def test_the_list_is_the_users_own_oldest_first(store):
    await store.create(key("b" * 64, connection_id="conn-2", created_at=T0 + timedelta(minutes=1), label="sms-forward"))
    await store.create(key("a" * 64))
    await store.create(key("c" * 64, connection_id="conn-3", user_id="usr-2", account_id="acc-2"))
    assert [k.connection_id for k in await store.list_keys("usr-1")] == ["conn-1", "conn-2"]
    assert [k.connection_id for k in await store.list_keys("usr-2")] == ["conn-3"]
    assert await store.list_keys("usr-3") == []


async def test_a_delete_takes_the_users_key_of_that_account_only(store):
    await store.create(key())
    await store.create(key("b" * 64, connection_id="conn-2"))
    assert await store.delete("usr-2", "acc-1", "conn-1") is False             # another user
    assert await store.delete("usr-1", "acc-2", "conn-1") is False             # another account
    assert await store.delete("usr-1", "acc-1", "conn-9") is False             # no such connection
    assert await store.delete("usr-1", "acc-1", "") is False
    assert await store.get("k" * 64) is not None
    assert await store.delete("usr-1", "acc-1", "conn-1") is True
    assert await store.get("k" * 64) is None                                   # revoked = gone
    assert [k.connection_id for k in await store.list_keys("usr-1")] == ["conn-2"]
    assert await store.delete("usr-1", "acc-1", "conn-1") is False             # already gone


async def test_touch_stamps_the_last_use_and_never_recreates_a_deleted_key(store, db):
    await store.create(key())
    await store.touch("k" * 64, T0 + timedelta(minutes=5))
    assert (await store.get("k" * 64)).last_used_at == T0 + timedelta(minutes=5)
    await store.touch("m" * 64, T0 + timedelta(minutes=6))
    await store.touch("", T0 + timedelta(minutes=6))
    assert set(db.collection(KEYS).docs) == {"k" * 64}
