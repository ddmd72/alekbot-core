"""The owner inbox's intake door `/inbox-mcp` end to end over the real streamable-HTTP app.

The world: the real `MCPAuthorizationService` over `FirestoreMCPClientRepository` on `EvalDb`, minting tokens through
consent and code exchange (each grant bound to one box); the real `InboxIntakeService` over the real `OwnerInboxService`
and owner inbox store (`owner_inbox_store`, evaluating) and the real `FirestoreWindowCounter` on `EvalDb`; the real
`InactiveUserCheck`. Two boxes are served: the real `money_transaction` (its caps lowered here so they can be reached)
and a second box, `parcel_notice`, accepting the same kinds, so "lands in its own box only" has another box to miss.
Results are read from `tools/call` over HTTP; assertions are on the stored items and on the closed answer texts.

Alex Doe is `u1` (account `a1`); the envelopes carry the hardware shop's invoice `FA-0137` (Ferretería El Tornillo Feliz,
249,00 EUR, 15/09/2026) and a Kindle (89 EUR), card `**** 0000`.
"""
import json
import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import httpx
import jwt
import pytest

from src.adapters.firestore_mcp_client_repository import FirestoreMCPClientRepository
from src.adapters.firestore_window_counter import FirestoreWindowCounter
from src.composition import inbox_intake_mcp_setup as iis
from src.composition.drive_mcp_setup import DriveTokenVerifier
from src.composition.mcp_sdk_oauth_provider import MCPSdkOAuthProvider
from src.composition.mcp_setup import SCOPE_OF
from src.composition.memory_inbox_mcp_setup import MemoryInboxTokenVerifier
from src.composition.tasks_mcp_setup import TasksTokenVerifier
from src.domain import inbox_intake_texts as texts
from src.domain.billing import BillingAccount
from src.domain.mcp import MCPClient
from src.domain.money_transaction import MONEY_TRANSACTION_INTAKE, MONEY_TRANSACTION_POLICY, MONEY_TRANSACTION_TYPE_ID
from src.domain.inbox_envelope import TEXT_MAX_CHARS
from src.domain.owner_inbox_intake import (
    IntakeAnswer, IntakeBox, IntakeCaps, InboxIntakeSpec, RefusalReason, Verdict,
)
from src.domain.user import UserBotConfig, UserProfile
from src.services.inactive_user_check import InactiveUserCheck
from src.services.inbox_intake_service import InboxIntakeService
from src.services.mcp_authorization_service import AuthorizationParams, MCPAuthorizationService
from src.domain.inbox_secretary import SecretaryBox
from src.domain.money_inbox_skill_texts import default_money_inbox_skill
from src.services.envelope_box_item_type import EnvelopeBoxItemType
from src.services.owner_inbox_service import OwnerInboxService
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from tests.support.aes_gcm_cipher import AesGcmTestCipher
from tests.support.effective_config import resolving
from tests.support.firestore_eval import EvalDb
from tests.support.mcp_gate_fakes import ALLOWED_EMAIL, FakeWhitelistRepo
from tests.support.owner_inbox_store import owner_inbox_store
from tests.support.recording_task_queue import make_task_queue
from tests.support.task_file_fakes import InMemoryMediaStorage
from tests.unit.domain.test_prohibited_content import VISA

UTC = timezone.utc
NOW = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
BASE = "https://mcp.example.test"
FACTS = f"{BASE}/mcp"
DRIVE = f"{BASE}/drive-mcp"
TASKS = f"{BASE}/tasks-mcp"
MEMORY_INBOX = f"{BASE}/memory-inbox-mcp"
INBOX = f"{BASE}/inbox-mcp"
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
SECRET = "intake-oauth-jwt-secret-0123456789abcdef-xyz"
AUTH = SimpleNamespace(mcp_resource_uri=FACTS, oauth_session_secret=SECRET, mcp_access_token_ttl=3600,
                       mcp_refresh_token_ttl=2592000, mcp_auth_code_ttl=600, mcp_consent_request_ttl=600)
ENV = SimpleNamespace(mcp_oauth_clients_collection="c", mcp_auth_codes_collection="a", mcp_refresh_tokens_collection="r")
MONEY = MONEY_TRANSACTION_TYPE_ID
PARCEL = "parcel_notice"
SHOP = "Ferretería El Tornillo Feliz"
INVOICE = {"source_id": "FA-0137", "occurred_at": "2026-09-15", "amount": "249.00", "currency": "EUR",
           "counterparty": SHOP, "description": "lock cylinder and two key copies", "account": "**** 0000",
           "text": f"{SHOP}, invoice FA-0137 of 15/09/2026: lock cylinder and two key copies, 249,00 EUR IVA incluido"}
KINDLE = {"source_id": "card-kindle", "occurred_at": "2026-10-27T01:00:00+01:00", "amount": "-89", "currency": "eur",
          "account": "**** 0000", "text": "Kindle, 89 EUR, card **** 0000"}
CAPS = IntakeCaps(per_call=3, per_connection_per_day=4, per_box_per_day=6)
PARCEL_BOX = IntakeBox(box=PARCEL, title="Parcel notices", consent_line="Notices about parcels on their way.")


