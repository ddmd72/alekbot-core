"""
Unit tests for UserNotificationService.notify().

Focus: verifying that SmartResponse fields (link_list, structured_data) are
correctly delivered — regression for the bug where only .text was sent.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from datetime import datetime

from src.domain.agent import AgentResponse, AgentStatus
from src.domain.messaging import RichContent, SmartResponse
from src.domain.notification import NotificationChannel
from src.domain.notification_kind import NotificationKind
from src.infrastructure.notification_sla import NOTIFICATION_SLA
from src.ports.notification_channel_factory_port import NotificationChannelFactoryPort
from src.ports.notification_state_port import NotificationStatePort
from src.services.user_notification_service import UserNotificationService


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_USER_ID = "user-abc123"
_ACCOUNT_ID = "account-xyz"
_PLATFORM = "slack"
_CHANNEL_ID = "C0123456"

_LINK_LIST = [{"anchor": "1", "title": "Full Report", "url": "https://storage.example.com/report.html"}]
_RICH_CONTENT = RichContent(
    content_type="table",
    data={
        "title": "Results",
        "headers": ["Col A", "Col B"],
        "rows": [{"cells": ["val1", "val2"]}],
    },
    fallback_text="Results table",
)


def _make_channel_info() -> NotificationChannel:
    return NotificationChannel(
        user_id=_USER_ID,
        platform=_PLATFORM,
        channel_id=_CHANNEL_ID,
        updated_at=datetime(2026, 1, 1),
    )


def _make_response_channel(max_message_length: int = 4000) -> MagicMock:
    ch = MagicMock()
    ch.send_message = AsyncMock(return_value={"ts": "msg-placeholder-ts", "channel": "D0123456"})
    ch.send_long_text = AsyncMock(return_value={"ts": "msg-placeholder-ts", "channel": "D0123456"})
    ch.send_rich_content = AsyncMock()
    ch.send_chunked_message = AsyncMock()
    ch.max_message_length = max_message_length
    return ch


def _make_success_response(result) -> AgentResponse:
    resp = MagicMock(spec=AgentResponse)
    resp.status = AgentStatus.SUCCESS
    resp.result = result
    return resp


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def state_repo() -> AsyncMock:
    repo = AsyncMock(spec=NotificationStatePort)
    repo.get.return_value = _make_channel_info()
    repo.get_primary.return_value = None  # No explicit primary — fall through to last-active
    return repo


@pytest.fixture
def response_channel() -> MagicMock:
    return _make_response_channel()


@pytest.fixture
def channel_factory(response_channel) -> MagicMock:
    factory = MagicMock(spec=NotificationChannelFactoryPort)
    factory.create.return_value = response_channel
    return factory


@pytest.fixture
def coordinator() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def service(state_repo, channel_factory, coordinator) -> UserNotificationService:
    return UserNotificationService(
        state_repo=state_repo,
        channel_factory=channel_factory,
        coordinator=coordinator,
        notification_sla=NOTIFICATION_SLA,
    )


# ---------------------------------------------------------------------------
# Tests: notify() — SmartResponse delivery
# ---------------------------------------------------------------------------

class TestNotifySmartResponse:
    """notify() correctly delivers all three fields of SmartResponse."""

    async def test_text_only_smart_response(self, service, coordinator, response_channel):
        """Plain text SmartResponse: forwarded to send_long_text, no rich_content delivery."""
        smart = SmartResponse(text="Hello user")
        coordinator.route_message.return_value = _make_success_response(smart)

        await service.notify(_USER_ID, _ACCOUNT_ID, "some alert", kind=NotificationKind.INTERACTIVE)

        # Delivery (single-vs-thread) is owned by the channel via send_long_text;
        # notify only forwards the text + link_list.
        response_channel.send_long_text.assert_awaited_once()
        call_args = response_channel.send_long_text.call_args
        assert call_args[0][0] == "Hello user"
        assert call_args[1].get("link_list") is None
        response_channel.send_rich_content.assert_not_awaited()

    async def test_link_list_delivered(self, service, coordinator, response_channel):
        """SmartResponse with link_list: send_long_text receives exact text and link_list."""
        smart = SmartResponse(text="See [Report][1].", link_list=_LINK_LIST)
        coordinator.route_message.return_value = _make_success_response(smart)

        await service.notify(_USER_ID, _ACCOUNT_ID, "alert with links", kind=NotificationKind.INTERACTIVE)

        response_channel.send_long_text.assert_awaited_once()
        call_args = response_channel.send_long_text.call_args
        assert call_args[0][0] == "See [Report][1]."
        assert call_args[1]["link_list"] == _LINK_LIST
        response_channel.send_rich_content.assert_not_awaited()

    async def test_rich_content_delivered(self, service, coordinator, response_channel):
        """SmartResponse with structured_data: text delivered and send_rich_content called."""
        smart = SmartResponse(text="Here is your table.", structured_data=_RICH_CONTENT)
        coordinator.route_message.return_value = _make_success_response(smart)

        await service.notify(_USER_ID, _ACCOUNT_ID, "alert with table", kind=NotificationKind.INTERACTIVE)

        response_channel.send_long_text.assert_awaited_once()
        assert response_channel.send_long_text.call_args[0][0] == "Here is your table."
        response_channel.send_rich_content.assert_awaited_once_with(_RICH_CONTENT)

    async def test_link_list_and_rich_content_delivered(self, service, coordinator, response_channel):
        """Deep research case: text + link_list + structured_data all delivered."""
        smart = SmartResponse(
            text="Research done. [Повний звіт][1].",
            link_list=_LINK_LIST,
            structured_data=_RICH_CONTENT,
        )
        coordinator.route_message.return_value = _make_success_response(smart)

        await service.notify(_USER_ID, _ACCOUNT_ID, "deep research complete", kind=NotificationKind.INTERACTIVE)

        response_channel.send_long_text.assert_awaited_once()
        call_args = response_channel.send_long_text.call_args
        assert call_args[0][0] == "Research done. [Повний звіт][1]."
        assert call_args[1]["link_list"] == _LINK_LIST
        response_channel.send_rich_content.assert_awaited_once_with(_RICH_CONTENT)

    async def test_empty_link_list_not_forwarded(self, service, coordinator, response_channel):
        """Empty link_list → send_long_text gets link_list=None, not an empty list."""
        smart = SmartResponse(text="No links here.", link_list=[])
        coordinator.route_message.return_value = _make_success_response(smart)

        await service.notify(_USER_ID, _ACCOUNT_ID, "plain alert", kind=NotificationKind.INTERACTIVE)

        call_kwargs = response_channel.send_long_text.call_args[1]
        assert call_kwargs.get("link_list") is None

    async def test_no_send_when_text_empty(self, service, coordinator, response_channel):
        """Empty text + rich_content: send_message not called, send_rich_content IS called."""
        smart = SmartResponse(text="", structured_data=_RICH_CONTENT)
        coordinator.route_message.return_value = _make_success_response(smart)

        await service.notify(_USER_ID, _ACCOUNT_ID, "table only alert", kind=NotificationKind.INTERACTIVE)

        response_channel.send_message.assert_not_awaited()
        response_channel.send_rich_content.assert_awaited_once_with(_RICH_CONTENT)

    async def test_long_text_forwarded_whole_to_channel(self, service, coordinator, response_channel):
        """notify() hands the FULL text + link_list to send_long_text untouched.

        notify no longer estimates length or chooses single-vs-thread — that decision
        moved into the channel (send_long_text), which measures the rendered length.
        notify must therefore forward the complete body without truncating or pre-chunking.
        """
        long_text = "A" * 6000
        smart = SmartResponse(text=long_text, link_list=_LINK_LIST)
        coordinator.route_message.return_value = _make_success_response(smart)

        await service.notify(_USER_ID, _ACCOUNT_ID, "deep research alert", kind=NotificationKind.INTERACTIVE)

        response_channel.send_long_text.assert_awaited_once()
        call_args = response_channel.send_long_text.call_args
        assert call_args[0][0] == long_text  # full body, not truncated
        assert call_args[1]["link_list"] == _LINK_LIST
        # notify must not pre-empt the channel's decision with its own gating calls.
        response_channel.send_chunked_message.assert_not_awaited()


class TestNotifyLegacyStringResult:
    """notify() legacy path: result is a plain string, not SmartResponse."""

    async def test_string_result_delivered(self, service, coordinator, response_channel):
        """Plain string result: delivered as-is via send_long_text, no link_list, no rich_content."""
        coordinator.route_message.return_value = _make_success_response("Plain text answer")

        await service.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE)

        response_channel.send_long_text.assert_awaited_once()
        assert response_channel.send_long_text.call_args[0][0] == "Plain text answer"
        response_channel.send_rich_content.assert_not_awaited()

    async def test_none_result_not_delivered(self, service, coordinator, response_channel):
        """None result: nothing sent to channel."""
        coordinator.route_message.return_value = _make_success_response(None)

        await service.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE)

        response_channel.send_message.assert_not_awaited()
        response_channel.send_rich_content.assert_not_awaited()


class TestNotifyEarlyExits:
    """notify() silently skips when channel is unavailable."""

    async def test_no_channel_stored(self, service, state_repo, coordinator):
        """No stored channel → coordinator never called."""
        state_repo.get.return_value = None

        await service.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE)

        coordinator.route_message.assert_not_awaited()

    async def test_factory_returns_none(self, service, channel_factory, coordinator):
        """Factory returns None (unknown platform) → coordinator never called."""
        channel_factory.create.return_value = None

        await service.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE)

        coordinator.route_message.assert_not_awaited()

    async def test_agent_failure_not_delivered(self, service, coordinator, response_channel):
        """Agent returns FAILURE → nothing sent to channel."""
        fail_resp = MagicMock(spec=AgentResponse)
        fail_resp.status = AgentStatus.FAILED
        coordinator.route_message.return_value = fail_resp

        await service.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE)

        response_channel.send_message.assert_not_awaited()
        response_channel.send_rich_content.assert_not_awaited()

    async def test_state_repo_error_swallowed(self, service, state_repo, coordinator):
        """state_repo.get raises → silently returns, no crash."""
        state_repo.get.side_effect = RuntimeError("db offline")

        await service.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE)  # must not raise

        coordinator.route_message.assert_not_awaited()


class TestNotifyRequestContext:
    """notify() sets RequestContext with correct user_id/account_id during route_message."""

    async def test_request_context_set_during_route_message(self, service, coordinator, response_channel):
        """RequestContext must be active with correct IDs when coordinator.route_message is called."""
        from src.domain.request_context import get_current_user_id, get_current_account_id

        captured = {}

        async def capture_context(message):
            captured["user_id"] = get_current_user_id()
            captured["account_id"] = get_current_account_id()
            return _make_success_response(SmartResponse(text="ok"))

        coordinator.route_message.side_effect = capture_context

        await service.notify(_USER_ID, _ACCOUNT_ID, "test alert", kind=NotificationKind.INTERACTIVE)

        assert captured["user_id"] == _USER_ID
        assert captured["account_id"] == _ACCOUNT_ID


class TestNotifyRaw:
    """notify_raw() delivers text directly without agent routing."""

    async def test_raw_text_delivered(self, service, state_repo, channel_factory, response_channel):
        """notify_raw: send_long_text called with exact text (threads if long, no truncation)."""
        await service.notify_raw(_USER_ID, _ACCOUNT_ID, "📄 Full report: https://example.com")

        response_channel.send_long_text.assert_awaited_once_with(
            "📄 Full report: https://example.com"
        )
        response_channel.send_rich_content.assert_not_awaited()

    async def test_raw_no_channel_skips(self, service, state_repo, response_channel):
        """notify_raw with no stored channel → nothing sent."""
        state_repo.get.return_value = None

        await service.notify_raw(_USER_ID, _ACCOUNT_ID, "report link")

        response_channel.send_message.assert_not_awaited()


# ---------------------------------------------------------------------------
# Tests: save_channel()
# ---------------------------------------------------------------------------

class TestSaveChannel:

    async def test_saves_to_state_repo(self, service, state_repo):
        await service.save_channel(_USER_ID, "slack", "C-999")
        state_repo.save.assert_awaited_once_with(_USER_ID, "slack", "C-999")

    async def test_exception_swallowed(self, service, state_repo):
        state_repo.save = AsyncMock(side_effect=RuntimeError("db error"))
        await service.save_channel(_USER_ID, "slack", "C-999")  # must not raise


# ---------------------------------------------------------------------------
# Tests: notify_raw() — additional paths
# ---------------------------------------------------------------------------

class TestNotifyRawExtended:

    async def test_state_repo_error_swallowed(self, service, state_repo, response_channel):
        state_repo.get = AsyncMock(side_effect=RuntimeError("db error"))
        await service.notify_raw(_USER_ID, _ACCOUNT_ID, "text")  # must not raise
        response_channel.send_message.assert_not_awaited()

    async def test_factory_returns_none_skips(self, service, channel_factory, response_channel):
        channel_factory.create.return_value = None
        await service.notify_raw(_USER_ID, _ACCOUNT_ID, "text")
        response_channel.send_message.assert_not_awaited()

    async def test_send_message_exception_swallowed(self, service, response_channel):
        response_channel.send_message = AsyncMock(side_effect=RuntimeError("slack timeout"))
        await service.notify_raw(_USER_ID, _ACCOUNT_ID, "text")  # must not raise


# ---------------------------------------------------------------------------
# Tests: notify() — Slack mention + history saving
# ---------------------------------------------------------------------------

class TestNotifySlackAndHistory:

    def _make_svc_with_session_store(self, state_repo, channel_factory, coordinator):
        session_store = AsyncMock()
        session_store.append_messages_batch = AsyncMock()
        return UserNotificationService(
            state_repo=state_repo,
            channel_factory=channel_factory,
            coordinator=coordinator,
            notification_sla=NOTIFICATION_SLA,
            session_store=session_store,
        ), session_store

    async def test_slack_dm_channel_prepends_mention(
        self, state_repo, channel_factory, coordinator, response_channel
    ):
        """notify() prepends <@UID> when channel_id starts with U (Slack DM)."""
        from src.domain.notification import NotificationChannel
        state_repo.get.return_value = NotificationChannel(
            user_id=_USER_ID,
            platform="slack",
            channel_id="U1234567",  # user ID, not DM channel
            updated_at=datetime(2026, 1, 1),
        )
        from src.domain.messaging import SmartResponse
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="Hello!")
        )
        response_channel.send_message = AsyncMock(return_value={"ts": "t", "channel": "D1234567"})

        svc = UserNotificationService(
            state_repo=state_repo,
            channel_factory=channel_factory,
            coordinator=coordinator,
            notification_sla=NOTIFICATION_SLA,
        )
        await svc.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE)

        sent_text = response_channel.send_long_text.call_args[0][0]
        assert sent_text.startswith("<@U1234567>")

    async def test_history_saved_when_session_store_configured(
        self, state_repo, channel_factory, coordinator, response_channel
    ):
        from src.domain.messaging import SmartResponse
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="Done!")
        )
        svc, session_store = self._make_svc_with_session_store(
            state_repo, channel_factory, coordinator
        )
        await svc.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE, save_history=True)

        session_store.append_messages_batch.assert_awaited_once()

    async def test_user_turn_tiered_when_summary_given(
        self, state_repo, channel_factory, coordinator, response_channel
    ):
        # With a summary, the user turn must be tierable: text=short label,
        # full_text=full alert. Aged-out turns then drop the long alert body.
        from src.domain.messaging import SmartResponse
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="Done!"))
        svc, session_store = self._make_svc_with_session_store(
            state_repo, channel_factory, coordinator
        )
        await svc.notify(
            _USER_ID, _ACCOUNT_ID, "FULL ALERT BODY", kind=NotificationKind.REMINDER,
            save_history=True, system_alert_summary="short label",
        )

        user_part = session_store.append_messages_batch.call_args.kwargs["messages"][0].parts[0]
        assert user_part.text == "short label"
        assert user_part.full_text == "FULL ALERT BODY"

    async def test_user_turn_not_tiered_without_summary(
        self, state_repo, channel_factory, coordinator, response_channel
    ):
        # No summary → backward-compatible: full alert in text, no full_text (no tiering).
        from src.domain.messaging import SmartResponse
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="Done!"))
        svc, session_store = self._make_svc_with_session_store(
            state_repo, channel_factory, coordinator
        )
        await svc.notify(
            _USER_ID, _ACCOUNT_ID, "FULL ALERT BODY", kind=NotificationKind.INTERACTIVE,
            save_history=True,
        )

        user_part = session_store.append_messages_batch.call_args.kwargs["messages"][0].parts[0]
        assert user_part.text == "FULL ALERT BODY"
        assert user_part.full_text is None

    async def test_history_not_saved_when_save_history_false(
        self, state_repo, channel_factory, coordinator, response_channel
    ):
        from src.domain.messaging import SmartResponse
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="Done!")
        )
        svc, session_store = self._make_svc_with_session_store(
            state_repo, channel_factory, coordinator
        )
        await svc.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE, save_history=False)

        session_store.append_messages_batch.assert_not_awaited()

    async def test_history_save_exception_swallowed(
        self, state_repo, channel_factory, coordinator, response_channel
    ):
        from src.domain.messaging import SmartResponse
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="Done!")
        )
        svc, session_store = self._make_svc_with_session_store(
            state_repo, channel_factory, coordinator
        )
        session_store.append_messages_batch = AsyncMock(side_effect=RuntimeError("history error"))
        await svc.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE)  # must not raise


# ---------------------------------------------------------------------------
# Tests: notify_document_link()
# ---------------------------------------------------------------------------

class TestNotifyDocumentLink:

    def _svc(self, state_repo, channel_factory, *, with_session_store=False):
        session_store = AsyncMock() if with_session_store else None
        return UserNotificationService(
            state_repo=state_repo,
            channel_factory=channel_factory,
            coordinator=AsyncMock(),
            notification_sla=NOTIFICATION_SLA,
            session_store=session_store,
        ), session_store

    async def test_sends_document_link(self, state_repo, channel_factory, response_channel):
        response_channel.send_document_link = AsyncMock()
        svc, _ = self._svc(state_repo, channel_factory)
        await svc.notify_document_link(_USER_ID, _ACCOUNT_ID, "https://doc.url", "My Report")
        response_channel.send_document_link.assert_awaited_once_with(
            url="https://doc.url", label="My Report"
        )

    async def test_no_channel_skips(self, state_repo, channel_factory, response_channel):
        state_repo.get.return_value = None
        response_channel.send_document_link = AsyncMock()
        svc, _ = self._svc(state_repo, channel_factory)
        await svc.notify_document_link(_USER_ID, _ACCOUNT_ID, "https://doc.url", "Report")
        response_channel.send_document_link.assert_not_awaited()

    async def test_factory_none_skips(self, state_repo, channel_factory, response_channel):
        channel_factory.create.return_value = None
        svc, _ = self._svc(state_repo, channel_factory)
        await svc.notify_document_link(_USER_ID, _ACCOUNT_ID, "https://doc.url", "Report")

    async def test_state_repo_error_swallowed(self, state_repo, channel_factory):
        state_repo.get = AsyncMock(side_effect=RuntimeError("db error"))
        svc, _ = self._svc(state_repo, channel_factory)
        await svc.notify_document_link(_USER_ID, _ACCOUNT_ID, "https://doc.url", "Report")

    async def test_saves_history_when_session_store_present(
        self, state_repo, channel_factory, response_channel
    ):
        response_channel.send_document_link = AsyncMock()
        svc, session_store = self._svc(state_repo, channel_factory, with_session_store=True)
        await svc.notify_document_link(_USER_ID, _ACCOUNT_ID, "https://doc.url", "My Doc")
        session_store.append_messages_batch.assert_awaited_once()

    async def test_history_note_uses_key_and_open_file_when_key_given(
        self, state_repo, channel_factory, response_channel
    ):
        # With an internal key, history must point the agent at open_file (server-side
        # re-read), NOT at the user-facing URL / fetch_url.
        response_channel.send_document_link = AsyncMock()
        svc, session_store = self._svc(state_repo, channel_factory, with_session_store=True)
        await svc.notify_document_link(
            _USER_ID, _ACCOUNT_ID, "https://doc.url", "My Doc", key="docs/u/uuid-x.pdf"
        )
        msgs = session_store.append_messages_batch.call_args.kwargs["messages"]
        note = msgs[-1].parts[0].text
        assert "open_file" in note
        assert "docs/u/uuid-x.pdf" in note
        assert "https://doc.url" not in note  # URL must not leak into agent history
        assert "fetch_url" not in note

    async def test_history_note_video_key_points_to_open_file_as_attachment(
        self, state_repo, channel_factory, response_channel
    ):
        # Video can't be "read" — the note must tell the agent open_file resends
        # it as a file attachment, not text content.
        response_channel.send_document_link = AsyncMock()
        svc, session_store = self._svc(state_repo, channel_factory, with_session_store=True)
        await svc.notify_document_link(
            _USER_ID, _ACCOUNT_ID, "https://doc.url", "Your generated video",
            key="video_generation/u1/ts.mp4",
        )
        note = session_store.append_messages_batch.call_args.kwargs["messages"][-1].parts[0].text
        assert "open_file" in note
        assert "video_generation/u1/ts.mp4" in note
        assert "attachment" in note
        assert "read the full content" not in note
        assert "https://doc.url" not in note

    async def test_history_note_falls_back_to_url_without_key(
        self, state_repo, channel_factory, response_channel
    ):
        response_channel.send_document_link = AsyncMock()
        svc, session_store = self._svc(state_repo, channel_factory, with_session_store=True)
        await svc.notify_document_link(_USER_ID, _ACCOUNT_ID, "https://doc.url", "My Doc")
        note = session_store.append_messages_batch.call_args.kwargs["messages"][-1].parts[0].text
        assert "https://doc.url" in note

    @pytest.mark.parametrize(
        "key,url,intent,field,value",
        [
            ("video_generation/u1/ts.mp4", "https://doc.url", "open_file", "file_ref", "video_generation/u1/ts.mp4"),
            ("docs/u/uuid-x.pdf", "https://doc.url", "open_file", "file_ref", "docs/u/uuid-x.pdf"),
            (None, "https://doc.url/page", "fetch_url", "url", "https://doc.url/page"),
        ],
    )
    async def test_history_notes_name_the_tool_and_the_intent_as_a_commission(
        self, state_repo, channel_factory, response_channel, key, url, intent, field, value
    ):
        response_channel.send_document_link = AsyncMock()
        svc, session_store = self._svc(state_repo, channel_factory, with_session_store=True)
        await svc.notify_document_link(_USER_ID, _ACCOUNT_ID, url, "My Doc", key=key)
        note = session_store.append_messages_batch.call_args.kwargs["messages"][-1].parts[0].text
        assert "delegate_to_specialist" in note
        assert f'intent "{intent}"' in note
        assert f'"{field}": "{value}"' in note
        assert "in query" in note
        assert "intent with context=" not in note
        assert f"the {intent} intent" not in note

    async def test_send_document_link_exception_swallowed(
        self, state_repo, channel_factory, response_channel
    ):
        response_channel.send_document_link = AsyncMock(side_effect=RuntimeError("net error"))
        svc, _ = self._svc(state_repo, channel_factory)
        await svc.notify_document_link(_USER_ID, _ACCOUNT_ID, "https://doc.url", "Report")


# ---------------------------------------------------------------------------
# Tests: notify_file_bytes()
# ---------------------------------------------------------------------------

class TestNotifyFileBytes:

    def _svc(self, state_repo, channel_factory, *, with_media=True):
        platform_media = AsyncMock() if with_media else None
        if platform_media:
            platform_media.upload_file = AsyncMock()
        return UserNotificationService(
            state_repo=state_repo,
            channel_factory=channel_factory,
            coordinator=AsyncMock(),
            notification_sla=NOTIFICATION_SLA,
            platform_media={"slack": platform_media} if platform_media else None,
        ), platform_media

    async def test_no_platform_media_skips(self, state_repo, channel_factory, response_channel):
        svc, _ = self._svc(state_repo, channel_factory, with_media=False)
        await svc.notify_file_bytes(_USER_ID, _ACCOUNT_ID, b"bytes", "f.docx", "Title")
        response_channel.send_message.assert_not_awaited()

    async def test_no_channel_skips(self, state_repo, channel_factory, response_channel):
        state_repo.get.return_value = None
        svc, media = self._svc(state_repo, channel_factory)
        await svc.notify_file_bytes(_USER_ID, _ACCOUNT_ID, b"bytes", "f.docx", "Title")
        media.upload_file.assert_not_awaited()

    async def test_factory_none_skips(self, state_repo, channel_factory):
        channel_factory.create.return_value = None
        svc, media = self._svc(state_repo, channel_factory)
        await svc.notify_file_bytes(_USER_ID, _ACCOUNT_ID, b"bytes", "f.docx", "Title")
        media.upload_file.assert_not_awaited()

    async def test_state_repo_error_swallowed(self, state_repo, channel_factory):
        state_repo.get = AsyncMock(side_effect=RuntimeError("db"))
        svc, _ = self._svc(state_repo, channel_factory)
        await svc.notify_file_bytes(_USER_ID, _ACCOUNT_ID, b"bytes", "f.docx", "Title")

    async def test_uploads_file_via_media_port(self, state_repo, channel_factory, response_channel):
        response_channel.send_message = AsyncMock(return_value={"ts": "t", "channel": "D999"})
        response_channel.channel_id = "D999"
        svc, media = self._svc(state_repo, channel_factory)
        await svc.notify_file_bytes(_USER_ID, _ACCOUNT_ID, b"docx", "out.docx", "My Doc")
        media.upload_file.assert_awaited_once_with(
            file_bytes=b"docx",
            filename="out.docx",
            title="My Doc",
            channel_id="D999",
        )

    async def test_upload_exception_swallowed(self, state_repo, channel_factory, response_channel):
        response_channel.send_message = AsyncMock(return_value={"ts": "t", "channel": "D999"})
        response_channel.channel_id = "D999"
        svc, media = self._svc(state_repo, channel_factory)
        media.upload_file = AsyncMock(side_effect=RuntimeError("upload failed"))
        await svc.notify_file_bytes(_USER_ID, _ACCOUNT_ID, b"docx", "f.docx", "T")  # must not raise


# ---------------------------------------------------------------------------
# Tests: save_primary() — primary channel persistence
# ---------------------------------------------------------------------------


class TestSavePrimary:
    async def test_save_primary_writes_to_state_repo(self, service, state_repo):
        await service.save_primary(_USER_ID, _PLATFORM, _CHANNEL_ID)
        state_repo.save_primary.assert_awaited_once_with(_USER_ID, _PLATFORM, _CHANNEL_ID)

    async def test_save_primary_swallows_exception(self, service, state_repo):
        state_repo.save_primary = AsyncMock(side_effect=RuntimeError("db down"))
        # must not raise
        await service.save_primary(_USER_ID, _PLATFORM, _CHANNEL_ID)


# ---------------------------------------------------------------------------
# Tests: _resolve_channel branches not covered by main notify() tests
# ---------------------------------------------------------------------------


class TestResolveChannelEdgeCases:
    async def test_explicit_override_bypasses_state_repo(
        self, service, state_repo, coordinator, response_channel
    ):
        """When channel_id_override + platform_override are both set,
        notify() must NOT consult the state repository — the override
        wins outright."""
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="ok")
        )

        result = await service.notify(
            _USER_ID, _ACCOUNT_ID, "alert",
            kind=NotificationKind.INTERACTIVE,
            channel_id_override="C_OVERRIDE",
            platform_override="slack",
        )

        # state repo MUST NOT have been touched.
        state_repo.get.assert_not_awaited()
        state_repo.get_primary.assert_not_awaited()
        # notify still succeeded via the override.
        assert result.delivered is True

    async def test_get_primary_exception_posts_nothing_and_never_falls_back_to_get(
        self, service, state_repo, coordinator
    ):
        """If get_primary raises (e.g. transient Firestore), notify()
        must not fall back to last-active via get() (it may be a project's
        workroom, PROJECT_CHANNELS_RFC §5.8): nothing is delivered, the
        turn never started (a Cloud Task caller retries), no error bubbles."""
        state_repo.get_primary = AsyncMock(side_effect=RuntimeError("primary fetch failed"))
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="ok")
        )

        result = await service.notify(
            _USER_ID, _ACCOUNT_ID, "alert",
            kind=NotificationKind.INTERACTIVE,
        )

        state_repo.get_primary.assert_awaited_once_with(_USER_ID)
        state_repo.get.assert_not_awaited()
        assert result.delivered is False
        assert result.turn_started is False
        coordinator.route_message.assert_not_awaited()


# ---------------------------------------------------------------------------
# Tests: notify() exception path returns NotifyResult(delivered=False)
# ---------------------------------------------------------------------------


class TestNotifyExceptionPath:
    """When route_message or channel send raises, notify() must capture
    the exception and report it via NotifyResult (NOT bubble the error)."""

    async def test_route_message_exception_returns_failed_result(
        self, service, coordinator
    ):
        coordinator.route_message = AsyncMock(
            side_effect=RuntimeError("router boom")
        )

        result = await service.notify(
            _USER_ID, _ACCOUNT_ID, "alert",
            kind=NotificationKind.INTERACTIVE,
        )

        assert result.delivered is False
        assert result.agent_status == AgentStatus.FAILED
        assert "router boom" in (result.error or "")

    async def test_send_long_text_exception_returns_failed_result(
        self, service, coordinator, response_channel
    ):
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="hi")
        )
        response_channel.send_long_text = AsyncMock(
            side_effect=RuntimeError("slack down")
        )

        result = await service.notify(
            _USER_ID, _ACCOUNT_ID, "alert",
            kind=NotificationKind.INTERACTIVE,
        )

        assert result.delivered is False
        assert result.agent_status == AgentStatus.FAILED
        assert "slack down" in (result.error or "")


# ---------------------------------------------------------------------------
# Tests: tier override resolution (complexity-aware SLA)
# ---------------------------------------------------------------------------


class TestNotifyTierResolution:
    """notify(tier=…) propagates the tier-specific timeout from the SLA
    table to AgentMessage.timeout_ms. When SLA has no override for the
    given (kind, tier) the kind's default timeout is used."""

    async def test_no_tier_uses_kind_default(self, service, coordinator):
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="ok")
        )

        await service.notify(
            _USER_ID, _ACCOUNT_ID, "alert",
            kind=NotificationKind.REMINDER,
        )

        msg = coordinator.route_message.call_args[0][0]
        # REMINDER default: 600_000ms.
        assert msg.timeout_ms == 600_000

    async def test_tier_with_override_supersedes_default(
        self, service, coordinator
    ):
        from src.domain.user import PerformanceTier
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="ok")
        )

        await service.notify(
            _USER_ID, _ACCOUNT_ID, "alert",
            kind=NotificationKind.REMINDER,
            tier=PerformanceTier.PERFORMANCE,
        )

        msg = coordinator.route_message.call_args[0][0]
        # REMINDER + PERFORMANCE override: 1_500_000ms (25 min).
        assert msg.timeout_ms == 1_500_000

    async def test_eco_tier_picks_tightest_budget(self, service, coordinator):
        from src.domain.user import PerformanceTier
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="ok")
        )

        await service.notify(
            _USER_ID, _ACCOUNT_ID, "alert",
            kind=NotificationKind.REMINDER,
            tier=PerformanceTier.ECO,
        )

        msg = coordinator.route_message.call_args[0][0]
        # REMINDER + ECO override: 180_000ms (3 min).
        assert msg.timeout_ms == 180_000

    async def test_tier_ignored_when_kind_has_no_overrides(
        self, service, coordinator
    ):
        """INTERACTIVE has no tier_overrides — passing tier= must NOT
        change the resolved timeout. Caller setting tier on a fixed-
        purpose kind is silently tolerated."""
        from src.domain.user import PerformanceTier
        coordinator.route_message.return_value = _make_success_response(
            SmartResponse(text="ok")
        )

        await service.notify(
            _USER_ID, _ACCOUNT_ID, "alert",
            kind=NotificationKind.INTERACTIVE,
            tier=PerformanceTier.PERFORMANCE,
        )

        msg = coordinator.route_message.call_args[0][0]
        # INTERACTIVE: 300_000ms regardless of tier passed.
        assert msg.timeout_ms == 300_000


