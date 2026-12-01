"""Slack HTTP adapter in a project channel (PROJECT_CHANNELS_RFC §5.1): a rejected sender gets silence there (the
rejection text would answer every message of an outside member in public) and a mention carries its channel for the
handler to drop; every other channel is unchanged."""
from typing import Any, List
from unittest.mock import AsyncMock, MagicMock

import pytest

import src.adapters.slack.http_adapter as adapter_module
from src.adapters.slack.http_adapter import HTTPModeAdapter
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.language import LanguageCode

REJECTION = "You are not registered."
PROJECT = ChannelBinding(channel_id="C0PROJ1", agent_type="project", intent="project", created_by="u1",
                         kind=BINDING_KIND_PROJECT, project_slug="demo-project")
AGENT = ChannelBinding(channel_id="C0AGENT", agent_type="tutor", intent="tutor_chat", created_by="u1")


class Bindings:
    def __init__(self, *bindings: ChannelBinding, fail: bool = False) -> None:
        self.docs = {b.channel_id: b for b in bindings}
        self.fail = fail

    async def get_fresh(self, channel_id):
        if self.fail:
            raise RuntimeError("down")
        return self.docs.get(channel_id)


class RecordingChannel:
    sent: List[str] = []

    def __init__(self, client, channel_id, token, **kw) -> None:
        pass

    async def send_message(self, text, thread_id=None, **kw):
        RecordingChannel.sent.append(text)


@pytest.fixture(autouse=True)
def recording(monkeypatch):
    RecordingChannel.sent = []
    monkeypatch.setattr(adapter_module, "SlackResponseChannel", RecordingChannel)


def _adapter(bindings: Any = None, allow: bool = False):
    adapter = object.__new__(HTTPModeAdapter)
    adapter.conversation_handler = AsyncMock()
    decision = MagicMock()
    decision.action = "allow" if allow else "reject"
    decision.message = REJECTION
    decision.user = MagicMock(user_id="u1", account_id="acc-1")
    adapter.iam_service = AsyncMock()
    adapter.iam_service.authorize.return_value = decision
    adapter.app = MagicMock()
    adapter.slack_bot_token = "xoxb-test"
    adapter._localization = None
    adapter._resolve_language = AsyncMock(return_value=LanguageCode.EN)
    if bindings is not None:
        adapter._channel_bindings = bindings
    return adapter


def _event(channel: str) -> dict:
    return {"text": "hello", "channel": channel, "user": "U0OUT", "ts": "1760000200.000200"}


async def _reject(kind: str, channel: str, bindings: Any = None) -> List[str]:
    adapter = _adapter(bindings)
    if kind == "message":
        await adapter._process_message_event(_event(channel), session_id="x")
    else:
        await adapter._process_mention_event(_event(channel), session_id="x")
    return RecordingChannel.sent


@pytest.mark.parametrize("kind", ["message", "mention"])
class TestRejectedSender:
    async def test_is_silent_in_a_project_channel(self, kind):
        assert await _reject(kind, "C0PROJ1", Bindings(PROJECT)) == []

    async def test_still_gets_the_rejection_text_in_an_ordinary_channel(self, kind):
        assert await _reject(kind, "C0OTHER", Bindings(PROJECT)) == [REJECTION]

    async def test_still_gets_the_rejection_text_in_a_channel_bound_to_an_agent(self, kind):
        assert await _reject(kind, "C0AGENT", Bindings(PROJECT, AGENT)) == [REJECTION]

    async def test_still_gets_the_rejection_text_without_a_binding_source(self, kind):
        assert await _reject(kind, "C0PROJ1", None) == [REJECTION]

    async def test_still_gets_the_rejection_text_when_the_binding_read_fails(self, kind):
        assert await _reject(kind, "C0PROJ1", Bindings(PROJECT, fail=True)) == [REJECTION]


async def test_a_mention_carries_its_channel_without_putting_it_in_the_channel_key():
    adapter = _adapter(Bindings(), allow=True)
    await adapter._process_mention_event(_event("C0PROJ1"), session_id="x")
    context = adapter.conversation_handler.handle_message.call_args.args[0]
    assert context.metadata["mention_channel"] == "C0PROJ1" and "channel" not in context.metadata