def MoneyTransactionItemType(media: Any, type_id: str = MONEY) -> EnvelopeBoxItemType:
    """The money box's type (the generic envelope box; no run happens here, so no secretary)."""
    return EnvelopeBoxItemType(type_id=type_id, policy=MONEY_TRANSACTION_POLICY, title="Money transactions",
                               box=SecretaryBox("inbox_secretary_money_transaction", default_money_inbox_skill),
                               secretary=None)  # type: ignore[arg-type]


def ParcelType(media: Any) -> EnvelopeBoxItemType:
    """A second box accepting the money box's kinds, so a send has another box to land in by mistake."""
    return MoneyTransactionItemType(media, PARCEL)


SPECS = {
    MONEY: InboxIntakeSpec(box=MONEY_TRANSACTION_INTAKE.box, caps=CAPS, about=MONEY_TRANSACTION_INTAKE.about,
                           accepted=MONEY_TRANSACTION_INTAKE.accepted, recommended=MONEY_TRANSACTION_INTAKE.recommended),
    PARCEL: InboxIntakeSpec(box=PARCEL_BOX, caps=CAPS, about="Parcel notices.",
                            accepted=MONEY_TRANSACTION_INTAKE.accepted, recommended=()),
}


class Users:
    def __init__(self) -> None:
        self.profiles = {"u1": UserProfile(user_id="u1", account_id="a1", email=ALLOWED_EMAIL,
                                           config=UserBotConfig(timezone="Europe/Lisbon"))}

    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return self.profiles.get(user_id)


class Accounts:
    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        return BillingAccount(account_id=account_id, iam_policy={"u1": "owner"}) if account_id == "a1" else None


class Settings:
    def __init__(self, types: Dict[str, Any]) -> None:
        self.types = types

    async def resolve(self, user_id: str, type_id: str):
        return self.types[type_id].policy.settings


