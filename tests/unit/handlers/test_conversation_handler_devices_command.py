"""ConversationHandler: `$devices` and `$devices off` (CABINET_DEVICE_SESSIONS_RFC §7.5, §7.6) end to end over the real
`DeviceSessionService` on the in-memory repository: the list (only the owner's live sessions, a hostile label shown
as one inert entry), the kill switch (every session of the owner revoked as `kill_switch`, the reply carrying the count
and the lost-phone checklist, other users untouched), the empty list, usage, no service, a failing service, and all of
it in each of the four languages' strings."""
from __future__ import annotations

from datetime import timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.billing import AccountTier, BillingAccount
from src.domain.device_session import SessionAuthKind, SessionRevokeReason
from src.domain.messaging import MessageContext
from src.domain.settings import ConsolidationSettings
from src.domain.ui_messages import UIMessage
from src.domain.user import UserProfile
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.locales import en, es, fr, uk
from src.services.device_session_service import DeviceSessionService
from src.services.session_service import SessionService
from tests.support.device_session_repo import FakeDeviceSessionRepository

ALEX = UserProfile(user_id="user-alex", external_user_id="firebase|alex", email="alex@example.com",
                   display_name="Alex", account_id="acct-alex")
OTHER = UserProfile(user_id="user-other", external_user_id="firebase|other", email="other@example.com",
                    display_name="Other", account_id="acct-other")
ACCOUNT = BillingAccount(account_id="acct-alex", tier=AccountTier.FAMILY, iam_policy={"user-alex": "owner"})
OTHER_ACCOUNT = BillingAccount(account_id="acct-other", tier=AccountTier.FAMILY, iam_policy={"user-other": "owner"})
PHONE, MAC = "iPhone — Home Screen (call)", "Mac — Chrome"


class Env:
    def __init__(self, commands_service=True):
        self.repo = FakeDeviceSessionRepository()
        notifications = AsyncMock()
        notifications.notify_ui_notice.return_value = True
        self.service = DeviceSessionService(self.repo, SessionService(secret_key="test-secret-key-must-be-32-characters-minimum"),
                                            notifications)
        self.handler = ConversationHandler(
            coordinator=MagicMock(), agent_factory=MagicMock(),
            global_config=ConsolidationSettings(threshold=50, batch_size=30),
            commands=CommandServices(device_sessions=self.service if commands_service else None))

    async def sign_in(self, label, user=ALEX, account=ACCOUNT):
        session, _, _ = await self.service.start(user, account, label=label, platform_hint="x",
                                                 auth_kind=SessionAuthKind.GOOGLE)
        return session

    def live(self, user_id):
        return [s for s in self.repo.sessions.values() if s.user_id == user_id and s.revoked_at is None]


async def run(env, command, language=None, user=ALEX):
    channel = MagicMock()
    channel.send_message = AsyncMock()
    channel.language = language
    context = MessageContext(text=f"${command}", session_id=f"{user.user_id}:C1", user_id=user.user_id,
                             account_id=user.account_id, attachments=[], metadata={})
    await env.handler.handle_command(command, context, channel)
    return [c.args[0] for c in channel.send_message.await_args_list]


def ui(message, locale=uk, **fmt):
    return locale.UI_STRINGS[message.value].format(**fmt) if fmt else locale.UI_STRINGS[message.value]


def details(env, sid, age, locale=uk):
    """An entry's second line for a session with no stored place: the sign-in day (UTC) and the activity."""
    day = env.repo.sessions[sid].created_at.astimezone(timezone.utc)
    month = ui(UIMessage.DEVICES_MONTHS, locale).split()[day.month - 1]
    signed_in = ui(UIMessage.DEVICES_SIGNED_IN, locale, date=ui(UIMessage.DEVICES_DATE, locale, month=month, day=day.day))
    return "   " + signed_in + " · " + ui(UIMessage.DEVICES_ACTIVE, locale, age=age)


