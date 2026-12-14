"""The Cabinet's "Voice notes" settings routes (VOICE_NOTES_RFC §9.5, §9.10; `cabinet_voice_note_settings.py`) over the
real service, configuration service and Firestore user repository on one evaluating Firestore fake, with the built-in
floor production builds from the registered types. Callers come from the invented cast: usr-1 Alex (acc-1), usr-2 Clara
(acc-2)."""
from types import SimpleNamespace
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest
from quart import Quart

from src.adapters.firestore_account_repo import FirestoreAccountRepository
from src.adapters.firestore_user_repo import FirestoreUserRepository
from src.composition.connector_registry import ConnectorRegistry
from src.composition.owner_inbox_types import OWNER_INBOX_TYPES
from src.domain.billing import BillingAccount
from src.domain.config_resolution import BuiltInConfig
from src.domain.owner_inbox_settings import inbox_built_ins
from src.domain.user import UserBotConfig, UserProfile
from src.domain.voice_note import VOICE_NOTE_POLICY, VOICE_NOTE_TYPE_ID
from src.services.configuration_service import ConfigurationService
from src.services.inbox_schedule_settings_service import InboxScheduleSettingsService
from src.web.user_cabinet_app import create_user_cabinet_blueprint
from tests.support.cabinet_session_kit import CabinetSessionKit
from tests.support.firestore_eval import EvalDb

PATH = "/api/user/voice-notes/settings"
USERS, ACCOUNTS = "users", "accounts"
ALEX = ("usr-1", "acc-1", "alex@example.com")
CLARA = ("usr-2", "acc-2", "clara@example.com")
DEFAULT = {"schedule": "daily", "run_times": ["08:30"], "interval_days": None, "quiet_hours": "23:00-08:00"}


class Users(FirestoreUserRepository):
    """The real repository; `meanwhile` runs between a read and the next write (another writer's change)."""
    meanwhile: Optional[Any] = None

    async def compare_and_set_fields(self, user_id, updates):
        if self.meanwhile is not None:
            await self.meanwhile()
            self.meanwhile = None
        return await super().compare_and_set_fields(user_id, updates)


class World:
    def __init__(self, *, wired: bool = True) -> None:
        self.db = EvalDb()
        env = SimpleNamespace(domain_users_collection=USERS, is_production=False)
        self.accounts = FirestoreAccountRepository(self.db, ACCOUNTS)
        self.users = Users(self.db, env, self.accounts)
        floor = BuiltInConfig(intent_access={}, **inbox_built_ins({r.type_id: r.policy for r in OWNER_INBOX_TYPES}))
        configuration = ConfigurationService(user_repo=self.users, account_repo=self.accounts, built_in=floor)
        settings = InboxScheduleSettingsService(users=self.users, configuration=configuration,
                                                type_id=VOICE_NOTE_TYPE_ID, policy=VOICE_NOTE_POLICY)
        self.kit = CabinetSessionKit()
        app = Quart("test_cabinet_voice_note_settings")
        app.register_blueprint(create_user_cabinet_blueprint(
            invite_service=MagicMock(), cabinet_sessions=self.kit.verifier, user_repo=self.users,
            fact_repo=MagicMock(), embedding_service=MagicMock(), connectors=ConnectorRegistry(),
            voice_note_settings=settings if wired else None))
        self.client = app.test_client()

    async def seed(self, who=ALEX, config: Optional[UserBotConfig] = None) -> None:
        user_id, account_id, email = who
        await self.accounts.create_account(BillingAccount(account_id=account_id, iam_policy={user_id: "owner"}))
        await self.users.create_user(UserProfile(user_id=user_id, account_id=account_id, email=email,
                                                 config=config or UserBotConfig()))

    async def call(self, method: str, body: Any = None, who=ALEX, signed_in: bool = True):
        user_id, account_id, email = who
        headers = self.kit.sign_in_now(user_id, account_id, email=email).bearer if signed_in else {}
        kwargs: dict = {"headers": headers}
        if body is not None:
            kwargs["json"] = body
        return await self.client.open(PATH, method=method, **kwargs)

    def config(self, user_id: str = "usr-1") -> dict:
        return self.db.collection(USERS).docs[user_id]["config"]

    def inbox(self, user_id: str = "usr-1") -> dict:
        return {k: v for k, v in self.config(user_id).items() if k.startswith("inbox_")}


@pytest.fixture
async def world():
    w = World()
    await w.seed()
    return w


async def test_a_user_with_nothing_stored_reads_the_built_in_daily_morning(world):
    resp = await world.call("GET")

    assert resp.status_code == 200 and await resp.get_json() == DEFAULT


async def test_three_times_a_day_are_stored_at_the_users_level_and_read_back(world):
    resp = await world.call("PUT", {"schedule": "daily", "run_times": ["08:30", "13:00", "19:00"]})

    assert resp.status_code == 200
    assert await resp.get_json() == {**DEFAULT, "run_times": ["08:30", "13:00", "19:00"]}
    assert world.config()["inbox_schedule"] == {"voice_note": "daily"}
    assert world.config()["inbox_run_times"] == {"voice_note": ["08:30", "13:00", "19:00"]}
    assert await (await world.call("GET")).get_json() == {**DEFAULT, "run_times": ["08:30", "13:00", "19:00"]}


async def test_every_few_days_stores_its_interval_and_its_one_time(world):
    resp = await world.call("PUT", {"schedule": "interval", "interval_days": 3, "run_times": ["07:00"]})

    assert await resp.get_json() == {**DEFAULT, "schedule": "interval", "run_times": ["07:00"], "interval_days": 3}
    assert world.config()["inbox_interval_days"] == {"voice_note": 3}


