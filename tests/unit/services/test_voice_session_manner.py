"""Lelik's manner follows the talk (decisions/lelik_manner.md), through the real VoiceSessionService with a fake
provider: after a turn with the caller's words the relay asks for the next manner in the background and swaps its texts
into the call's own instructions; any failure keeps the manner in force."""
import asyncio
import logging
from typing import Any, AsyncIterator, Callable, List, Optional

import pytest

from src.domain.voice_audio_frame import AudioFrame
from src.domain.voice_manner import (
    DEFAULT_MANNER, MANNER_FIELD, Manner, MannerTurn, apply_manner, manner_texts, persona_slots,
)
from src.domain.voice_manner_texts import DEFAULT_ROLE, DEFAULT_TONE, ROLES
from src.domain.voice_playback_tracker import PlaybackTracker
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES
from src.domain.voice_relay_call_options import VoiceRelayCallOptions
from src.domain.voice_turn_ownership import TurnOwnership
from src.ports.realtime_session_port import RealtimeSessionEvent, RealtimeSessionPort
from src.services.voice_session_service import VoiceSessionService
from tests.support.prompt_render import render_static

BASE = render_static("lelik_xai")
SLOTS = persona_slots(BASE)
SERIOUS = Manner("serious", DEFAULT_ROLE)
WARM = Manner("warm", next(role for role in ROLES if role != DEFAULT_ROLE))


def _instructions(manner: Manner) -> str:
    return apply_manner(BASE, SLOTS, manner_texts(manner, SLOTS))


class _Provider(RealtimeSessionPort):
    supported_turn_ownership = frozenset({TurnOwnership.PROVIDER, TurnOwnership.RELAY})

    def __init__(self) -> None:
        self.events: "asyncio.Queue[Optional[RealtimeSessionEvent]]" = asyncio.Queue()
        self.updates: List[Optional[str]] = []
        self.update_error: Optional[Exception] = None

    async def open(self, instructions: str, reasoning_effort: str, tools: List[Any]) -> None:
        self.opened_with = instructions

    async def send_audio(self, frame: AudioFrame) -> None:
        pass

    async def receive_events(self) -> AsyncIterator[RealtimeSessionEvent]:
        while (event := await self.events.get()) is not None:
            yield event
            self.events.task_done()

    async def update_session(self, instructions: Optional[str] = None, tools: Optional[Any] = None) -> None:
        if self.update_error is not None:
            raise self.update_error
        self.updates.append(instructions)

    async def submit_tool_result(self, call_id: str, output: str) -> None:
        pass

    async def submit_message(self, role: str, text: str) -> None:
        pass

    async def request_response(self) -> None:
        pass

    async def cancel_response(self) -> None:
        pass

    async def truncate(self, item_id: str, audio_end_ms: int) -> None:
        pass

    async def close(self) -> None:
        pass


class _ControlPlane:
    """The main service: answers each ask with the next of `answers` (a manner or an error), once `gate` is open."""

    def __init__(self, config: dict, answers: List[Any]) -> None:
        self._config = config
        self.answers = list(answers)
        self.asked: List[tuple] = []        # (turns, current)
        self.cancelled = 0
        self.gate = asyncio.Event()
        self.gate.set()
        self.reported = False

    async def fetch_session_config(self, ticket: str) -> dict:
        return self._config

    async def next_manner(self, ticket, user_id, account_id, turns, current, slots):
        assert (ticket, user_id, account_id, slots) == ("ticket-1", "user-1", "account-1", SLOTS)
        self.asked.append((list(turns), current))
        answer = self.answers.pop(0)
        try:
            await self.gate.wait()
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        if isinstance(answer, Exception):
            raise answer
        return answer, manner_texts(answer, slots)

    async def submit_transcript(self, **kwargs: Any) -> None:
        self.reported = True


class _Alerts:
    async def post(self, text: str) -> None:
        pass


async def _noop(*args: Any) -> None:
    pass


