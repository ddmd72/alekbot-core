"""The Cabinet's Inbox connections routes (`cabinet_inbox_connections.py`) over the real `MCPAuthorizationService` on the
evaluating Firestore, with grants minted through consent and code exchange (the intake test's world), and the real
`/inbox-mcp` app for the token check. Callers come from the invented cast: Alex (`u1`, account `a1`) and Clara (`u2`);
the connection is the client "Claude", bound to the `money_transaction` box."""
import json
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


# ------------------------------------------------------------------------------------------------ inbox keys
#
# The Connections block's keys over the intake test's `KeyWorld` (the real `InboxKeyService` over the real store on the
# evaluating Firestore, the real `/inbox-mcp` app). Labels are neutral technical words.

from tests.unit.composition.test_inbox_intake_mcp_setup import KeyWorld  # noqa: E402


class LockedPin:
    async def facts_open(self, user_id: str, account_id: str, session_id: str) -> bool:
        return False


class KeyPage:
    def __init__(self, user: str = "u1", account: str = "a1", facts_pin: Any = None, keys: bool = True) -> None:
        self.world = KeyWorld()
        verifier, self.headers = cabinet_session_for(user, account)
        self.app = Quart("test_cabinet_inbox_keys")
        self.app.register_blueprint(create_user_cabinet_blueprint(
            invite_service=MagicMock(), cabinet_sessions=verifier, user_repo=MagicMock(), fact_repo=MagicMock(),
            embedding_service=MagicMock(), connectors=ConnectorRegistry(), mcp_authorization=self.world.mcp,
            language_service=Language("en"), localization=LocalizationService(FileLocalizationAdapter()),
            facts_pin=facts_pin, inbox_keys=self.world.keys if keys else None))
        self.client = self.app.test_client()

    async def mint(self, body: Any) -> Any:
        return await self.client.post(BASE, json=body, headers=self.headers)

    async def list(self) -> Any:
        return await self.client.get(BASE, headers=self.headers)

    async def revoke(self, grant_id: str) -> Any:
        return await self.client.delete(f"{BASE}/{grant_id}", headers=self.headers)


async def test_a_key_is_minted_once_listed_beside_the_grants_and_sends():
    page = KeyPage()
    grant = await page.world.grant(box=MONEY)
    resp = await page.mint({"box": MONEY, "label": "  bank-sync "})
    minted = await resp.get_json()
    assert resp.status_code == 201
    assert (minted["label"], minted["box"], minted["box_name"]) == ("bank-sync", MONEY, "Money transactions")
    assert minted["key"].startswith("alekik_") and len(minted["key"]) == 50
    assert minted["key"] not in str(page.world.stored_keys())          # stored as its digest only

    body = await (await page.list()).get_json()
    assert body["key_boxes"] == [{"box": MONEY, "box_name": "Money transactions"}]
    oauth, key = body["connections"]
    assert oauth["kind"] == "oauth" and oauth["client_name"] == "Bank feed"
    assert key == {"kind": "key", "grant_id": minted["grant_id"], "label": "bank-sync", "box": MONEY,
                   "box_name": "Money transactions", "granted_at": NOW.isoformat(), "last_active": None}
    assert minted["key"] not in json.dumps(body)                      # the list never shows a key again

    assert answered(await page.world.put(minted["key"], INVOICE)) == texts.envelope_answers(
        [Verdict(IntakeAnswer.ACCEPTED)])
    [_, used] = (await (await page.list()).get_json())["connections"]
    assert used["last_active"] == NOW.isoformat()
    assert answered(await page.world.put(grant, INVOICE)) == texts.envelope_answers([Verdict(IntakeAnswer.ACCEPTED)])


@pytest.mark.parametrize("body, error", [
    ({"box": PARCEL, "label": "sms-forward"}, "box_not_allowed"),       # the parcel box admits no key
    ({"box": "voice_note", "label": "sms-forward"}, "box_not_allowed"),
    ({"label": "sms-forward"}, "box_not_allowed"),
    ({"box": MONEY, "label": "   "}, "label_invalid"),
    ({"box": MONEY, "label": "x" * 61}, "label_invalid"),
    ({"box": MONEY}, "label_invalid"),
    (["bank-sync"], "invalid_body"),
])
async def test_a_refused_mint_answers_400_with_its_code_and_stores_nothing(body, error):
    page = KeyPage()
    resp = await page.mint(body)
    assert resp.status_code == 400 and await resp.get_json() == {"error": error}
    assert page.world.stored_keys() == {}