class TestNotifySuppressTransientRetry:
    """suppress_transient_retry flag → message context, for Cloud-Task-backed callers."""

    async def test_flag_propagated_to_message_context(self, service, coordinator, response_channel):
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="ok"))

        await service.notify(
            _USER_ID, _ACCOUNT_ID, "alert",
            kind=NotificationKind.REMINDER,
            suppress_transient_retry=True,
        )

        msg = coordinator.route_message.call_args[0][0]
        assert msg.context.get("suppress_transient_retry") is True


_CALL_EVENT = "[System: phone call with Lelik, 22:07–22:09 (2 min). The note below was posted to the user's chat.]"


class TestRecordCallSummary:
    """record_call_summary() — end-of-call note for the voice companion (Lelik): written to session history only,
    never posted to the chat (decisions/chat_carries_conversation_only.md). RFC §4.9 has no CompanionRecord store for
    Lelik, so this is the only durable trace of a call."""

    async def test_posts_nothing_to_the_chat(self, state_repo, channel_factory, response_channel):
        session_store = MagicMock()
        session_store.append_messages_batch = AsyncMock()
        svc = UserNotificationService(
            state_repo=state_repo, channel_factory=channel_factory, coordinator=MagicMock(), notification_sla={},
            session_store=session_store,
        )

        await svc.record_call_summary(
            user_id=_USER_ID, account_id=_ACCOUNT_ID, summary="Talked about Q3 budget.", call_event=_CALL_EVENT,
        )

        response_channel.send_long_text.assert_not_awaited()
        channel_factory.create.assert_not_called()
        session_store.append_messages_batch.assert_awaited_once()

    async def test_without_a_session_store_nothing_is_written_and_nothing_posted(
            self, state_repo, channel_factory, response_channel):
        svc = UserNotificationService(
            state_repo=state_repo, channel_factory=channel_factory, coordinator=MagicMock(), notification_sla={},
        )

        await svc.record_call_summary(
            user_id=_USER_ID, account_id=_ACCOUNT_ID, summary="Talked about Q3 budget.", call_event=_CALL_EVENT,
        )

        response_channel.send_long_text.assert_not_awaited()
        channel_factory.create.assert_not_called()

    async def test_persists_to_session_history(self, state_repo, channel_factory, response_channel):
        session_store = MagicMock()
        session_store.append_messages_batch = AsyncMock()
        svc = UserNotificationService(
            state_repo=state_repo,
            channel_factory=channel_factory,
            coordinator=MagicMock(),
            notification_sla={},
            session_store=session_store,
        )

        await svc.record_call_summary(
            user_id=_USER_ID, account_id=_ACCOUNT_ID, summary="Talked about Q3 budget.", call_event=_CALL_EVENT,
        )

        session_store.append_messages_batch.assert_awaited_once()
        kwargs = session_store.append_messages_batch.call_args.kwargs
        assert kwargs["session_id"] == f"{_USER_ID}:{_CHANNEL_ID}"
        assert kwargs["owner_id"] == _USER_ID
        messages = kwargs["messages"]
        # An unmistakable event, then the note the user actually received - never a
        # bare marker followed by what reads as Alek's own reply.
        assert messages[0].role == "user"
        assert messages[0].parts[0].text == _CALL_EVENT
        assert messages[1].role == "model"
        assert messages[1].parts[0].text == "📞 Talked about Q3 budget."

    async def test_no_channel_skips_delivery(self, channel_factory):
        state_repo = MagicMock()
        state_repo.get_primary = AsyncMock(return_value=None)
        state_repo.get = AsyncMock(return_value=None)
        session_store = MagicMock()
        session_store.append_messages_batch = AsyncMock()
        svc = UserNotificationService(
            state_repo=state_repo,
            channel_factory=channel_factory,
            coordinator=MagicMock(),
            notification_sla={},
            session_store=session_store,       # wired, so the skip is the missing channel's, not the missing store's
        )

        await svc.record_call_summary(user_id=_USER_ID, account_id=_ACCOUNT_ID, summary="hi", call_event=_CALL_EVENT)

        channel_factory.create.assert_not_called()
        session_store.append_messages_batch.assert_not_awaited()

    async def test_a_history_write_failure_is_swallowed(self, state_repo, channel_factory, caplog):
        session_store = MagicMock()
        session_store.append_messages_batch = AsyncMock(side_effect=RuntimeError("firestore down"))
        svc = UserNotificationService(
            state_repo=state_repo, channel_factory=channel_factory, coordinator=MagicMock(), notification_sla={},
            session_store=session_store,
        )

        with caplog.at_level("ERROR"):
            await svc.record_call_summary(user_id=_USER_ID, account_id=_ACCOUNT_ID, summary="hi", call_event=_CALL_EVENT)  # must not raise

        assert "Call summary history write failed" in caplog.text and "firestore down" in caplog.text

    async def test_absent_by_default(self, service, coordinator, response_channel):
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="ok"))

        await service.notify(
            _USER_ID, _ACCOUNT_ID, "alert",
            kind=NotificationKind.INTERACTIVE,
        )

        msg = coordinator.route_message.call_args[0][0]
        assert "suppress_transient_retry" not in msg.context


