"""CoachingPackStorePort kit: the promises of `src/ports/coaching_pack_store_port.py` and the layout of
`src/adapters/firestore_coaching_pack_store.py`, on `kit_db`. Assertions are on the raw stored documents and on what the
store returns. The packs are invented and hold no language: the store reads nothing of what a type keeps."""
import asyncio
from dataclasses import replace
from datetime import datetime

import pytest

from src.adapters.firestore_coaching_pack_store import FirestoreCoachingPackStore
from src.domain.coaching.stored_pack import AddOutcome, PackNotStored, PackPassport, PassportBroken, StoredPack

PACKS = "eval_packs"
FIRST = StoredPack(code="tt", version=3, names=("testish", "toyish"), layout=1, about={"layers": [{"name": "one"}]},
                   ids=("G02", "G01"),
                   parts={"sounds": ({"id": "G02", "fields": {"correct from": "A1", "note": "a · b"}},),
                          "grammar-a1": ({"id": "G01", "uses": ["G02"]},)})
SECOND = replace(FIRST, version=5, names=("testish",), ids=("G02", "G01", "G03"))


@pytest.fixture
def db(kit_db):
    return kit_db()


@pytest.fixture
def store(db):
    return FirestoreCoachingPackStore(db, PACKS)


def _passport(db, code="tt"):
    return {k: v for k, v in db.collection(PACKS).docs[code].items() if k != "updated_at"}


def _versions(db):
    return db.collection(f"{PACKS}/tt/versions").docs


async def test_a_version_is_stored_whole_under_its_names_and_read_back_equal(db, store):
    assert await store.passports() == ()
    assert await store.add(FIRST, 0) is AddOutcome.ADDED
    assert _passport(db) == {"code": "tt", "names": ["testish", "toyish"], "highest": 3, "in_force": {"1": 3}}
    assert isinstance(db.collection(PACKS).docs["tt"]["updated_at"], datetime)
    version = dict(_versions(db)["3"])
    assert isinstance(version.pop("created_at"), datetime)
    assert version == {"version": 3, "layout": 1, "about": {"layers": [{"name": "one"}]}, "ids": ["G02", "G01"],
                       "parts": ["sounds", "grammar-a1"]}
    parts = db.collection(f"{PACKS}/tt/versions/3/parts").docs
    assert sorted(parts) == ["grammar-a1", "sounds"]
    assert parts["grammar-a1"] == {"part": "grammar-a1", "records": [{"id": "G01", "uses": ["G02"]}]}

    read = await store.version("tt", 3)
    assert read == FIRST and list(read.parts) == ["sounds", "grammar-a1"]
    assert await store.passports() == (PackPassport("tt", ("testish", "toyish"), 3, {1: 3}),)


async def test_a_later_version_takes_force_and_the_names_and_the_earlier_one_stays(db, store):
    await store.add(FIRST, 0)
    before = dict(_versions(db)["3"])
    assert await store.add(SECOND, 3) is AddOutcome.ADDED
    assert _passport(db) == {"code": "tt", "names": ["testish"], "highest": 5, "in_force": {"1": 5}}
    assert dict(_versions(db)["3"]) == before
    assert await store.version("tt", 3) == replace(FIRST, names=("testish",))       # a pack goes by one set of names


async def test_the_pointer_is_kept_per_layout_by_an_upload_and_by_a_step_back(db, store):
    await store.add(FIRST, 0)
    await store.add(replace(SECOND, layout=2), 3)
    assert _passport(db)["in_force"] == {"1": 3, "2": 5}          # code of layout 1 goes on with version 3
    await store.put_in_force("tt", 3)
    assert _passport(db) == {"code": "tt", "names": ["testish"], "highest": 5, "in_force": {"1": 3, "2": 3}}
    await store.put_in_force("tt", 5)
    assert _passport(db)["in_force"] == {"1": 3, "2": 5}


async def test_a_number_is_never_written_twice(db, store):
    await store.add(FIRST, 0)
    assert await store.add(replace(FIRST, names=("other",), parts={"sounds": ({"id": "G02"},)}), 0) is AddOutcome.ALREADY_THERE
    assert _passport(db)["names"] == ["testish", "toyish"] and await store.version("tt", 3) == FIRST


@pytest.mark.parametrize("expected", [0, 2, 4])
async def test_a_highest_version_other_than_the_one_judged_against_is_a_conflict_and_writes_nothing(db, store, expected):
    await store.add(FIRST, 0)
    before = _passport(db)
    assert await store.add(SECOND, expected) is AddOutcome.CONFLICT
    assert _passport(db) == before and sorted(_versions(db)) == ["3"]


async def test_of_two_uploads_at_once_one_is_added_and_the_other_is_told_to_judge_again(db, store):
    outcomes = await asyncio.gather(store.add(FIRST, 0), store.add(SECOND, 0))
    assert sorted(o.value for o in outcomes) == ["added", "conflict"]
    added = 3 if outcomes[0] is AddOutcome.ADDED else 5
    assert sorted(_versions(db)) == [str(added)] and _passport(db)["highest"] == added


async def test_a_number_not_above_the_highest_judged_against_is_a_programming_error(db, store):
    with pytest.raises(ValueError, match="version 3 is not above 3"):
        await store.add(FIRST, 3)
    assert await store.passports() == ()


async def test_what_is_not_stored_or_not_whole_is_never_answered(db, store):
    for call in (store.version, store.put_in_force):
        with pytest.raises(PackNotStored, match="tt: version 3 is not stored"):
            await call("tt", 3)
    await store.add(FIRST, 0)
    for call in (store.version, store.put_in_force):
        with pytest.raises(PackNotStored, match="tt: version 4 is not stored"):
            await call("tt", 4)
    assert _passport(db)["in_force"] == {"1": 3}
    del db.collection(f"{PACKS}/tt/versions/3/parts").docs["sounds"]
    with pytest.raises(PackNotStored, match="its part sounds is missing"):
        await store.version("tt", 3)


async def test_a_passport_that_cannot_be_read_is_logged_and_takes_no_other_with_it(db, store, caplog):
    await store.add(replace(FIRST, code="zz"), 0)
    await store.add(FIRST, 0)
    db.collection(PACKS).docs["aa"] = {"code": "aa", "names": ["other"], "highest": 1}
    with caplog.at_level("ERROR"):
        assert [passport.code for passport in await store.passports()] == ["tt", "zz"]
    assert "[Packs] a pack is left out: aa: its passport cannot be read" in caplog.text


async def test_one_packs_passport_is_read_or_said_to_be_broken_never_taken_for_none(db, store):
    assert await store.passport("tt") is None
    await store.add(FIRST, 0)
    assert await store.passport("tt") == PackPassport("tt", ("testish", "toyish"), 3, {1: 3})
    db.collection(PACKS).docs["tt"] = {"code": "tt", "names": ["testish"], "highest": 3}
    for call in (store.passport("tt"), store.version("tt", 3), store.add(SECOND, 3), store.put_in_force("tt", 3)):
        with pytest.raises(PassportBroken, match="tt: its passport cannot be read"):
            await call
    del db.collection(PACKS).docs["tt"]
    with pytest.raises(PassportBroken, match="tt: versions are stored, their passport is missing"):
        await store.passport("tt")


async def test_the_versions_stored_are_told_by_number_and_a_document_of_another_name_is_none(db, store):
    assert await store.versions("tt") == ()
    await store.add(replace(FIRST, version=9), 0)
    await store.add(replace(SECOND, version=10), 9)
    _versions(db)["notes"] = {"text": "typed by hand"}
    assert await store.versions("tt") == (9, 10)
