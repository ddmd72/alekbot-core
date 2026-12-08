"""The owner's administration routes (`/api/admin/*`, CONFIG_OVERRIDE_HIERARCHY_RFC §4.1, §4.7-4.9) over the real
`ConfigAdminService` on the evaluating Firestore fake, the real device-session verifier and the real owner gate.

The session store of the verifier is the one the service reads the step-up proof from, so a fresh proof is a fresh
Google sign-in and a stale one is the kit's clock moved past the grace. Assertions are on the JSON the page reads and on
the stored documents (a refusal writes nothing).

The cast: `user-owner` (the system owner), `user-alex` and `user-clara` (one account), `user-stranger` (another).
"""
from types import SimpleNamespace

import pytest
from quart import Quart

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_facts_pin_repo import FirestoreFactsPinRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.adapters.firestore_whitelist_repo import FirestoreWhitelistRepository
from src.domain.billing import BillingAccount
from src.domain.config_resolution import BuiltInConfig
from src.domain.provider_catalogue import ProviderCatalogue
from src.domain.user import UserProfile
from src.ports.agent_factory_port import AgentFactoryPort
from src.ports.biographical_cache_port import BiographicalCacheRefresher
from src.services.account_lock_service import AccountLockService
from src.services.config_admin_service import ConfigAdminService
from src.services.configuration_service import ConfigurationService
from src.web import user_cabinet_app
from src.web.cabinet_admin import parse_target
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import CabinetSessionKit
from tests.support.fact_store import FactStore
from tests.support.firestore_eval import EvalDb
from tests.support.system_config_store import FakeSystemConfigStore
from tests.unit.web.gate_fakes import Tripwire

USERS, ACCOUNTS, WHITELIST, PINS = "adm_users", "adm_accounts", "adm_whitelist", "adm_pins"
OWNER, ALEX, CLARA, STRANGER = "user-owner", "user-alex", "user-clara", "user-stranger"
BUILT_IN = BuiltInConfig(intent_access={"tutor_chat": True, "generate_image": True, "generate_video": False})


CATALOGUE = ProviderCatalogue(allowed_providers={"tutor_chat": ("gemini", "claude")},
                              models={"gemini": {"balanced": "model-x"}})


class _Agents(AgentFactoryPort):
    async def create_agent_on_demand(self, agent_type: str, user_id: str) -> bool:
        return True

    def invalidate_user_cache(self, user_id: str) -> None:
        pass

    def invalidate_user_prompt_cache(self, user_id: str) -> None:
        pass

    def invalidate_prompt_cache(self) -> None:
        pass


class _Biography(BiographicalCacheRefresher):
    async def refresh_cache(self, owner_id, facts_limit=None, principles_limit=None) -> None:
        pass


class _Notices:
    async def notify_ui_notice_all_channels(self, user_id, message) -> int:
        return 1


class World:
    def __init__(self, monkeypatch) -> None:
        monkeypatch.setattr(user_cabinet_app, "DOCS_OWNER_USER_ID", OWNER)
        self.kit = CabinetSessionKit()
        self.db = EvalDb()
        self.accounts = FirestoreAccountRepository(self.db, ACCOUNTS)
        self.users = FirestoreUserRepository(
            self.db, SimpleNamespace(domain_users_collection=USERS, is_production=False), self.accounts)
        self.whitelist = FirestoreWhitelistRepository(self.db, SimpleNamespace(domain_whitelist_collection=WHITELIST))
        self.pins = FirestoreFactsPinRepository(self.db, PINS, USERS)
        self.system = FakeSystemConfigStore()
        configuration = ConfigurationService(
            user_repo=self.users, account_repo=self.accounts, built_in=BUILT_IN, system_store=self.system)
        service = ConfigAdminService(
            users=self.users, accounts=self.accounts, system_store=self.system, whitelist=self.whitelist,
            facts_pins=self.pins, agents=_Agents(), biography=_Biography(),
            account_lock=AccountLockService(self.kit.device_sessions, _Notices()), sessions=self.kit.repo,
            configuration=configuration, owner_user_id=OWNER, clock=self.kit.clock)
        self.touched: list = []
        facts = FactStore()
        app = Quart("cabinet_admin")
        app.register_blueprint(create_user_cabinet_blueprint(
            invite_service=Tripwire("invite_service", self.touched), cabinet_sessions=self.kit.verifier,
            user_repo=self.users, fact_repo=facts.repo, embedding_service=facts.embedder, config_admin=service,
            provider_catalogue=CATALOGUE))
        self.client = app.test_client()
        self.owner = self.kit.sign_in_now(OWNER, "acct-owner")

    async def seed(self) -> None:
        for account in ("acct-owner", "acct-alex", "acct-stranger"):
            await self.accounts.create_account(BillingAccount(account_id=account))
        for user_id, account in ((OWNER, "acct-owner"), (ALEX, "acct-alex"), (CLARA, "acct-alex"),
                                 (STRANGER, "acct-stranger")):
            await self.users.create_user(UserProfile(user_id=user_id, account_id=account,
                                                     email=f"{user_id.removeprefix('user-')}@example.com",
                                                     display_name=user_id.removeprefix("user-")))
        self.db.collection(WHITELIST).docs["config"] = {"allowed_emails": ["alex@example.com"],
                                                        "allowed_domains": ["example.org"]}

    def get(self, path: str):
        return self.client.get(path, headers=self.owner.bearer)

    def post(self, path: str, body: dict):
        return self.client.post(path, json=body, headers=self.owner.bearer)

    def user_doc(self, user_id: str) -> dict:
        return self.db.collection(USERS).docs[user_id]