class TestNotifyEmptyAnswerResult:
    """The agent's `empty_answer` failure reaches the caller as a NotifyResult that `is_empty_answer` recognises."""

    async def test_empty_answer_failure_is_recognised_and_nothing_sent(self, service, coordinator, response_channel):
        from src.domain.notify_result import is_empty_answer
        coordinator.route_message.return_value = AgentResponse.failure(
            task_id="t", agent_id="smart", error="empty_answer",
        )

        result = await service.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE)

        assert (result.delivered, result.sent, result.error) == (False, False, "empty_answer")
        assert is_empty_answer(result) is True
        response_channel.send_message.assert_not_awaited()
        response_channel.send_rich_content.assert_not_awaited()

    async def test_other_failure_is_not_an_empty_answer(self, service, coordinator, response_channel):
        from src.domain.notify_result import is_empty_answer
        coordinator.route_message.return_value = AgentResponse.failure(
            task_id="t", agent_id="smart", error="provider exploded",
        )

        result = await service.notify(_USER_ID, _ACCOUNT_ID, "alert", kind=NotificationKind.INTERACTIVE)

        assert result.error == "provider exploded"
        assert is_empty_answer(result) is False
        response_channel.send_message.assert_not_awaited()


# ============================================================================
# The account lock (CABINET_DEVICE_SESSIONS_RFC §7.8): no channel resolves for an inactive user
# ============================================================================
class TestAccountLockChannelResolution:

    async def _world(self):
        from datetime import datetime, timezone
        from src.adapters.file_localization_adapter import FileLocalizationAdapter
        from src.services.inactive_user_check import InactiveUserCheck
        from src.services.localization_service import LocalizationService
        from tests.support.fact_review_world import FakeNotificationState, RecordingChannelFactory
        from tests.support.locked_user import AlexStore
        store = await AlexStore().seed()
        state = FakeNotificationState(datetime(2026, 11, 1, tzinfo=timezone.utc))
        await state.save_primary("user-alex", "slack", "C-alex")
        await state.save("user-alex", "telegram", "chat-alex")
        channels = RecordingChannelFactory()
        service = UserNotificationService(
            state_repo=state, channel_factory=channels, coordinator=MagicMock(), notification_sla={},
            localization=LocalizationService(FileLocalizationAdapter()),
            inactive_users=InactiveUserCheck(store.users))
        return store, channels, service

    async def test_a_locked_user_has_no_channel_and_gets_nothing_but_the_lock_notice(self):
        from src.domain.ui_messages import UIMessage
        store, channels, service = await self._world()
        assert (await service.resolve_channel("user-alex")).channel_id == "C-alex"

        await store.lock()

        assert await service.resolve_channel("user-alex") is None
        assert await service.resolve_channel("user-alex", "C-origin", "slack") is None
        assert await service.notify_raw("user-alex", "acct-alex", "Reminder: water the plants") is False
        assert await service.notify_ui_notice("user-alex", "acct-alex", UIMessage.FACTS_PIN_RESET_DONE_NOTICE,
                                              time="now") is False
        assert channels.sent == []
        assert await service.notify_ui_notice_all_channels("user-alex", UIMessage.ACCOUNT_LOCKED_DURESS_NOTICE) == 2

    async def test_a_failed_user_read_resolves_no_channel(self):
        store, channels, service = await self._world()
        store.users.get_user = AsyncMock(side_effect=RuntimeError("store down"))

        assert await service.resolve_channel("user-alex", "C-origin", "slack") is None
        assert await service.notify_raw("user-alex", "acct-alex", "Reminder") is False
        assert channels.sent == []


