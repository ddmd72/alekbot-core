"""Lelik's manner follows the talk (decisions/lelik_manner.md), through the real VoiceSessionService with a fake
provider: after a turn with the caller's words the relay asks for the next manner in the background and swaps its texts
into the call's own instructions, in one queue with the caller's wishes about the speed and the pause; any failure keeps the
manner in force."""
import asyncio
import json
import logging
from typing import Any, AsyncIterator, Callable, List, Optional

import pytest

from src.domain.voice_audio_frame import AudioFrame
from src.domain.voice_manner import (
    DEFAULT_MANNER, MANNER_FIELD, Manner, MannerTurn, apply_manner, manner_texts, persona_slots,
)
from src.domain.voice_manner_texts import DEFAULT_ROLE, DEFAULT_TONE, ROLES
from src.domain.voice_pace import VoicePace
from src.domain.voice_pace_tool import SET_SPEAKING_PACE
from src.domain.voice_pause import WaitingPause
from src.domain.voice_pause_tool import SET_WAITING_PAUSE
from src.domain.voice_playback_tracker import PlaybackTracker
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES
from src.domain.voice_relay_call_options import VoiceRelayCallOptions
from src.domain.voice_turn_ownership import TurnOwnership
from src.ports.realtime_session_port import RealtimeSessionEvent, RealtimeSessionPort
from src.services import voice_session_service
from src.services.voice_session_service import VoiceSessionService
from tests.support.prompt_render import render_static

BASE = render_static("lelik_xai")
SLOTS = persona_slots(BASE)
SERIOUS = Manner("serious", DEFAULT_ROLE)
WARM = Manner("warm", next(role for role in ROLES if role != DEFAULT_ROLE))


def _instructions(manner: Manner) -> str:
    return apply_manner(BASE, SLOTS, manner_texts(manner, SLOTS))


class _Provider(RealtimeSessionPort):
    """Confirms new instructions at once unless `silent`; a pace or a pause only when the test says so."""

    supported_turn_ownership = frozenset({TurnOwnership.PROVIDER, TurnOwnership.RELAY})
    takes_pace = True
    takes_pause = True

    def __init__(self) -> None:
        self.silent = False
        self.wire: List[tuple] = []
        self.events: "asyncio.Queue[Optional[RealtimeSessionEvent]]" = asyncio.Queue()
        self.updates: List[Optional[str]] = []
        self.update_error: Optional[Exception] = None

    async def open(self, instructions: str, reasoning_effort: str, tools: List[Any]) -> None:
        self.opened_with, self.opened_tools = instructions, tools

    async def send_audio(self, frame: AudioFrame) -> None:
        pass

    async def receive_events(self) -> AsyncIterator[RealtimeSessionEvent]:
        while (event := await self.events.get()) is not None:
            yield event
            self.events.task_done()

    async def update_session(self, instructions: Optional[str] = None, tools: Optional[Any] = None,
                             pace: Any = None, pause: Any = None, answered: bool = False) -> None:
        if self.update_error is not None:
            raise self.update_error
        assert tools is None
        [(kind, value)] = [(kind, value) for kind, value in (
            ("instructions", instructions), ("pace", pace), ("pause", pause)) if value is not None]
        self.wire.append((kind, value))
        if kind == "instructions":
            assert answered
            self.updates.append(instructions)
            if not self.silent:
                self.events.put_nowait(RealtimeSessionEvent(type="instructions_changed", payload={}))

    async def submit_tool_result(self, call_id: str, output: str) -> None:
        self.wire.append(("tool_result", call_id))

    async def submit_message(self, role: str, text: str) -> None:
        pass

    async def request_response(self) -> None:
        self.wire.append(("response.create",))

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
        self.reported, self.report = True, kwargs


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

    async def wish(self, tool: str, change: str) -> None:
        """The caller's wish inside a reply that is running."""
        await self.event("tool_call", call_id="call-1", name=tool, arguments=json.dumps({"change": change}))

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
        await call.settled()
        assert call.provider.updates == []                            # sent between replies only
        await call.event("user_transcript", text="Which oil?", item_id="item-2")
        await call.event("model_transcript", text="A thin one.")
        await call.event("response_done")
        await call.until(lambda: len(call.main.asked) == 2)
        await call.settled()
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