class _Call:

    def __init__(self, *answers: Any, mode: str = "lelik", field: Any = SLOTS.to_dict(), debug: bool = False) -> None:
        config = {"instructions": BASE, "user_id": "user-1", "account_id": "account-1", "tools": [], "mode": mode,
                  "voice": VOICE_PROVIDER_PROFILES["xai"].session.to_dict()}
        if field is not None:
            config[MANNER_FIELD] = field
        self.provider = _Provider()
        self.main = _ControlPlane(config, list(answers))
        self.service = VoiceSessionService(
            realtime_session_factory=lambda spec: self.provider, control_plane=self.main, alert_sink=_Alerts(),
            call_options=VoiceRelayCallOptions(debug_transcript_users=frozenset({"user-1"} if debug else ())))
        self._ends = asyncio.Event()

    async def __aenter__(self) -> "_Call":
        async def inbound():
            await self._ends.wait()
            return
            yield  # pragma: no cover
        self._task = asyncio.ensure_future(self.service.handle_call(
            ticket="ticket-1", inbound_audio=inbound(), send_outbound_audio=_noop, clear_outbound_audio=_noop,
            playback=PlaybackTracker()))
        return self

    async def __aexit__(self, *exc: Any) -> None:
        self._ends.set()
        await asyncio.wait_for(self._task, timeout=2)

    async def event(self, event_type: str, **payload: Any) -> None:
        """One provider event, handled by the relay to its end when this returns."""
        self.provider.events.put_nowait(RealtimeSessionEvent(type=event_type, payload=payload))
        await asyncio.wait_for(self.provider.events.join(), timeout=2)

    async def turn(self, caller: str, reply: str) -> None:
        await self.event("response_created")
        if caller:
            await self.event("user_transcript", text=caller, item_id="item-1")
        if reply:
            await self.event("model_transcript", text=reply)
        await self.event("response_done")

    async def until(self, true: Callable[[], bool]) -> None:
        async def poll():
            while not true():
                await asyncio.sleep(0)
        await asyncio.wait_for(poll(), timeout=2)

    async def settled(self) -> None:
        for _ in range(20):
            await asyncio.sleep(0)


async def test_a_changed_manner_replaces_the_persona_in_the_calls_own_instructions():
    async with _Call(SERIOUS, WARM) as call:
        await call.turn("My bicycle squeaks.", "Oil the chain.")
        await call.until(lambda: len(call.provider.updates) == 1)
        await call.turn("Tell me a riddle.", "What has keys?")
        await call.until(lambda: len(call.provider.updates) == 2)

    assert call.provider.opened_with == BASE
    # The second is built from the call's own text again: nothing of the first manner is left in it.
    assert call.provider.updates == [_instructions(SERIOUS), _instructions(WARM)]


async def test_back_to_the_default_manner_is_the_calls_own_prompt():
    async with _Call(SERIOUS, DEFAULT_MANNER) as call:
        await call.turn("My bicycle squeaks.", "Oil the chain.")
        await call.until(lambda: len(call.provider.updates) == 1)
        await call.turn("Joke again.", "Gladly.")
        await call.until(lambda: len(call.provider.updates) == 2)

    assert call.provider.updates[1] == BASE


async def test_an_unchanged_manner_sends_no_update():
    async with _Call(DEFAULT_MANNER) as call:
        await call.turn("My soup is cold.", "Warm it.")
        await call.until(lambda: len(call.main.asked) == 1)
        await call.settled()

    assert call.provider.updates == []


async def test_a_reply_carries_the_manner_in_force_when_it_started():
    async with _Call(SERIOUS, SERIOUS, SERIOUS) as call:
        call.main.gate.clear()
        await call.turn("My bicycle squeaks.", "Oil the chain.")
        await call.event("response_created")                          # begun before the change arrives
        call.main.gate.set()
        await call.until(lambda: len(call.provider.updates) == 1)
        await call.event("user_transcript", text="Which oil?", item_id="item-2")
        await call.event("model_transcript", text="A thin one.")
        await call.event("response_done")
        await call.until(lambda: len(call.main.asked) == 2)
        await call.turn("Thanks.", "Any time.")
        await call.until(lambda: len(call.main.asked) == 3)

    turns, current = call.main.asked[2]
    assert turns == [MannerTurn("My bicycle squeaks.", "Oil the chain.", DEFAULT_MANNER),
                     MannerTurn("Which oil?", "A thin one.", DEFAULT_MANNER),
                     MannerTurn("Thanks.", "Any time.", SERIOUS)]
    assert current == SERIOUS


