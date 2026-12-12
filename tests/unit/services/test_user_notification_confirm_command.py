"""`post_confirm_command_to` and the call path's erase request (decision confirm_command_button.md): on Slack, with the
interactive port wired and the owner known, the command message carries the confirm button (the command text is its
prompt, the binding names the owner and the command); anywhere else, or when the button cannot be built or posted, the
command goes alone as plain text, exactly as before.

The button goes out through the real `InteractiveMessageRouter` and `SlackInteractiveMessageAdapter`, mocked at the
slack_sdk client boundary only; assertions are on what the Slack client and the channel were sent. Alex Doe is
`usr-1`, Slack `U1`."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.adapters.slack.binding_codec import decode
from src.adapters.slack.interactive_message_adapter import SlackInteractiveMessageAdapter
from src.domain.agent import DeliveryItem
from src.domain.confirm_command import CONFIRM_COMMAND_KIND
from src.domain.drive_note import DRIVE_NOTE_ERASE_DELIVERY, EraseRequestReceipt
from src.domain.interactive_binding import InteractiveBinding
from src.domain.language import LanguageCode
from src.domain.notification import NotificationChannel
from src.domain.ui_messages import UIMessage
from src.domain.user import UserProfile
from src.infrastructure.interactive_message_router import InteractiveMessageRouter
from src.locales import en
from src.ports.language_service_port import LanguageServicePort
from src.ports.user_repository import UserRepository
from src.services.localization_service import LocalizationService
from src.services.project_session_target import ProjectSessionTarget
from src.services.user_notification_service import UserNotificationService, post_confirm_command_to
from tests.unit.handlers.test_conversation_handler_project_mode import Bindings

COMMAND = "`$memory save ab12`"
T = datetime(2026, 11, 23, 9, 0, tzinfo=timezone.utc)
ERASE = EraseRequestReceipt(scope="one", code="c0ffee", note_count=1, path="R&D/Tom's plan.docx", version_count=2)


def strings(message: UIMessage) -> str:
    return en.UI_STRINGS[message.value]


def _channel(platform: str = "slack") -> MagicMock:
    ch = MagicMock()
    ch.platform, ch.channel_id = platform, "D1"
    ch.send_message = AsyncMock()
    ch.send_literal = AsyncMock()
    return ch


def _slack_client(fails: bool = False) -> MagicMock:
    c = MagicMock()
    c.chat_postMessage = AsyncMock(side_effect=RuntimeError("invalid_blocks") if fails else None,
                                   return_value={"ok": True, "channel": "D1", "ts": "1761295900.000200"})
    return c


def _router(client: MagicMock) -> InteractiveMessageRouter:
    return InteractiveMessageRouter({"slack": SlackInteractiveMessageAdapter(client)})


class TestPostConfirmCommand:

    async def test_on_slack_the_command_message_carries_the_owners_confirm_button(self):
        ch, client = _channel(), _slack_client()

        await post_confirm_command_to(ch, COMMAND, strings, _router(client), "U1")

        ch.send_message.assert_not_awaited()
        posted = client.chat_postMessage.call_args.kwargs
        assert posted["channel"] == "D1" and "thread_ts" not in posted
        prompt, actions = posted["blocks"]
        assert prompt["text"]["text"] == COMMAND
        assert decode(actions["block_id"]) == InteractiveBinding(kind=CONFIRM_COMMAND_KIND, id="U1:memory:save:ab12")
        [button] = actions["elements"]
        assert button["text"]["text"] == strings(UIMessage.CONFIRM_SAVE_FACTS_BUTTON)

    async def test_in_a_thread_the_button_message_goes_in_that_thread(self):
        ch, client = _channel(), _slack_client()

        await post_confirm_command_to(ch, COMMAND, strings, _router(client), "U1", "1761295800.000100")

        assert client.chat_postMessage.call_args.kwargs["thread_ts"] == "1761295800.000100"

    @pytest.mark.parametrize("platform, wired, owner, text", [
        ("telegram", True, "U1", COMMAND),                       # no buttons there
        ("slack", False, "U1", COMMAND),                         # no interactive port
        ("slack", True, None, COMMAND),                          # the owner unknown: nobody could press it safely
        ("slack", True, "U1", "`$task send ab12`"),              # a family without a confirm label
        ("slack", True, "U1", f"`$memory save {'x' * 300}`"),    # a binding the mechanism cannot carry
    ])
    async def test_otherwise_the_command_goes_alone_as_plain_text(self, platform, wired, owner, text):
        ch, client = _channel(platform), _slack_client()

        await post_confirm_command_to(ch, text, strings, _router(client) if wired else None, owner, "T1")

        ch.send_message.assert_awaited_once_with(text, "T1")
        client.chat_postMessage.assert_not_called()

    async def test_a_failed_button_post_is_logged_and_the_command_goes_alone(self, caplog):
        ch = _channel()

        with caplog.at_level(logging.ERROR):
            await post_confirm_command_to(ch, COMMAND, strings, _router(_slack_client(fails=True)), "U1")

        ch.send_message.assert_awaited_once_with(COMMAND, None)
        assert any("confirm button was not posted" in r.getMessage() for r in caplog.records)


class TestCallEraseRequest:
    """A drive-note erase request Alek produced during a call with Lelik (DRIVE_FILE_NOTES_RFC §4.9): its command posted
    to the owner's Slack primary carries the confirm button, the owner's Slack id read from his user record."""

    def _service(self, client: MagicMock, *, identities: dict, platform: str = "slack"):
        state = AsyncMock()
        state.get_primary.return_value = NotificationChannel(user_id="usr-1", platform=platform, channel_id="D1",
                                                             updated_at=T)
        channel = _channel(platform)
        factory = MagicMock()
        factory.create.return_value = channel
        users = AsyncMock(spec=UserRepository)
        users.get_user.return_value = UserProfile(user_id="usr-1", display_name="Alex Doe",
                                                  platform_identities=identities)
        language = AsyncMock(spec=LanguageServicePort)
        language.resolve_ui_language.return_value = LanguageCode.EN
        service = UserNotificationService(
            state_repo=state, channel_factory=factory, coordinator=MagicMock(), notification_sla={},
            localization=LocalizationService(FileLocalizationAdapter()), language=language,
            task_send_buttons=_router(client),
            project_target=ProjectSessionTarget(Bindings(), MagicMock(), users))
        return service, channel

    async def test_the_erase_command_carries_the_owners_confirm_button(self):
        client = _slack_client()
        service, channel = self._service(client, identities={"slack": "U1"})

        await service.notify_drive_note_receipt("usr-1", "acc-1", DeliveryItem(type=DRIVE_NOTE_ERASE_DELIVERY,
                                                                               data=ERASE.delivery_data()))

        channel.send_literal.assert_awaited_once()          # the request's line, literally, first
        channel.send_message.assert_not_awaited()
        prompt, actions = client.chat_postMessage.call_args.kwargs["blocks"]
        assert prompt["text"]["text"] == "`$drive-notes erase c0ffee`"
        assert decode(actions["block_id"]).id == "U1:drive-notes:erase:c0ffee"

    async def test_without_a_slack_identity_the_command_goes_alone(self):
        client = _slack_client()
        service, channel = self._service(client, identities={})

        await service.notify_drive_note_receipt("usr-1", "acc-1", DeliveryItem(type=DRIVE_NOTE_ERASE_DELIVERY,
                                                                               data=ERASE.delivery_data()))

        channel.send_message.assert_awaited_once_with("`$drive-notes erase c0ffee`", None)
        client.chat_postMessage.assert_not_called()
