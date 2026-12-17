"""The Cabinet's box schedule routes (Settings → Inbox; `cabinet_inbox_schedules.py`) over the real service,
configuration service and Firestore user repository on one evaluating Firestore fake, with the built-in floor production
builds from the registered types and both registered boxes served. Settings, not items: a locked facts PIN does not stop
them. Callers come from the invented cast: usr-1 Alex (acc-1), usr-2 Clara (acc-2)."""
from types import SimpleNamespace
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from quart import Quart

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.composition.connector_registry import ConnectorRegistry
from src.composition.owner_inbox_types import OWNER_INBOX_TYPES
from src.domain.billing import BillingAccount
from src.domain.config_resolution import BuiltInConfig
from src.domain.owner_inbox_settings import inbox_built_ins
from src.domain.user import UserBotConfig, UserProfile
from src.services.configuration_service import ConfigurationService
from src.services.inbox_schedule_settings_service import InboxScheduleSettingsService
from src.services.localization_service import LocalizationService
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import CabinetSessionKit
from tests.support.firestore_eval import EvalDb

PATH = "/api/user/inbox/schedules"
VOICE, MONEY = "voice_note", "money_transaction"
USERS, ACCOUNTS = "users", "accounts"
ALEX = ("usr-1", "acc-1", "alex@example.com")
CLARA = ("usr-2", "acc-2", "clara@example.com")
QUIET = "23:00-08:00"
VOICE_DEFAULT = {"schedule": "daily", "run_times": ["08:30"], "interval_days": None, "quiet_hours": QUIET}
MONEY_DEFAULT = {"schedule": "daily", "run_times": ["07:00"], "interval_days": None, "quiet_hours": QUIET}


class Language:
    def __init__(self, language: str) -> None:
        self.language = language

    async def resolve_ui_language(self, user_id: str) -> str:
        return self.language


class LockedPin:
    async def facts_open(self, user_id: str, account_id: str, session_id: str) -> bool:
        return False


class Users(FirestoreUserRepository):
    """The real repository; `meanwhile` runs between a read and the next write (another writer's change)."""
    meanwhile: Optional[Any] = None

    async def compare_and_set_fields(self, user_id, updates):
        if self.meanwhile is not None:
            await self.meanwhile()
            self.meanwhile = None
        return await super().compare_and_set_fields(user_id, updates)


class World:
    def __init__(self, *, wired: bool = True, language: str = "en", boxes=(VOICE, MONEY)) -> None:
        self.db = EvalDb()
        env = SimpleNamespace(domain_users_collection=USERS, is_production=False)
        self.accounts = FirestoreAccountRepository(self.db, ACCOUNTS)
        self.users = Users(self.db, env, self.accounts)
        policies = {r.type_id: r.policy for r in OWNER_INBOX_TYPES}
        floor = BuiltInConfig(intent_access={}, **inbox_built_ins(policies))
        configuration = ConfigurationService(user_repo=self.users, account_repo=self.accounts, built_in=floor)
        schedules = InboxScheduleSettingsService(users=self.users, configuration=configuration,
                                                 policies={box: policies[box] for box in boxes})
        self.kit = CabinetSessionKit()
        app = Quart("test_cabinet_inbox_schedules")
        app.register_blueprint(create_user_cabinet_blueprint(
            invite_service=MagicMock(), cabinet_sessions=self.kit.verifier, user_repo=self.users,
            fact_repo=MagicMock(), embedding_service=MagicMock(), connectors=ConnectorRegistry(),
            facts_pin=LockedPin(), language_service=Language(language),
            localization=LocalizationService(FileLocalizationAdapter()),
            inbox_schedules=schedules if wired else None))
        self.client = app.test_client()

    async def seed(self, who=ALEX, config: Optional[UserBotConfig] = None) -> None:
        user_id, account_id, email = who
        await self.accounts.create_account(BillingAccount(account_id=account_id, iam_policy={user_id: "owner"}))
        await self.users.create_user(UserProfile(user_id=user_id, account_id=account_id, email=email,
                                                 config=config or UserBotConfig()))

    async def call(self, method: str, box: Optional[str] = None, body: Any = None, who=ALEX, signed_in: bool = True):
        user_id, account_id, email = who
        headers = self.kit.sign_in_now(user_id, account_id, email=email).bearer if signed_in else {}
        kwargs: dict = {"headers": headers}
        if body is not None:
            kwargs["json"] = body
        return await self.client.open(PATH if box is None else f"{PATH}/{box}", method=method, **kwargs)

    async def boxes(self, who=ALEX) -> list:
        return (await (await self.call("GET", who=who)).get_json())["boxes"]

    def config(self, user_id: str = "usr-1") -> dict:
        return self.db.collection(USERS).docs[user_id]["config"]

    def inbox(self, user_id: str = "usr-1") -> dict:
        return {k: v for k, v in self.config(user_id).items() if k.startswith("inbox_")}


