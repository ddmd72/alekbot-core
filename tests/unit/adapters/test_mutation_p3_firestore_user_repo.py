"""Mutation P3: `delete_user` removes the stored document."""
from types import SimpleNamespace

from src.adapters.firestore_user_repo import FirestoreUserRepository
from tests.support.firestore_eval import EvalDb

COL = "eval_users"


async def test_delete_user_removes_the_document():
    db = EvalDb()
    db.collection(COL).docs["usr-1"] = {"user_id": "usr-1"}
    db.collection(COL).docs["usr-2"] = {"user_id": "usr-2"}
    env = SimpleNamespace(domain_users_collection=COL, is_production=False)
    repo = FirestoreUserRepository(db, env, None)
    assert await repo.delete_user("usr-1") is True
    assert set(db.collection(COL).docs) == {"usr-2"}


# --- the tutor binding transactions: the read joins the transaction, the write stamps updated_at ---------------------

from datetime import datetime, timezone

from src.domain.coaching_types.learning.tutor_binding import TutorBinding

_STALE = datetime(2020, 1, 1, tzinfo=timezone.utc)


def _tutor_repo(tutor_project: str):
    db = EvalDb()
    db.collection(COL).docs["usr-1"] = {"user_id": "usr-1", "tutor_project": tutor_project, "updated_at": _STALE}
    env = SimpleNamespace(domain_users_collection=COL, is_production=False)
    return db, FirestoreUserRepository(db, env, None)


async def test_bind_tutor_project_rereads_when_the_user_changed_under_its_transactional_read():
    db, repo = _tutor_repo("vocabulario")
    db.interfere_on_txn_read(COL, "usr-1", {"tutor_project": "palavras"}, after_read=True)

    outcome = await repo.bind_tutor_project("usr-1", "gramatica")

    assert outcome == TutorBinding(bound=True, previous="palavras")
    assert db.collection(COL).docs["usr-1"]["tutor_project"] == "gramatica"


async def test_clear_tutor_project_rereads_when_the_user_changed_under_its_transactional_read():
    db, repo = _tutor_repo("vocabulario")
    db.interfere_on_txn_read(COL, "usr-1", {"tutor_project": "palavras"}, after_read=True)

    assert await repo.clear_tutor_project("usr-1", "vocabulario") is False
    assert db.collection(COL).docs["usr-1"]["tutor_project"] == "palavras"


async def test_bind_tutor_project_stamps_updated_at():
    db, repo = _tutor_repo("vocabulario")

    await repo.bind_tutor_project("usr-1", "palavras")

    stored = db.collection(COL).docs["usr-1"]
    assert stored["tutor_project"] == "palavras"
    assert stored["updated_at"] > _STALE


async def test_clear_tutor_project_stamps_updated_at():
    db, repo = _tutor_repo("vocabulario")

    assert await repo.clear_tutor_project("usr-1", "vocabulario") is True

    stored = db.collection(COL).docs["usr-1"]
    assert "tutor_project" not in stored
    assert stored["updated_at"] > _STALE
