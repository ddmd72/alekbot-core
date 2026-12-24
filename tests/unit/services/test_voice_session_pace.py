"""Lelik's pace tool and his pause tool through the real VoiceSessionService (decisions/lelik_voice_modes.md § The speed of his voice, § The pause before he
answers): every
call has it, what he is told rests on the provider's answer, and the call's record says what came of each wish.

The provider is a fake that keeps one ordered `wire` of what the relay sent and answers a change only when told to."""
import asyncio
import json
from typing import Any, AsyncIterator, Dict, List, Optional, Type
from unittest.mock import AsyncMock

import pytest

import relay_main
from src.domain.voice_audio_frame import AudioFrame
from src.domain.voice_call_pace import PACE_CONFIG_FIELD, CallPace, PaceOutcome, PaceWish
from src.domain.voice_mode import VoiceMode
from src.domain.voice_pace import VoicePace
from src.domain.voice_pace_tool import (
    PACE_TOOL_BAD, SET_SPEAKING_PACE, pace_tool_answer, pace_tool_declaration,
)
from src.domain.voice_pause import PAUSE_FIELD, WaitingPause
from src.domain.voice_pause_tool import (
    PAUSE_TOOL_BAD, SET_WAITING_PAUSE, PauseWish, pause_tool_answer, pause_tool_declaration,
)
from src.domain.voice_playback_tracker import PlaybackTracker
from src.domain.voice_provider_profile import VOICE_PROVIDER_PROFILES
from src.domain.voice_tools_in_translation import WISH_IN_TRANSLATION, with_translation
from src.domain.voice_turn_ownership import TurnOwnership
from src.ports.realtime_session_port import RealtimeSessionEvent, RealtimeSessionPort
from src.services import voice_session_service
from src.services.voice_session_service import _CANCELLED_TOOL_CALL, VoiceSessionService

_SETTLE_S = 0.02
VERY_SLOW, SLOW, UNHURRIED, NATURAL, QUICK = VoicePace
NOW, NEXT_CALL, NOT_POSSIBLE, AT_LIMIT = PaceOutcome


class _Provider(RealtimeSessionPort):
    supported_turn_ownership = frozenset({TurnOwnership.PROVIDER, TurnOwnership.RELAY})
    takes_pace = True
    takes_pause = True

    def __init__(self) -> None:
        self.events: "asyncio.Queue[Optional[RealtimeSessionEvent]]" = asyncio.Queue()
        self.wire: List[tuple] = []
        self.opened: Dict[str, Any] = {}
        self.active = False
        self.create_while_active = 0
        self.pace_while_active = 0

    async def open(self, **opening: Any) -> None:
        self.opened = opening

    async def send_audio(self, frame: AudioFrame) -> None:
        pass

    async def receive_events(self) -> AsyncIterator[RealtimeSessionEvent]:
        while (event := await self.events.get()) is not None:
            if event.type in ("response_created", "response_done"):
                self.active = event.type == "response_created"
            yield event

    async def update_session(self, instructions: Any = None, tools: Any = None, pace: Any = None, pause: Any = None) -> None:
        assert pace is None or pause is None
        if pace is not None or pause is not None:
            self.pace_while_active += self.active
            self.wire.append(("pace", pace) if pace is not None else ("pause", pause))

    async def submit_tool_result(self, call_id: str, output: str) -> None:
        self.wire.append(("tool_result", call_id, output))

    async def submit_message(self, role: str, text: str) -> None:
        self.wire.append(("message", role, text))

    async def request_response(self) -> None:
        self.create_while_active += self.active
        self.wire.append(("response.create",))

    async def cancel_response(self) -> None:
        self.active = False

    async def truncate(self, item_id: str, audio_end_ms: int) -> None:
        pass

    async def close(self) -> None:
        pass


class _OneSpeedProvider(_Provider):
    takes_pace = takes_pause = False