# ------------------------------------------------------------------------------------------------ one queue with the
# caller's wishes about the speed and the pause (decisions/lelik_voice_modes.md)

WISHES = pytest.mark.parametrize("tool, wire, changed, refused", [
    (SET_SPEAKING_PACE, ("pace", VoicePace.UNHURRIED), ("pace_changed", {"pace": VoicePace.UNHURRIED}), "pace_refused"),
    (SET_WAITING_PAUSE, ("pause", WaitingPause.LONG), ("pause_changed", {"pause": WaitingPause.LONG}), "pause_refused"),
])


def _change(tool: str) -> str:
    return "slower" if tool == SET_SPEAKING_PACE else "longer"


async def _greeted(call: _Call) -> None:
    await call.turn("", "Hello there.")
    call.provider.wire.clear()


async def _manner_out_and_a_wish_behind_it(call: _Call, tool: str) -> None:
    """The manner is sent and not answered yet when the caller's wish comes in the next reply."""
    call.provider.silent = True
    await _greeted(call)
    await call.turn("My bicycle squeaks.", "Oil the chain.")
    await call.until(lambda: len(call.provider.updates) == 1)
    await call.event("response_created")
    await call.wish(tool, _change(tool))
    await call.event("response_done")
    assert call.provider.wire == [("instructions", _instructions(SERIOUS))]


@WISHES
@pytest.mark.parametrize("manner_taken", [True, False])
@pytest.mark.parametrize("wish_taken", [True, False])
async def test_a_wish_behind_a_manner_waits_for_its_answer_and_each_gets_its_own(
        tool, wire, changed, refused, manner_taken, wish_taken, caplog):
    with caplog.at_level(logging.WARNING):
        async with _Call(SERIOUS, SERIOUS) as call:
            await _manner_out_and_a_wish_behind_it(call, tool)
            await call.event(*(("instructions_changed",) if manner_taken else ("instructions_refused",)))
            assert call.provider.wire[1:] == [wire]                   # Lelik is told nothing of the manner
            if wish_taken:
                await call.event(changed[0], **changed[1])
            else:
                await call.event(refused, message="no such field")
            assert call.provider.wire[2:] == [("tool_result", "call-1"), ("response.create",)]
            await call.turn("Thanks.", "Any time.")
            await call.until(lambda: len(call.main.asked) == 2)

    assert call.main.asked[1][1] == (SERIOUS if manner_taken else DEFAULT_MANNER)
    assert len(_warnings(caplog)) == (0 if manner_taken else 1)
    reported = {"pace": call.main.report.get("pace") and call.main.report["pace"].changes[0].outcome.value,
                "pause": call.main.report.get("pause")}
    assert reported[wire[0]] == ({"pace": "now", "pause": WaitingPause.LONG} if wish_taken else
                                 {"pace": "not_possible", "pause": None})[wire[0]]


@WISHES
@pytest.mark.parametrize("wish_taken", [True, False])
async def test_a_manner_behind_a_wish_waits_for_its_answer_and_for_the_reply_it_owes(
        tool, wire, changed, refused, wish_taken):
    async with _Call(SERIOUS, SERIOUS) as call:
        await _greeted(call)
        await call.event("response_created")
        await call.event("user_transcript", text="Not so fast, please.", item_id="item-1")
        await call.wish(tool, _change(tool))
        await call.event("response_done")
        await call.until(lambda: len(call.main.asked) == 1)
        await call.settled()
        await call.event("instructions_changed")                      # of nobody: not the answer to the wish
        await call.event("instructions_refused", message="x")
        assert call.provider.wire == [wire]
        if wish_taken:
            await call.event(changed[0], **changed[1])
        else:
            await call.event(refused, message="no such field")
        assert call.provider.wire[1:] == [("tool_result", "call-1"), ("response.create",)]
        await call.turn("", "Better now?")
        assert call.provider.wire[3:] == [("instructions", _instructions(SERIOUS))]     # the instructions alone
        await call.turn("Much.", "Good.")
        await call.until(lambda: len(call.main.asked) == 2)

    assert [turn.manner for turn in call.main.asked[1][0]] == [DEFAULT_MANNER] * 3 + [SERIOUS]
    assert call.main.report.get("pause") == (WaitingPause.LONG if wish_taken and wire[0] == "pause" else None)
    assert len(call.main.report["pace"].changes if wire[0] == "pace" else [1]) == 1


