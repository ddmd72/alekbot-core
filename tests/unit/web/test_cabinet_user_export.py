"""GET /api/user/export: a signed-in user's ZIP, closed by the facts PIN like the facts routes, streamed from the real
export service (tests/support/user_data_export_world.py)."""
import io
import json
import zipfile
from typing import Any, Optional
from unittest.mock import MagicMock

from quart import Quart

from src.composition.connector_registry import ConnectorRegistry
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