@pytest.fixture
async def world(monkeypatch):
    w = World(monkeypatch)
    await w.seed()
    return w


IMAGE = {"ref": "intent_access:generate_image", "value": False}
FLAG_ON = {"ref": "external_tasks_enabled", "value": True}
ROBIN = {"ref": "whitelist_emails:Robin@Example.net", "value": True}


class TestReads:
    async def test_probe_is_200_and_empty_for_the_owner(self, world):
        resp = await world.get("/api/admin/probe")
        assert resp.status_code == 200 and await resp.get_json() == {}

    async def test_the_lists_carry_the_summaries_field_for_field(self, world):
        users = (await (await world.get("/api/admin/users")).get_json())["users"]
        assert {u["user_id"] for u in users} == {OWNER, ALEX, CLARA, STRANGER}
        assert set(users[0]) == {"user_id", "display_name", "email", "account_id", "is_active", "inactive_reason"}
        accounts = (await (await world.get("/api/admin/accounts")).get_json())["accounts"]
        assert {a["account_id"]: a["members"] for a in accounts} == {"acct-owner": 1, "acct-alex": 2,
                                                                     "acct-stranger": 1}

    async def test_a_view_names_every_row_by_token_with_enums_as_values(self, world):
        view = await (await world.get(f"/api/admin/user:{ALEX}/view")).get_json()
        assert view["target"] == {"level": "user", "id": ALEX} and view["refusal"] is None
        row = next(r for r in view["rows"] if r["ref"] == "intent_access:generate_image")
        assert (row["built_in"], row["effective"], row["source"]) == (True, True, "built_in")
        assert {"title_key", "hint_key", "group", "system", "account", "user", "drift", "members"} <= set(row)

    async def test_a_numeric_row_is_serialized_with_its_kind_minimum_maximum_and_levels(self, world):
        await world.accounts.compare_and_set_fields("acct-alex", {"account_defaults.semantic_search_limit": (None, 40)})
        view = await (await world.get(f"/api/admin/user:{ALEX}/view")).get_json()
        row = next(r for r in view["rows"] if r["ref"] == "semantic_search_limit")
        assert row == {
            "ref": "semantic_search_limit", "title_key": "admin.semantic_search_limit.title",
            "hint_key": "admin.semantic_search_limit.hint", "group": "admin.group.memory",
            "applies_when": "next_agent_build", "built_in": 30, "system": None, "account": 40, "user": None,
            "effective": 40, "source": "account", "drift": None, "members": [],
            "value_kind": "integer", "minimum": 1, "maximum": None, "levels": ["system", "account", "user"]}
        flag = next(r for r in view["rows"] if r["ref"] == "external_tasks_enabled")
        assert (flag["value_kind"], flag["minimum"], flag["maximum"]) == ("boolean", None, None)
        assert not any(r["ref"] == "biographical_cache_limit" for r in view["rows"])     # an ACCOUNT-level resource
        account = await (await world.get("/api/admin/account:acct-alex/view")).get_json()
        facts = next(r for r in account["rows"] if r["ref"] == "biographical_cache_limit")
        assert (facts["levels"], facts["applies_when"]) == (["system", "account"], "next_turn")

    async def test_only_the_system_view_carries_the_provider_catalogue(self, world):
        system = await (await world.get("/api/admin/system/view")).get_json()
        assert system["read_only"]["provider_catalogue"] == CATALOGUE.plain()
        for target in (f"user:{ALEX}", "account:acct-alex"):
            view = await (await world.get(f"/api/admin/{target}/view")).get_json()
            assert "provider_catalogue" not in view["read_only"]

    @pytest.mark.parametrize("target", ["user:nobody", "account:nobody"])
    async def test_an_unknown_target_is_404(self, world, target):
        assert (await world.get(f"/api/admin/{target}/view")).status_code == 404

    @pytest.mark.parametrize("target", ["planet", "user:", "user", "other:x"])
    async def test_a_malformed_target_is_404(self, world, target):
        assert (await world.get(f"/api/admin/{target}/view")).status_code == 404

    def test_the_target_encoding(self):
        assert parse_target("system").id is None
        assert parse_target("account:a1").id == "a1" and parse_target("user:u:1").id == "u:1"
        assert parse_target("user:") is None