class TestProjectChannelTarget:
    """A channel that is a project's workroom keeps its async pairs in the project session (PROJECT_CHANNELS_RFC §5.2):
    the real project store on the evaluating Firestore fake, the real binding port contract in memory. A delivery that
    belongs to the project names its channel, as every async result does (its origin channel): the last-active fallback
    never reaches a workroom (`TestProjectWorkroomIsNoFallback`)."""

    _ORIGIN = {"channel_id_override": _CHANNEL_ID, "platform_override": _PLATFORM}

    @pytest.fixture
    def rig(self, state_repo, channel_factory, coordinator):
        from types import SimpleNamespace

        from src.adapters.firestore_project_store import FirestoreProjectStore
        from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
        from src.domain.project import ProjectExecutionSetting
        from src.domain.user import PerformanceTier
        from src.services.project_session_service import ProjectSessionService
        from src.services.project_session_target import ProjectSessionTarget
        from tests.support.firestore_eval import EvalDb

        docs: dict = {}

        class Bindings:
            async def get(self, channel_id):
                if docs.get("fail"):
                    raise RuntimeError("down")
                return docs.get(channel_id)

        sessions = ProjectSessionService(FirestoreProjectStore(EvalDb(), "eval_projects"), draw_key=lambda: "k-1")
        session_store = MagicMock()
        session_store.append_messages_batch = AsyncMock()
        service = UserNotificationService(
            state_repo=state_repo, channel_factory=channel_factory, coordinator=coordinator,
            notification_sla=NOTIFICATION_SLA, session_store=session_store,
            project_target=ProjectSessionTarget(Bindings(), sessions))
        docs[_CHANNEL_ID] = ChannelBinding(
            channel_id=_CHANNEL_ID, agent_type="project", intent="project", created_by=_USER_ID,
            kind=BINDING_KIND_PROJECT, project_slug="demo-project")
        return SimpleNamespace(service=service, sessions=sessions, docs=docs, store=session_store,
                               setting=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED))

    async def _turns(self, rig):
        session = await rig.sessions.load_session(_USER_ID, "demo-project")
        return session.turns if session else []

    async def test_a_notify_into_a_project_channel_reads_and_writes_the_project_session(self, rig, coordinator):
        from src.domain.project import HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, TurnKind

        await rig.sessions.create_project(_USER_ID, "demo-project", "demo-template", rig.setting)
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="Reminder: topic alpha"))

        result = await rig.service.notify(_USER_ID, _ACCOUNT_ID, "the venue changed", kind=NotificationKind.INTERACTIVE,
                                          fire_key="fire-1", **self._ORIGIN)

        assert result.delivered is True
        context = coordinator.route_message.call_args.args[0].context
        assert context[HISTORY_SESSION_ID_KEY] == f"project:{_USER_ID}:demo-project"
        assert context[HISTORY_WINDOW_KEY] == HISTORY_WINDOW_FULL
        assert context["session_id"] == f"{_USER_ID}:{_CHANNEL_ID}"
        [turn] = await self._turns(rig)
        assert (turn.kind, turn.text, turn.answer, turn.turn_id) == (
            TurnKind.BACKGROUND, "the venue changed", "Reminder: topic alpha", "fire-1")
        rig.store.append_messages_batch.assert_not_awaited()

    async def test_a_project_runs_note_and_its_pre_run_start_mark_reach_the_stored_record(self, rig, coordinator):
        from datetime import datetime, timezone

        from src.domain.project_turn_keys import TURN_NOTE_METADATA_KEY
        from src.domain.turn_note import ReplyNote

        await rig.sessions.create_project(_USER_ID, "demo-project", "demo-template", rig.setting)
        note = ReplyNote(reply_purpose="compared the two options and recommended the first",
                         expected_answer="a yes to go ahead; a no means the first option does not fit",
                         next_step="go ahead with the first option and log it")
        response = _make_success_response(SmartResponse(text="Options compared."))
        response.metadata = {TURN_NOTE_METADATA_KEY: note}
        inside_the_run: list = []

        async def route(_message):
            inside_the_run.append(datetime.now(timezone.utc))
            return response

        coordinator.route_message.side_effect = route
        before = datetime.now(timezone.utc)

        result = await rig.service.notify(_USER_ID, _ACCOUNT_ID, "the options are compared", kind=NotificationKind.INTERACTIVE,
                                          fire_key="fire-note", **self._ORIGIN)

        assert result.delivered is True
        stored = (await rig.sessions._store.get_project(_USER_ID, "demo-project")).turn_note
        assert stored is not None and stored.reply_purpose == note.reply_purpose
        assert (stored.expected_answer, stored.next_step) == (note.expected_answer, note.next_step)
        assert before <= stored.run_started_at <= inside_the_run[0]     # taken before the run began, never after it
        assert stored.missed_at is None

    async def test_a_background_reply_with_no_note_marks_the_stored_note_missed(self, rig, coordinator):
        from datetime import datetime

        from src.domain.project_turn_keys import TURN_NOTE_METADATA_KEY
        from src.domain.turn_note import ReplyNote

        await rig.sessions.create_project(_USER_ID, "demo-project", "demo-template", rig.setting)
        note = ReplyNote(reply_purpose="summed up the options", expected_answer="a yes",
                         next_step="record the choice")
        first = _make_success_response(SmartResponse(text="Summary drafted."))
        first.metadata = {TURN_NOTE_METADATA_KEY: note}
        second = _make_success_response(SmartResponse(text="Nothing new."))
        second.metadata = {}
        coordinator.route_message.side_effect = [first, second]
        for key in ("fire-1", "fire-2"):
            await rig.service.notify(_USER_ID, _ACCOUNT_ID, "tick", kind=NotificationKind.INTERACTIVE,
                                     fire_key=key, **self._ORIGIN)
        stored = (await rig.sessions._store.get_project(_USER_ID, "demo-project")).turn_note
        assert stored.reply_purpose == "summed up the options"
        assert isinstance(stored.missed_at, datetime) and stored.missed_at >= stored.run_started_at

    @pytest.mark.parametrize("kind", [NotificationKind.DEEP_RESEARCH, NotificationKind.EXTERNAL_TASK])
    async def test_a_background_delivery_into_a_project_channel_runs_on_the_projects_execution(
            self, rig, coordinator, kind):
        from src.domain.project import ProjectExecutionSetting
        from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY
        from src.domain.user import PerformanceTier

        pinned = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE)
        await rig.sessions.create_project(_USER_ID, "demo-project", "demo-template", pinned)
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="Done"))

        result = await rig.service.notify(_USER_ID, _ACCOUNT_ID, "the result is ready", kind=kind, **self._ORIGIN)

        assert result.delivered is True
        context = coordinator.route_message.call_args.args[0].context
        assert context[PROJECT_EXECUTION_KEY] == pinned.model_dump(mode="json")

    @pytest.mark.parametrize("kind", [NotificationKind.DEEP_RESEARCH, NotificationKind.EXTERNAL_TASK])
    async def test_a_background_delivery_into_an_ordinary_channel_carries_no_execution(
            self, rig, coordinator, kind):
        from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY

        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="Done"))

        result = await rig.service.notify(_USER_ID, _ACCOUNT_ID, "the result is ready", kind=kind,
                                          channel_id_override="C0OTHER", platform_override=_PLATFORM)

        assert result.delivered is True
        assert PROJECT_EXECUTION_KEY not in coordinator.route_message.call_args.args[0].context

    @pytest.mark.parametrize("channel, carried", [(_CHANNEL_ID, True), ("C0OTHER", False)],
                             ids=["project-channel", "ordinary-channel"])
    async def test_a_runs_own_setting_rides_beside_a_projects_only(self, rig, coordinator, channel, carried):
        from src.domain.project import ProjectExecutionSetting
        from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY, RUN_EXECUTION_KEY
        from src.domain.user import PerformanceTier

        await rig.sessions.create_project(_USER_ID, "demo-project", "demo-template", rig.setting)
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="Done"))
        own = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")

        await rig.service.notify(_USER_ID, _ACCOUNT_ID, "the result is ready", kind=NotificationKind.EXTERNAL_TASK,
                                 channel_id_override=channel, platform_override=_PLATFORM, run_execution=own)

        context = coordinator.route_message.call_args.args[0].context
        assert context.get(RUN_EXECUTION_KEY) == (own.model_dump(mode="json") if carried else None)
        if carried:
            assert context[PROJECT_EXECUTION_KEY] == rig.setting.model_dump(mode="json")

    async def test_a_delivery_into_a_project_channel_with_an_unreadable_record_runs_no_model(
            self, rig, coordinator, monkeypatch):
        await rig.sessions.create_project(_USER_ID, "demo-project", "demo-template", rig.setting)
        monkeypatch.setattr(rig.sessions, "get_project", AsyncMock(side_effect=RuntimeError("down")))

        result = await rig.service.notify(_USER_ID, _ACCOUNT_ID, "the result is ready",
                                          kind=NotificationKind.DEEP_RESEARCH, **self._ORIGIN)

        assert (result.delivered, result.error, result.turn_started) == (False, "project_read_failed", False)
        coordinator.route_message.assert_not_awaited()

    async def test_a_background_turn_keeps_no_request_frame(self, rig, coordinator):
        """Only an owner turn's request is the fold's frame (PROJECT_CHANNELS_RFC §5.3, §5.5): a background run has
        another tool list, so its frame would never match the session's cache."""
        from datetime import datetime, timezone

        from src.domain.project import RequestFrame
        from src.domain.project_turn_keys import REQUEST_FRAME_METADATA_KEY

        await rig.sessions.create_project(_USER_ID, "demo-project", "demo-template", rig.setting)
        response = _make_success_response(SmartResponse(text="Reminder: topic alpha"))
        response.metadata = {REQUEST_FRAME_METADATA_KEY: RequestFrame(
            owner_seq=0, provider="claude", model="model-x", system_prompt="SYSTEM", generation=0,
            generation_key="lamp-orbit-fern", saved_at=datetime(2026, 11, 2, tzinfo=timezone.utc))}
        coordinator.route_message.return_value = response

        result = await rig.service.notify(_USER_ID, _ACCOUNT_ID, "the venue changed",
                                          kind=NotificationKind.INTERACTIVE, fire_key="fire-1", **self._ORIGIN)

        assert result.delivered is True and len(await self._turns(rig)) == 1
        assert await rig.sessions.get_request_frame(_USER_ID, "demo-project") is None

    async def test_a_notify_without_save_history_stores_nothing(self, rig, coordinator):
        await rig.sessions.create_project(_USER_ID, "demo-project", "demo-template", rig.setting)
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="Hello"))
        await rig.service.notify(_USER_ID, _ACCOUNT_ID, "a", kind=NotificationKind.INTERACTIVE, save_history=False,
                                 **self._ORIGIN)
        assert await self._turns(rig) == []

    async def test_a_failing_project_append_is_logged_and_the_delivery_stands(self, rig, coordinator, monkeypatch, caplog):
        await rig.sessions.create_project(_USER_ID, "demo-project", "demo-template", rig.setting)
        monkeypatch.setattr(rig.service._project_target, "append_background", AsyncMock(side_effect=RuntimeError("boom")))
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="Hello"))
        result = await rig.service.notify(_USER_ID, _ACCOUNT_ID, "a", kind=NotificationKind.INTERACTIVE, **self._ORIGIN)
        assert result.delivered is True and "Failed to save project history" in caplog.text
        assert await self._turns(rig) == []

    async def test_a_project_write_failure_is_logged_and_the_delivery_stands(self, rig, coordinator):
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="Hello"))
        result = await rig.service.notify(_USER_ID, _ACCOUNT_ID, "a", kind=NotificationKind.INTERACTIVE, **self._ORIGIN)
        assert result.delivered is True    # no such project: the store refuses, the answer is already sent

    async def test_another_users_project_channel_or_a_failed_lookup_goes_the_ordinary_way(self, rig, coordinator):
        coordinator.route_message.return_value = _make_success_response(SmartResponse(text="Hello"))
        rig.docs["fail"] = True
        await rig.service.notify(_USER_ID, _ACCOUNT_ID, "a", kind=NotificationKind.INTERACTIVE, **self._ORIGIN)
        rig.store.append_messages_batch.assert_awaited_once()
        rig.docs.pop("fail")
        rig.docs[_CHANNEL_ID] = rig.docs[_CHANNEL_ID].__class__(
            channel_id=_CHANNEL_ID, agent_type="project", intent="project", created_by="someone-else",
            kind="project", project_slug="demo-project")
        rig.store.append_messages_batch.reset_mock()
        await rig.service.notify(_USER_ID, _ACCOUNT_ID, "a", kind=NotificationKind.INTERACTIVE, **self._ORIGIN)
        rig.store.append_messages_batch.assert_awaited_once()

    async def test_a_document_link_note_goes_to_the_project_session(self, rig, response_channel):
        from src.domain.project import TurnKind

        await rig.sessions.create_project(_USER_ID, "demo-project", "demo-template", rig.setting)
        response_channel.send_document_link = AsyncMock()

        await rig.service.notify_document_link(_USER_ID, _ACCOUNT_ID, "https://example.com/d", "Plan", key="docs/plan.docx",
                                              **self._ORIGIN)

        [turn] = await self._turns(rig)
        assert turn.kind is TurnKind.BACKGROUND and turn.text == "[System: async document ready — Plan]"
        assert "docs/plan.docx" in turn.answer
        rig.store.append_messages_batch.assert_not_awaited()