async def test_an_answer_to_a_wish_is_not_the_manners():
    async with _Call(SERIOUS, SERIOUS) as call:
        call.provider.silent = True
        await call.turn("My bicycle squeaks.", "Oil the chain.")
        await call.until(lambda: len(call.provider.updates) == 1)
        for late in (("pace_changed", {"pace": VoicePace.SLOW}), ("pace_refused", {"message": "x"}),
                     ("pause_changed", {"pause": WaitingPause.LONG}), ("pause_refused", {"message": "x"})):
            await call.event(late[0], **late[1])
        await call.turn("Go on.", "Then the brakes.")
        await call.until(lambda: len(call.main.asked) == 2)

    assert call.main.asked[1][1] == DEFAULT_MANNER


async def test_only_the_newest_manner_waits():
    async with _Call(SERIOUS, WARM, DEFAULT_MANNER) as call:
        call.provider.silent = True
        await call.turn("My bicycle squeaks.", "Oil the chain.")
        await call.until(lambda: len(call.provider.updates) == 1)     # out, and not answered
        await call.turn("Tell me a riddle.", "What has keys?")
        await call.turn("I give up.", "A piano.")
        await call.until(lambda: len(call.main.asked) == 3)
        await call.settled()
        assert len(call.provider.updates) == 1
        await call.event("instructions_changed")

    assert call.provider.updates == [_instructions(SERIOUS), BASE]


async def test_a_manner_never_answered_is_one_warning_and_the_next_one_goes_out(caplog, monkeypatch):
    monkeypatch.setattr(voice_session_service, "_CHANGE_ANSWER_WAIT_S", 0.03)
    with caplog.at_level(logging.WARNING):
        async with _Call(SERIOUS, DEFAULT_MANNER) as call:
            call.provider.silent = True
            await call.turn("My bicycle squeaks.", "Oil the chain.")
            await call.until(lambda: len(_warnings(caplog)) == 1)
            call.provider.silent = False
            await call.turn("Joke again.", "Gladly.")
            await call.until(lambda: len(call.provider.updates) == 2)

    # The first may hold all the same, so the default manner is sent although it never left.
    assert call.provider.updates[1] == BASE and call.main.asked[1][1] == DEFAULT_MANNER
    assert len(_warnings(caplog)) == 1


async def test_a_reply_that_is_due_does_not_wait_for_a_manner():
    async with _Call(SERIOUS) as call:
        call.provider.silent = True
        await _greeted(call)
        await call.turn("My bicycle squeaks.", "Oil the chain.")
        await call.until(lambda: len(call.provider.updates) == 1)
        await call.event("response_created")
        await call.event("response_done", remote_tools={"calls": 1, "finished": ["notes"], "pending": []})
        assert call.provider.wire[-1] == ("response.create",)


async def test_what_the_relay_adds_to_the_call_stays_after_a_manner():
    """Its own tools for the voice are beside the instructions, and those the session opened with are the base."""
    async with _Call(SERIOUS) as call:
        await call.turn("My bicycle squeaks.", "Oil the chain.")
        await call.until(lambda: len(call.provider.updates) == 1)

    assert {tool["name"] for tool in call.provider.opened_tools} >= {SET_SPEAKING_PACE, SET_WAITING_PAUSE}
    opened = call.provider.opened_with
    assert call.provider.wire[-1] == ("instructions", apply_manner(opened, SLOTS, manner_texts(SERIOUS, SLOTS)))