class TestPreviewThenApply:
    async def test_the_round_trip_writes_the_document_and_returns_the_applied_preview(self, world):
        path = f"/api/admin/user:{CLARA}"
        preview = await (await world.post(f"{path}/preview", {"changes": [IMAGE]})).get_json()
        (line,) = preview["changes"]
        assert (line["ref"], line["stored_old"], line["stored_new"], line["old"], line["new"]) == (
            "intent_access:generate_image", None, False, True, False)
        assert line["source_new"] == "user" and line["affected"] == {"count": 1, "user_ids": [CLARA]}
        assert line["revert"] == {"ref": "intent_access:generate_image", "value": None}
        assert preview["expected"] == {"intent_access:generate_image": None} and preview["requires_proof"] is False
        resp = await world.post(f"{path}/apply", {"changes": [IMAGE], "expected": preview["expected"]})
        body = await resp.get_json()
        assert resp.status_code == 200 and body["applied"] is True and body["preview"]["target"]["id"] == CLARA
        assert world.user_doc(CLARA)["config"]["intent_access"] == {"generate_image": False}

    async def test_a_stale_apply_is_409_and_writes_nothing(self, world):
        path = f"/api/admin/user:{CLARA}"
        preview = await (await world.post(f"{path}/preview", {"changes": [IMAGE]})).get_json()
        await world.post(f"{path}/apply", {"changes": [{"ref": IMAGE["ref"], "value": True}],
                                           "expected": preview["expected"]})
        before = dict(world.user_doc(CLARA))
        resp = await world.post(f"{path}/apply", {"changes": [IMAGE], "expected": preview["expected"]})
        assert resp.status_code == 409 and (await resp.get_json())["error"] == "stale"
        assert world.user_doc(CLARA) == before

    async def test_an_invalid_value_is_400_with_the_per_change_reason(self, world):
        resp = await world.post("/api/admin/system/preview", {"changes": [
            {"ref": "intent_access:generate_image", "value": "yes"}]})
        body = await resp.get_json()
        assert resp.status_code == 400 and body["error"] == "invalid"
        assert body["preview"]["changes"][0]["invalid"] == "bad_value"

    async def test_a_mixed_document_change_set_is_400_and_writes_nothing(self, world):
        changes = [IMAGE, {"ref": "whitelist_emails:robin@example.net", "value": True}]
        preview = await world.post("/api/admin/system/preview", {"changes": changes})
        assert preview.status_code == 400 and (await preview.get_json())["error"] == "mixed_documents"
        resp = await world.post("/api/admin/system/apply", {"changes": changes, "expected": {}})
        assert resp.status_code == 400 and (await resp.get_json())["error"] == "mixed_documents"
        assert world.system.writes == 0
        assert world.db.collection(WHITELIST).docs["config"]["allowed_emails"] == ["alex@example.com"]

    @pytest.mark.parametrize("body", [{}, {"changes": "x"}, {"changes": [{"ref": "k"}]}, {"changes": [5]}])
    async def test_a_malformed_body_is_400(self, world, body):
        resp = await world.post("/api/admin/system/preview", body)
        assert resp.status_code == 400 and (await resp.get_json()) == {"error": "body"}

    async def test_an_apply_without_expected_is_400(self, world):
        resp = await world.post("/api/admin/system/apply", {"changes": [IMAGE]})
        assert resp.status_code == 400