class TestProjectWorkroomIsNoFallback:
    """The last-active fallback of `resolve_channel` skips a project's workroom (PROJECT_CHANNELS_RFC §5.8): reached
    only when a stored primary is gone, since `$project` binds only with one. Fakes with semantics for the
    notification state and the bindings, the real `ProjectSessionTarget`, the real session store on the fake."""

    async def _world(self, *, last=("slack", "C0PROJ1"), binding="own", primary=None, target=True):
        from datetime import datetime, timezone

        from src.adapters.file_localization_adapter import FileLocalizationAdapter
        from src.adapters.firestore_session_store import FirestoreSessionStore
        from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
        from src.services.localization_service import LocalizationService
        from src.services.project_session_target import ProjectSessionTarget
        from tests.support.fact_review_world import FakeChannelBindings, FakeNotificationState, RecordingChannelFactory
        from tests.support.firestore_eval import EvalDb

        state = FakeNotificationState(datetime(2026, 11, 2, tzinfo=timezone.utc))
        await state.save("u1", *last)
        if primary is not None:
            await state.save_primary("u1", *primary)
        bindings = FakeChannelBindings()
        owners = {"own": "u1", "other": "u2"}
        if binding in owners:
            bindings.bindings["C0PROJ1"] = ChannelBinding(
                channel_id="C0PROJ1", agent_type="project", intent="project", created_by=owners[binding],
                kind=BINDING_KIND_PROJECT, project_slug="demo-project")
        elif binding == "agent":
            bindings.bindings["C0PROJ1"] = ChannelBinding(channel_id="C0PROJ1", agent_type="tutor",
                                                           intent="tutor_chat", created_by="u1")
        sessions = FirestoreSessionStore(EvalDb(), collection_prefix="eval_")
        channels = RecordingChannelFactory()
        service = UserNotificationService(
            state_repo=state, channel_factory=channels, coordinator=MagicMock(), notification_sla={},
            localization=LocalizationService(FileLocalizationAdapter()), session_store=sessions,
            project_target=ProjectSessionTarget(bindings, MagicMock()) if target else None)
        return service, channels, bindings, sessions

    @pytest.mark.parametrize("binding", ["own", "other"])
    async def test_a_project_bound_last_active_channel_gets_nothing(self, binding):
        from src.domain.ui_messages import UIMessage
        service, channels, _, sessions = await self._world(binding=binding)
        assert await service.resolve_channel("u1") is None
        assert await service.notify_raw("u1", "a1", "Reminder: topic alpha") is False
        assert await service.notify_ui_notice("u1", "a1", UIMessage.FACTS_PIN_RESET_DONE_NOTICE, time="now") is False
        assert channels.sent == [] and channels.sent_literal == []
        assert (await sessions.load_session("u1:C0PROJ1")).history == []

    @pytest.mark.parametrize("binding", [None, "agent"])
    async def test_an_ordinary_or_agent_last_active_channel_is_returned(self, binding):
        service, *_ = await self._world(binding=binding)
        assert (await service.resolve_channel("u1")).channel_id == "C0PROJ1"

    async def test_a_primary_wins_whatever_the_last_active_is(self):
        service, *_ = await self._world(primary=("slack", "D0DM1"))
        assert (await service.resolve_channel("u1")).channel_id == "D0DM1"

    async def test_an_override_is_used_even_for_a_project_channel(self):
        service, *_ = await self._world()
        assert (await service.resolve_channel("u1", "C0PROJ1", "slack")).channel_id == "C0PROJ1"

    async def test_a_failed_binding_read_returns_none_and_logs(self, caplog):
        # A failed workroom check is not "no workroom" (PROJECT_CHANNELS_RFC §5.8): the last active channel may be
        # one its members read, so nothing is resolved.
        service, _, bindings, _ = await self._world()

        async def boom(channel_id):
            raise RuntimeError("down")
        bindings.get = boom
        assert await service.resolve_channel("u1") is None
        assert "[ProjectTarget] binding lookup for C0PROJ1 failed" in caplog.text

    async def test_without_a_project_target_the_last_active_is_returned(self):
        service, *_ = await self._world(target=False)
        assert (await service.resolve_channel("u1")).channel_id == "C0PROJ1"

    async def test_the_lock_notice_still_reaches_a_project_bound_last_active_channel(self):
        from src.domain.ui_messages import UIMessage
        service, channels, *_ = await self._world()
        assert await service.notify_ui_notice_all_channels("u1", UIMessage.ACCOUNT_LOCKED_DURESS_NOTICE) == 1
        assert {(p, c) for p, c, _ in channels.sent} == {("slack", "C0PROJ1")}