@pytest.fixture
async def world():
    w = World()
    await w.seed()
    return w


async def test_every_box_is_listed_in_registration_order_with_its_name_and_the_schedule_that_applies(world):
    resp = await world.call("GET")

    assert resp.status_code == 200
    assert (await resp.get_json())["boxes"] == [{"box": VOICE, "name": "Voice notes", **VOICE_DEFAULT},
                                                {"box": MONEY, "name": "Money transactions", **MONEY_DEFAULT}]


async def test_the_box_names_follow_the_owners_language():
    world = World(language="uk")
    await world.seed()

    assert [b["name"] for b in await world.boxes()] == ["Голосові нотатки", "Грошові транзакції"]


async def test_the_money_box_gains_a_user_value_the_first_time_it_is_saved_and_inherits_until_then(world):
    assert world.inbox()["inbox_schedule"] == {}

    resp = await world.call("PUT", MONEY, {"schedule": "daily", "run_times": ["07:00", "19:30"]})

    assert resp.status_code == 200
    assert await resp.get_json() == {**MONEY_DEFAULT, "run_times": ["07:00", "19:30"]}
    assert world.config()["inbox_schedule"] == {MONEY: "daily"}
    assert world.config()["inbox_run_times"] == {MONEY: ["07:00", "19:30"]}
    voice, money = await world.boxes()
    assert voice == {"box": VOICE, "name": "Voice notes", **VOICE_DEFAULT}          # the other box is untouched
    assert money["run_times"] == ["07:00", "19:30"]


async def test_each_box_keeps_its_own_schedule(world):
    await world.call("PUT", VOICE, {"schedule": "on_demand"})
    await world.call("PUT", MONEY, {"schedule": "interval", "interval_days": 3, "run_times": ["06:30"]})

    voice, money = await world.boxes()

    assert voice["schedule"] == "on_demand" and voice["run_times"] == ["08:30"]
    assert (money["schedule"], money["interval_days"], money["run_times"]) == ("interval", 3, ["06:30"])
    assert world.config()["inbox_schedule"] == {VOICE: "on_demand", MONEY: "interval"}
    assert world.config()["inbox_interval_days"] == {MONEY: 3}


@pytest.mark.parametrize("switch_to", [{"schedule": "on_demand"}, {"schedule": "immediate"}, {"schedule": "daily"}])
async def test_switching_a_boxs_schedule_removes_only_that_boxs_values_of_the_one_left_behind(world, switch_to):
    await world.call("PUT", VOICE, {"schedule": "daily", "run_times": ["09:00", "21:00"]})
    await world.call("PUT", MONEY, {"schedule": "immediate", "quiet_hours": "22:30-07:00"})
    await world.call("PUT", MONEY, {"schedule": "interval", "interval_days": 5, "run_times": ["06:00"]})

    resp = await world.call("PUT", MONEY, switch_to)

    assert resp.status_code == 200
    assert await resp.get_json() == {**MONEY_DEFAULT, "schedule": switch_to["schedule"], "quiet_hours": "22:30-07:00"}
    stored = world.inbox()
    assert stored["inbox_schedule"] == {VOICE: "daily", MONEY: switch_to["schedule"]}
    assert stored["inbox_run_times"] == {VOICE: ["09:00", "21:00"]}                 # the money box inherits again
    assert stored["inbox_interval_days"] == {}
    assert stored["inbox_quiet_hours"] == "22:30-07:00"                              # inbox-wide: kept


async def test_the_quiet_hours_are_one_value_for_every_box(world):
    resp = await world.call("PUT", MONEY, {"schedule": "immediate", "quiet_hours": "22:30-07:00"})

    assert resp.status_code == 200
    assert await resp.get_json() == {**MONEY_DEFAULT, "schedule": "immediate", "quiet_hours": "22:30-07:00"}
    assert world.config()["inbox_quiet_hours"] == "22:30-07:00"
    assert [b["quiet_hours"] for b in await world.boxes()] == ["22:30-07:00", "22:30-07:00"]


