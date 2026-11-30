"""The Cabinet's consent routes (decisions/consent_records_and_legal_pages.md): `GET /api/consents` and
`POST /api/consents/<kind>`, over the real user repository on the evaluating Firestore fake, behind the Cabinet gate."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from quart import Quart

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.composition.connector_registry import ConnectorRegistry
from src.domain.consent import CURRENT_VERSIONS, ConsentKind
from src.domain.user import UserProfile
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import cabinet_session_for
from tests.support.firestore_eval import EvalDb

USERS = "reg_users"


@pytest.fixture
async def world():
    db = EvalDb()
    repo = FirestoreUserRepository(db, SimpleNamespace(domain_users_collection=USERS, is_production=False),
                                   FirestoreAccountRepository(db, "reg_accounts"))
    await repo.create_user(UserProfile(user_id="usr-1", account_id="acc-1", email="alex@example.com"))
    verifier, bearer = cabinet_session_for("usr-1", "acc-1")
    app = Quart("consents")
    app.register_blueprint(create_user_cabinet_blueprint(
        invite_service=MagicMock(), cabinet_sessions=verifier, user_repo=repo, fact_repo=MagicMock(),
        embedding_service=MagicMock(), connectors=ConnectorRegistry()))
    return SimpleNamespace(db=db, repo=repo, client=app.test_client(), auth=bearer)


async def test_a_new_user_has_accepted_nothing(world):
    resp = await world.client.get("/api/consents", headers=world.auth)
    body = await resp.get_json()
    assert resp.status_code == 200
    assert set(body) == {"terms", "mail", "drive"}
    assert sorted(body, key=lambda kind: body[kind]["position"]) == ["terms", "mail", "drive"]   # the Cabinet's order
    assert body["mail"] == {"current_version": "2026-12-01", "accepted_version": None, "accepted_at": None,
                             "current": False, "position": 1, "connectors": ["gmail"]}


async def test_each_consent_names_the_connector_kinds_it_covers(world):
    body = await (await world.client.get("/api/consents", headers=world.auth)).get_json()
    assert body["terms"]["connectors"] == []
    assert body["drive"]["connectors"] == ["microsoft_onedrive", "google_drive"]


async def test_accepting_stores_the_record_and_the_list_shows_it(world):
    resp = await world.client.post("/api/consents/mail", headers=world.auth, json={"version": "2026-12-01"})
    assert resp.status_code == 200
    stored = world.db.collection(USERS).docs["usr-1"]["consents"]
    assert set(stored) == {"mail"} and stored["mail"]["version"] == "2026-12-01"
    listed = await (await world.client.get("/api/consents", headers=world.auth)).get_json()
    assert listed["mail"]["current"] is True and listed["mail"]["accepted_at"]
    assert listed["terms"]["current"] is False and listed["drive"]["current"] is False


async def test_a_second_consent_keeps_the_first(world):
    for kind in (ConsentKind.TERMS, ConsentKind.DRIVE):     # each kind's current version: the test outlives a bump
        resp = await world.client.post(f"/api/consents/{kind.value}", headers=world.auth,
                                       json={"version": CURRENT_VERSIONS[kind]})
        assert resp.status_code == 200, kind
    assert set(world.db.collection(USERS).docs["usr-1"]["consents"]) == {"terms", "drive"}


async def test_a_version_that_is_not_the_current_one_is_409_and_stores_nothing(world):
    resp = await world.client.post("/api/consents/terms", headers=world.auth, json={"version": "2026-11-01"})
    assert resp.status_code == 409
    assert (await resp.get_json())["current_version"] == "2026-12-02"
    assert not world.db.collection(USERS).docs["usr-1"].get("consents")


async def test_an_unknown_kind_is_404(world):
    resp = await world.client.post("/api/consents/cookies", headers=world.auth, json={"version": "2026-12-01"})
    assert resp.status_code == 404


async def test_a_body_that_is_not_an_object_is_400(world):
    resp = await world.client.post("/api/consents/terms", headers=world.auth, json=["2026-12-01"])
    assert resp.status_code == 400


@pytest.mark.parametrize("method, path", [("get", "/api/consents"), ("post", "/api/consents/terms")])
async def test_an_anonymous_caller_is_refused(world, method, path):
    resp = await getattr(world.client, method)(path, json={"version": "2026-12-01"})
    assert resp.status_code == 401
    assert not world.db.collection(USERS).docs["usr-1"].get("consents")
