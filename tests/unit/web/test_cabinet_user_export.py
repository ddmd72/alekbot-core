"""GET /api/user/export: a signed-in user's ZIP, closed by the facts PIN like the facts routes, streamed from the real
export service (tests/support/user_data_export_world.py)."""
import io
import json
import zipfile
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from quart import Quart

from src.composition.connector_registry import ConnectorRegistry
from src.domain.user_data_export import PASSPHRASE_MIN_LENGTH
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import cabinet_session_for
from tests.support.user_data_export_world import ALEX, ALEX_ACC, CARD_VECTOR, ExportWorld

PATH = "/api/user/export"


class Pin:
    def __init__(self, open_: bool) -> None:
        self.open_ = open_

    async def facts_open(self, user_id: str, account_id: str, session_id: str) -> bool:
        return self.open_


async def client_for(service: Any, facts_pin: Optional[Any] = None):
    verifier, headers = cabinet_session_for(ALEX, ALEX_ACC)
    app = Quart("test_cabinet_user_export")
    app.register_blueprint(create_user_cabinet_blueprint(
        invite_service=MagicMock(), cabinet_sessions=verifier, user_repo=MagicMock(), fact_repo=MagicMock(),
        embedding_service=MagicMock(), connectors=ConnectorRegistry(), facts_pin=facts_pin, user_data_export=service))
    return app.test_client(), headers


async def seeded_world() -> ExportWorld:
    world = ExportWorld()
    await world.seed_alex()
    return world


async def test_the_export_is_a_zip_attachment_of_the_users_files():
    world = await seeded_world()
    client, headers = await client_for(world.service, Pin(True))

    response = await client.get(PATH, headers=headers)

    assert response.status_code == 200 and response.mimetype == "application/zip"
    assert response.headers["Content-Disposition"].startswith('attachment; filename="alek-export-')
    assert response.headers["Content-Disposition"].endswith('.zip"')
    archive = zipfile.ZipFile(io.BytesIO(await response.get_data()))
    assert archive.testzip() is None
    assert set(archive.namelist()) >= {"manifest.json", "profile.json", "memory/facts.jsonl", "mail/indexed_emails.jsonl"}
    mail = json.loads(archive.read("mail/indexed_emails.jsonl").decode("utf-8").splitlines()[0])
    assert mail["data"]["card_vector"] == CARD_VECTOR
    assert json.loads(archive.read("manifest.json"))["user_id"] == ALEX


async def test_a_locked_facts_pin_session_gets_403_facts_locked_and_nothing_is_read():
    world = await seeded_world()
    reads = []
    original = world.source.documents
    world.source.documents = lambda *a, **k: reads.append(a) or original(*a, **k)    # type: ignore[method-assign]
    client, headers = await client_for(world.service, Pin(False))

    response = await client.get(PATH, headers=headers)

    assert response.status_code == 403 and (await response.get_json()) == {"error": "facts_locked"}
    assert reads == []


async def test_a_user_without_a_pin_passes_the_guard():
    world = await seeded_world()
    client, headers = await client_for(world.service, None)
    assert (await client.get(PATH, headers=headers)).status_code == 200


async def test_without_the_service_the_route_answers_501():
    client, headers = await client_for(None, None)
    assert (await client.get(PATH, headers=headers)).status_code == 501


async def test_a_session_is_required():
    world = await seeded_world()
    client, _ = await client_for(world.service, None)
    assert (await client.get(PATH)).status_code == 401


ENCRYPTED = "/api/user/export/encrypted"
PASSPHRASE = "test-passphrase-0000"


@pytest.mark.slow
async def test_the_encrypted_export_streams_an_age_file_with_the_download_headers():
    world = await seeded_world()
    client, headers = await client_for(world.service, Pin(True))

    response = await client.post(ENCRYPTED, headers=headers, json={"passphrase": PASSPHRASE})

    assert response.status_code == 200 and response.mimetype == "application/octet-stream"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Content-Disposition"].startswith('attachment; filename="alek-export-')
    assert response.headers["Content-Disposition"].endswith('.zip.age"')
    assert (await response.get_data()).startswith(b"age-encryption.org/v1\n-> scrypt ")


async def test_the_plain_export_still_answers_after_the_encrypted_one_was_added():
    world = await seeded_world()
    client, headers = await client_for(world.service, Pin(True))
    response = await client.get(PATH, headers=headers)
    assert response.status_code == 200 and response.mimetype == "application/zip"


@pytest.mark.parametrize("body,code", [
    ({"passphrase": "x" * (PASSPHRASE_MIN_LENGTH - 1)}, "weak_passphrase"),
    ({}, "bad_request"),
    ({"passphrase": 123456789012345}, "bad_request"),
    ({"passphrase": None}, "bad_request"),
    (["test-passphrase-0000"], "bad_request"),
    ("test-passphrase-0000", "bad_request"),
])
async def test_a_refused_encrypted_export_is_400_before_anything_is_streamed(body, code):
    world = await seeded_world()
    client, headers = await client_for(world.service, Pin(True))

    response = await client.post(ENCRYPTED, headers=headers, json=body)

    assert response.status_code == 400 and response.mimetype == "application/json"
    answer = await response.get_json()
    assert answer["error"] == code
    assert ("min_length" in answer) == (code == "weak_passphrase")
    assert answer.get("min_length", PASSPHRASE_MIN_LENGTH) == PASSPHRASE_MIN_LENGTH


async def test_a_body_that_is_not_json_is_400_bad_request():
    world = await seeded_world()
    client, headers = await client_for(world.service, Pin(True))
    response = await client.post(ENCRYPTED, headers=headers, data=b"passphrase=test-passphrase-0000")
    assert response.status_code == 400 and (await response.get_json()) == {"error": "bad_request"}


async def test_a_passphrase_that_is_not_valid_text_is_400_bad_passphrase():
    world = await seeded_world()
    client, headers = await client_for(world.service, Pin(True))
    raw = b'{"passphrase": "lone-surrogate-\\ud800-here"}'    # a JSON escape for a lone surrogate

    response = await client.post(ENCRYPTED, headers={**headers, "Content-Type": "application/json"}, data=raw)

    assert response.status_code == 400 and (await response.get_json()) == {"error": "bad_passphrase"}


async def test_the_encrypted_export_needs_a_session_an_open_pin_and_the_service():
    world = await seeded_world()
    client, headers = await client_for(world.service, Pin(False))
    body = {"passphrase": PASSPHRASE}
    assert (await client.post(ENCRYPTED, json=body)).status_code == 401
    locked = await client.post(ENCRYPTED, headers=headers, json=body)
    assert locked.status_code == 403 and (await locked.get_json()) == {"error": "facts_locked"}
    bare, bare_headers = await client_for(None, Pin(True))
    assert (await bare.post(ENCRYPTED, headers=bare_headers, json=body)).status_code == 501