@pytest.mark.parametrize("body, error", [
    ({"schedule": "daily", "run_times": ["7:00"]}, "run_times"),
    ({"schedule": "daily", "run_times": ["06:00", "08:30", "12:00", "18:00", "21:00"]}, "run_times"),
    ({"schedule": "interval", "interval_days": 31, "run_times": ["07:00"]}, "interval_days"),
    ({"schedule": "interval", "run_times": ["07:00"]}, "interval_days"),
    ({"schedule": "immediate", "quiet_hours": "late"}, "quiet_hours"),
    ({"schedule": "weekly"}, "schedule"),
    ({"schedule": "on_demand", "run_times": ["07:00"]}, "field"),
    ({"schedule": "daily", "inbox_expire_days": {MONEY: 7}}, "body"),
    ("daily", "body"),
])
async def test_a_refused_edit_of_a_box_answers_400_and_writes_nothing(world, body, error):
    await world.call("PUT", MONEY, {"schedule": "daily", "run_times": ["09:00"]})
    before = dict(world.inbox())

    resp = await world.call("PUT", MONEY, body)

    assert resp.status_code == 400 and await resp.get_json() == {"error": error}
    assert world.inbox() == before


async def test_a_box_this_process_does_not_serve_answers_404_and_writes_nothing():
    world = World(boxes=(MONEY,))
    await world.seed()

    for box in (VOICE, "parcel_notice"):
        resp = await world.call("PUT", box, {"schedule": "on_demand"})
        assert resp.status_code == 404 and await resp.get_json() == {"error": "not_found"}
    assert world.inbox()["inbox_schedule"] == {}
    assert [b["box"] for b in await world.boxes()] == [MONEY]


async def test_a_change_made_meanwhile_answers_409_and_is_kept(world):
    async def clara_edits_alex_in_firestore():
        await world.db.collection(USERS).document("usr-1").update({"config.inbox_run_times.money_transaction": ["10:00"]})
    world.users.meanwhile = clara_edits_alex_in_firestore

    resp = await world.call("PUT", MONEY, {"schedule": "daily", "run_times": ["07:30"]})

    assert resp.status_code == 409 and await resp.get_json() == {"error": "stale"}
    assert world.config()["inbox_run_times"] == {MONEY: ["10:00"]}
    assert world.config()["inbox_schedule"] == {}                                    # nothing of the refused edit


async def test_only_the_signed_in_users_values_of_that_box_are_touched(world):
    await world.seed(CLARA, UserBotConfig(inbox_schedule={MONEY: "interval"}, inbox_interval_days={MONEY: 2}))
    other = {"inbox_schedule": {"memory_submission": "interval"}, "inbox_run_times": {"memory_submission": ["20:00"]},
             "inbox_interval_days": {"memory_submission": 2}, "inbox_expire_days": {MONEY: 30}}
    world.db.collection(USERS).docs["usr-1"] = {**world.db.collection(USERS).docs["usr-1"],
                                                "config": {**world.config(), **other}}

    await world.call("PUT", MONEY, {"schedule": "on_demand"})

    stored = world.inbox()
    assert stored["inbox_schedule"] == {"memory_submission": "interval", MONEY: "on_demand"}
    assert stored["inbox_run_times"] == {"memory_submission": ["20:00"]}
    assert stored["inbox_interval_days"] == {"memory_submission": 2}
    assert stored["inbox_expire_days"] == {MONEY: 30}
    assert world.inbox("usr-2")["inbox_schedule"] == {MONEY: "interval"}
    assert world.inbox("usr-2")["inbox_interval_days"] == {MONEY: 2}


async def test_a_signed_in_caller_without_a_profile_gets_404(world):
    resp = await world.call("PUT", MONEY, {"schedule": "daily"}, who=CLARA)

    assert resp.status_code == 404 and await resp.get_json() == {"error": "not_found"}


@pytest.mark.parametrize("method, box, body", [("GET", None, None), ("PUT", MONEY, {"schedule": "on_demand"})])
async def test_an_anonymous_caller_is_refused_and_nothing_is_written(world, method, box, body):
    resp = await world.call(method, box, body, signed_in=False)

    assert resp.status_code == 401
    assert world.config()["inbox_schedule"] == {}


@pytest.mark.parametrize("method, box, body", [("GET", None, None), ("PUT", MONEY, {"schedule": "on_demand"})])
async def test_without_the_service_the_routes_answer_501(method, box, body):
    world = World(wired=False)
    await world.seed()

    resp = await world.call(method, box, body)

    assert resp.status_code == 501