class _Call:
    def __init__(self, *, mode: str = "tutor", pace: Optional[dict] = None, provider: str = "xai", pause: str = "",
                 session: Type[_Provider] = _Provider) -> None:
        self.provider = session()
        self.ends = asyncio.Event()
        self.control_plane = AsyncMock()
        self.control_plane.fetch_session_config.return_value = {
            "instructions": "base", "user_id": "usr-1", "account_id": "acc-1", "tools": [], "call_kind": "web",
            "mode": mode, "voice": VOICE_PROVIDER_PROFILES[provider].session.to_dict(),
            **({PACE_CONFIG_FIELD: pace} if pace is not None else {}), **({PAUSE_FIELD: pause} if pause else {})}
        self.service = VoiceSessionService(realtime_session_factory=lambda spec: self.provider,
                                           control_plane=self.control_plane, alert_sink=AsyncMock())
        self._items = 0

    async def __aenter__(self) -> "_Call":
        async def inbound():
            await self.ends.wait()
            return
            yield  # pragma: no cover

        self._task = asyncio.ensure_future(self.service.handle_call(
            ticket="ticket-0003-invented", inbound_audio=inbound(), send_outbound_audio=AsyncMock(),
            clear_outbound_audio=AsyncMock(), playback=PlaybackTracker()))
        await asyncio.sleep(_SETTLE_S)
        self.greeted_with = list(self.provider.wire)
        self.provider.wire.clear()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        self.ends.set()
        await asyncio.wait_for(self._task, timeout=2)

    async def says(self, event_type: str, **payload: Any) -> None:
        self.provider.events.put_nowait(RealtimeSessionEvent(type=event_type, payload=payload))
        await asyncio.sleep(_SETTLE_S)

    async def caller_speaks(self) -> None:
        self._items += 1
        for event_type in ("speech_started", "speech_stopped", "turn_committed"):
            await self.says(event_type, item_id=f"item-u{self._items}")

    async def tool_call(self, change: str, call_id: str = "call-1", tool: str = SET_SPEAKING_PACE) -> None:
        await self.says("tool_call", call_id=call_id, name=tool, arguments=json.dumps({"change": change}))

    async def wish(self, change: str, call_id: str = "call-1", *, by_caller: bool = True,
                   tool: str = SET_SPEAKING_PACE) -> None:
        """The caller's words, the reply that carries the tool call, and its end."""
        if by_caller:
            await self.caller_speaks()
        await self.says("response_created")
        await self.tool_call(change, call_id, tool)
        await self.says("response_done")

    def told(self) -> Dict[str, str]:
        return {entry[1]: entry[2] for entry in self.provider.wire if entry[0] == "tool_result"}

    def paces(self) -> List[VoicePace]:
        return [entry[1] for entry in self.provider.wire if entry[0] == "pace"]

    def reported(self) -> Optional[CallPace]:
        return self.control_plane.submit_transcript.await_args.kwargs.get("pace")

    def outcomes(self) -> List[tuple]:
        return [(change.before, change.after, change.outcome) for change in self.reported().changes]


async def test_a_wish_is_sent_after_the_reply_and_answered_only_when_the_provider_confirms():
    async with _Call() as call:
        await call.caller_speaks()
        await call.says("response_created")
        await call.tool_call("slower")
        assert call.provider.wire == []                          # a provider may take a speed between replies only
        await call.says("response_done")
        assert call.provider.wire == [("pace", UNHURRIED)]       # nothing is told on hope
        await call.says("pace_changed", pace=UNHURRIED)
        assert call.provider.wire[1:] == [
            ("tool_result", "call-1", pace_tool_answer(PaceWish.SLOWER, UNHURRIED, NOW)), ("response.create",)]

    [change] = call.reported().changes
    assert (call.reported().started, change.wish, change.before, change.after, change.outcome, change.by_caller) == (
        NATURAL, PaceWish.SLOWER, NATURAL, UNHURRIED, NOW, True)


