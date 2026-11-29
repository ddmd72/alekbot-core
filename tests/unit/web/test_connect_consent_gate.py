"""The consent gate of `GET /auth/connect/<kind>` (decisions/consent_records_and_legal_pages.md): a kind that reads user
data starts its OAuth only with a current consent, else the user returns to `/cabinet?consent=<kind>` and no flow is
stored; the drive sheet's transcription choice rides the flow to the new connection."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlparse

import pytest
from quart import Quart

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.domain.consent import CURRENT_VERSIONS, ConsentKind, ConsentRecord
from src.domain.user import UserProfile
from src.web.cabinet_auth import ACCESS_COOKIE
from src.web.oauth_app import create_oauth_blueprint
from tests.support.firestore_eval import EvalDb, eval_transactions
from tests.unit.web.connect_world import ALEX, ConnectWorld

NOW = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)
# connector kind -> the consent it needs
GATED = {"gmail": ConsentKind.MAIL, "google_drive": ConsentKind.DRIVE, "microsoft_onedrive": ConsentKind.DRIVE}


class GateWorld:
    def __init__(self, monkeypatch) -> None:
        self.world = ConnectWorld(monkeypatch, drives=True)
        db = EvalDb()
        self.users = FirestoreUserRepository(db, SimpleNamespace(domain_users_collection="reg_users", is_production=False),
                                             FirestoreAccountRepository(db, "reg_accounts"))
        self.app = Quart("gate")
        w = self.world
        self.app.register_blueprint(create_oauth_blueprint(
            auth_service=Mock(), cabinet_sessions=w.kit.verifier, device_sessions=w.kit.device_sessions,
            auth_registry=Mock(), auth_config=SimpleNamespace(oauth_redirect_uri="https://service.example/auth/callback"),
            connect_service=w.connect_service, connectors=w.registry, user_repo=self.users))

    async def consent(self, *kinds: ConsentKind, version=None) -> None:
        user = UserProfile(user_id=ALEX, account_id="acct-1", consents={
            k.value: ConsentRecord(version or CURRENT_VERSIONS[k], NOW) for k in kinds})
        await self.users.create_user(user)

    async def get(self, path: str):
        async with self.app.test_client() as client:
            client.set_cookie("localhost", ACCESS_COOKIE, self.world.session())
            return await client.get(path)

    async def start(self, kind: str, query: str = ""):
        self.world._flow_kind = kind
        resp = await self.get(f"/auth/connect/{kind}{query}")
        state = parse_qs(urlparse(resp.headers.get("Location", "")).query).get("state", [""])[0]
        return resp, state


@pytest.fixture
def gate(monkeypatch):
    with eval_transactions():
        yield GateWorld(monkeypatch)


@pytest.mark.parametrize("kind", GATED)
async def test_without_a_consent_no_oauth_starts_and_the_user_goes_back_to_the_cabinet(gate, kind):
    await gate.consent()
    resp, state = await gate.start(kind)
    assert (resp.status_code, resp.headers["Location"]) == (302, f"/cabinet?consent={kind}")
    assert state == "" and gate.world.flows == {}


@pytest.mark.parametrize("kind", GATED)
async def test_an_older_version_of_the_consent_is_not_a_consent(gate, kind):
    await gate.consent(GATED[kind], version="2026-11-01")
    resp, _ = await gate.start(kind)
    assert resp.headers["Location"] == f"/cabinet?consent={kind}"
    assert gate.world.flows == {}


@pytest.mark.parametrize("kind", GATED)
async def test_with_the_current_consent_the_oauth_starts(gate, kind):
    await gate.consent(GATED[kind])
    resp, state = await gate.start(kind)
    assert resp.status_code == 302 and state
    assert not resp.headers["Location"].startswith("/cabinet")
    assert len(gate.world.flows) == 1


async def test_the_gmail_consent_does_not_open_a_drive(gate):
    await gate.consent(ConsentKind.MAIL, ConsentKind.TERMS)
    resp, _ = await gate.start("google_drive")
    assert resp.headers["Location"] == "/cabinet?consent=google_drive"


@pytest.mark.parametrize("kind", ["microsoft_todo"])
async def test_a_kind_that_reads_no_user_data_starts_without_a_consent(gate, kind):
    await gate.consent()
    resp, state = await gate.start(kind)
    assert resp.status_code == 302 and state
    assert not resp.headers["Location"].startswith("/cabinet")


@pytest.mark.parametrize("query, expected", [("?intent=add&transcribe=1", True), ("?intent=add", False)])
async def test_the_transcription_choice_reaches_the_new_connection(gate, query, expected):
    await gate.consent(ConsentKind.DRIVE)
    _, state = await gate.start("google_drive", query)
    await gate.world.callback(state)
    (conn,) = await gate.world.drive_connections.list_for_user(ALEX)
    assert conn.transcribe_enabled is expected


async def test_a_reconnect_keeps_the_stored_transcription_value(gate):
    await gate.consent(ConsentKind.DRIVE)
    _, state = await gate.start("google_drive", "?intent=add&transcribe=1")
    await gate.world.callback(state)
    (first,) = await gate.world.drive_connections.list_for_user(ALEX)
    await gate.world.drive_connections.set_transcribe(ALEX, first.connection_id, False)
    _, state = await gate.start("google_drive", "?transcribe=1")
    await gate.world.callback(state)
    (again,) = await gate.world.drive_connections.list_for_user(ALEX)
    assert again.connection_id == first.connection_id and again.transcribe_enabled is False
