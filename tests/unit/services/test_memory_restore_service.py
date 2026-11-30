"""The memory parts of the restore (src/services/memory_restore_service.py) end to end in the import world
(tests/support/user_data_import_world.py): Alex's confirmed people list, profile answers and facts are exported, the
memory is emptied, and the batches the Cabinet sends when memory is chosen (`memory_batches`) go through the real
`UserDataImportService` into the real stores. The facts part's own cases are in test_user_data_import_service.py."""
import json
from datetime import datetime, timezone

import pytest

from src.domain.confirmed_people import parse_confirmed_people
from src.domain.fact_review_rules import profile_question_id
from src.domain.profile_answers import EMPTY_ANSWERS, PersonAnswer, PlaceAnswer, person_point_key, place_point_key
from src.domain.user_data_import import parse_batch
from tests.support.fact_kit import make_fact
from tests.support.user_data_import_world import ALEX, ALEX_ACC, ImportWorld, memory_batches

OTHER_USER, OTHER_ACC = "usr-2", "acc-2"
AT = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)
HOUSEHOLD = parse_confirmed_people({
    "user": {"name": "Alex Doe", "forms": ["Alex"]},
    "people": [{"name": "Maria Doe", "forms": ["Mia"], "relation": "mother"},
               {"name": "Ana Doe", "forms": [], "relation": "daughter"},
               {"name": "Hanna Doe", "forms": [], "relation": "sister"}]})
ROME_KEY = place_point_key("Rome", "")
DOE_KEY = person_point_key("lin-fact-2", "Doe")


def rome(account: str = ALEX_ACC) -> PlaceAnswer:
    return PlaceAnswer(key=ROME_KEY, city="Rome", country="", resolution="atlas", geonameid="2000",
                       question_id=profile_question_id(account, ROME_KEY), answered_at=AT)


def doe(account: str = ALEX_ACC) -> PersonAnswer:
    return PersonAnswer(key=DOE_KEY, lineage_id="lin-fact-2", mention="Doe", resolution="not_listed",
                        question_id=profile_question_id(account, DOE_KEY), answered_at=AT)


@pytest.fixture
async def world():
    w = ImportWorld()
    await w.seed()
    w.db.collection(w.env.domain_facts_collection).docs.clear()
    await w.people.replace(ALEX_ACC, HOUSEHOLD, "owner_script")
    await w.answers.record(ALEX_ACC, rome())
    await w.answers.record(ALEX_ACC, doe())
    await w.facts.add_fact(make_fact("User has a daughter, Ana", id="fact-1", account=ALEX_ACC, created_by_user_id=ALEX,
                                     lineage_id="lin-fact-1"))
    await w.facts.add_fact(make_fact("mother is Maria", id="fact-2", account=ALEX_ACC, created_by_user_id=ALEX,
                                     lineage_id="lin-fact-2"))
    return w


def forget_memory(world: ImportWorld) -> None:
    for name in (world.env.confirmed_people_collection, world.env.profile_answers_collection,
                 world.env.domain_facts_collection):
        world.db.collection(name).docs.clear()


def logged(world: ImportWorld) -> list:
    """The order the three stores are written in: each create_absent appends its store's name, then runs."""
    log: list = []
    for name, store in (("people", world.people), ("answers", world.answers), ("facts", world.facts)):
        real = store.create_absent

        async def recorded(*args, _real=real, _name=name, **kwargs):
            log.append(_name)
            return await _real(*args, **kwargs)
        store.create_absent = recorded
    return log


async def run(world: ImportWorld, bodies):
    answers = []
    for body in bodies:
        answers.append((body["part"], (await world.service.import_batch(ALEX, ALEX_ACC, parse_batch(body))).to_json()))
    return answers


async def test_into_an_emptied_account_the_list_then_the_answers_then_the_facts_come_back(world):
    archive = await world.archive()
    bodies = memory_batches(archive)
    forget_memory(world)
    log = logged(world)

    answers = await run(world, bodies)

    assert [part for part, _ in answers] == ["confirmed_people", "profile_answers", "facts"]
    assert log == ["people", "answers", "facts"]
    assert answers[0][1]["confirmed_people"] == {"imported": 1, "present": 0, "invalid": 0, "skipped": None}
    assert answers[1][1]["profile_answers"] == {"imported": 1, "present": 0, "invalid": 0, "skipped": None}
    assert answers[2][1]["facts"]["imported"] == 2
    restored = await world.people.get(ALEX_ACC)
    assert restored == HOUSEHOLD and [p.entry_id for p in restored.people] == [1, 2, 3]
    back = await world.answers.get(ALEX_ACC)
    assert back.places == {ROME_KEY: rome()} and back.people == {DOE_KEY: doe()}