async def test_wishes_go_on_in_both_directions_from_where_the_voice_is():
    async with _Call() as call:
        for number, (change, pace) in enumerate([("slower", UNHURRIED), ("much_slower", VERY_SLOW), ("faster", SLOW),
                                                 ("full_speed", NATURAL), ("faster", QUICK), ("usual", NATURAL)]):
            await call.wish(change, f"call-{number}")
            await call.says("pace_changed", pace=pace)
    assert call.paces() == [UNHURRIED, VERY_SLOW, SLOW, NATURAL, QUICK, NATURAL]
    assert [outcome for *_, outcome in call.outcomes()] == [NOW] * 6
    assert call.provider.create_while_active == call.provider.pace_while_active == 0


@pytest.mark.parametrize("remembered, outcome", [(True, NEXT_CALL), (False, NOT_POSSIBLE)])
async def test_a_refusal_is_told_and_the_call_goes_on(remembered, outcome):
    async with _Call(pace={"start": None, "remembered": remembered}) as call:
        await call.wish("slower")
        await call.says("pace_refused", message="no such field")
        assert call.told() == {"call-1": pace_tool_answer(PaceWish.SLOWER, UNHURRIED, outcome)}
        await call.wish("slower", "call-2")                      # the call is alive, and the next wish is tried again
        await call.says("pace_changed", pace=call.paces()[-1])
    assert [change.outcome for change in call.reported().changes] == [outcome, NOW]
    # A wish kept for the next call is where the next step starts; one that came to nothing is not.
    assert call.paces() == [UNHURRIED, SLOW if remembered else UNHURRIED]


async def test_no_answer_in_time_is_told_as_no_change_and_a_late_one_is_taken_note_of(monkeypatch):
    monkeypatch.setattr(voice_session_service, "_CHANGE_ANSWER_WAIT_S", 0.03)
    async with _Call() as call:
        await call.wish("slower")
        await asyncio.sleep(0.05)
        assert call.told() == {"call-1": pace_tool_answer(PaceWish.SLOWER, UNHURRIED, NOT_POSSIBLE)}
        await call.says("pace_changed", pace=UNHURRIED)          # it did change after all
        assert len(call.told()) == 1
        await call.wish("slower", "call-2")
    assert call.paces() == [UNHURRIED, SLOW]


async def test_a_wish_that_leads_no_further_is_told_so_without_asking_the_provider():
    async with _Call(pace={"start": "very_slow", "remembered": False}) as call:
        await call.wish("slower")
        assert call.provider.wire == [
            ("tool_result", "call-1", pace_tool_answer(PaceWish.SLOWER, VERY_SLOW, AT_LIMIT)), ("response.create",)]
    assert call.outcomes() == [(VERY_SLOW, VERY_SLOW, AT_LIMIT)]


async def test_two_wishes_of_one_reply_are_made_one_after_the_other():
    async with _Call() as call:
        await call.caller_speaks()
        await call.says("response_created")
        await call.tool_call("slower", "call-1")
        await call.tool_call("slower", "call-2")
        await call.says("response_done")
        assert call.paces() == [UNHURRIED]
        await call.says("pace_changed", pace=UNHURRIED)
        await call.says("pace_changed", pace=SLOW)
    assert call.outcomes() == [(NATURAL, UNHURRIED, NOW), (UNHURRIED, SLOW, NOW)]
    assert set(call.told()) == {"call-1", "call-2"}


async def test_what_the_same_reply_owes_otherwise_waits_for_the_change_and_shares_its_one_reply():
    """The reply also ran a remote tool, whose result is owed a reply: one reply for both, after the voice has changed."""
    async with _Call() as call:
        await call.caller_speaks()
        await call.says("response_created")
        await call.tool_call("slower")
        await call.says("response_done", remote_tools={"calls": 1, "finished": ["notes"], "pending": []})
        assert call.provider.wire == [("pace", UNHURRIED)]
        await call.says("pace_changed", pace=UNHURRIED)
        await call.says("response_created")
        await call.says("response_done")
    assert [entry[0] for entry in call.provider.wire] == ["pace", "tool_result", "response.create"]


