"""The answer to new instructions sent with `answered` (Lelik's manner, decisions/lelik_manner.md), at xAI's websocket
boundary, beside the answers to a pace and a pause: whose each `session.updated` and each error is."""
import json
from unittest.mock import AsyncMock

import pytest

from src.adapters.openai_realtime_adapter import OpenAIRealtimeAdapter
from src.adapters.xai_realtime_adapter import XaiRealtimeAdapter
from src.domain.voice_pace import VoicePace
from src.domain.voice_pause import WaitingPause

ASKED = "base\n\nserious"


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


async def _opened(adapter_cls=XaiRealtimeAdapter):
    ws = FakeWebSocket()
    adapter = adapter_cls(api_key="key-placeholder", ws_connect=AsyncMock(return_value=ws))
    await adapter.open(instructions="base", reasoning_effort="low", tools=[])
    ws.sent.clear()
    return adapter, ws


async def _kinds(adapter, ws, *incoming):
    ws.incoming.extend(incoming)
    return [event.type async for event in adapter.receive_events()]


def _updated(speed=1.0, silence_ms=800, **session):
    return {"type": "session.updated", "session": {
        "audio": {"output": {"speed": speed}}, "turn_detection": {"silence_duration_ms": silence_ms}, **session}}


def _error(event_id=None):
    return {"type": "error", "error": {"message": "no such field", "event_id": event_id}}


async def test_the_instructions_go_alone_under_their_own_event_id():
    adapter, ws = await _opened()
    await adapter.update_session(instructions=ASKED, answered=True)
    assert ws.sent == [{"type": "session.update", "event_id": "set_instructions", "session": {"instructions": ASKED}}]


@pytest.mark.parametrize("answer", [_updated(instructions=ASKED), _updated()])
async def test_a_confirmation_counts_once_whether_it_repeats_the_instructions_or_not(answer):
    adapter, ws = await _opened()
    await adapter.update_session(instructions=ASKED, answered=True)
    assert await _kinds(adapter, ws, answer, answer) == ["instructions_changed"]


async def test_a_confirmation_that_repeats_older_instructions_is_not_the_answer():
    adapter, ws = await _opened()
    await adapter.update_session(instructions=ASKED, answered=True)
    assert await _kinds(adapter, ws, _updated(instructions="base")) == []


@pytest.mark.parametrize("setting, late, kind", [
    ({"pace": VoicePace.SLOW}, {"speed": 0.8}, "pace_changed"),
    ({"pause": WaitingPause.LONG}, {"silence_ms": 1500}, "pause_changed")])
async def test_the_late_answer_to_a_wish_is_the_wishs_and_not_the_instructions(setting, late, kind):
    adapter, ws = await _opened()
    await adapter.update_session(**setting)                                # given up by the relay, no answer in time
    await adapter.update_session(instructions=ASKED, answered=True)
    assert await _kinds(adapter, ws, _updated(**late), _updated(**late)) == [kind, "instructions_changed"]


async def test_the_answer_to_the_instructions_is_not_a_paces():
    adapter, ws = await _opened()
    await adapter.update_session(instructions=ASKED, answered=True)        # given up, answered late
    await adapter.update_session(pace=VoicePace.SLOW)
    assert await _kinds(adapter, ws, _updated(instructions=ASKED), _updated(0.8, instructions=ASKED)) == [
        "instructions_changed", "pace_changed"]


async def test_one_confirmation_can_show_that_both_hold():
    adapter, ws = await _opened()
    await adapter.update_session(instructions=ASKED, answered=True)        # its own answer was lost
    await adapter.update_session(pace=VoicePace.SLOW)
    assert await _kinds(adapter, ws, _updated(0.8, instructions=ASKED)) == ["pace_changed", "instructions_changed"]


async def test_a_refusal_is_no_error_and_names_its_own_change():
    adapter, ws = await _opened()
    await adapter.update_session(instructions=ASKED, answered=True)
    assert await _kinds(adapter, ws, _error()) == ["instructions_refused"]
    assert await _kinds(adapter, ws, _error("set_instructions"), _error("set_voice_pace"), _error()) == [
        "instructions_refused", "pace_refused", "error"]


async def test_instructions_nobody_waits_for_are_answered_with_nothing():
    """The interpreter's language pair: as before."""
    adapter, ws = await _opened()
    await adapter.update_session(instructions=ASKED)
    assert await _kinds(adapter, ws, _updated(instructions=ASKED), _error()) == ["error"]


async def test_openai_takes_no_instructions_in_mid_call():
    adapter, ws = await _opened(OpenAIRealtimeAdapter)
    with pytest.raises(NotImplementedError):
        await adapter.update_session(instructions=ASKED, answered=True)
    assert ws.sent == []