class TestIsWorkroom:
    """`ProjectSessionTarget.is_workroom`: any owner's project binding is a workroom; a failed read is raised
    (logged), never answered "not a workroom"."""

    @pytest.mark.parametrize("stored, expected", [("own", True), ("other", True), ("agent", False), (None, False)])
    async def test_a_project_binding_of_any_owner_is_a_workroom(self, stored, expected):
        from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
        from src.services.project_session_target import ProjectSessionTarget
        from tests.support.fact_review_world import FakeChannelBindings

        bindings = FakeChannelBindings()
        if stored == "agent":
            bindings.bindings["C0PROJ1"] = ChannelBinding("C0PROJ1", "tutor", "tutor_chat", "u1")
        elif stored is not None:
            bindings.bindings["C0PROJ1"] = ChannelBinding(
                "C0PROJ1", "project", "project", "u1" if stored == "own" else "u2", kind=BINDING_KIND_PROJECT,
                project_slug="demo-project")
        assert await ProjectSessionTarget(bindings, MagicMock()).is_workroom("C0PROJ1") is expected

    async def test_a_failed_read_is_raised_and_logged(self, caplog):
        import logging

        from src.services.project_session_target import ProjectSessionTarget
        from tests.support.fact_review_world import FakeChannelBindings

        bindings = FakeChannelBindings()

        async def boom(channel_id):
            raise RuntimeError("down")
        bindings.get = boom
        with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError, match="down"):
            await ProjectSessionTarget(bindings, MagicMock()).is_workroom("C0PROJ1")
        assert any(r.levelno == logging.ERROR and "C0PROJ1" in r.getMessage() for r in caplog.records)


