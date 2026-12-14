"""`$devices` in chat: the user's three sessions as plain two-line entries, newest activity first, in each language, with no
ids, hashes, raw User-Agent or label text, and the footer that says sessions are ended in the Cabinet. An inactive user
never reaches this command: the chat gate refuses first (`tests/unit/test_locked_user_entry_points.py`, "chat")."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.billing import AccountTier, BillingAccount
from src.domain.device_session import SessionAuthKind, SessionClient
from src.domain.messaging import MessageContext
from src.domain.settings import ConsolidationSettings
from src.domain.ui_messages import UIMessage
from src.domain.user import UserProfile
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.handlers.device_list_text import devices_list_text
from src.locales import en, es, fr, uk
from src.services.device_session_service import DeviceSessionService
from src.services.localization_service import LocalizationService
from src.services.session_service import SessionService
from tests.support.device_session_repo import FakeDeviceSessionRepository

ALEX = UserProfile(user_id="user-alex", external_user_id="firebase|alex", email="alex@example.com",
                   display_name="Alex Doe", account_id="acct-alex")
ACCOUNT = BillingAccount(account_id="acct-alex", tier=AccountTier.FAMILY, iam_policy={"user-alex": "owner"})
LOCALES = {"en": en, "uk": uk, "fr": fr, "es": es}


class Env:
    def __init__(self) -> None:
        self.repo = FakeDeviceSessionRepository()
        notifications = AsyncMock()
        notifications.notify_ui_notice.return_value = True
        self.service = DeviceSessionService(
            self.repo, SessionService(secret_key="test-secret-key-must-be-32-characters-minimum"), notifications)
        self.handler = ConversationHandler(
            coordinator=MagicMock(), agent_factory=MagicMock(),
            global_config=ConsolidationSettings(threshold=50, batch_size=30),
            commands=CommandServices(device_sessions=self.service),
            localization=LocalizationService(FileLocalizationAdapter()))

    async def sign_in(self, label, *, idle: timedelta, auth=SessionAuthKind.GOOGLE, client=SessionClient.WEB):
        session, _, _ = await self.service.start(ALEX, ACCOUNT, label=label, platform_hint="x", auth_kind=auth,
                                                 client=client)
        stored = session.model_copy(update={"last_seen_at": datetime.now(timezone.utc) - idle})
        self.repo.sessions[session.sid] = stored
        return stored


async def run_devices(env, language=None, command="devices"):
    channel = MagicMock()
    channel.send_message = AsyncMock()
    channel.language = language
    context = MessageContext(text=f"${command}", session_id="user-alex:C1", user_id=ALEX.user_id,
                             account_id=ALEX.account_id, attachments=[], metadata={}, language=language)
    await env.handler.handle_command(command, context, channel)
    return [c.args[0] for c in channel.send_message.await_args_list]


async def three_sessions() -> Env:
    env = Env()
    await env.sign_in("Mac — Chrome", idle=timedelta(days=3))
    await env.sign_in("iPhone — Lelik app", idle=timedelta(minutes=5), auth=SessionAuthKind.APP_KEY,
                      client=SessionClient.APP)
    await env.sign_in("Windows — Edge", idle=timedelta(hours=26), auth=SessionAuthKind.PASSKEY)
    return env


def _signed_in_en(env: Env, label: str) -> str:
    """"signed in <Mon> <day>" of the stored session with `label`, in the English words (UTC day)."""
    [created] = [s.created_at for s in env.repo.sessions.values() if s.label == label]
    day = created.astimezone(timezone.utc)
    month = en.UI_STRINGS[UIMessage.DEVICES_MONTHS.value].split()[day.month - 1]
    return f"signed in {month} {day.day}"


async def test_three_sessions_are_three_two_line_entries_newest_activity_first():
    env = await three_sessions()

    [text] = await run_devices(env, "en")

    lines = text.split("\n")
    assert lines[0] == "Devices signed in to your Cabinet (3):"
    assert lines[1:7] == [
        "• iPhone · Lelik app", f"   {_signed_in_en(env, 'iPhone — Lelik app')} · active 5 min ago",
        "• Windows · Edge", f"   {_signed_in_en(env, 'Windows — Edge')} · active yesterday",
        "• Mac · Chrome", f"   {_signed_in_en(env, 'Mac — Chrome')} · active 3 d ago",
    ]
    assert lines[7] == en.UI_STRINGS[UIMessage.DEVICES_LIST_FOOTER.value]
    assert "Settings → Security → Devices" in lines[7]
    assert len(lines) == 8


async def test_no_id_hash_or_label_text_is_shown():
    env = await three_sessions()
    await env.sign_in("<@here> `evil` — <script>", idle=timedelta(minutes=1))

    [text] = await run_devices(env, "en")

    for stored in env.repo.sessions.values():
        assert stored.sid not in text and stored.refresh_hash not in text
    assert "evil" not in text and "<" not in text and "`evil`" not in text
    assert "Unknown device · browser" in text


@pytest.mark.parametrize("language", ["en", "uk", "fr", "es"])
async def test_each_language_gives_two_lines_per_session_without_a_missing_placeholder(language):
    env = await three_sessions()

    [text] = await run_devices(env, language)

    lines = text.split("\n")
    assert len(lines) == 8                         # the header, two lines for each of the three sessions, the footer
    assert [line.startswith("•") for line in lines[1:7]] == [True, False] * 3
    assert "{" not in text and "}" not in text
    assert LOCALES[language].UI_STRINGS[UIMessage.DEVICES_LIST_FOOTER.value] == lines[-1]


async def test_the_pure_text_of_an_empty_list_is_the_empty_line():
    now = datetime.now(timezone.utc)

    text = devices_list_text([], now, lambda message, **fmt: en.UI_STRINGS[message.value].format(**fmt))

    assert text == en.UI_STRINGS[UIMessage.DEVICES_LIST_EMPTY.value]


async def test_devices_off_still_signs_every_session_out():
    env = await three_sessions()

    [text] = await run_devices(env, "en", command="devices off")

    assert text.startswith("Signed out of 3 device(s).")
    assert [s for s in env.repo.sessions.values() if s.revoked_at is None] == []


# ---------------------------------------------------------------- the two-line entry (CABINET_DEVICE_SESSIONS_RFC delta 2026-12-14)

LIST_NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def _stored(sid, label="Mac — Chrome", *, city=None, country=None, hint=None, signed_in=datetime(2026, 12, 3, 8, 0,
            tzinfo=timezone.utc), idle=timedelta(hours=2), client=SessionClient.WEB):
    from src.domain.device_session import DeviceSession
    return DeviceSession(sid=sid, user_id="user-alex", account_id="acct-alex", label=label, platform_hint="x",
                         auth_kind=SessionAuthKind.GOOGLE, auth_at=signed_in, created_at=signed_in,
                         last_seen_at=LIST_NOW - idle, expires_at=LIST_NOW + timedelta(days=20), refresh_hash="h",
                         purge_after=LIST_NOW + timedelta(days=20), client=client, geo_city=city, geo_country=country,
                         model_hint=hint)


def _ui(language):
    return lambda message, **fmt: LOCALES[language].UI_STRINGS[message.value].format(**fmt)


@pytest.mark.parametrize("city, country, second", [
    ("Springfield", "Portugal", "   Springfield, Portugal · signed in Dec 3 · active 2 h ago"),
    (None, "Germany", "   Germany · signed in Dec 3 · active 2 h ago"),
    (None, None, "   signed in Dec 3 · active 2 h ago"),
    ("Springfield", None, "   signed in Dec 3 · active 2 h ago"),         # a city alone is never shown
])
def test_line_two_names_the_place_the_sign_in_day_and_the_activity_and_drops_what_is_unknown(city, country, second):
    text = devices_list_text([_stored("s1", city=city, country=country)], LIST_NOW, _ui("en"))
    assert text.split("\n")[1:3] == ["• Mac · Chrome", second]


def test_line_one_names_the_model_hint_when_the_session_has_one():
    text = devices_list_text([_stored("s1", hint="MacBook Pro 14″"), _stored("s2", hint="Mac · 1920×1080",
                                                                              idle=timedelta(days=3))],
                             LIST_NOW, _ui("en"))
    assert text.split("\n")[1] == "• MacBook Pro 14″ · Chrome"
    assert text.split("\n")[3] == "• Mac · 1920×1080 · Chrome"


def test_a_stored_hint_the_table_could_not_have_written_is_not_shown():
    text = devices_list_text([_stored("s1", hint="<b>Hacked</b>")], LIST_NOW, _ui("en"))
    assert text.split("\n")[1] == "• Mac · Chrome" and "Hacked" not in text


def test_two_macs_of_one_model_are_told_apart_by_line_two():
    text = devices_list_text([_stored("s1", hint="MacBook Air 13″", city="Springfield", country="Portugal"),
                              _stored("s2", hint="MacBook Air 13″", city="Porto", country="Portugal",
                                      signed_in=datetime(2026, 11, 20, tzinfo=timezone.utc), idle=timedelta(days=2))],
                             LIST_NOW, _ui("en"))
    assert text.split("\n")[1:5] == ["• MacBook Air 13″ · Chrome",
                                     "   Springfield, Portugal · signed in Dec 3 · active 2 h ago",
                                     "• MacBook Air 13″ · Chrome",
                                     "   Porto, Portugal · signed in Nov 20 · active 2 d ago"]


@pytest.mark.parametrize("language, second", [
    ("en", "   Springfield, Portugal · signed in Dec 3 · active 2 h ago"),
    ("uk", "   Springfield, Portugal · вхід 3 груд. · активність 2 год тому"),
    ("fr", "   Springfield, Portugal · connexion 3 déc. · actif il y a 2 h"),
    ("es", "   Springfield, Portugal · acceso 3 dic · activo hace 2 h"),
])
def test_line_two_in_each_language(language, second):
    text = devices_list_text([_stored("s1", city="Springfield", country="Portugal")], LIST_NOW, _ui(language))
    assert text.split("\n")[2] == second and "{" not in text


@pytest.mark.parametrize("language", ["en", "uk", "fr", "es"])
def test_every_language_has_twelve_months(language):
    assert len(LOCALES[language].UI_STRINGS[UIMessage.DEVICES_MONTHS.value].split()) == 12
