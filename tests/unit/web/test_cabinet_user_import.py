"""POST /api/user/import/batch: one JSON batch of the index restore, behind the Cabinet gate and the facts PIN like the
export, with its per-request cap, answered with the batch's counts, over the real import service
(tests/support/user_data_import_world.py)."""
import json
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from quart import Quart

from src.composition.connector_registry import ConnectorRegistry
from src.domain.user_data_import import IMPORT_BATCH_CAP_BYTES
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import cabinet_session_for
from tests.support.user_data_import_world import ALEX, ALEX_ACC, ImportWorld, batches

PATH = "/api/user/import/batch"


class Pin:
    def __init__(self, open_: bool) -> None:
        self.open_ = open_

    async def facts_open(self, user_id: str, account_id: str, session_id: str) -> bool:
        return self.open_


async def client_for(service: Any, facts_pin: Optional[Any] = None, role: str = "owner"):
    verifier, headers = cabinet_session_for(ALEX, ALEX_ACC, role=role)
    app = Quart("test_cabinet_user_import")
    app.register_blueprint(create_user_cabinet_blueprint(
        invite_service=MagicMock(), cabinet_sessions=verifier, user_repo=MagicMock(), fact_repo=MagicMock(),
        embedding_service=MagicMock(), connectors=ConnectorRegistry(), facts_pin=facts_pin, user_data_import=service))
    return app.test_client(), headers


async def reconnected_world():
    world = ImportWorld()
    await world.seed()
    archive = await world.archive()
    await world.purge()
    await world.reconnect()
    return world, {b["part"]: b for b in batches(archive)}


async def test_each_batch_is_imported_and_its_counts_come_back():
    world, bodies = await reconnected_world()
    client, headers = await client_for(world.service, Pin(True))

    answers = {part: await client.post(PATH, headers=headers, json=bodies[part])
               for part in ("mail", "mail_state", "transcripts")}

    assert {p: r.status_code for p, r in answers.items()} == {"mail": 200, "mail_state": 200, "transcripts": 200}
    mail = await answers["mail"].get_json()
    assert mail["mail"] == {"imported": 2, "present": 0, "invalid": 0, "skipped": None}
    assert (await answers["mail_state"].get_json())["mail_state"]["imported"] == 1
    transcripts = await answers["transcripts"].get_json()
    assert transcripts["transcripts"]["imported"] == 2 and transcripts["transcripts"]["skipped_counts"] == {"no_drive": 1}
    assert [(d["kind"], d["result"]) for d in transcripts["drives"]] == [("fake_a", "matched")]
    assert len(world.mail_docs()) == 2


async def test_a_locked_facts_pin_session_gets_403_facts_locked_and_nothing_is_written():
    world, bodies = await reconnected_world()
    client, headers = await client_for(world.service, Pin(False))

    response = await client.post(PATH, headers=headers, json=bodies["mail"])

    assert response.status_code == 403 and (await response.get_json()) == {"error": "facts_locked"}
    assert world.mail_docs() == {}


@pytest.mark.parametrize("size", [
    2_048,             # over the cap: refused on the declared length
    200 * 1024,
])
async def test_a_batch_over_the_cap_is_413_and_nothing_is_written(monkeypatch, size):
    import src.web.user_cabinet_app as cabinet
    monkeypatch.setattr(cabinet, "IMPORT_BATCH_CAP_BYTES", 1_024)
    world, bodies = await reconnected_world()
    client, headers = await client_for(world.service, Pin(True))
    body = {**bodies["mail"], "padding": "x" * size}

    response = await client.post(PATH, headers=headers, json=body)

    assert response.status_code == 413
    assert (await response.get_json()) == {"error": "too_large", "limit_bytes": 1_024}
    assert world.mail_docs() == {}


def test_the_cap_holds_a_batch_the_browser_makes_with_room_to_spare():
    assert IMPORT_BATCH_CAP_BYTES == 8 * 1024 * 1024


async def test_another_users_batch_is_400_wrong_user():
    world, bodies = await reconnected_world()
    client, headers = await client_for(world.service, Pin(True))
    forged = {**bodies["mail"], "manifest": {**bodies["mail"]["manifest"], "user_id": "usr-2"}}

    response = await client.post(PATH, headers=headers, json=forged)

    assert response.status_code == 400 and (await response.get_json()) == {"error": "wrong_user"}
    assert world.mail_docs() == {}


@pytest.mark.parametrize("data", [b"plain text", json.dumps({"part": "mail"}).encode(), b"\xff\xfe"])
async def test_a_body_that_is_no_batch_is_400_bad_format(data):
    world, _ = await reconnected_world()
    client, headers = await client_for(world.service, Pin(True))
    response = await client.post(PATH, headers=headers, data=data)
    assert response.status_code == 400 and (await response.get_json()) == {"error": "bad_format"}


async def test_too_many_lines_is_413():
    world, bodies = await reconnected_world()
    client, headers = await client_for(world.service, Pin(True))
    body = {**bodies["mail"], "lines": bodies["mail"]["lines"] * 251}
    response = await client.post(PATH, headers=headers, json=body)
    assert response.status_code == 413 and (await response.get_json()) == {"error": "too_large"}


async def test_without_the_service_the_route_answers_501():
    client, headers = await client_for(None, None)
    assert (await client.post(PATH, headers=headers, json={})).status_code == 501


async def test_a_session_is_required():
    world, bodies = await reconnected_world()
    client, _ = await client_for(world.service, None)
    assert (await client.post(PATH, json=bodies["mail"])).status_code == 401
    assert world.mail_docs() == {}


async def test_a_batch_the_embedding_service_could_not_take_is_503_embedding_unavailable():
    from src.domain.user_data_import import ImportRefusal, ImportRefused

    class Unavailable:
        async def import_batch(self, *args: Any) -> None:
            raise ImportRefused(ImportRefusal.EMBEDDING_UNAVAILABLE, "embedding service down")

    _, bodies = await reconnected_world()
    client, headers = await client_for(Unavailable(), Pin(True))

    response = await client.post(PATH, headers=headers, json=bodies["mail"])

    assert response.status_code == 503 and (await response.get_json()) == {"error": "embedding_unavailable"}


@pytest.mark.parametrize("part", ["facts", "confirmed_people", "profile_answers"])
async def test_a_memory_part_from_a_member_is_403_owner_only_and_nothing_is_written(part):
    world, bodies = await reconnected_world()
    client, headers = await client_for(world.service, Pin(True), role="member")
    body = {"manifest": bodies["mail"]["manifest"], "part": part, "lines": []}

    response = await client.post(PATH, headers=headers, json=body)

    assert response.status_code == 403 and (await response.get_json()) == {"error": "owner_only"}


async def test_a_mail_part_from_a_member_is_still_imported():
    world, bodies = await reconnected_world()
    client, headers = await client_for(world.service, Pin(True), role="member")
    assert (await client.post(PATH, headers=headers, json=bodies["mail"])).status_code == 200