async def test_what_is_owed_is_said_although_the_provider_never_answers_the_change(monkeypatch):
    monkeypatch.setattr(voice_session_service, "_CHANGE_ANSWER_WAIT_S", 0.03)
    async with _Call() as call:
        await call.caller_speaks()
        await call.says("response_created")
        await call.tool_call("slower")
        await call.says("response_done", remote_tools={"calls": 1, "finished": ["notes"], "pending": []})
        await asyncio.sleep(0.05)
    assert [entry[0] for entry in call.provider.wire] == ["pace", "tool_result", "response.create"]


async def test_arguments_that_cannot_be_read_change_nothing():
    async with _Call() as call:
        await call.wish("warp")
        assert call.told() == {"call-1": PACE_TOOL_BAD}
    assert call.paces() == [] and call.reported() is None


async def test_a_wish_stands_although_the_caller_spoke_over_the_reply_that_carried_it():
    async with _Call(provider="openai") as call:
        await call.says("response_created")
        await call.says("speech_started", item_id="item-u1")
        await call.tool_call("slower")
        await call.says("response_done")
        assert _CANCELLED_TOOL_CALL not in call.told().values()
        assert call.paces() == [UNHURRIED]


async def test_a_wish_nobody_spoke_for_is_not_the_callers():
    async with _Call() as call:
        await call.wish("slower", by_caller=True)
        await call.says("pace_changed", pace=UNHURRIED)
        await call.wish("slower", "call-2", by_caller=False)     # Lelik's own second thought in his next reply
        await call.says("pace_changed", pace=SLOW)
    assert [change.by_caller for change in call.reported().changes] == [True, False]


async def test_a_course_call_starts_at_its_pace_and_as_before_goes_back_to_it():
    async with _Call(pace={"start": "very_slow", "usual": "very_slow", "remembered": False}) as call:
        assert call.provider.opened["pace"] is VERY_SLOW
        await call.wish("full_speed")
        await call.says("pace_changed", pace=NATURAL)
        await call.wish("usual", "call-2")
        await call.says("pace_changed", pace=VERY_SLOW)
    assert call.paces() == [NATURAL, VERY_SLOW]
    assert call.reported().started is VERY_SLOW


async def test_a_call_at_the_usual_pace_with_no_wish_opens_and_reports_as_before():
    async with _Call(pace={"start": None, "remembered": True}) as call:
        assert "pace" not in call.provider.opened
    assert "pace" not in call.control_plane.submit_transcript.await_args.kwargs


async def test_a_provider_with_one_speed_offers_no_tool():
    async with _Call(session=_OneSpeedProvider, pace={"start": "slow", "remembered": True}) as call:
        assert call.provider.opened["tools"] == [] and "pace" not in call.provider.opened
    assert call.reported() is None


@pytest.mark.parametrize("tool, change, outcome, said", [
    (SET_SPEAKING_PACE, "slower", ("pace_changed", {"pace": UNHURRIED}),
     pace_tool_answer(PaceWish.SLOWER, UNHURRIED, NOW, interpreting=True)),
    (SET_SPEAKING_PACE, "slower", ("pace_refused", {"message": "no"}),
     pace_tool_answer(PaceWish.SLOWER, UNHURRIED, NOT_POSSIBLE, interpreting=True)),
    (SET_SPEAKING_PACE, "warp", None, with_translation(PACE_TOOL_BAD, done=False)),
    (SET_WAITING_PAUSE, "longer", ("pause_changed", {"pause": WaitingPause.LONG}),
     pause_tool_answer(PauseWish.LONGER, NOW, interpreting=True)),
    (SET_WAITING_PAUSE, "usual", None, pause_tool_answer(PauseWish.USUAL, AT_LIMIT, interpreting=True)),
])
async def test_an_interpreter_makes_the_wish_of_either_side_and_still_owes_its_translation(tool, change, outcome, said):
    """No press of "Ask Lelik" is needed, and whatever came of the wish, the reply that follows is asked to translate it:
    it may have been meant for the other person."""
    async with _Call(mode="interpreter") as call:
        await call.wish(change, tool=tool)
        [note] = [entry[2] for entry in call.provider.wire if entry[0] == "message"]
        assert note.endswith(WISH_IN_TRANSLATION + "]")
        if outcome is not None:
            await call.says(outcome[0], **outcome[1])
        assert call.told() == {"call-1": said}
        assert "still to be translated" in said
        assert call.provider.wire[-1] == ("response.create",)
        assert call.provider.wire.count(("response.create",)) == 1


