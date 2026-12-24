"""The speed of the voice and the pause before a reply at the websocket boundary of both realtime adapters: what open() and a mid-call change send, and
which of the provider's answers become `pace_changed` and `pace_refused`, `pause_changed` and
`pause_refused` (decisions/lelik_voice_modes.md § The speed of
his voice). The numbers are pinned here once: they change by decision."""
import json
from unittest.mock import AsyncMock

import pytest

from src.adapters.openai_realtime_adapter import OpenAIRealtimeAdapter
from src.adapters.realtime_voice_speed import VOICE_SPEED, pace_update
from src.adapters.xai_realtime_adapter import XaiRealtimeAdapter
from src.domain.voice_pace import VoicePace
from src.domain.voice_pause import WaitingPause

EVENT_ID = "set_voice_pace"
ADAPTERS = pytest.mark.parametrize("adapter_cls", [XaiRealtimeAdapter, OpenAIRealtimeAdapter])


class FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list = []
        self.incoming: list = []

    async def send(self, raw: str) -> None:
        self.sent.append(json.loads(raw))

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self.incoming:
            raise StopAsyncIteration
        return json.dumps(self.incoming.pop(0))

    async def close(self) -> None:
        pass


async def _opened(adapter_cls, **opening):
    ws = FakeWebSocket()
    adapter = adapter_cls(api_key="key-placeholder", ws_connect=AsyncMock(return_value=ws))
    await adapter.open(instructions="base", reasoning_effort="low", tools=[], **opening)
    return adapter, ws


async def _events(adapter, ws, *incoming):
    ws.incoming.extend(incoming)
    return [(event.type, event.payload) async for event in adapter.receive_events()]


def _updated(speed):
    return {"type": "session.updated", "session": {"audio": {"output": {"speed": speed}}}}


def test_the_speed_of_each_pace():
    assert VOICE_SPEED == {VoicePace.VERY_SLOW: 0.7, VoicePace.SLOW: 0.8, VoicePace.UNHURRIED: 0.9,
                           VoicePace.NATURAL: 1.0, VoicePace.QUICK: 1.15}


@ADAPTERS
async def test_a_call_opens_at_the_pace_it_is_given(adapter_cls):
    _, ws = await _opened(adapter_cls, pace=VoicePace.VERY_SLOW)
    assert ws.sent[0]["session"]["audio"]["output"]["speed"] == 0.7


async def test_without_a_pace_xai_is_sent_no_speed():
    _, ws = await _opened(XaiRealtimeAdapter)
    assert "speed" not in ws.sent[0]["session"]["audio"]["output"]


@pytest.mark.parametrize("adapter_cls, session", [
    (XaiRealtimeAdapter, {"audio": {"output": {"speed": 0.8}}}),
    (OpenAIRealtimeAdapter, {"type": "realtime", "audio": {"output": {"speed": 0.8}}}),
])
async def test_a_change_sends_the_speed_alone_under_its_own_event_id(adapter_cls, session):
    adapter, ws = await _opened(adapter_cls)
    await adapter.update_session(pace=VoicePace.SLOW)
    assert ws.sent[1:] == [{"type": "session.update", "event_id": EVENT_ID, "session": session}]


@ADAPTERS
async def test_the_providers_echo_of_the_asked_speed_confirms_once(adapter_cls):
    adapter, ws = await _opened(adapter_cls)
    before = await _events(adapter, ws, _updated(1.0))       # the answer to open()
    await adapter.update_session(pace=VoicePace.SLOW)
    after = await _events(adapter, ws, _updated(1.0), _updated(None), _updated(0.8), _updated(0.8))

    assert before == []
    assert after == [("pace_changed", {"pace": VoicePace.SLOW})]


@ADAPTERS
@pytest.mark.parametrize("event_id", [EVENT_ID, None])
async def test_an_error_to_the_change_is_a_refusal_and_not_an_error(adapter_cls, event_id):
    adapter, ws = await _opened(adapter_cls)
    await adapter.update_session(pace=VoicePace.SLOW)
    refusal = {"type": "error", "error": {"message": "no such field", "event_id": event_id}}

    events = await _events(adapter, ws, refusal, refusal)

    # One that names our change never ends the call, even when none is out any more (a late answer to a wish given up);
    # one that names nothing is then an error like any other.
    assert [kind for kind, _ in events] == ["pace_refused", "pace_refused" if event_id else "error"]


@ADAPTERS
async def test_an_error_of_another_event_stays_an_error(adapter_cls):
    adapter, ws = await _opened(adapter_cls)
    await adapter.update_session(pace=VoicePace.SLOW)

    events = await _events(adapter, ws, {"type": "error", "error": {"message": "x", "event_id": "event-other"}},
                           _updated(0.8))

    assert [kind for kind, _ in events] == ["error", "pace_changed"]


def test_an_error_that_names_no_event_is_the_updates_only_right_after_it():
    now = [100.0]
    update = pace_update(clock=lambda: now[0])
    update.ask(VoicePace.SLOW)
    now[0] += 60
    assert update.refused_by({"message": "x"}) is False
    assert update.refused_by({"message": "x", "event_id": EVENT_ID}) is True


async def test_openai_cuts_a_slowed_reply_within_its_own_audio():
    """The heard time of a slowed voice is longer than the item it was made from; a cut beyond the item is an error."""
    adapter, ws = await _opened(OpenAIRealtimeAdapter, pace=VoicePace.SLOW)
    await _events(adapter, ws, {"type": "response.created", "response": {}})
    await adapter.truncate("item-1", 1000)
    assert ws.sent[-1]["audio_end_ms"] == 800


async def test_openai_takes_nothing_but_a_pace_in_mid_call():
    adapter, ws = await _opened(OpenAIRealtimeAdapter)
    with pytest.raises(NotImplementedError):
        await adapter.update_session(instructions="new", pace=VoicePace.SLOW)
    assert len(ws.sent) == 1


# ---- the pause before a reply (xAI alone: on OpenAI the relay waits itself)

_XAI_TURN_DETECTION = {"type": "server_vad", "create_response": True, "interrupt_response": True}


@pytest.mark.parametrize("pause, silence_ms", [(WaitingPause.LONG, 1500), (WaitingPause.VERY_LONG, 2500),
                                               (WaitingPause.USUAL, 800)])
async def test_a_pause_sends_the_whole_turn_detection_and_is_confirmed_by_its_echo(pause, silence_ms):
    adapter, ws = await _opened(XaiRealtimeAdapter)
    await adapter.update_session(pause=pause)
    whole = {**_XAI_TURN_DETECTION, "silence_duration_ms": silence_ms}
    assert ws.sent[1:] == [{"type": "session.update", "event_id": "set_waiting_pause",
                            "session": {"turn_detection": whole}}]

    events = await _events(adapter, ws, {"type": "session.updated", "session": {}},
                           {"type": "session.updated", "session": {"turn_detection": whole}})

    assert events == [("pause_changed", {"pause": pause})]


async def test_a_refused_pause_is_no_error():
    adapter, ws = await _opened(XaiRealtimeAdapter)
    await adapter.update_session(pause=WaitingPause.LONG)
    events = await _events(adapter, ws, {"type": "error", "error": {"message": "x", "event_id": "set_waiting_pause"}})
    assert [kind for kind, _ in events] == ["pause_refused"]


async def test_openai_is_sent_no_pause():
    adapter, ws = await _opened(OpenAIRealtimeAdapter)
    with pytest.raises(NotImplementedError):
        await adapter.update_session(pause=WaitingPause.LONG)
    assert len(ws.sent) == 1
