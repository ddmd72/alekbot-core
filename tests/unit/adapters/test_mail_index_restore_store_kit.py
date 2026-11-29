"""Store kit: `FirestoreMailIndexRestore` against `src/ports/mail_index_restore_port.py` on the evaluating Firestore fake.
Create-only (a stored mail is never touched; the read and the creates share one transaction per chunk), the vector
stored as the store's vector type with every float as given, chunks past 500, and tenancy refused before any write."""
import pytest
from google.cloud.firestore_v1.vector import Vector

from src.adapters.firestore_mail_index_restore import FirestoreMailIndexRestore
from src.config.environment import EnvironmentConfig
from src.ports.mail_index_restore_port import MailIndexRestorePort
from tests.support.firestore_eval import stored_vector

ENV = EnvironmentConfig()
MAIL = ENV.domain_email_facts_collection
VECTOR = [0.1234567890123456789, -1.5e-7, 3.0, 1e21]


def mail(email_id: str, user: str = "usr-1", **extra):
    return {"user_id": user, "email_id": email_id, "subject": "Lease", "card_state": "carded",
            "card_vector": list(VECTOR), **extra}


@pytest.fixture
def db(kit_db):
    return kit_db()


def test_it_implements_the_port():
    assert issubclass(FirestoreMailIndexRestore, MailIndexRestorePort)


async def test_absent_mails_are_created_with_their_vector_exactly(db):
    created = await FirestoreMailIndexRestore(db, ENV).insert_absent("usr-1", {"usr-1_e1": mail("e1")})

    assert created == (1, 0)
    stored = db.collection(MAIL).docs["usr-1_e1"]
    assert isinstance(stored["card_vector"], Vector) and stored_vector(stored["card_vector"]) == VECTOR
    assert stored["subject"] == "Lease" and stored["card_state"] == "carded"


async def test_a_stored_mail_is_never_overwritten(db):
    await db.collection(MAIL).document("usr-1_e1").set({"user_id": "usr-1", "email_id": "e1", "subject": "Live"})

    created = await FirestoreMailIndexRestore(db, ENV).insert_absent(
        "usr-1", {"usr-1_e1": mail("e1"), "usr-1_e2": mail("e2")})

    assert created == (1, 1)
    assert db.collection(MAIL).docs["usr-1_e1"] == {"user_id": "usr-1", "email_id": "e1", "subject": "Live"}
    assert db.collection(MAIL).docs["usr-1_e2"]["subject"] == "Lease"


async def test_more_than_one_chunk_is_written_whole(db):
    documents = {f"usr-1_e{n}": mail(f"e{n}") for n in range(1203)}
    assert await FirestoreMailIndexRestore(db, ENV).insert_absent("usr-1", documents) == (1203, 0)
    assert len([k for k in db.collection(MAIL).docs if k.startswith("usr-1_")]) == 1203


@pytest.mark.parametrize("doc_id, data", [
    ("usr-2_e1", mail("e1")),                       # another user's id
    ("usr-1_e1", mail("e1", user="usr-2")),         # another user's document under this user's id
])
async def test_another_users_document_is_refused_before_any_write(db, doc_id, data):
    with pytest.raises(ValueError):
        await FirestoreMailIndexRestore(db, ENV).insert_absent("usr-1", {"usr-1_ok": mail("ok"), doc_id: data})
    assert db.collection(MAIL).docs == {}