class _LinkChannel:
    """A recording channel that takes the answer path's `link_list` (`_send_answer_text`)."""

    def __init__(self, platform: str, channel_id: str) -> None:
        self.platform, self.channel_id = platform, channel_id
        self.texts: list = []

    async def send_long_text(self, text, link_list=None):
        self.texts.append(text)

    async def send_literal(self, text, to_message_id=None):
        self.texts.append(text)


class _LinkChannels(NotificationChannelFactoryPort):
    def __init__(self) -> None:
        self.channels: dict = {}

    def create(self, platform, channel_id):
        return self.channels.setdefault((platform, channel_id), _LinkChannel(platform, channel_id))

    @property
    def sent(self) -> list:
        return [(c.platform, c.channel_id, t) for c in self.channels.values() for t in c.texts]


class _Turn:
    """The agent side of a background run: records the message, may act while the run is under way (`during`), and
    answers one SmartResponse."""

    def __init__(self, answer: str = "Topic alpha: the venue changed.", during=None) -> None:
        self.messages: list = []
        self.answer, self.during = answer, during

    async def route_message(self, message):
        self.messages.append(message)
        if self.during is not None:
            await self.during()
        return AgentResponse.success(task_id=message.task_id, agent_id="smart", result=SmartResponse(text=self.answer))