async def test_into_the_same_account_with_its_memory_in_place_nothing_is_changed(world):
    archive = await world.archive()
    people_before = dict(world.db.collection(world.env.confirmed_people_collection).docs[ALEX_ACC])
    answers_before = dict(world.db.collection(world.env.profile_answers_collection).docs[ALEX_ACC])

    answers = await run(world, memory_batches(archive))

    assert answers[0][1]["confirmed_people"] == {"imported": 0, "present": 1, "invalid": 0, "skipped": None}
    assert answers[1][1]["profile_answers"] == {"imported": 0, "present": 1, "invalid": 0, "skipped": None}
    assert answers[2][1]["facts"]["present"] == 2
    assert world.db.collection(world.env.confirmed_people_collection).docs[ALEX_ACC] == people_before
    assert world.db.collection(world.env.profile_answers_collection).docs[ALEX_ACC] == answers_before


def foreign(bodies):
    """The same memory as another account's archive (usr-2 of acc-2): every id and owner field moved to acc-2."""
    out = []
    for body in bodies:
        manifest = {**body["manifest"], "user_id": OTHER_USER, "account_id": OTHER_ACC}
        lines = []
        for line in body["lines"]:
            record = json.loads(line)
            data = record["data"]
            if body["part"] == "facts":
                data.update(account_id=OTHER_ACC, created_by_user_id=OTHER_USER)
            else:
                record["id"] = OTHER_ACC
                data["account_id"] = OTHER_ACC
                if body["part"] == "profile_answers":
                    for kind in ("places", "people", "dates"):
                        for answer in data.get(kind) or []:
                            answer["question_id"] = profile_question_id(OTHER_ACC, answer["key"])
            lines.append(json.dumps(record))
        out.append({**body, "manifest": manifest, "lines": lines})
    return out


async def test_another_accounts_memory_lands_whole_in_the_callers_empty_account(world):
    bodies = foreign(memory_batches(await world.archive()))
    forget_memory(world)

    answers = await run(world, bodies)

    assert [a[part]["imported"] for part, a in answers] == [1, 1, 2]
    assert await world.people.get(ALEX_ACC) == HOUSEHOLD
    stored = world.db.collection(world.env.profile_answers_collection).docs
    assert list(stored) == [ALEX_ACC] and stored[ALEX_ACC]["account_id"] == ALEX_ACC
    back = await world.answers.get(ALEX_ACC)
    assert back.places[ROME_KEY].question_id == profile_question_id(ALEX_ACC, ROME_KEY)
    assert back.people[DOE_KEY].question_id == profile_question_id(ALEX_ACC, DOE_KEY)
    assert list(world.db.collection(world.env.confirmed_people_collection).docs) == [ALEX_ACC]
    assert OTHER_ACC not in json.dumps({k: str(v) for k, v in world.snapshot().items()})


async def test_an_invalid_document_writes_nothing_and_the_facts_still_come_back(world):
    bodies = memory_batches(await world.archive())
    forget_memory(world)
    for body in bodies[:2]:
        record = json.loads(body["lines"][0])
        record["id"] = OTHER_ACC                       # not the archive's account
        body["lines"] = [json.dumps(record)]

    answers = await run(world, bodies)

    assert answers[0][1]["confirmed_people"] == {"imported": 0, "present": 0, "invalid": 1, "skipped": None}
    assert answers[1][1]["profile_answers"] == {"imported": 0, "present": 0, "invalid": 1, "skipped": None}
    assert answers[2][1]["facts"]["imported"] == 2
    assert world.db.collection(world.env.confirmed_people_collection).docs == {}
    assert world.db.collection(world.env.profile_answers_collection).docs == {}
    assert await world.people.get(ALEX_ACC) is None and await world.answers.get(ALEX_ACC) == EMPTY_ANSWERS


async def test_the_two_documents_refresh_nothing_and_their_readers_see_them_at_once(world):
    bodies = memory_batches(await world.archive())
    forget_memory(world)

    await run(world, bodies[:2])

    assert world.cache.refreshed == [] and world.embedder.calls == []     # only a facts batch refreshes the cache
    assert await world.people.get(ALEX_ACC) == HOUSEHOLD                 # every reader reads the store fresh
    assert (await world.answers.get(ALEX_ACC)).places[ROME_KEY].geonameid == "2000"
