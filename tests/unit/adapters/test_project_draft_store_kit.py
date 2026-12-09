"""ProjectDraftRepository kit (decision project_owner_texts_by_draft.md): the docstring of
`src/ports/project_draft_repository.py` checked against `FirestoreProjectDraftRepository` on `kit_db`, with the index
refusal ON (the adapter issues no query). Assertions are on the raw stored documents and on what `get_draft` returns;
the port's own code allocation (`store_draft`) runs over the adapter.

`_adapter(db)` is the one place the adapter is constructed.
"""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.adapters import firestore_project_draft_repository
from src.adapters.firestore_project_draft_repository import FirestoreProjectDraftRepository
from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind
from src.domain.project_owner_text import OwnerTextPayload
from src.ports.project_draft_repository import MAX_CODE_ATTEMPTS
from tests.support.clock_instants import UTC_MIDNIGHT, pin_datetime

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
COL = "eval_project_drafts"
NOW = UTC_MIDNIGHT.utc


def _adapter(db) -> FirestoreProjectDraftRepository:
    return FirestoreProjectDraftRepository(db, SimpleNamespace(project_drafts_collection=COL))


class Store:
    def __init__(self, kit_db) -> None:
        self.db = kit_db(indexes=INDEXES_FILE)
        self.repo = _adapter(self.db)

    @property
    def docs(self) -> dict:
        return self.db.collection(COL).docs


@pytest.fixture
def store(monkeypatch, kit_db):
    pin_datetime(monkeypatch, firestore_project_draft_repository, NOW)
    return Store(kit_db)


def draft(user_id: str = "u1", text: str = "Purpose: ship the garden plan.", **over) -> ProjectDraft:
    fields = dict(user_id=user_id, slug="garden-plan", kind=ProjectDraftKind.BRIEF,
                  reason="The owner set the purpose today.", origin=DraftOrigin.FOLD, generation=2, fold_id="fold-a",
                  payload=OwnerTextPayload(text=text, base="3f2a", heading="Brief"))
    fields.update(over)
    return ProjectDraft(**fields)


async def test_create_stores_every_field_and_a_seven_day_expiry(store):
    # The project's title (ENGINEERING.md § 8 "Names") is set, so its round trip is seen; untitled, it is stored None.
    assert await store.repo.create_draft("u1", "ab12", draft(title="Garden plan")) is True
    assert store.docs == {"u1:ab12": {
        "user_id": "u1", "slug": "garden-plan", "kind": "brief", "reason": "The owner set the purpose today.",
        "origin": "fold", "generation": 2, "fold_id": "fold-a", "title": "Garden plan",
        "payload": {"text": "Purpose: ship the garden plan.", "base": "3f2a", "heading": "Brief", "subproject": None},
        "created_at": NOW, "expires_at": NOW + timedelta(days=7)}}
    assert await store.repo.get_draft("u1", "ab12") == draft(title="Garden plan")
    assert await store.repo.create_draft("u1", "cd34", draft()) is True
    assert store.docs["u1:cd34"]["title"] is None and await store.repo.get_draft("u1", "cd34") == draft()


async def test_a_second_create_of_one_code_returns_false_and_keeps_the_first_draft(store):
    assert await store.repo.create_draft("u1", "ab12", draft()) is True
    assert await store.repo.create_draft("u1", "ab12", draft(text="Another purpose.")) is False
    assert (await store.repo.get_draft("u1", "ab12")).payload.text == "Purpose: ship the garden plan."


async def test_a_draft_is_invisible_to_another_user_and_one_code_of_two_users_is_two_drafts(store):
    await store.repo.create_draft("u1", "ab12", draft())
    assert await store.repo.create_draft("u2", "ab12", draft("u2", kind=ProjectDraftKind.RULES)) is True
    assert (await store.repo.get_draft("u2", "ab12")).kind is ProjectDraftKind.RULES
    assert await store.repo.get_draft("u3", "ab12") is None
    assert await store.repo.get_draft("u1", "zz99") is None


async def test_an_expired_draft_reads_none_at_the_expiry_instant_and_not_a_second_before(store, monkeypatch):
    await store.repo.create_draft("u1", "ab12", draft())
    pin_datetime(monkeypatch, firestore_project_draft_repository, NOW + timedelta(days=7) - timedelta(seconds=1))
    assert await store.repo.get_draft("u1", "ab12") is not None
    pin_datetime(monkeypatch, firestore_project_draft_repository, NOW + timedelta(days=7))
    assert await store.repo.get_draft("u1", "ab12") is None
    assert "u1:ab12" in store.docs                      # reading never deletes: the backend's TTL sweep does