class World:
    def __init__(self) -> None:
        self.users = Users()
        self.store = owner_inbox_store()
        self.queue, _ = make_task_queue()
        self.media = InMemoryMediaStorage()
        types = {MONEY: MoneyTransactionItemType(self.media), PARCEL: ParcelType(self.media)}
        self.inbox = OwnerInboxService(store=self.store.repo, types=types, task_queue=self.queue,
                                       settings=Settings(types),
                                       owner_zones=OwnerTimezoneResolver(Accounts(), self.users),  # type: ignore[arg-type]
                                       clock=lambda: NOW)
        self.counter = FirestoreWindowCounter(EvalDb(), SimpleNamespace(worker_task_dedup_collection="rates"))
        self.intake = InboxIntakeService(inbox=self.inbox, specs=SPECS, counter=self.counter, media=self.media,
                                         clock=lambda: NOW)
        self.whitelist = FakeWhitelistRepo()
        self.mcp = MCPAuthorizationService(
            FirestoreMCPClientRepository(EvalDb(), ENV, cipher=AesGcmTestCipher(), digest_key=bytes(range(32))),
            jwt_secret=SECRET, mcp_resource_uri=FACTS, drive_resource_uri=DRIVE, scope_of=SCOPE_OF,
            consent_base_url=f"{BASE}/mcp/consent", allowed_redirect_hosts=("claude.ai",), user_repo=self.users,  # type: ignore[arg-type]
            whitelist_repo=self.whitelist, effective_config=resolving(self.users),  # type: ignore[arg-type]
            inbox_boxes=(MONEY_TRANSACTION_INTAKE.box, PARCEL_BOX))
        self.inactive: Any = InactiveUserCheck(self.users)  # type: ignore[arg-type]

    async def grant(self, scope: str = "inbox_put", resource: str = INBOX, **bound: str) -> str:
        """An access token through consent and code exchange, for a client registered with `scope`."""
        client = MCPClient(client_id=f"cli-{scope}", client_secret="s", client_name="Bank\nfeed",
                           redirect_uris=[REDIRECT], scope=scope, created_at=NOW)
        await self.mcp.save_client(client)
        url = await self.mcp.build_consent_redirect(client, AuthorizationParams(
            redirect_uri=REDIRECT, code_challenge="c" * 43, scopes=[scope], resource=resource))
        code, _ = await self.mcp.issue_auth_code_for_consent(url.split("req=", 1)[1], user_id="u1", account_id="a1",
                                                             **bound)
        return (await self.mcp.finalize_auth_code(code)).access_token

    def app(self):
        """A fresh app per request: a stateless app's session manager starts once per instance."""
        return iis.build_inbox_intake_mcp_app(intake=self.intake, specs=SPECS, inactive_users=self.inactive,
                                              auth_config=AUTH, authorization_service=self.mcp)  # type: ignore[arg-type]

    async def post(self, body: Dict[str, Any], token: Optional[str]) -> httpx.Response:
        app = self.app()
        headers = {"Accept": "application/json, text/event-stream"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        transport = httpx.ASGITransport(app=app.streamable_http_app(), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url=BASE) as http:
            async with app.session_manager.run():
                return await http.post("/inbox-mcp", json=body, headers=headers)

    async def put(self, token: str, *records: Any) -> Dict[str, Any]:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": texts.TOOL, "arguments": {"envelopes": list(records)}}}
        resp = await self.post(body, token)
        assert resp.status_code == 200, resp.text
        data = next(line[len("data: "):] for line in resp.text.splitlines() if line.startswith("data: ")) \
            if resp.headers["content-type"].startswith("text/event-stream") else resp.text
        return json.loads(data)["result"]

    def items(self) -> List[dict]:
        return sorted(self.store.items.values(), key=lambda d: d["source_id"])


def answered(result: Dict[str, Any]) -> str:
    return result["content"][0]["text"]


def records(*answers: IntakeAnswer) -> str:
    return texts.envelope_answers([Verdict(a) for a in answers])


@pytest.fixture
async def world() -> World:
    return World()


# -------------------------------------------------------------------------------------------------- the listing


async def test_the_one_tool_takes_envelopes_only_and_no_box(world):
    # reviewer edit, mailbox: the box's `format_text` is gone; its `about` is what the description carries
    [tool] = await world.app().list_tools()
    schema = tool.inputSchema
    dumped = json.dumps(schema)
    assert tool.name == texts.TOOL and list(schema["properties"]) == [texts.PARAM]
    assert schema["required"] == [texts.PARAM]
    assert schema["properties"][texts.PARAM]["type"] == "array"
    keys: set = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            keys.update(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(schema)
    assert "box" not in keys and not {"anyOf", "maxItems", "maxLength", "minLength", "pattern"} & keys
    assert '"null"' not in dumped
    assert tool.annotations is None                                   # it writes: no read-only hint
    assert MONEY_TRANSACTION_INTAKE.about in tool.description


# -------------------------------------------------------------------------------------------------- the box


async def test_a_send_lands_in_the_bound_box_only_with_the_envelope_and_its_connection(world):
    # reviewer edit, mailbox: the record schema and the per-connection source id are gone (no sender id, no dedup):
    # the payload is the envelope's text, its (no) attachments and the connection's client; the item's id is ours, its
    # time the receipt time, and the record keys sent beside the text are not stored
    money = await world.grant(box=MONEY)
    result = await world.put(money, INVOICE)
    assert result["isError"] is False and answered(result) == records(IntakeAnswer.ACCEPTED)
    [item] = world.items()
    assert (item["user_id"], item["account_id"], item["type_id"], item["state"]) == ("u1", "a1", MONEY, "received")
    assert "FA-0137" not in item["source_id"] and item["occurred_at"] == NOW
    assert item["payload"] == {"text": INVOICE["text"], "attachments": [], "client_id": "cli-inbox_put",
                               "client_name": "Bank feed"}

    parcel = await world.grant(box=PARCEL)
    assert answered(await world.put(parcel, KINDLE)) == records(IntakeAnswer.ACCEPTED)
    assert sorted((d["type_id"], d["payload"]["text"]) for d in world.items()) == [
        (MONEY, INVOICE["text"]), (PARCEL, KINDLE["text"])]


async def test_a_token_whose_box_is_not_served_is_refused_at_the_door(world):
    money = await world.grant(box=MONEY)
    claims = jwt.decode(money, SECRET, algorithms=["HS256"], options={"verify_aud": False})
    verifier = iis.InboxIntakeTokenVerifier(world.mcp, INBOX, frozenset(SPECS))
    for forged_box in ("voice_note", None):
        forged = dict(claims, box=forged_box) if forged_box else {k: v for k, v in claims.items() if k != "box"}
        token = jwt.encode(forged, SECRET, algorithm="HS256")
        assert await verifier.verify_token(token) is None
        assert (await world.post({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": texts.TOOL, "arguments": {"envelopes": [INVOICE]}}}, token)).status_code == 401
    assert world.items() == []


# -------------------------------------------------------------------------------------------------- limits


def _invoices(prefix: str, count: int) -> List[dict]:
    return [dict(INVOICE, source_id=f"{prefix}-{n}") for n in range(count)]


async def test_records_over_the_per_call_cap_are_the_limit_answer(world):
    money = await world.grant(box=MONEY)
    result = await world.put(money, *_invoices("FA", CAPS.per_call + 1))
    assert answered(result) == records(*[IntakeAnswer.ACCEPTED] * CAPS.per_call, IntakeAnswer.LIMIT)
    assert len(world.items()) == CAPS.per_call


async def test_one_connections_day_cap_leaves_the_others_room_until_the_box_cap(world):
    one, two = await world.grant(box=MONEY), await world.grant(box=MONEY)
    assert answered(await world.put(one, *_invoices("a", 3))) == records(*[IntakeAnswer.ACCEPTED] * 3)
    assert answered(await world.put(one, *_invoices("b", 2))) == records(IntakeAnswer.ACCEPTED, IntakeAnswer.LIMIT)
    assert answered(await world.put(one, *_invoices("c", 1))) == records(IntakeAnswer.LIMIT)     # its own cap (4)
    assert answered(await world.put(two, *_invoices("d", 2))) == records(*[IntakeAnswer.ACCEPTED] * 2)   # unaffected
    # the box's cap (6) is reached by the two together; the second connection's own cap (4) is not
    assert answered(await world.put(two, *_invoices("e", 1))) == records(IntakeAnswer.LIMIT)
    assert len(world.items()) == CAPS.per_box_per_day


async def test_the_box_cap_is_per_box(world):
    one, two = await world.grant(box=MONEY), await world.grant(box=MONEY)
    await world.put(one, *_invoices("a", 3))
    await world.put(one, *_invoices("b", 1))
    await world.put(two, *_invoices("c", 2))
    parcel = await world.grant(box=PARCEL)
    assert answered(await world.put(parcel, KINDLE)) == records(IntakeAnswer.ACCEPTED)


# -------------------------------------------------------------------------------------------------- refusals


@pytest.mark.parametrize("envelope, reason", [
    ({k: v for k, v in INVOICE.items() if k != "text"}, RefusalReason.EMPTY),
    (dict(INVOICE, text="x" * (TEXT_MAX_CHARS + 1)), RefusalReason.TEXT_TOO_LONG),
    ("FA-0137 249,00 EUR", RefusalReason.NOT_AN_ENVELOPE),
])
async def test_an_envelope_outside_the_form_is_refused_with_the_fixed_text_and_nothing_stored(world, envelope, reason):
    # reviewer edit, mailbox: a refusal names its reason; the record-field cases (source_id, occurred_at, amount,
    # currency, account) are retired with the record schema (other keys are ignored: test_inbox_envelope.py)
    money = await world.grant(box=MONEY)
    result = await world.put(money, envelope)
    assert result["isError"] is True and answered(result) == texts.envelope_answers([Verdict.refused(reason)])
    assert world.items() == []


async def test_a_mixed_call_answers_each_envelope_in_order(world):
    # reviewer edit, mailbox: an amount is no longer read, so the middle envelope is refused by its form (no text, no
    # attachment) and its line names the reason
    money = await world.grant(box=MONEY)
    result = await world.put(money, INVOICE, {k: v for k, v in KINDLE.items() if k != "text"}, KINDLE)
    assert result["isError"] is False
    assert answered(result) == texts.envelope_answers([
        Verdict(IntakeAnswer.ACCEPTED), Verdict.refused(RefusalReason.EMPTY), Verdict(IntakeAnswer.ACCEPTED)])


async def test_an_unexpected_store_failure_answers_only_the_fixed_error_text(world, monkeypatch, caplog):
    async def boom(item):
        raise RuntimeError(f"store down while writing {SHOP} FA-0137")

    monkeypatch.setattr(world.store.repo, "create_if_absent", boom)
    money = await world.grant(box=MONEY)
    caplog.set_level(logging.INFO)
    result = await world.put(money, INVOICE)
    assert result["isError"] is True and answered(result) == records(IntakeAnswer.ERROR)
    assert "store down" not in answered(result) and SHOP not in answered(result)
    assert "not stored: RuntimeError" in caplog.text and SHOP not in caplog.text and "store down" not in caplog.text


async def test_a_failing_grant_check_answers_only_the_fixed_error_text(world, monkeypatch, caplog):
    async def boom(user_id, grant_id):
        raise RuntimeError(f"store down while reading {SHOP}")

    money = await world.grant(box=MONEY)
    monkeypatch.setattr(world.mcp, "grant_allowed", boom)
    caplog.set_level(logging.INFO)
    result = await world.put(money, INVOICE)
    assert result["isError"] is True and answered(result) == texts.call_answer(Verdict(IntakeAnswer.ERROR))
    assert "failed: RuntimeError" in caplog.text and SHOP not in caplog.text
    assert world.items() == []


async def test_a_revoked_grant_puts_nothing_and_the_other_connection_lives(world):
    money, other = await world.grant(box=MONEY), await world.grant(box=MONEY)
    await world.mcp.revoke_grant("u1", world.mcp.verify_access_token(money, resource=INBOX).grant_id)
    assert world.mcp.verify_access_token(money, resource=INBOX) is not None      # the access token still verifies
    result = await world.put(money, INVOICE)
    # reviewer edit, mailbox: the whole-call refusal names its reason, the connection
    assert result["isError"] is True
    assert answered(result) == texts.call_answer(Verdict.refused(RefusalReason.CONNECTION))
    assert world.items() == []
    assert answered(await world.put(other, INVOICE)) == records(IntakeAnswer.ACCEPTED)


async def test_a_locked_account_puts_nothing(world):
    money = await world.grant(box=MONEY)
    world.users.profiles["u1"].is_active = False
    result = await world.put(money, INVOICE)
    # reviewer edit, mailbox: the whole-call refusal names its reason, the connection
    assert result["isError"] is True
    assert answered(result) == texts.call_answer(Verdict.refused(RefusalReason.CONNECTION))
    assert world.items() == []


async def test_the_log_carries_counts_and_ids_never_the_envelope(world, caplog):
    # reviewer edit, mailbox: an amount is no longer read, so the second envelope carries a full card number beside
    # the invoice text; reviewer edit, masking (owner 2026-12-15): that envelope is now masked and kept, so the log
    # counts it by its answer code and quotes neither the text, nor the number, nor the last four it keeps
    money = await world.grant(box=MONEY)
    caplog.set_level(logging.INFO)
    await world.put(money, INVOICE, dict(INVOICE, text=f"{INVOICE['text']} card {VISA}"))
    lines = [r.getMessage() for r in caplog.records if "[InboxIntake]" in r.getMessage()]
    assert any("accepted=1 accepted_masked=1" in line for line in lines)
    assert all(SHOP not in line and "FA-0137" not in line and "249" not in line and VISA not in line
               and VISA[-4:] not in line for line in lines)


# -------------------------------------------------------------------------------------------------- the door


async def test_tokens_of_every_other_resource_are_refused_on_the_inbox(world):
    world.users.profiles["u1"].config.external_tasks_enabled = True
    verifier = iis.InboxIntakeTokenVerifier(world.mcp, INBOX, frozenset(SPECS))
    facts = await world.grant("user_context", FACTS)
    drive = await world.grant("drive_read", DRIVE)
    tasks = await world.grant("external_tasks", TASKS, worker_id="w1")
    memory = await world.grant("memory_submit", MEMORY_INBOX)
    voice = jwt.encode({"sub": "u1", "account_id": "a1", "aud": INBOX, "type": "mcp_access", "scope": "inbox_put",
                        "client_id": "voice", "box": MONEY, "exp": 4_102_444_800},
                       "voice-signing-key-0123456789abcdef-xyz", algorithm="HS256", headers={"kid": "voice-mcp"})
    others = (facts, drive, tasks, memory, voice)
    assert [await verifier.verify_token(t) for t in (*others, "not-a-token")] == [None] * 6
    for other in (*others, None):
        resp = await world.post({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                 "params": {"name": texts.TOOL, "arguments": {"envelopes": [INVOICE]}}}, other)
        assert resp.status_code == 401
    assert world.items() == []


async def test_an_inbox_token_is_refused_on_every_other_resource(world):
    money = await world.grant(box=MONEY)
    token = await iis.InboxIntakeTokenVerifier(world.mcp, INBOX, frozenset(SPECS)).verify_token(money)
    assert token is not None and (token.user_id, token.box, token.scopes) == ("u1", MONEY, ["inbox_put"])
    tasks = TasksTokenVerifier(None, None, TASKS, world.mcp, limiter=None)  # type: ignore[arg-type]
    doors = [MCPSdkOAuthProvider(world.mcp).load_access_token(money),           # /mcp
             DriveTokenVerifier(world.mcp, DRIVE).verify_token(money),         # /drive-mcp
             tasks.verify_token(money),                                         # /tasks-mcp
             MemoryInboxTokenVerifier(world.mcp, MEMORY_INBOX).verify_token(money)]   # /memory-inbox-mcp
    assert [await door for door in doors] == [None] * 4


async def test_the_app_serves_the_endpoint_and_only_public_metadata_besides(world):
    paths = {route.path for route in world.app().streamable_http_app().routes}
    assert paths == {"/inbox-mcp", "/.well-known/oauth-protected-resource/inbox-mcp"}


# -------------------------------------------------------------------------------------------------- the build


async def test_the_build_serves_the_built_boxes_or_nothing(world):
    owner_inbox = SimpleNamespace(service=world.inbox, types={MONEY: MoneyTransactionItemType(world.media)},
                                  media=world.media)
    kwargs: Dict[str, Any] = dict(db_client=EvalDb(), env_config=SimpleNamespace(worker_task_dedup_collection="r"),
                                  inactive_users=world.inactive, auth_config=AUTH, authorization_service=world.mcp)
    built = iis.build_inbox_intake_mcp_or_none(owner_inbox=owner_inbox, **kwargs)
    assert built is not None
    [tool] = await built.list_tools()
    assert MONEY_TRANSACTION_INTAKE.about in tool.description         # reviewer edit, mailbox: `about`
    assert iis.build_inbox_intake_mcp_or_none(owner_inbox=None, **kwargs) is None
    assert iis.build_inbox_intake_mcp_or_none(owner_inbox=SimpleNamespace(service=world.inbox, types={}),
                                              **kwargs) is None


# -------------------------------------------------------------------------------------------------- the mailbox


async def test_the_description_explains_the_mailbox_first_then_each_box_its_kinds_and_formats_then_the_rules(world):
    from src.domain.attachment_kind import KIND_NAMES
    [tool] = await world.app().list_tools()
    text = tool.description
    money = MONEY_TRANSACTION_INTAKE
    assert text.index("The inbox is a mailbox") < text.index(money.about) < text.index("Never send a full card number")
    assert text.index("Never send a full card number") < text.index("An envelope is an object") \
        < text.index("one line per envelope")
    for kind in money.accepted:
        assert KIND_NAMES[kind] in text
    for recommended in money.recommended:
        assert recommended.what in text and recommended.why in text
    assert "Why:" in text and "last four digits" in text          # the prohibited contents: the reason, then the rule


async def test_an_envelope_with_files_lands_with_its_refs_and_its_files_in_the_bucket(world):
    import base64
    pdf, csv = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n", b"date;amount\n2026-09-15;249,00\n"
    envelope = {"text": INVOICE["text"], "attachments": [
        {"name": "FA-0137.pdf", "data": base64.b64encode(pdf).decode()},
        {"name": "FA-0137.csv", "data": base64.b64encode(csv).decode()}]}
    money = await world.grant(box=MONEY)
    result = await world.put(money, envelope)
    assert result["isError"] is False and answered(result) == records(IntakeAnswer.ACCEPTED)
    [item] = world.items()
    refs = item["payload"]["attachments"]
    assert item["payload"]["text"] == INVOICE["text"] and item["payload"]["client_name"] == "Bank feed"
    assert [(r["name"], r["kind"]) for r in refs] == [("FA-0137.pdf", "pdf"), ("FA-0137.csv", "text")]
    assert {key: blob[0] for key, blob in world.media.objects.items()} == {refs[0]["path"]: pdf, refs[1]["path"]: csv}


async def test_each_envelope_answer_names_its_outcome_and_echoes_nothing(world):
    # reviewer edit, masking (owner 2026-12-15): the envelope with a full number is masked and kept, no longer refused;
    # its answer, like the refusal's, echoes neither the text nor the number nor the last four kept
    import base64
    from src.domain.owner_inbox_intake import RefusalReason
    from tests.unit.domain.test_prohibited_content import VISA
    gif = base64.b64encode(b"GIF89a\x01\x00\x01\x00\x00").decode()
    money = await world.grant(box=MONEY)
    result = await world.put(money, {"text": f"{SHOP} card {VISA}"},
                             {"attachments": [{"name": f"{SHOP}.pdf", "data": gif}]}, INVOICE)     # CAPS.per_call: 3
    assert result["isError"] is False
    assert answered(result) == texts.envelope_answers([
        Verdict(IntakeAnswer.ACCEPTED_MASKED), Verdict.refused(RefusalReason.KIND_NOT_ACCEPTED),
        Verdict(IntakeAnswer.ACCEPTED)])
    assert VISA not in json.dumps(result) and VISA[-4:] not in json.dumps(result) and SHOP not in json.dumps(result)
    assert len(world.items()) == 2 and world.media.objects == {}


@pytest.mark.parametrize("arguments", [{}, {"records": [INVOICE]}, {"envelopes": []}, {"envelopes": None},
                                       {"record": [INVOICE]}, {"FA-0137": "Ferreteria"}])
async def test_a_call_without_envelopes_is_refused_as_a_whole_for_that_reason(world, arguments):
    # the call reaches the tool: without the default the SDK's own validation answered, echoing the caller's input
    # (`input_value=...`); the last two rows came from the retired test_a_call_without_records_reaches_the_tool_...
    money = await world.grant(box=MONEY)
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": texts.TOOL, "arguments": arguments}}
    resp = await world.post(body, money)
    data = next(line[len("data: "):] for line in resp.text.splitlines() if line.startswith("data: "))
    result = json.loads(data)["result"]
    assert result["isError"] is True
    assert answered(result) == texts.call_answer(Verdict.refused(RefusalReason.NO_ENVELOPE))
    assert world.items() == []


async def test_a_locked_account_or_a_revoked_grant_is_refused_as_a_whole_as_the_connection(world):
    from src.domain.owner_inbox_intake import RefusalReason
    connection = texts.call_answer(Verdict.refused(RefusalReason.CONNECTION))
    revoked, locked = await world.grant(box=MONEY), await world.grant(box=MONEY)
    await world.mcp.revoke_grant("u1", world.mcp.verify_access_token(revoked, resource=INBOX).grant_id)
    assert answered(await world.put(revoked, INVOICE)) == connection
    world.users.profiles["u1"].is_active = False
    assert answered(await world.put(locked, INVOICE)) == connection
    assert world.items() == []


async def test_without_a_media_store_the_door_is_not_served(world):
    owner_inbox = SimpleNamespace(service=world.inbox, types={MONEY: MoneyTransactionItemType(world.media)}, media=None)
    assert iis.build_inbox_intake_mcp_or_none(
        owner_inbox=owner_inbox, db_client=EvalDb(), env_config=SimpleNamespace(worker_task_dedup_collection="r"),
        inactive_users=world.inactive, auth_config=AUTH, authorization_service=world.mcp) is None


# -------------------------------------------------------------------------------------------------- inbox keys
#
# The second credential kind: a program's inbox key (`domain/inbox_key.py`), minted by the real `InboxKeyService` over
# the real `FirestoreInboxKeyStore` on `EvalDb`. The money box admits keys here (`bearer_keys`), the parcel box does not.
# Labels are neutral technical words.

from dataclasses import replace as _replace  # noqa: E402

from src.adapters.firestore_inbox_key_store import FirestoreInboxKeyStore  # noqa: E402
from src.domain.inbox_key import INBOX_KEY_CLIENT_ID, InboxKey, InboxKeyRefusal, InboxKeyRefused  # noqa: E402
from src.domain.voice_mcp_token import McpTokenKind  # noqa: E402
from src.services.inbox_key_service import InboxKeyService  # noqa: E402

KEY_SPECS = {MONEY: _replace(SPECS[MONEY], bearer_keys=True), PARCEL: SPECS[PARCEL]}
LABEL = "bank-sync"


class KeyWorld(World):
    """`World` whose app serves keys for the money box."""

    def __init__(self) -> None:
        super().__init__()
        self.key_db = EvalDb()
        self.keys = InboxKeyService(FirestoreInboxKeyStore(self.key_db, SimpleNamespace(inbox_keys_collection="k")),
                                    bytes(range(32, 64)), [MONEY], clock=lambda: NOW)

    def app(self):
        return iis.build_inbox_intake_mcp_app(intake=self.intake, specs=KEY_SPECS, inactive_users=self.inactive,
                                              auth_config=AUTH, authorization_service=self.mcp,  # type: ignore[arg-type]
                                              inbox_keys=self.keys)

    def verifier(self) -> "iis.InboxIntakeTokenVerifier":
        return iis.InboxIntakeTokenVerifier(self.mcp, INBOX, frozenset(KEY_SPECS), keys=self.keys,
                                            key_boxes=frozenset({MONEY}))

    async def mint(self, label: str = LABEL, box: str = MONEY) -> Any:
        return await self.keys.mint("u1", "a1", box, label)

    def stored_keys(self) -> Dict[str, dict]:
        return dict(self.key_db.collection("k").docs)

    async def call(self, token: str, *envelopes: Any) -> httpx.Response:
        return await self.post({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                "params": {"name": texts.TOOL, "arguments": {"envelopes": list(envelopes)}}}, token)


@pytest.fixture
async def keyed() -> KeyWorld:
    return KeyWorld()


async def test_a_key_sends_into_its_box_with_one_plain_post_without_initialize(keyed, caplog):
    # the Cloud Run sender's path: one POST of `tools/call` with the bearer, JSON and the two Accept types, no session
    minted = await keyed.mint()
    caplog.set_level(logging.INFO)
    result = await keyed.put(minted.key, INVOICE)
    assert result["isError"] is False and answered(result) == records(IntakeAnswer.ACCEPTED)
    [item] = keyed.items()
    assert (item["user_id"], item["account_id"], item["type_id"]) == ("u1", "a1", MONEY)
    cid = minted.record.connection_id
    assert item["payload"]["client_id"] == INBOX_KEY_CLIENT_ID
    assert item["payload"]["client_name"] == f"inbox key {cid}"
    assert LABEL not in json.dumps(item, default=str)                      # the owner's label is never the source
    [stored] = keyed.stored_keys().values()
    assert stored["last_used_at"] == NOW and stored["label"] == LABEL
    lines = [r.getMessage() for r in caplog.records if "[InboxIntake]" in r.getMessage()]
    assert any(f"client=key:{cid[:8]}" in line and "status=answered" in line for line in lines)
    digest = keyed.keys.digest(minted.key)
    assert minted.key not in caplog.text and digest not in caplog.text and LABEL not in caplog.text


async def test_the_verified_token_carries_the_digest_never_the_key(keyed):
    minted = await keyed.mint()
    token = await keyed.verifier().verify_token(minted.key)
    assert token is not None and token.kind is McpTokenKind.INBOX_KEY
    assert token.token == keyed.keys.digest(minted.key) and minted.key not in token.model_dump_json()
    assert (token.user_id, token.account_id, token.box, token.grant_id) == ("u1", "a1", MONEY,
                                                                            minted.record.connection_id)
    assert token.scopes == ["inbox_put"] and token.expires_at is None


async def test_a_deleted_key_is_refused_at_the_door(keyed):
    minted = await keyed.mint()
    assert answered(await keyed.put(minted.key, INVOICE)) == records(IntakeAnswer.ACCEPTED)
    assert await keyed.keys.delete("u1", "a1", minted.record.connection_id) is True
    assert (await keyed.call(minted.key, KINDLE)).status_code == 401
    assert len(keyed.items()) == 1


async def test_a_key_deleted_after_the_door_sends_nothing(keyed, monkeypatch):
    # the per-call re-check: the key verified at the door is read again by its digest before anything is stored
    minted = await keyed.mint()

    async def gone(key_digest: str) -> Optional[InboxKey]:
        return None

    monkeypatch.setattr(keyed.keys, "current", gone)
    result = await keyed.put(minted.key, INVOICE)
    assert result["isError"] is True
    assert answered(result) == texts.call_answer(Verdict.refused(RefusalReason.CONNECTION))
    assert keyed.items() == []


async def test_a_key_is_minted_only_for_a_box_that_admits_keys_and_a_forged_one_is_refused(keyed):
    with pytest.raises(InboxKeyRefused) as refused:
        await keyed.mint(box=PARCEL)
    assert refused.value.reason is InboxKeyRefusal.BOX_NOT_ALLOWED and keyed.stored_keys() == {}
    # a record for the parcel box written past the service (as if a box lost `bearer_keys`): the door refuses it
    raw = "alekik_" + "P" * 43
    await FirestoreInboxKeyStore(keyed.key_db, SimpleNamespace(inbox_keys_collection="k")).create(InboxKey(
        key_digest=keyed.keys.digest(raw), connection_id="c-parcel", user_id="u1", account_id="a1", box=PARCEL,
        label=LABEL, created_at=NOW))
    assert await keyed.verifier().verify_token(raw) is None
    assert (await keyed.call(raw, KINDLE)).status_code == 401
    assert keyed.items() == []


async def test_a_locked_account_and_a_user_off_the_whitelist_are_refused(keyed):
    minted = await keyed.mint()
    keyed.users.profiles["u1"].is_active = False
    assert (await keyed.call(minted.key, INVOICE)).status_code == 401
    keyed.users.profiles["u1"].is_active = True
    keyed.whitelist.entry.allowed_emails.clear()
    assert (await keyed.call(minted.key, INVOICE)).status_code == 401
    assert keyed.items() == []
    keyed.whitelist.entry.allowed_emails.add(ALLOWED_EMAIL)
    assert answered(await keyed.put(minted.key, INVOICE)) == records(IntakeAnswer.ACCEPTED)


async def test_a_lock_or_the_whitelist_after_the_door_refuses_the_call(keyed, monkeypatch):
    # the verifier passed; the call reads the lock and the user gate again
    minted = await keyed.mint()
    verify = keyed.verifier().verify_token
    token = await verify(minted.key)
    assert token is not None
    connection = texts.call_answer(Verdict.refused(RefusalReason.CONNECTION))
    calls = {"n": 0}
    real_allowed = keyed.mcp.user_allowed

    async def off_after_the_door(user_id: str) -> bool:
        calls["n"] += 1
        return calls["n"] == 1 and await real_allowed(user_id)       # the door's check passes, the call's does not

    monkeypatch.setattr(keyed.mcp, "user_allowed", off_after_the_door)
    assert answered(await keyed.put(minted.key, INVOICE)) == connection
    assert keyed.items() == []


async def test_malformed_and_unknown_keys_and_a_failing_lookup_are_401_without_detail(keyed, monkeypatch, caplog):
    minted = await keyed.mint()
    for raw in ("alekik_", "alekik_" + "x" * 42, minted.key[:-1] + "+", "alekik_" + "Q" * 43):
        assert await keyed.verifier().verify_token(raw) is None
        assert (await keyed.call(raw, INVOICE)).status_code == 401

    async def boom(key_digest: str) -> None:
        raise RuntimeError(f"store down while reading {LABEL}")

    monkeypatch.setattr(keyed.keys._store, "get", boom)
    caplog.set_level(logging.INFO)
    assert await keyed.verifier().verify_token(minted.key) is None
    assert "key check failed: RuntimeError" in caplog.text and "store down" not in caplog.text
    assert keyed.items() == []


async def test_a_key_counts_under_its_own_connection_and_shares_the_box_cap(keyed):
    one, two = await keyed.mint(), await keyed.mint(label="sms-forward")
    grant = await keyed.grant(box=MONEY)
    assert answered(await keyed.put(one.key, *_invoices("a", 3))) == records(*[IntakeAnswer.ACCEPTED] * 3)
    assert answered(await keyed.put(one.key, *_invoices("b", 2))) == records(IntakeAnswer.ACCEPTED, IntakeAnswer.LIMIT)
    # the first key's own cap (4) is spent; the second key and the grant still have room until the box cap (6)
    assert answered(await keyed.put(two.key, KINDLE)) == records(IntakeAnswer.ACCEPTED)
    assert answered(await keyed.put(grant, INVOICE)) == records(IntakeAnswer.ACCEPTED)
    assert answered(await keyed.put(two.key, KINDLE)) == records(IntakeAnswer.LIMIT)
    assert len(keyed.items()) == CAPS.per_box_per_day


async def test_the_last_use_is_written_at_most_once_a_day(keyed, monkeypatch):
    minted = await keyed.mint()
    touches: List[str] = []
    store = keyed.keys._store
    real_touch = store.touch

    async def counting(key_digest, now):
        touches.append(key_digest)
        await real_touch(key_digest, now)

    monkeypatch.setattr(store, "touch", counting)
    for _ in range(3):
        assert answered(await keyed.put(minted.key, INVOICE)) == records(IntakeAnswer.ACCEPTED)
    assert touches == [keyed.keys.digest(minted.key)]


async def test_a_failed_stamp_does_not_fail_the_send(keyed, monkeypatch, caplog):
    minted = await keyed.mint()

    async def boom(key_digest, now):
        raise RuntimeError("stamp store down")

    monkeypatch.setattr(keyed.keys._store, "touch", boom)
    caplog.set_level(logging.INFO)
    assert answered(await keyed.put(minted.key, INVOICE)) == records(IntakeAnswer.ACCEPTED)
    assert "last use not stamped" in caplog.text and "stamp store down" not in caplog.text


async def test_without_the_key_service_no_key_verifies(world):
    verifier = iis.InboxIntakeTokenVerifier(world.mcp, INBOX, frozenset(KEY_SPECS))
    assert await verifier.verify_token("alekik_" + "A" * 43) is None
    keyed = KeyWorld()
    minted = await keyed.mint()
    assert await iis.InboxIntakeTokenVerifier(keyed.mcp, INBOX, frozenset(KEY_SPECS)).verify_token(minted.key) is None


async def test_the_build_hands_the_keys_to_the_door(keyed):
    owner_inbox = SimpleNamespace(service=keyed.inbox, types={MONEY: MoneyTransactionItemType(keyed.media)},
                                  media=keyed.media)
    built = iis.build_inbox_intake_mcp_or_none(
        owner_inbox=owner_inbox, db_client=EvalDb(), env_config=SimpleNamespace(worker_task_dedup_collection="r"),
        inactive_users=keyed.inactive, auth_config=AUTH, authorization_service=keyed.mcp, inbox_keys=keyed.keys)
    minted = await keyed.mint()
    token = await built._token_verifier.verify_token(minted.key)   # the real money box admits keys
    assert token is not None and token.kind is McpTokenKind.INBOX_KEY


# -------------------------------------------------------------------------------------------------- masking (2026-12-15)


async def test_a_full_number_is_masked_and_the_answer_says_so_and_the_description_tells_the_sender(world):
    # fire-and-forget senders never read the answer: a full number is masked and the envelope kept, never refused
    from tests.unit.domain.test_prohibited_content import _masked_like
    money = await world.grant(box=MONEY)
    result = await world.put(money, {"text": f"{INVOICE['text']} card {VISA}"})
    assert result["isError"] is False
    assert answered(result) == texts.envelope_answers([Verdict(IntakeAnswer.ACCEPTED_MASKED)])
    assert VISA not in json.dumps(result)
    [item] = world.items()
    assert item["payload"]["text"] == f"{INVOICE['text']} card {_masked_like(VISA)}"
    [tool] = await world.app().list_tools()
    rule = tool.description[tool.description.index("Never send a full card number"):]
    assert "last four digits" in rule and "masked to its last four characters" in rule