async def test_a_deleted_key_is_gone_from_the_list_and_refused_at_the_door():
    page = KeyPage()
    one = await (await page.mint({"box": MONEY, "label": "bank-sync"})).get_json()
    two = await (await page.mint({"box": MONEY, "label": "sms-forward"})).get_json()
    resp = await page.revoke(one["grant_id"])
    assert resp.status_code == 200 and await resp.get_json() == {"revoked": True}
    assert [c["label"] for c in (await (await page.list()).get_json())["connections"]] == ["sms-forward"]
    assert (await page.world.call(one["key"], INVOICE)).status_code == 401
    assert answered(await page.world.put(two["key"], INVOICE)) == texts.envelope_answers(
        [Verdict(IntakeAnswer.ACCEPTED)])


async def test_another_users_key_cannot_be_deleted_or_seen():
    alex = KeyPage()
    theirs = await alex.world.keys.mint("u2", "a2", MONEY, "sms-forward")
    resp = await alex.revoke(theirs.record.connection_id)
    assert resp.status_code == 404 and await resp.get_json() == {"error": "not_found"}
    assert len(alex.world.stored_keys()) == 1
    assert (await (await alex.list()).get_json())["connections"] == []
    # the same user under another account is a foreign key too
    other_account = await alex.world.keys.mint("u1", "a9", MONEY, "bank-sync")
    assert (await alex.revoke(other_account.record.connection_id)).status_code == 404
    assert len(alex.world.stored_keys()) == 2


async def test_a_locked_facts_pin_answers_facts_locked_on_mint_only_while_list_and_delete_answer():
    # Settings → Inbox (owner, 2026-12-17): the list and a revoke are settings and take no PIN; a mint keeps it.
    page = KeyPage(facts_pin=LockedPin())
    minted = await page.world.mint()
    stored_before = dict(page.world.stored_keys())
    refused = await page.mint({"box": MONEY, "label": "sms-forward"})
    stored_after_mint = dict(page.world.stored_keys())
    listed = await page.list()
    revoked = await page.revoke(minted.record.connection_id)
    assert [r.status_code for r in (refused, listed, revoked)] == [403, 200, 200]
    assert await refused.get_json() == {"error": "facts_locked"}
    assert len(stored_before) == 1 and stored_after_mint == stored_before   # the refused mint stored nothing
    assert [(c["kind"], c["label"]) for c in (await listed.get_json())["connections"]] == [("key", "bank-sync")]
    assert await revoked.get_json() == {"revoked": True}
    assert page.world.stored_keys() == {}


async def test_with_the_pin_locked_the_list_and_a_revoke_answer_by_their_own_logic():
    page = KeyPage(facts_pin=LockedPin())
    await page.world.grant(box=MONEY)
    minted = await page.world.keys.mint("u1", "a1", MONEY, "bank-sync")

    listed = await page.list()
    body = await listed.get_json()
    assert listed.status_code == 200
    assert [c["kind"] for c in body["connections"]] == ["oauth", "key"]
    assert body["key_boxes"] == [{"box": MONEY, "box_name": "Money transactions"}]

    assert (await page.revoke("no-such-grant")).status_code == 404
    revoked = await page.revoke(minted.record.connection_id)
    assert revoked.status_code == 200 and await revoked.get_json() == {"revoked": True}
    assert page.world.stored_keys() == {}


async def test_with_the_pin_locked_the_list_and_revoke_still_refuse_an_anonymous_caller():
    page = KeyPage(facts_pin=LockedPin())
    minted = await page.world.keys.mint("u1", "a1", MONEY, "bank-sync")

    assert (await page.client.get(BASE)).status_code == 401
    resp = await page.client.delete(f"{BASE}/{minted.record.connection_id}")
    assert resp.status_code == 401
    assert len(page.world.stored_keys()) == 1


async def test_without_the_key_service_a_mint_answers_501_and_no_key_boxes_are_offered():
    page = KeyPage(keys=False)
    resp = await page.mint({"box": MONEY, "label": "bank-sync"})
    assert resp.status_code == 501 and await resp.get_json() == {"error": "not_available"}
    assert set(await (await page.list()).get_json()) == {"connections"}


async def test_a_failing_key_store_answers_the_fixed_500(monkeypatch):
    page = KeyPage()

    async def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("store down")

    monkeypatch.setattr(page.world.keys, "mint", boom)
    resp = await page.mint({"box": MONEY, "label": "bank-sync"})
    assert resp.status_code == 500 and "store down" not in (await resp.get_data(as_text=True))


async def test_the_mint_route_refuses_an_anonymous_caller():
    page = KeyPage()
    assert (await page.client.post(BASE, json={"box": MONEY, "label": "bank-sync"})).status_code == 401
    assert page.world.stored_keys() == {}
