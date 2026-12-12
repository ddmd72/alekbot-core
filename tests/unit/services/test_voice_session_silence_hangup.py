"""After the one "still there?" check, continued silence ends the call instead of holding a
voicemail box (or a phone put down) open until the carrier cuts it.

The idle hang-up: on every call, whoever owns the turns, five minutes with nobody starting to speak and no reply audio
end the call through the same teardown (the service clock and beat are injected)."""
import asyncio
import logging
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.secret_digest import fingerprint
from src.domain.voice_audio_frame import AudioFrame
from src.domain.voice_playback_tracker import PlaybackTracker
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES
from src.ports.realtime_session_port import RealtimeSessionEvent as E
from src.services.voice_session_service import VoiceSessionService


class _EchoSession:
    """Every requested response is created and finished at once, with no audio."""

    def __init__(self):
        self._events: asyncio.Queue = asyncio.Queue()
        self.notes = []

    async def open(self, **_):
        pass

    async def submit_message(self, role, text):
        self.notes.append(text)

    async def request_response(self):
        await self._events.put(E(type="response_created", payload={}))
        await self._events.put(E(type="response_done", payload={}))

    async def receive_events(self):
        while True:
            yield await self._events.get()

    async def send_audio(self, frame):
        pass

    async def close(self):
        pass


async def _call(hangup_after_s):
    session = _EchoSession()
    control = AsyncMock()
    control.fetch_session_config.return_value = {
        "instructions": "you are Lelik", "user_id": "u1", "account_id": "a1", "tools": []}

    async def inbound():
        await asyncio.sleep(5)
        return
        yield  # pragma: no cover

    service = VoiceSessionService(realtime_session_factory=MagicMock(return_value=session),
                                  control_plane=control, alert_sink=AsyncMock(),
                                  silence_timeout_s=0.3, hangup_after_silence_s=hangup_after_s)
    loop = asyncio.get_running_loop()
    started = loop.time()
    await service.handle_call(ticket="t1", inbound_audio=inbound(), send_outbound_audio=AsyncMock(),
                              clear_outbound_audio=AsyncMock(), playback=PlaybackTracker())
    return session, control, loop.time() - started


@pytest.mark.slow
@pytest.mark.asyncio
async def test_silence_after_the_check_ends_the_call_and_still_submits_the_transcript():
    session, control, elapsed = await _call(hangup_after_s=0.5)

    assert elapsed < 3  # well before the inbound stream would have ended (5 s)
    assert sum("silent" in note for note in session.notes) == 1  # the one "still there?" check first
    control.submit_transcript.assert_awaited_once()


@pytest.mark.slow
@pytest.mark.asyncio
async def test_without_a_hangup_setting_the_call_waits_for_the_line():
    _, _, elapsed = await _call(hangup_after_s=None)

    assert elapsed >= 4.5


# --- The idle hang-up ------------------------------------------------------------------------------------------------

_SETTLE_S = 0.03  # several of the injected 5 ms beats


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class _ScriptedSession:
    """Provider events come from the test; a requested response produces nothing."""

    def __init__(self):
        self.events: asyncio.Queue = asyncio.Queue()

    async def open(self, **_):
        pass

    async def submit_message(self, role, text):
        pass

    async def request_response(self):
        pass

    async def receive_events(self):
        while True:
            yield await self.events.get()

    async def send_audio(self, frame):
        pass

    async def close(self):
        pass


class _IdleCall:
    """One call on the provider that owns its turns (xAI): the relay's silence watchdog never runs there, so only the
    idle hang-up can end a silent line."""

    def __init__(self):
        self.clock = _Clock()
        self.t0 = self.clock.now
        self.session = _ScriptedSession()
        self.control = AsyncMock()
        self.control.fetch_session_config.return_value = {
            "instructions": "you are Lelik", "user_id": "u1", "account_id": "a1", "tools": [],
            "voice": VOICE_PROVIDER_PROFILES["xai"].session.to_dict()}
        self.line_open = asyncio.Event()
        self.service = VoiceSessionService(
            realtime_session_factory=MagicMock(return_value=self.session), control_plane=self.control,
            alert_sink=AsyncMock(), ask_clock=self.clock, ask_tick_s=0.005)
        self.task: asyncio.Task

    async def _inbound(self):
        await self.line_open.wait()
        return
        yield  # pragma: no cover - makes this an async generator

    async def start(self):
        self.line_open.clear()
        self.task = asyncio.ensure_future(self.service.handle_call(
            ticket="t1", inbound_audio=self._inbound(), send_outbound_audio=AsyncMock(),
            clear_outbound_audio=AsyncMock(), playback=PlaybackTracker()))
        await asyncio.sleep(_SETTLE_S)

    async def at(self, seconds: float):
        """The clock `seconds` after the call started; the watch gets a few beats to look at it."""
        self.clock.now = self.t0 + seconds
        await asyncio.sleep(_SETTLE_S)

    async def event(self, event_type: str, **payload):
        await self.session.events.put(E(type=event_type, payload=payload))
        await asyncio.sleep(_SETTLE_S)

    def ended(self) -> bool:
        return self.task.done()


def _idle_lines(caplog):
    return [r.getMessage() for r in caplog.records if "reason=idle" in r.getMessage()]


@pytest.fixture
async def idle_call():
    call = _IdleCall()
    await call.start()
    yield call
    call.line_open.set()
    await asyncio.wait_for(call.task, timeout=2)


@pytest.mark.asyncio
async def test_five_minutes_with_no_activity_ends_the_call_once_with_the_idle_reason(idle_call, caplog):
    caplog.set_level(logging.INFO)

    await idle_call.at(299.9)
    assert not idle_call.ended()

    await idle_call.at(300.0)
    await asyncio.wait_for(idle_call.task, timeout=2)
    idle_call.control.submit_transcript.assert_awaited_once()  # the usual teardown: the summary and the billing
    lines = _idle_lines(caplog)
    assert len(lines) == 1 and fingerprint("t1") in lines[0]


@pytest.mark.asyncio
async def test_speech_at_four_fifty_nine_keeps_the_call_and_restarts_the_count(idle_call):
    await idle_call.at(299.0)
    await idle_call.event("speech_started", item_id="item_1")

    await idle_call.at(300.0)
    assert not idle_call.ended()
    await idle_call.at(299.0 + 299.9)
    assert not idle_call.ended()

    await idle_call.at(299.0 + 300.0)
    await asyncio.wait_for(idle_call.task, timeout=2)
    idle_call.control.submit_transcript.assert_awaited_once()


@pytest.mark.asyncio
async def test_reply_audio_counts_as_activity(idle_call):
    frame = AudioFrame(encoding="audio/pcmu", sample_rate_hz=8000, payload=b"\xff" * 160, track="outbound")
    await idle_call.at(200.0)
    await idle_call.event("audio_delta", frame=frame, item_id="reply_1")

    await idle_call.at(499.9)
    assert not idle_call.ended()

    await idle_call.at(500.0)
    await asyncio.wait_for(idle_call.task, timeout=2)


@pytest.mark.asyncio
async def test_a_call_that_ended_leaves_no_idle_watch_behind(idle_call, caplog):
    caplog.set_level(logging.INFO)
    idle_call.line_open.set()  # the caller hangs up
    await asyncio.wait_for(idle_call.task, timeout=2)

    await idle_call.at(10_000.0)

    assert not [task for task in asyncio.all_tasks() if "_watch_idle" in repr(task.get_coro())]
    assert _idle_lines(caplog) == []
    idle_call.control.submit_transcript.assert_awaited_once()