class TestProof:
    @pytest.mark.parametrize("change", [ROBIN, FLAG_ON], ids=["whitelist_add", "flag_on"])
    async def test_without_a_fresh_proof_the_apply_is_400_passkey_required_and_writes_nothing(self, world, change):
        preview = await (await world.post("/api/admin/system/preview", {"changes": [change]})).get_json()
        assert preview["requires_proof"] is True
        world.kit.clock.advance(minutes=6)
        resp = await world.post("/api/admin/system/apply", {"changes": [change], "expected": preview["expected"]})
        assert resp.status_code == 400 and await resp.get_json() == {"error": "passkey_required"}
        assert world.system.writes == 0
        assert world.db.collection(WHITELIST).docs["config"]["allowed_emails"] == ["alex@example.com"]

    async def test_with_a_fresh_proof_the_whitelist_add_is_stored_lowercased(self, world):
        preview = await (await world.post("/api/admin/system/preview", {"changes": [ROBIN]})).get_json()
        resp = await world.post("/api/admin/system/apply", {"changes": [ROBIN], "expected": preview["expected"]})
        assert resp.status_code == 200
        assert set(world.db.collection(WHITELIST).docs["config"]["allowed_emails"]) == {
            "alex@example.com", "robin@example.net"}


class TestActions:
    async def test_the_unlock_previews_then_applies(self, world):
        await world.users.compare_and_set_fields(CLARA, {"is_active": (True, False),
                                                         "inactive_reason": (None, "operator")})
        path = f"/api/admin/user:{CLARA}/actions/unlock"
        preview = await (await world.post(f"{path}/preview", {})).get_json()
        assert preview["action"] == "unlock" and preview["expected"] == {"is_active": False}
        assert preview["affected"] == {"count": 1, "user_ids": [CLARA]} and preview["refusal"] is None
        resp = await world.post(f"{path}/apply", {"expected": preview["expected"]})
        assert resp.status_code == 200 and (await resp.get_json())["applied"] is True
        assert world.user_doc(CLARA)["is_active"] is True

    async def test_unlocking_an_active_user_is_409(self, world):
        resp = await world.post(f"/api/admin/user:{ALEX}/actions/unlock/preview", {})
        assert resp.status_code == 409 and (await resp.get_json())["error"] == "not_locked"

    async def test_a_stale_action_apply_is_409(self, world):
        await world.users.compare_and_set_fields(CLARA, {"is_active": (True, False),
                                                         "inactive_reason": (None, "operator")})
        resp = await world.post(f"/api/admin/user:{CLARA}/actions/unlock/apply", {"expected": {"is_active": True}})
        assert resp.status_code == 409 and world.user_doc(CLARA)["is_active"] is False

    async def test_the_owner_cannot_lock_himself(self, world):
        resp = await world.post(f"/api/admin/user:{OWNER}/actions/lock/preview", {})
        assert resp.status_code == 400 and (await resp.get_json())["error"] == "owner_lock_refused"

    async def test_an_action_on_the_wrong_target_is_400(self, world):
        resp = await world.post("/api/admin/account:acct-alex/actions/lock/preview", {})
        assert resp.status_code == 400 and (await resp.get_json())["error"] == "wrong_target"

    async def test_an_unknown_action_is_404(self, world):
        assert (await world.post(f"/api/admin/user:{ALEX}/actions/explode/preview", {})).status_code == 404


class TestWithoutTheService:
    async def test_the_routes_answer_501(self, monkeypatch):
        monkeypatch.setattr(user_cabinet_app, "DOCS_OWNER_USER_ID", OWNER)
        kit, facts = CabinetSessionKit(), FactStore()
        app = Quart("cabinet_admin_off")
        app.register_blueprint(create_user_cabinet_blueprint(
            invite_service=Tripwire("invite_service", []), cabinet_sessions=kit.verifier,
            user_repo=Tripwire("user_repo", []), fact_repo=facts.repo, embedding_service=facts.embedder))
        headers = kit.sign_in_now(OWNER, "acct-owner").bearer
        assert (await app.test_client().get("/api/admin/probe", headers=headers)).status_code == 200
        assert (await app.test_client().get("/api/admin/users", headers=headers)).status_code == 501