async def test_the_note_before_every_utterance_of_an_interpreter_call_stays_short():
    """It goes in before each of them, between the caller's first word and Lelik's translation."""
    assert len(WISH_IN_TRANSLATION) <= 200


# ---- the pause before he answers

def _pauses(call: _Call) -> List[WaitingPause]:
    return [entry[1] for entry in call.provider.wire if entry[0] == "pause"]


async def test_a_longer_pause_is_set_at_the_provider_and_told_when_it_confirms():
    async with _Call() as call:
        await call.wish("longer", tool=SET_WAITING_PAUSE)
        assert call.provider.wire == [("pause", WaitingPause.LONG)]
        await call.says("pause_changed", pause=WaitingPause.LONG)
        assert call.provider.wire[1:] == [
            ("tool_result", "call-1", pause_tool_answer(PauseWish.LONGER, NOW)), ("response.create",)]
        await call.wish("much_longer", "call-2", tool=SET_WAITING_PAUSE)
        await call.says("pause_changed", pause=WaitingPause.VERY_LONG)
        await call.wish("longer", "call-3", tool=SET_WAITING_PAUSE)
        assert call.told()["call-3"] == pause_tool_answer(PauseWish.LONGER, AT_LIMIT)
    assert _pauses(call) == [WaitingPause.LONG, WaitingPause.VERY_LONG]
    report = call.control_plane.submit_transcript.await_args.kwargs
    assert report["pause"] is WaitingPause.VERY_LONG and "pace" not in report


async def test_a_refused_pause_is_told_and_never_promised_for_the_next_call():
    async with _Call(pace={"start": None, "remembered": True}) as call:
        await call.wish("longer", tool=SET_WAITING_PAUSE)
        await call.says("pause_refused", message="no such field")
        assert call.told() == {"call-1": pause_tool_answer(PauseWish.LONGER, NOT_POSSIBLE)}
        await call.wish("warp", "call-2", tool=SET_WAITING_PAUSE)
        assert call.told()["call-2"] == PAUSE_TOOL_BAD
    assert "pause" not in call.control_plane.submit_transcript.await_args.kwargs


async def test_a_pace_and_a_pause_asked_for_at_once_are_made_one_after_the_other():
    async with _Call() as call:
        await call.caller_speaks()
        await call.says("response_created")
        await call.tool_call("slower", "call-1")
        await call.tool_call("longer", "call-2", SET_WAITING_PAUSE)
        await call.says("response_done")
        await call.says("pause_refused", message="of another update")      # not the answer to the pace that is out
        assert call.told() == {}
        await call.says("pace_changed", pace=UNHURRIED)
        await call.says("pause_changed", pause=WaitingPause.LONG)
    assert [entry[0] for entry in call.provider.wire] == ["pace", "tool_result", "pause", "tool_result", "response.create"]


async def test_a_dropped_line_dialled_again_keeps_the_pause_beside_its_opening():
    async with _Call(pause="long") as call:
        assert call.greeted_with[0] == ("pause", WaitingPause.LONG)
        assert "pause" not in call.provider.opened and call.greeted_with[-1] == ("response.create",)
        await call.says("pause_changed", pause=WaitingPause.LONG)
        await call.wish("usual", tool=SET_WAITING_PAUSE)
        await call.says("pause_changed", pause=WaitingPause.USUAL)
    assert _pauses(call) == [WaitingPause.USUAL]


async def test_a_call_that_resumed_off_its_blocks_pace_reports_it_for_the_next_dial():
    async with _Call(pace={"start": "natural", "usual": "slow", "remembered": False}) as call:
        pass
    assert call.control_plane.submit_transcript.await_args.kwargs["pace"] == CallPace(NATURAL)


