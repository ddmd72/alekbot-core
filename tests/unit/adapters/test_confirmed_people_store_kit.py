"""Confirmed people store kit (fact profile RFC §4.5): `FirestoreConfirmedPeopleRepository` checked against its port
docstring on the evaluating Firestore fake. Examples come from the invented universe."""
import asyncio

import pytest

from src.adapters.firestore_confirmed_people_repo import FirestoreConfirmedPeopleRepository
from src.domain.confirmed_people import parse_confirmed_people
from tests.support.fact_kit import ACC, OTHER
from tests.support.fact_store import make_env_config

COLLECTION = "eval_confirmed_people"
HOUSEHOLD = parse_confirmed_people({
    "user": {"name": "Alex Doe", "forms": ["Alex", "Bo"]},
    "people": [{"name": "Clara Moreira", "forms": ["Clara"], "relation": "partner"},
               {"name": "Maria Doe", "forms": ["Mariia", "Mia"], "relation": "mother"}]})
SMALLER = parse_confirmed_people({"user": {"name": "Alex Doe", "forms": []}, "people": []})


def env():
    config = make_env_config()
    config.confirmed_people_collection = COLLECTION
    return config


@pytest.fixture
def db(kit_db):
    return kit_db()


@pytest.fixture
def lists(db):
    return FirestoreConfirmedPeopleRepository(db, env())


def docs(db):
    return db.collection(COLLECTION).docs


async def test_replace_then_get_round_trips_the_order_and_the_forms(lists):
    await lists.replace(ACC, HOUSEHOLD, "owner_script")
    assert await lists.get(ACC) == HOUSEHOLD


async def test_the_document_id_is_the_account_id_and_carries_account_source_and_time(db, lists):
    await lists.replace(ACC, HOUSEHOLD, "review_answer")

    assert list(docs(db)) == [ACC]
    stored = docs(db)[ACC]
    assert stored["account_id"] == ACC and stored["source"] == "review_answer"
    assert stored["confirmed_at"] is not None
    assert stored["user"] == {"name": "Alex Doe", "forms": ["Alex", "Bo"]}
    assert [p["name"] for p in stored["people"]] == ["Clara Moreira", "Maria Doe"]


async def test_replace_replaces_the_whole_list(lists):
    await lists.replace(ACC, HOUSEHOLD, "owner_script")
    await lists.replace(ACC, SMALLER, "owner_script")
    assert await lists.get(ACC) == SMALLER


async def test_another_accounts_list_is_neither_touched_nor_read(db, lists):
    await lists.replace(OTHER, SMALLER, "owner_script")
    await lists.replace(ACC, HOUSEHOLD, "owner_script")
    await lists.replace(ACC, SMALLER, "owner_script")

    assert await lists.get(OTHER) == SMALLER
    assert sorted(docs(db)) == sorted([ACC, OTHER])


async def test_no_document_is_none(lists):
    assert await lists.get(ACC) is None


async def test_a_stored_document_that_does_not_parse_raises_and_is_not_none(db, lists):
    docs(db)[ACC] = {"account_id": ACC, "user": {"name": ""}, "people": []}
    with pytest.raises(ValueError):
        await lists.get(ACC)


async def test_a_document_stored_under_another_account_raises(db, lists):
    await lists.replace(OTHER, SMALLER, "owner_script")
    docs(db)[ACC] = dict(docs(db)[OTHER])
    with pytest.raises(ValueError):
        await lists.get(ACC)


async def test_an_unknown_source_raises_before_any_write(db, lists):
    with pytest.raises(ValueError):
        await lists.replace(ACC, HOUSEHOLD, "model_guess")
    assert docs(db) == {}


# -- create_absent: the restore from a data export -------------------------------------------------------------------

RESTORED = parse_confirmed_people({
    "user": {"name": "Alex Doe", "forms": ["Alex"]},
    "people": [{"name": "Maria Doe", "forms": ["Mia"], "relation": "mother", "entry_id": 1},
               {"name": "Ana Doe", "forms": [], "relation": "daughter", "entry_id": 2},
               {"name": "Hanna Doe", "forms": [], "relation": "sister", "entry_id": 4}],
    "next_entry_id": 5})


async def test_create_absent_writes_the_list_with_its_entry_ids_when_the_account_has_none(db, lists):
    assert await lists.create_absent(ACC, RESTORED, "owner_script") is True

    got = await lists.get(ACC)
    assert got == RESTORED
    assert [p.entry_id for p in got.people] == [1, 2, 4] and got.next_entry_id == 5
    stored = docs(db)[ACC]
    assert stored["account_id"] == ACC and stored["source"] == "owner_script" and stored["confirmed_at"] is not None


async def test_create_absent_assigns_the_ids_a_list_without_them_lacks(lists):
    plain = parse_confirmed_people({"user": {"name": "Alex Doe"},
                                    "people": [{"name": "Maria Doe", "relation": "mother"},
                                               {"name": "Hanna Doe", "relation": "sister"}]})
    assert await lists.create_absent(ACC, plain, "review_answer") is True
    got = await lists.get(ACC)
    assert [p.entry_id for p in got.people] == [1, 2] and got.next_entry_id == 3


@pytest.mark.parametrize("stored", [HOUSEHOLD, SMALLER])     # SMALLER: the user entry alone is still the owner's list
async def test_create_absent_never_changes_a_stored_list(db, lists, stored):
    await lists.replace(ACC, stored, "owner_script")
    before = dict(docs(db)[ACC])

    assert await lists.create_absent(ACC, RESTORED, "owner_script") is False

    assert docs(db)[ACC] == before


async def test_create_absent_over_an_unreadable_or_foreign_document_raises_and_writes_nothing(db, lists):
    docs(db)[ACC] = {"account_id": ACC, "user": {"name": ""}, "people": []}
    with pytest.raises(ValueError):
        await lists.create_absent(ACC, RESTORED, "owner_script")
    assert docs(db)[ACC] == {"account_id": ACC, "user": {"name": ""}, "people": []}
    docs(db)[ACC] = {"account_id": OTHER, "user": {"name": "Alex Doe"}, "people": []}
    with pytest.raises(ValueError):
        await lists.create_absent(ACC, RESTORED, "owner_script")


async def test_create_absent_refuses_an_unknown_source_before_any_write(db, lists):
    with pytest.raises(ValueError):
        await lists.create_absent(ACC, RESTORED, "data_restore")
    assert docs(db) == {}


async def test_concurrent_creates_write_one_list_and_the_other_reports_it_present(db, lists):
    db.collection(COLLECTION).yield_on_get = True      # both read the absent document before either writes
    results = await asyncio.gather(lists.create_absent(ACC, RESTORED, "owner_script"),
                                   lists.create_absent(ACC, SMALLER, "owner_script"))
    assert sorted(results) == [False, True]
    assert await lists.get(ACC) == (RESTORED if results[0] else SMALLER)
