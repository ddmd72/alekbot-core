"""Mutation survivors of `conversation_handler` (MUT-D80..D89 range): the `except Exception` handlers whose body the
mutant replaces with `return None` (6826086a, d843bf05, 295f14f1, 2fc4d62d, b20cf76d). Each test makes the guarded
call fail and asserts the owner-visible consequence the handler produces."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from src.domain.agent import AgentResponse, AgentStatus
from src.domain.geo_mark import GeoFix, GeoSource
from src.domain.long_turn import RetryVerdict
from src.domain.messaging import MessageContext, SmartResponse
from src.domain.settings import ConsolidationSettings
from src.domain.turn_clock import TurnClock
from src.domain.ui_messages import UIMessage
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.locales import uk
from src.services.long_turn_service import LongTurnService

_CHANNEL_METHODS = (
    "send_status", "send_message", "send_chunked_message", "send_flat_response",
    "update_message", "send_rich_content", "update_status_with_phrase_and_dots",
    "send_late_answer", "on_long_turn", "send_document_link", "send_file", "send_literal",
)


def _ui(message: UIMessage) -> str:
    return uk.UI_STRINGS[message.value]


def _channel():
    channel = MagicMock()
    channel.channel_id = "D1"
    channel.platform = "slack"
    for name in _CHANNEL_METHODS:
        setattr(channel, name, AsyncMock())
    channel.send_status_with_phrase = AsyncMock(return_value=("status-1", "phrase"))
    channel.get_status_phrase = AsyncMock(return_value="processing")
    channel.message_link = AsyncMock(return_value="https://example.invalid/msg")
    channel.max_message_length = 4000
    channel.supports_message_editing = True
    return channel


def _context(text="hello", **meta):
    return MessageContext(text=text, session_id="usr-1:D1", user_id="usr-1", account_id="acc-1", language="en",
                          attachments=[], metadata={"turn_id": "slack:E1", "origin_message_id": "100.1",
                                                    "event_time": 100.1, "channel": "D1", **meta})


def _handler(*, long_turns=None, commands=None, coordinator=None):
    session_store = MagicMock()
    session_store.append_messages_batch = AsyncMock()
    session_store.load_session = AsyncMock(return_value=None)
    factory = MagicMock()
    factory.ensure_agents_for_user = AsyncMock()
    factory.get_session_store = MagicMock(return_value=session_store)
    factory.user_repo.get_user = AsyncMock(return_value=None)
    coordinator = coordinator or MagicMock()
    fallback = MagicMock()
    fallback.try_quick_fallback = AsyncMock(side_effect=lambda response, *a, **k: response)
    return ConversationHandler(
        coordinator=coordinator, agent_factory=factory,
        global_config=ConsolidationSettings(threshold=50, batch_size=30),
        fallback_service=fallback, long_turn_service=long_turns, commands=commands)


def _sent(channel):
    return [c.args[0] for c in channel.send_message.await_args_list]


async def test_a_failed_turn_tells_the_owner_something_went_wrong():
    """Kills 6826086a: the outer handler sends the error status and the apology."""
    coordinator = MagicMock()
    coordinator.route_message = AsyncMock(side_effect=RuntimeError("boom"))
    channel = _channel()

    await _handler(coordinator=coordinator).handle_message(_context(), channel)

    channel.send_status.assert_awaited()
    assert _sent(channel) == ["Something went wrong on my end. Please try again."]


async def test_a_failing_heartbeat_does_not_stop_the_cancel_poll():
    """Kills d843bf05: after one failed heartbeat the loop continues, so the next one can cancel the turn."""
    service = AsyncMock(spec=LongTurnService)
    service.notice_after_s, service.heartbeat_s = 0.02, 0.01
    service.check_retry.return_value = RetryVerdict.NEW
    service.new_clock = MagicMock(side_effect=lambda session_id: TurnClock.start())
    service.heartbeat.side_effect = [RuntimeError("store down"), True]
    coordinator = MagicMock()

    async def slow(message):
        await asyncio.sleep(5.0)
        return AgentResponse(task_id="t", agent_id="smart", status=AgentStatus.SUCCESS,
                             result=SmartResponse(text="never"), confidence=1.0, metadata={})
    coordinator.route_message = AsyncMock(side_effect=slow)
    channel = _channel()

    await _handler(long_turns=service, coordinator=coordinator).handle_message(_context(), channel)

    assert service.heartbeat.await_count == 2
    assert channel.send_late_answer.call_args.args[0] == _ui(UIMessage.LONG_TURN_CANCELLED)


class _FailingGeo:
    async def locate(self, fix):
        return SimpleNamespace()

    async def record(self, mark, **kw):
        raise RuntimeError("store down")

    async def issue_link(self, binding):
        raise RuntimeError("store down")


def _geo_handler():
    return _handler(commands=CommandServices(geo_marks=_FailingGeo()))


async def test_a_geo_mark_that_cannot_be_recorded_says_so():
    """Kills 295f14f1: handle_geo_mark sends GEO_NOT_SAVED when recording fails."""
    channel = _channel()
    fix = GeoFix.parse(41.1, -8.6, 5, datetime(2026, 11, 18, 18, 40, tzinfo=timezone.utc), GeoSource.TELEGRAM_PIN)

    await _geo_handler().handle_geo_mark(fix, _context(), channel)

    assert _sent(channel) == [_ui(UIMessage.GEO_NOT_SAVED)]


async def test_a_geo_link_that_cannot_be_issued_says_unavailable():
    """Kills 2fc4d62d: `$geo` sends GEO_UNAVAILABLE when the link cannot be issued."""
    channel = _channel()
    context = _context("$geo", platform="slack", channel_type="im", slack_user_id="U1", event_type="command")

    await _geo_handler().handle_command("geo", context, channel)

    assert _sent(channel) == [_ui(UIMessage.GEO_UNAVAILABLE)]
    channel.send_document_link.assert_not_awaited()


async def test_a_drive_notes_service_failure_says_unavailable():
    """Kills b20cf76d: `$drive-notes erase-all` answers DRIVE_NOTES_UNAVAILABLE when the service raises."""
    notes = MagicMock()
    notes.request_erase_all = AsyncMock(side_effect=RuntimeError("store down"))
    handler = _handler(commands=CommandServices(drive_notes=notes))
    channel = _channel()

    await handler.handle_command("drive-notes erase-all", _context("$drive-notes erase-all"), channel)

    assert _sent(channel) == [_ui(UIMessage.DRIVE_NOTES_UNAVAILABLE)]


async def test_a_reply_to_the_inbox_picker_that_fails_is_answered_unavailable_and_never_reaches_a_model():
    """Kills 3c0ee49b: an inbox error is answered in the thread with OWNER_INBOX_UNAVAILABLE, the turn ends."""
    inbox = MagicMock()
    inbox.answer_reply = AsyncMock(side_effect=RuntimeError("store down"))
    coordinator = MagicMock()
    coordinator.route_message = AsyncMock()
    handler = _handler(commands=CommandServices(owner_inbox=inbox), coordinator=coordinator)
    channel = _channel()
    channel.send_reply = AsyncMock()

    await handler.handle_message(_context("2", reply_to_message_id="m1"), channel)

    channel.send_reply.assert_awaited_once_with(_ui(UIMessage.OWNER_INBOX_UNAVAILABLE), "m1")
    coordinator.route_message.assert_not_awaited()