async def test_leliks_words_without_the_caller_stay_in_the_talk_and_ask_nothing():
    async with _Call(DEFAULT_MANNER, DEFAULT_MANNER) as call:
        await call.turn("", "Hello there.")
        await call.turn("What is the weather?", "Let me look.")
        await call.turn("", "It will rain.")
        await call.turn("", "")                                       # a response that said nothing is no turn
        await call.settled()
        assert len(call.main.asked) == 1
        await call.turn("Then I stay in.", "Wise.")
        await call.until(lambda: len(call.main.asked) == 2)

    turns, _ = call.main.asked[1]
    assert [(turn.caller, turn.reply) for turn in turns] == [
        ("", "Hello there."), ("What is the weather?", "Let me look."), ("", "It will rain."),
        ("Then I stay in.", "Wise.")]


async def test_the_call_never_waits_and_a_newer_turn_replaces_an_unfinished_ask():
    async with _Call(SERIOUS, WARM) as call:
        call.main.gate.clear()
        await call.turn("My bicycle squeaks.", "Oil the chain.")
        await call.until(lambda: len(call.main.asked) == 1)
        await call.turn("Tell me a riddle.", "What has keys?")        # handled while the first ask is out
        await call.until(lambda: len(call.main.asked) == 2)
        call.main.gate.set()
        await call.until(lambda: len(call.provider.updates) == 1)
        await call.settled()

    assert call.main.cancelled == 1
    assert call.provider.updates == [_instructions(WARM)]


async def test_the_end_of_the_call_stops_an_unfinished_ask():
    async with _Call(SERIOUS) as call:
        call.main.gate.clear()
        await call.turn("My bicycle squeaks.", "Oil the chain.")
        await call.until(lambda: len(call.main.asked) == 1)

    assert (call.main.cancelled, call.main.reported, call.provider.updates) == (1, True, [])


def _warnings(caplog) -> List[str]:
    return [r.getMessage() for r in caplog.records if "manner not changed" in r.getMessage()]


async def test_a_failed_ask_keeps_the_manner_with_one_warning_and_the_call_goes_on(caplog):
    with caplog.at_level(logging.WARNING):
        async with _Call(RuntimeError("502"), SERIOUS) as call:
            await call.turn("My bicycle squeaks.", "Oil the chain.")
            await call.until(lambda: len(_warnings(caplog)) == 1)
            await call.turn("Be serious.", "All right.")
            await call.until(lambda: len(call.provider.updates) == 1)

    assert len(_warnings(caplog)) == 1 and "bicycle" not in _warnings(caplog)[0]
    assert [current for _, current in call.main.asked] == [DEFAULT_MANNER, DEFAULT_MANNER]


async def test_a_refused_update_leaves_the_old_manner_in_force(caplog):
    with caplog.at_level(logging.WARNING):
        async with _Call(SERIOUS, DEFAULT_MANNER) as call:
            call.provider.update_error = ConnectionError("closed")
            await call.turn("My bicycle squeaks.", "Oil the chain.")
            await call.until(lambda: len(_warnings(caplog)) == 1)
            await call.turn("Go on.", "Then the brakes.")
            await call.until(lambda: len(call.main.asked) == 2)

    turns, current = call.main.asked[1]
    assert current == DEFAULT_MANNER and turns[1].manner == DEFAULT_MANNER


@pytest.mark.parametrize("call_kwargs", [
    {"field": None},                                  # a main service without the feature, or a user not listed
    {"field": {"identity": "only one"}},
    {"mode": "interpreter"},                          # its instructions belong to the language pair
])
async def test_a_call_without_the_slots_keeps_one_manner(call_kwargs):
    async with _Call(**call_kwargs) as call:
        await call.turn("My bicycle squeaks.", "Oil the chain.")
        await call.settled()

    assert call.main.asked == []


async def test_a_debug_call_logs_one_line_per_change(caplog):
    with caplog.at_level(logging.INFO):
        async with _Call(SERIOUS, SERIOUS, debug=True) as call:
            await call.turn("My bicycle squeaks.", "Oil the chain.")
            await call.until(lambda: len(call.provider.updates) == 1)
            await call.turn("Go on.", "Then the brakes.")
            await call.until(lambda: len(call.main.asked) == 2)
            await call.settled()

    lines = [r.getMessage() for r in caplog.records if "manner changed" in r.getMessage()]
    assert len(lines) == 1 and DEFAULT_TONE in lines[0] and "serious" in lines[0]
