"""The Cabinet's Inbox connections routes (`cabinet_inbox_connections.py`) over the real `MCPAuthorizationService` on the
evaluating Firestore, with grants minted through consent and code exchange (the intake test's world), and the real
`/inbox-mcp` app for the token check. Callers come from the invented cast: Alex (`u1`, account `a1`) and Clara (`u2`);
the connection is the client "Claude", bound to the `money_transaction` box."""
from typing import Any

import pytest
from quart import Quart
from unittest.mock import MagicMock

from src.composition.connector_registry import ConnectorRegistry
from src.domain import inbox_intake_texts as texts
from src.domain.mcp import MCPClient
from src.domain.mcp_resource import MCPResource
from src.domain.owner_inbox_intake import IntakeAnswer, RefusalReason, Verdict
from src.domain.ui_messages import UIMessage
from src.domain.user import UserBotConfig, UserProfile
from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.services.localization_service import LocalizationService
from src.services.mcp_authorization_service import AuthorizationParams
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import cabinet_session_for
from tests.support.mcp_gate_fakes import ALLOWED_EMAIL
from tests.unit.composition.test_inbox_intake_mcp_setup import (
    DRIVE, INBOX, INVOICE, MONEY, NOW, PARCEL, REDIRECT, World, answered)

BASE = "/api/user/inbox/connections"


class Language:
    def __init__(self, language: str) -> None:
        self.language = language

    async def resolve_ui_language(self, user_id: str) -> str:
        return self.language


class Page:
    def __init__(self, language: str = "en", user: str = "u1", account: str = "a1") -> None:
        self.world = World()
        self.world.users.profiles["u2"] = UserProfile(user_id="u2", account_id="a2", email=ALLOWED_EMAIL,
                                                      config=UserBotConfig(timezone="Europe/Lisbon"))
        verifier, self.headers = cabinet_session_for(user, account)
        self.app = Quart("test_cabinet_inbox_connections")
        self.app.register_blueprint(create_user_cabinet_blueprint(
            invite_service=MagicMock(), cabinet_sessions=verifier, user_repo=MagicMock(), fact_repo=MagicMock(),
            embedding_service=MagicMock(), connectors=ConnectorRegistry(), mcp_authorization=self.world.mcp,
            language_service=Language(language),
            localization=LocalizationService(FileLocalizationAdapter())))
        self.client = self.app.test_client()

    async def connect(self, box: str = MONEY, user: str = "u1", account: str = "a1", name: str = "Claude",
                      scope: str = "inbox_put", resource: str = INBOX) -> str:
        """An access token of a new connection of `user`, made through consent and code exchange."""
        mcp = self.world.mcp
        client = MCPClient(client_id=f"cli-{name}-{scope}", client_secret="s", client_name=name,
                           redirect_uris=[REDIRECT], scope=scope, created_at=NOW)
        await mcp.save_client(client)
        url = await mcp.build_consent_redirect(client, AuthorizationParams(
            redirect_uri=REDIRECT, code_challenge="c" * 43, scopes=[scope], resource=resource))
        bound = {"box": box} if scope == "inbox_put" else {}
        code, _ = await mcp.issue_auth_code_for_consent(url.split("req=", 1)[1], user_id=user, account_id=account,
                                                        **bound)
        return (await mcp.finalize_auth_code(code)).access_token

    def grant_id(self, token: str) -> str:
        return self.world.mcp.verify_access_token(token, resource=INBOX).grant_id

    async def list(self) -> Any:
        return await self.client.get(BASE, headers=self.headers)

    async def revoke(self, grant_id: str) -> Any:
        return await self.client.delete(f"{BASE}/{grant_id}", headers=self.headers)


async def test_the_list_has_the_live_inbox_grants_of_the_caller_with_the_fields():
    page = Page()
    token = await page.connect()
    revoked = await page.connect(name="Old feed")
    await page.world.mcp.revoke_grant("u1", page.grant_id(revoked))
    await page.connect(box=MONEY, user="u2", account="a2", name="Clara's feed")
    await page.connect(scope="drive_read", resource=DRIVE, name="Drive app")

    resp = await page.list()
    body = await resp.get_json()

    assert resp.status_code == 200 and set(body) == {"connections"}
    [row] = body["connections"]
    assert row["grant_id"] == page.grant_id(token)
    assert (row["client_name"], row["box"], row["box_name"]) == ("Claude", MONEY, "Money transactions")
    assert row["granted_at"] and row["last_active"]