async def test_list_shows_the_owners_live_sessions_only():
    env = Env()
    phone = await env.sign_in(PHONE)
    mac = await env.sign_in(MAC)
    await env.sign_in("Their laptop", user=OTHER, account=OTHER_ACCOUNT)
    await env.service.revoke(ALEX.user_id, mac.sid, SessionRevokeReason.LOGOUT)
    ipad = await env.sign_in("iPad")
    # the phone, signed in first, was last active over a day ago: the iPad's newer activity puts it first
    env.repo.sessions[phone.sid] = phone.model_copy(update={"last_seen_at": phone.last_seen_at - timedelta(hours=26)})

    [text] = await run(env, "devices")

    assert text.split("\n") == [
        ui(UIMessage.DEVICES_LIST_HEADER, count=2),
        ui(UIMessage.DEVICES_LIST_LINE, device="iPad", app=ui(UIMessage.DEVICES_APP_BROWSER)),
        details(env, ipad.sid, ui(UIMessage.DEVICES_AGE_NOW)),
        ui(UIMessage.DEVICES_LIST_LINE, device="iPhone",
           app=ui(UIMessage.DEVICES_CALLS, app=ui(UIMessage.DEVICES_APP_HOME_SCREEN))),
        details(env, phone.sid, ui(UIMessage.DEVICES_AGE_YESTERDAY)),
        ui(UIMessage.DEVICES_LIST_FOOTER),
    ]
    # the revoked Mac and the other user's laptop (an unknown device) are absent; no raw label, provider or UTC time
    assert "Mac" not in text and ui(UIMessage.DEVICES_UNKNOWN) not in text and "Their laptop" not in text
    assert PHONE not in text and "google" not in text and "UTC" not in text


async def test_a_hostile_label_is_shown_as_one_plain_capped_entry():
    env = Env()
    hostile = await env.sign_in("<@here> `evil`\n[x](http://bad.example)" + "z" * 200)

    [text] = await run(env, "devices")

    lines = text.split("\n")
    assert len(lines) == 4                     # header, one two-line entry, footer: the newline of the label did not start a line
    assert lines[-1] == ui(UIMessage.DEVICES_LIST_FOOTER)
    for session_line in lines[1:-1]:
        assert not set("<>`") & set(session_line)
        assert "z" * 81 not in session_line
    assert lines[1] == ui(UIMessage.DEVICES_LIST_LINE, device=ui(UIMessage.DEVICES_UNKNOWN),
                          app=ui(UIMessage.DEVICES_APP_BROWSER))
    assert lines[2] == details(env, hostile.sid, ui(UIMessage.DEVICES_AGE_NOW))
    assert [part for part in ("@here", "evil", "bad.example", "zz") if part in text] == []   # no text of the label


async def test_an_empty_list_says_so():
    [text] = await run(Env(), "devices")

    assert text == ui(UIMessage.DEVICES_LIST_EMPTY)


async def test_off_revokes_every_session_of_the_owner_and_replies_with_count_and_checklist():
    env = Env()
    phone, mac = await env.sign_in(PHONE), await env.sign_in(MAC)
    theirs = await env.sign_in("Their laptop", user=OTHER, account=OTHER_ACCOUNT)

    [text] = await run(env, "devices off")

    assert text == ui(UIMessage.DEVICES_OFF_DONE, count=2) + "\n\n" + ui(UIMessage.DEVICES_CHECKLIST)
    assert "$devices off" in text and "Apple" in text and "Telegram" in text
    assert env.live(ALEX.user_id) == []
    assert {env.repo.sessions[s.sid].revoke_reason for s in (phone, mac)} == {SessionRevokeReason.KILL_SWITCH}
    assert [s.sid for s in env.live(OTHER.user_id)] == [theirs.sid]


async def test_off_with_no_session_reports_zero():
    [text] = await run(Env(), "devices off")

    assert text.startswith(ui(UIMessage.DEVICES_OFF_DONE, count=0))


async def test_any_other_argument_prints_usage_and_revokes_nothing():
    env = Env()
    await env.sign_in(PHONE)

    [text] = await run(env, "devices off now")

    assert text == ui(UIMessage.DEVICES_USAGE)
    assert len(env.live(ALEX.user_id)) == 1


async def test_without_the_service_the_command_says_unavailable():
    [text] = await run(Env(commands_service=False), "devices")

    assert text == ui(UIMessage.DEVICES_UNAVAILABLE)


async def test_a_failing_service_says_unavailable_and_does_not_raise():
    env = Env()
    env.service.revoke_all = AsyncMock(side_effect=RuntimeError("store down"))

    [text] = await run(env, "devices off")

    assert text == ui(UIMessage.DEVICES_UNAVAILABLE)


@pytest.mark.parametrize("language, locale", [("uk", uk), ("en", en), ("fr", fr), ("es", es)])
def test_every_language_has_every_devices_string(language, locale):
    for message in (UIMessage.DEVICES_UNAVAILABLE, UIMessage.DEVICES_USAGE, UIMessage.DEVICES_LIST_HEADER,
                    UIMessage.DEVICES_LIST_EMPTY, UIMessage.DEVICES_LIST_LINE, UIMessage.DEVICES_OFF_DONE,
                    UIMessage.DEVICES_CHECKLIST):
        assert locale.UI_STRINGS[message.value].strip()
    assert "$devices off" in locale.UI_STRINGS[UIMessage.DEVICES_CHECKLIST.value]