@pytest.mark.h1_only("a naive datetime written raw (tzinfo=None): the real client stores it as UTC, only the fake returns it naive")
async def test_a_naive_expiry_is_read_as_utc(store):
    await store.repo.create_draft("u1", "ab12", draft())
    store.docs["u1:ab12"] = {**store.docs["u1:ab12"], "expires_at": NOW.replace(tzinfo=None) - timedelta(days=1)}
    assert await store.repo.get_draft("u1", "ab12") is None


async def test_a_corrupt_draft_or_one_without_an_expiry_reads_as_stored(store):
    await store.repo.create_draft("u1", "ab12", draft())
    stored = dict(store.docs["u1:ab12"])
    store.docs["u1:ab12"] = {k: v for k, v in stored.items() if k != "expires_at"}
    assert await store.repo.get_draft("u1", "ab12") == draft()
    store.docs["u1:ab12"] = {**stored, "kind": "log"}                    # a kind this code does not know
    assert await store.repo.get_draft("u1", "ab12") is None


async def test_delete_removes_the_draft_and_a_missing_one_is_not_an_error(store):
    await store.repo.create_draft("u1", "ab12", draft())
    await store.repo.create_draft("u2", "ab12", draft("u2"))
    await store.repo.delete_draft("u1", "ab12")
    await store.repo.delete_draft("u1", "never-created")
    assert list(store.docs) == ["u2:ab12"]


async def test_store_draft_takes_the_first_free_code_of_its_user_and_gives_up_after_the_cap(store):
    await store.repo.create_draft("u1", "ab12", draft(text="Taken."))
    codes = iter(["ab12", "cd34"])
    assert await store.repo.store_draft(draft(), lambda: next(codes)) == "cd34"
    assert (await store.repo.get_draft("u1", "cd34")) == draft()
    assert (await store.repo.get_draft("u1", "ab12")).payload.text == "Taken."
    drawn = []
    assert await store.repo.store_draft(draft(), lambda: drawn.append("ab12") or "ab12") is None
    assert len(drawn) == MAX_CODE_ATTEMPTS and sorted(store.docs) == ["u1:ab12", "u1:cd34"]


# --- the projects specialist's proposal records (the repeat guard and the latest proposal of a place) --------------

async def test_a_proposal_is_claimed_once_and_again_only_after_it_expired(store, monkeypatch):
    assert await store.repo.claim_proposal("u1", "k1") is True
    assert await store.repo.claim_proposal("u1", "k1") is False
    assert await store.repo.claim_proposal("u2", "k1") is True       # another owner's record
    assert store.docs["u1#proposal#k1"] == {"created_at": NOW, "expires_at": NOW + timedelta(days=7)}
    later = NOW + timedelta(days=7)
    pin_datetime(monkeypatch, firestore_project_draft_repository, later)
    assert await store.repo.claim_proposal("u1", "k1") is True       # expired, not yet swept
    assert store.docs["u1#proposal#k1"]["expires_at"] == later + timedelta(days=7)


async def test_the_latest_proposal_of_a_place_replaces_the_earlier_one_and_expires(store, monkeypatch):
    assert await store.repo.current_proposal("u1", "slack:C1") is None
    await store.repo.set_current_proposal("u1", "slack:C1", "ab12")
    await store.repo.set_current_proposal("u1", "slack:C1", "cd34")
    assert await store.repo.current_proposal("u1", "slack:C1") == "cd34"
    assert await store.repo.current_proposal("u2", "slack:C1") is None
    assert store.docs["u1#current#slack:C1"] == {"code": "cd34", "created_at": NOW,
                                                  "expires_at": NOW + timedelta(days=7)}
    pin_datetime(monkeypatch, firestore_project_draft_repository, NOW + timedelta(days=7))
    assert await store.repo.current_proposal("u1", "slack:C1") is None


async def test_a_proposal_record_is_never_read_as_a_draft(store):
    await store.repo.set_current_proposal("u1", "slack:C1", "ab12")
    assert await store.repo.get_draft("u1", "current#slack:C1") is None