async def test_the_box_name_follows_the_owners_language():
    expected = {"en": "Money transactions", "uk": "Грошові транзакції", "fr": "Transactions financières",
                "es": "Transacciones de dinero"}
    for language, name in expected.items():
        page = Page(language=language)
        await page.connect()
        [row] = (await (await page.list()).get_json())["connections"]
        assert row["box_name"] == name


async def test_a_box_without_a_name_shows_its_type_id():
    page = Page()
    await page.connect(box=PARCEL)
    [row] = (await (await page.list()).get_json())["connections"]
    assert (row["box"], row["box_name"]) == (PARCEL, PARCEL)


async def test_the_money_transaction_type_has_a_name_in_every_language():
    adapter = FileLocalizationAdapter()
    names = {lang: adapter.get_ui_string(lang, UIMessage.OWNER_INBOX_TYPE_MONEY_TRANSACTION)
             for lang in ("en", "uk", "fr", "es")}
    assert all(names.values()) and len(set(names.values())) == 4


async def test_a_revoke_ends_one_connection_and_leaves_the_others():
    page = Page()
    one, two = await page.connect(name="Claude"), await page.connect(name="Second app")

    resp = await page.revoke(page.grant_id(one))

    assert resp.status_code == 200 and await resp.get_json() == {"revoked": True}
    rows = (await (await page.list()).get_json())["connections"]
    assert [r["grant_id"] for r in rows] == [page.grant_id(two)]
    refused = await page.world.put(one, INVOICE)
    # reviewer edit, mailbox: the whole-call refusal names its reason, the connection
    assert refused["isError"] is True
    assert answered(refused) == texts.call_answer(Verdict.refused(RefusalReason.CONNECTION))
    assert page.world.items() == []
    assert answered(await page.world.put(two, INVOICE)) == texts.envelope_answers([Verdict(IntakeAnswer.ACCEPTED)])
    assert len(page.world.items()) == 1


async def test_another_users_grant_and_a_foreign_resource_grant_answer_404_and_write_nothing():
    page = Page()
    theirs = await page.connect(user="u2", account="a2", name="Clara's feed")
    drive = await page.connect(scope="drive_read", resource=DRIVE, name="Drive app")
    mine = await page.connect()

    for foreign in (page.grant_id(theirs),):
        resp = await page.revoke(foreign)
        assert resp.status_code == 404 and await resp.get_json() == {"error": "not_found"}
    drive_id = page.world.mcp.verify_access_token(drive, resource=DRIVE).grant_id
    assert (await page.revoke(drive_id)).status_code == 404
    assert (await page.revoke("no-such-grant")).status_code == 404

    assert page.world.mcp.verify_access_token(theirs, resource=INBOX) is not None
    assert [g.grant_id for g in await page.world.mcp.resource_grants("u2", MCPResource.INBOX)] == [page.grant_id(theirs)]
    assert [g.grant_id for g in await page.world.mcp.resource_grants("u1", MCPResource.INBOX)] == [page.grant_id(mine)]
    assert answered(await page.world.put(theirs, INVOICE)) == texts.envelope_answers([Verdict(IntakeAnswer.ACCEPTED)])


async def test_without_the_service_the_list_is_empty_and_a_revoke_answers_404():
    verifier, headers = cabinet_session_for("u1", "a1")
    app = Quart("test_cabinet_inbox_connections_none")
    app.register_blueprint(create_user_cabinet_blueprint(
        invite_service=MagicMock(), cabinet_sessions=verifier, user_repo=MagicMock(), fact_repo=MagicMock(),
        embedding_service=MagicMock(), connectors=ConnectorRegistry()))
    client = app.test_client()
    assert await (await client.get(BASE, headers=headers)).get_json() == {"connections": []}
    assert (await client.delete(f"{BASE}/g1", headers=headers)).status_code == 404


async def test_the_routes_refuse_an_anonymous_caller():
    page = Page()
    assert (await page.client.get(BASE)).status_code == 401
    assert (await page.client.delete(f"{BASE}/g1")).status_code == 401


async def test_the_chat_picker_and_status_name_the_money_box_too():
    from src.services.owner_inbox_chat import OwnerInboxChat
    adapter = FileLocalizationAdapter()

    def strings(message: UIMessage) -> str:
        return adapter.get_ui_string("en", message)

    assert OwnerInboxChat._type_name(MONEY, strings) == "Money transactions"