async def test_where_the_relay_owns_the_turns_it_waits_itself_and_a_caller_who_goes_on_is_not_cut_off(monkeypatch):
    monkeypatch.setattr(voice_session_service, "added_s", lambda pause: 0.15)
    async with _Call(provider="openai", mode="lelik") as call:
        await call.says("response_created")
        await call.says("response_done")
        await call.caller_speaks()
        assert call.provider.wire == [("response.create",)]                  # as usual: at once
        await call.says("response_created")
        await call.tool_call("longer", tool=SET_WAITING_PAUSE)
        await call.says("response_done")
        assert call.told() == {"call-1": pause_tool_answer(PauseWish.LONGER, NOW)} and _pauses(call) == []
        await call.says("response_created")
        await call.says("response_done")

        call.provider.wire.clear()
        await call.caller_speaks()
        await call.caller_speaks()                                           # they were only looking for a word
        assert call.provider.wire == []
        await asyncio.sleep(0.2)
        assert call.provider.wire == [("response.create",)]


# The rule: every Lelik has both tools (owner, 2026-12-23). A mode, profile or provider that is new comes in here by itself;
# one that cannot have it is named below with the reason, or the test fails.
_WITHOUT_THE_TOOL: Dict[tuple, str] = {}     # (tool, provider, mode, lesson) -> why
# How a turn ends when a call opens: the owner is content with it, so only a wish in the call changes it.
_TURN_DETECTION_AT_OPENING = {
    "xai": {"type": "server_vad", "silence_duration_ms": 800, "create_response": True, "interrupt_response": True},
    "openai": {"type": "semantic_vad", "eagerness": "low", "create_response": False, "interrupt_response": False},
}


def _every_lelik():
    for provider, profile in VOICE_PROVIDER_PROFILES.items():
        for mode in VoiceMode:
            if mode is VoiceMode.LELIK or mode in profile.mode_profiles:
                yield provider, mode, False
        if profile.lesson_profile is not None:
            yield provider, VoiceMode.TUTOR, True


class _Socket:
    def __init__(self) -> None:
        self.sent: List[dict] = []

    async def send(self, raw: str) -> None:
        self.sent.append(json.loads(raw))

    def __aiter__(self):
        return self

    async def __anext__(self):
        await asyncio.Event().wait()

    async def close(self) -> None:
        pass


@pytest.mark.parametrize("provider, mode, lesson", list(_every_lelik()))
async def test_every_lelik_is_offered_both_tools_and_opens_with_the_pause_of_ever(provider, mode, lesson):
    """The relay's own adapter of the provider, opened by the relay's own service: the tools are in the first message."""
    socket = _Socket()
    call = _Call(mode=mode.value, provider=provider, pace={"start": "slow", "usual": "slow", "remembered": False}
                 if lesson else None)
    call.provider = relay_main._ADAPTERS[provider](api_key="key-placeholder", ws_connect=AsyncMock(return_value=socket))
    call.provider.wire = []
    async with call:
        opening = socket.sent[0]["session"]

    for tool in (pace_tool_declaration(), pause_tool_declaration()):
        offered = {"type": "function", **tool} in opening["tools"]
        assert offered is ((tool["name"], provider, mode, lesson) not in _WITHOUT_THE_TOOL)
    turn_detection = opening["turn_detection"] if provider == "xai" else opening["audio"]["input"]["turn_detection"]
    assert turn_detection == _TURN_DETECTION_AT_OPENING[provider]
    assert len(socket.sent) == sum(1 for event in socket.sent if event["type"] != "session.update") + 1
    if lesson:
        assert opening["audio"]["output"]["speed"] == 0.8


def test_every_provider_of_the_relay_has_a_profile_the_rule_is_checked_on():
    assert set(relay_main._ADAPTERS) == set(VOICE_PROVIDER_PROFILES) == {provider for provider, *_ in _every_lelik()}