@pytest.mark.parametrize("switch_to, expected", [
    ({"schedule": "on_demand"}, {**DEFAULT, "schedule": "on_demand"}),
    ({"schedule": "immediate"}, {**DEFAULT, "schedule": "immediate", "quiet_hours": "22:30-07:00"}),
    ({"schedule": "daily"}, DEFAULT),
])
async def test_switching_the_schedule_removes_the_values_of_the_one_left_behind(world, switch_to, expected):
    await world.call("PUT", {"schedule": "immediate", "quiet_hours": "22:30-07:00"})
    await world.call("PUT", {"schedule": "interval", "interval_days": 5, "run_times": ["06:00"]})

    resp = await world.call("PUT", switch_to)

    assert resp.status_code == 200
    stored = world.inbox()
    assert stored["inbox_schedule"] == {"voice_note": switch_to["schedule"]}
    assert stored["inbox_run_times"] == {} and stored["inbox_interval_days"] == {}      # removed: inherit again
    assert stored["inbox_quiet_hours"] == "22:30-07:00"                                # inbox-wide: kept
    view = await resp.get_json()
    if switch_to["schedule"] != "immediate":
        view["quiet_hours"] = expected["quiet_hours"] = "22:30-07:00"
    assert view == expected


async def test_immediate_sets_the_quiet_hours(world):
    resp = await world.call("PUT", {"schedule": "immediate", "quiet_hours": "00:00-06:30"})

    assert await resp.get_json() == {**DEFAULT, "schedule": "immediate", "quiet_hours": "00:00-06:30"}
    assert world.config()["inbox_quiet_hours"] == "00:00-06:30"


@pytest.mark.parametrize("body, error", [
    ({"schedule": "daily", "run_times": ["8:30"]}, "run_times"),
    ({"schedule": "daily", "run_times": ["06:00", "08:30", "12:00", "18:00", "21:00"]}, "run_times"),
    ({"schedule": "interval", "interval_days": 31, "run_times": ["08:30"]}, "interval_days"),
    ({"schedule": "interval", "run_times": ["08:30"]}, "interval_days"),
    ({"schedule": "immediate", "quiet_hours": "late"}, "quiet_hours"),
    ({"schedule": "weekly"}, "schedule"),
    ({"schedule": "on_demand", "run_times": ["08:30"]}, "field"),
    ({"schedule": "daily", "inbox_expire_days": {"voice_note": 7}}, "body"),
    ("daily", "body"),
])
async def test_a_refused_edit_answers_400_and_writes_nothing(world, body, error):
    await world.call("PUT", {"schedule": "daily", "run_times": ["09:00"]})
    before = dict(world.inbox())

    resp = await world.call("PUT", body)

    assert resp.status_code == 400 and await resp.get_json() == {"error": error}
    assert world.inbox() == before


async def test_only_the_voice_note_values_of_the_signed_in_user_are_touched(world):
    other_type = {"inbox_run_times": {"memory_submission": ["20:00"]}, "inbox_schedule": {"memory_submission": "interval"},
                  "inbox_interval_days": {"memory_submission": 2}, "inbox_expire_days": {"voice_note": 30}}
    await world.seed(CLARA, UserBotConfig(**other_type, inbox_quiet_hours="22:00-07:00"))
    world.db.collection(USERS).docs["usr-1"] = {**world.db.collection(USERS).docs["usr-1"],
                                                "config": {**world.config(), **other_type}}

    resp = await world.call("PUT", {"schedule": "on_demand"})

    assert resp.status_code == 200
    stored = world.inbox()
    assert stored["inbox_schedule"] == {"memory_submission": "interval", "voice_note": "on_demand"}
    assert stored["inbox_run_times"] == {"memory_submission": ["20:00"]}
    assert stored["inbox_interval_days"] == {"memory_submission": 2}
    assert stored["inbox_expire_days"] == {"voice_note": 30}
    clara = world.inbox("usr-2")
    assert clara["inbox_schedule"] == {"memory_submission": "interval"} and clara["inbox_quiet_hours"] == "22:00-07:00"


async def test_a_change_made_meanwhile_answers_409_and_is_kept(world):
    async def clara_edits_alex_in_firestore():
        await world.db.collection(USERS).document("usr-1").update({"config.inbox_run_times.voice_note": ["10:00"]})
    world.users.meanwhile = clara_edits_alex_in_firestore

    resp = await world.call("PUT", {"schedule": "daily", "run_times": ["07:30"]})

    assert resp.status_code == 409 and await resp.get_json() == {"error": "stale"}
    assert world.config()["inbox_run_times"] == {"voice_note": ["10:00"]}
    assert world.config()["inbox_schedule"] == {}


async def test_a_signed_in_caller_without_a_profile_gets_404(world):
    resp = await world.call("PUT", {"schedule": "daily"}, who=CLARA)

    assert resp.status_code == 404 and await resp.get_json() == {"error": "not_found"}


@pytest.mark.parametrize("method, body", [("GET", None), ("PUT", {"schedule": "on_demand"})])
async def test_an_anonymous_caller_is_refused_and_nothing_is_written(world, method, body):
    resp = await world.call(method, body, signed_in=False)

    assert resp.status_code == 401
    assert world.config()["inbox_schedule"] == {}


@pytest.mark.parametrize("method, body", [("GET", None), ("PUT", {"schedule": "on_demand"})])
async def test_without_the_service_the_routes_answer_501(method, body):
    world = World(wired=False)
    await world.seed()

    resp = await world.call(method, body)

    assert resp.status_code == 501