class TestProjectReminderFire:
    """`notify(project_slug=...)`, a project's own reminder (PROJECT_CHANNELS_RFC §5.8): it fires in the project's
    bound channel when the binding still names the project, runs on the project session with the project's setting and
    is stored there as a background turn; otherwise it fires in the primary as an ordinary reminder. The real project
    store and session store on the evaluating Firestore fake, the real `ProjectSessionTarget`, fakes with semantics for
    the bindings and the notification state."""

    SLUG = "demo-project"
    ALERT = '[SELF-REMINDER] "Topic alpha"\nCheck whether the venue changed.'

    async def _world(self, *, bound: bool = True, binding: str = "own", target: bool = True, primary: bool = True,
                     during=None):
        from types import SimpleNamespace

        from src.adapters.firestore_project_store import FirestoreProjectStore
        from src.adapters.firestore_session_store import FirestoreSessionStore
        from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
        from src.domain.project import ProjectExecutionSetting
        from src.domain.user import PerformanceTier
        from src.services.project_session_service import ProjectSessionService
        from src.services.project_session_target import ProjectSessionTarget
        from tests.support.fact_review_world import FakeChannelBindings, FakeNotificationState
        from tests.support.firestore_eval import EvalDb

        state = FakeNotificationState(datetime(2026, 11, 2))
        if primary:
            await state.save_primary(_USER_ID, "slack", "D0PRIMARY")
        await state.save(_USER_ID, "slack", "C0PROJ1")
        store = FirestoreProjectStore(EvalDb(), "eval_projects")
        sessions = ProjectSessionService(store, draw_key=lambda: "k-1")
        setting = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")
        await sessions.create_project(_USER_ID, self.SLUG, "demo-template", setting)
        if bound:
            await store.set_bound_channel(_USER_ID, self.SLUG, "C0PROJ1")
        bindings = FakeChannelBindings()
        owners = {"own": (_USER_ID, self.SLUG), "other-slug": (_USER_ID, "other-project"), "other-owner": ("u2", self.SLUG)}
        if binding in owners:
            owner, slug = owners[binding]
            bindings.bindings["C0PROJ1"] = ChannelBinding(
                channel_id="C0PROJ1", agent_type="project", intent="project", created_by=owner,
                kind=BINDING_KIND_PROJECT, project_slug=slug)
        history = FirestoreSessionStore(EvalDb(), collection_prefix="eval_")
        channels = _LinkChannels()
        world = SimpleNamespace(state=state, store=store, sessions=sessions, bindings=bindings, history=history,
                                channels=channels, setting=setting)
        world.turn = _Turn(during=(lambda: during(world)) if during else None)
        world.service = UserNotificationService(
            state_repo=state, channel_factory=channels, coordinator=world.turn, notification_sla=NOTIFICATION_SLA,
            session_store=history, project_target=ProjectSessionTarget(bindings, sessions) if target else None)
        return world

    async def _fire(self, world, **extra):
        from src.domain.user import PerformanceTier
        from src.services.execute_reminder_task import REMINDER_FRAMING_SUFFIX

        kwargs = dict(kind=NotificationKind.REMINDER, tier=PerformanceTier.ECO, task_complexity="small_talk",
                      agent_id_override=f"smart_response_agent_{_USER_ID}", suppress_transient_retry=True,
                      origin_detail="execute_reminder", fire_key="reminder:n1@2026-11-02T09:00:00+00:00",
                      framing_suffix=REMINDER_FRAMING_SUFFIX, system_alert_summary='Received reminder: "Topic alpha"')
        kwargs.update(extra)
        return await world.service.notify(_USER_ID, _ACCOUNT_ID, self.ALERT, **kwargs)

    async def _turns(self, world):
        session = await world.sessions.load_session(_USER_ID, self.SLUG)
        return session.turns if session else []

    async def _history(self, world, channel):
        return (await world.history.load_session(f"{_USER_ID}:{channel}")).history

    async def _assert_ordinary_primary(self, world, result):
        from src.domain.project import HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_KEY
        from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY
        from src.domain.user import PerformanceTier

        assert result.delivered is True
        assert world.channels.sent == [("slack", "D0PRIMARY", "Topic alpha: the venue changed.")]
        context = world.turn.messages[0].context
        assert not {HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_KEY, PROJECT_EXECUTION_KEY} & set(context)
        # The caller's tier sets the clock, as for any reminder.
        assert world.turn.messages[0].timeout_ms == NOTIFICATION_SLA[NotificationKind.REMINDER].tier_overrides[
            PerformanceTier.ECO]
        assert len(await self._history(world, "D0PRIMARY")) == 2
        assert await self._turns(world) == []

    async def test_a_bound_project_fires_in_its_workroom_on_its_session_and_setting(self):
        from src.domain.project import HISTORY_SESSION_ID_KEY, HISTORY_WINDOW_FULL, HISTORY_WINDOW_KEY, TurnKind
        from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY
        from src.domain.user import PerformanceTier
        from src.services.execute_reminder_task import REMINDER_FRAMING_SUFFIX

        world = await self._world()

        result = await self._fire(world, project_slug=self.SLUG)

        assert result.delivered is True and result.sent is True
        assert world.channels.sent == [("slack", "C0PROJ1", "Topic alpha: the venue changed.")]
        [message] = world.turn.messages
        assert message.context[HISTORY_SESSION_ID_KEY] == f"project:{_USER_ID}:{self.SLUG}"
        assert message.context[HISTORY_WINDOW_KEY] == HISTORY_WINDOW_FULL
        assert message.context[PROJECT_EXECUTION_KEY] == world.setting.model_dump(mode="json")
        assert message.timeout_ms == NOTIFICATION_SLA[NotificationKind.REMINDER].tier_overrides[PerformanceTier.PERFORMANCE]
        # The live frame is the existing notify frame, byte for byte; the stored text is the alert alone.
        assert [p.text for p in message.context["current_message_parts"]] == [
            "[System: " + self.ALERT + REMINDER_FRAMING_SUFFIX + "]"]
        [turn] = await self._turns(world)
        assert (turn.kind, turn.text, turn.answer, turn.turn_id) == (
            TurnKind.BACKGROUND, self.ALERT, "Topic alpha: the venue changed.", "reminder:n1@2026-11-02T09:00:00+00:00")
        assert await self._history(world, "C0PROJ1") == [] and await self._history(world, "D0PRIMARY") == []

    @staticmethod
    def _owner_identity(world, slack_id="U0OWNER1"):
        from types import SimpleNamespace

        async def get_user(user_id):
            return SimpleNamespace(platform_identities={"slack": slack_id} if slack_id else {})
        world.service._project_target._users = SimpleNamespace(get_user=get_user)

    async def test_a_project_reminder_in_its_workroom_mentions_the_owner(self):
        world = await self._world()
        self._owner_identity(world)
        await self._fire(world, project_slug=self.SLUG)
        assert world.channels.sent == [("slack", "C0PROJ1", "<@U0OWNER1> Topic alpha: the venue changed.")]

    @pytest.mark.parametrize("written, posted", [
        ("<@U0OWNER1> Topic alpha.", "<@U0OWNER1> Topic alpha."),
        (" <@U0OWNER1|owner>\n<@U0OWNER1> Topic alpha.", "<@U0OWNER1> Topic alpha."),
        ("<@U0OWNER1>, topic alpha.", "<@U0OWNER1>, topic alpha."),
        ("<@U0OWNER1>\n- topic alpha\n- topic beta", "<@U0OWNER1>\n- topic alpha\n- topic beta"),
        ("<@U0OWNER1>'s topic alpha.", "<@U0OWNER1>'s topic alpha."),
        ("<@U0OWNER1>Topic alpha.", "<@U0OWNER1> Topic alpha."),
        ("<@U0OWNER1>", "<@U0OWNER1>"),
        ("<@U0OWNER1> <@U0OTHER1> topic alpha.", "<@U0OWNER1> <@U0OTHER1> topic alpha."),
        ("<@U0OTHER1> Topic alpha.", "<@U0OWNER1> <@U0OTHER1> Topic alpha."),
        ("Topic alpha for <@U0OWNER1>.", "<@U0OWNER1> Topic alpha for <@U0OWNER1>.")])
    async def test_a_mention_the_model_wrote_itself_is_not_added_a_second_time(self, written, posted):
        """The history keeps what was posted, so from the second post on the model sees its own messages open so."""
        world = await self._world()
        self._owner_identity(world)
        await self._fire(world, project_slug=self.SLUG)
        world.turn.answer = written
        await self._fire(world, project_slug=self.SLUG, fire_key="reminder:n1@2026-11-03T09:00:00+00:00")
        assert world.channels.sent[1] == ("slack", "C0PROJ1", posted)
        assert [turn.answer for turn in await self._turns(world)] == ["<@U0OWNER1> Topic alpha: the venue changed.", posted]

    async def test_the_owners_direct_message_opens_with_one_mention_too(self):
        """A project whose channel is gone posts to the primary, and its history still holds the mentions."""
        world = await self._world(bound=False)
        await world.state.save_primary(_USER_ID, "slack", "U0OWNER1")
        world.turn.answer = "<@U0OWNER1> Topic alpha."
        await self._fire(world, project_slug=self.SLUG)
        assert [text for _, _, text in world.channels.sent] == ["<@U0OWNER1> Topic alpha."]

    async def test_a_project_reminder_without_a_slack_identity_or_in_the_primary_mentions_no_one(self):
        world = await self._world()
        self._owner_identity(world, slack_id=None)
        await self._fire(world, project_slug=self.SLUG)
        assert world.channels.sent == [("slack", "C0PROJ1", "Topic alpha: the venue changed.")]
        unbound = await self._world(bound=False)
        self._owner_identity(unbound)
        await self._fire(unbound, project_slug=self.SLUG)
        assert unbound.channels.sent == [("slack", "D0PRIMARY", "Topic alpha: the venue changed.")]

    async def test_an_ordinary_reminder_mentions_no_one(self):
        world = await self._world()
        self._owner_identity(world)
        await self._fire(world)
        assert world.channels.sent and all("<@U0OWNER1>" not in text for _, _, text in world.channels.sent)

    async def test_an_unbound_project_fires_in_the_primary_as_an_ordinary_reminder(self):
        world = await self._world(bound=False)
        await self._assert_ordinary_primary(world, await self._fire(world, project_slug=self.SLUG))

    @pytest.mark.parametrize("binding", ["other-slug", "other-owner", None])
    async def test_a_channel_whose_binding_is_not_the_projects_fires_in_the_primary(self, binding):
        world = await self._world(binding=binding)
        await self._assert_ordinary_primary(world, await self._fire(world, project_slug=self.SLUG))

    async def test_a_missing_project_fires_in_the_primary(self):
        world = await self._world()
        result = await self._fire(world, project_slug="other-project")
        assert result.delivered is True
        assert world.channels.sent == [("slack", "D0PRIMARY", "Topic alpha: the venue changed.")]

    async def test_without_a_project_target_it_fires_in_the_primary(self):
        world = await self._world(target=False)
        result = await self._fire(world, project_slug=self.SLUG)
        assert result.delivered is True
        assert world.channels.sent == [("slack", "D0PRIMARY", "Topic alpha: the venue changed.")]

    @pytest.mark.parametrize("failing", ["record", "binding"])
    async def test_a_failed_project_read_runs_nothing_and_is_retryable(self, failing, monkeypatch):
        from src.domain.notify_result import is_retryable_failure

        world = await self._world()

        async def boom(*_args, **_kw):
            raise RuntimeError("down")

        monkeypatch.setattr(world.store if failing == "record" else world.bindings,
                            "get_project" if failing == "record" else "get", boom)
        result = await self._fire(world, project_slug=self.SLUG)

        assert (result.delivered, result.turn_started, result.error) == (False, False, "project_read_failed")
        assert is_retryable_failure(result)
        assert world.turn.messages == [] and world.channels.sent == []

    async def test_an_ordinary_reminder_into_the_same_world_is_unchanged(self):
        world = await self._world()
        await self._assert_ordinary_primary(world, await self._fire(world))

    @pytest.mark.parametrize("change", ["rebound", "unbound", "read-fails"])
    async def test_a_channel_that_stops_being_the_workroom_mid_run_gets_no_post_and_the_turn_stays_the_projects(
            self, change):
        from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
        from src.domain.project import TurnKind

        async def during(world):
            if change == "rebound":
                world.bindings.bindings["C0PROJ1"] = ChannelBinding(
                    channel_id="C0PROJ1", agent_type="project", intent="project", created_by=_USER_ID,
                    kind=BINDING_KIND_PROJECT, project_slug="other-project")
            elif change == "unbound":
                await world.store.set_bound_channel(_USER_ID, self.SLUG, None)
                del world.bindings.bindings["C0PROJ1"]
            else:
                async def boom(_channel_id):
                    raise RuntimeError("down")
                world.bindings.get = boom

        world = await self._world(during=during)

        result = await self._fire(world, project_slug=self.SLUG)

        assert result.delivered is True
        assert world.channels.sent == [("slack", "D0PRIMARY", "Topic alpha: the venue changed.")]
        [turn] = await self._turns(world)
        assert (turn.kind, turn.text) == (TurnKind.BACKGROUND, self.ALERT)
        assert await self._history(world, "D0PRIMARY") == [] and await self._history(world, "C0PROJ1") == []

    async def test_a_moved_workroom_with_no_primary_posts_nothing(self):
        from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding

        async def during(world):
            world.bindings.bindings["C0PROJ1"] = ChannelBinding(
                channel_id="C0PROJ1", agent_type="project", intent="project", created_by=_USER_ID,
                kind=BINDING_KIND_PROJECT, project_slug="other-project")

        world = await self._world(primary=False, during=during)

        result = await self._fire(world, project_slug=self.SLUG)

        # The last active channel is now another project's workroom: no fallback there, nothing posted, the turn ran.
        assert (result.delivered, result.turn_started, result.error) == (False, True, "no_channel")
        assert world.channels.sent == [] and await self._turns(world) == []

    async def test_a_moved_workroom_whose_primary_has_no_adapter_posts_nothing(self):
        async def during(world):
            del world.bindings.bindings["C0PROJ1"]
            real = world.channels.create
            world.channels.create = lambda platform, channel_id: (
                None if channel_id == "D0PRIMARY" else real(platform, channel_id))

        world = await self._world(during=during)

        result = await self._fire(world, project_slug=self.SLUG)

        assert (result.delivered, result.turn_started, result.error) == (
            False, True, "channel_factory_returned_none:slack")
        assert world.channels.sent == [] and await self._turns(world) == []


class TestResolveChannelReadFailures:
    """A failed read while resolving the channel answers no channel (PROJECT_CHANNELS_RFC §5.8): the next step of the
    chain may be a workroom its members read, and a Cloud Task caller retries a delivery that never started."""

    async def _service(self):
        from src.services.project_session_target import ProjectSessionTarget
        from tests.support.fact_review_world import FakeChannelBindings, FakeNotificationState

        state = FakeNotificationState(datetime(2026, 11, 2))
        await state.save(_USER_ID, "slack", "C0LAST1")
        bindings = FakeChannelBindings()
        channels = _LinkChannels()
        turn = _Turn()
        service = UserNotificationService(
            state_repo=state, channel_factory=channels, coordinator=turn, notification_sla=NOTIFICATION_SLA,
            project_target=ProjectSessionTarget(bindings, MagicMock()))
        return service, state, bindings, channels, turn

    async def test_a_failed_primary_read_resolves_nothing_and_notify_is_retryable(self, monkeypatch, caplog):
        import logging

        service, state, _, channels, turn = await self._service()

        async def boom(_user_id):
            raise RuntimeError("down")

        monkeypatch.setattr(state, "get_primary", boom)
        with caplog.at_level(logging.ERROR):
            assert await service.resolve_channel(_USER_ID) is None
            result = await service.notify(_USER_ID, _ACCOUNT_ID, "a", kind=NotificationKind.REMINDER)

        assert (result.delivered, result.turn_started, result.error) == (False, False, "no_channel")
        assert turn.messages == [] and channels.sent == []
        assert any(r.levelno == logging.ERROR and "Primary channel read failed" in r.getMessage()
                   for r in caplog.records)

    async def test_a_failed_workroom_check_of_the_last_active_resolves_nothing(self, monkeypatch, caplog):
        import logging

        service, _, bindings, channels, turn = await self._service()

        async def boom(_channel_id):
            raise RuntimeError("down")

        monkeypatch.setattr(bindings, "get", boom)
        with caplog.at_level(logging.ERROR):
            assert await service.resolve_channel(_USER_ID) is None
            result = await service.notify(_USER_ID, _ACCOUNT_ID, "a", kind=NotificationKind.REMINDER)

        assert (result.delivered, result.turn_started, result.error) == (False, False, "no_channel")
        assert turn.messages == [] and channels.sent == []
        assert any("not checked for a workroom" in r.getMessage() for r in caplog.records)

    async def test_a_readable_ordinary_last_active_is_still_returned(self):
        service, *_ = await self._service()
        assert (await service.resolve_channel(_USER_ID)).channel_id == "C0LAST1"
