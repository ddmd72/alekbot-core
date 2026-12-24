from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, AsyncIterator, ClassVar, Dict, FrozenSet, List, Optional, Sequence

from src.domain.remote_tool_server import RemoteToolServer
from src.domain.voice_audio_frame import AudioFrame
from src.domain.voice_pace import VoicePace
from src.domain.voice_pause import WaitingPause
from src.domain.voice_turn_ownership import TurnOwnership


@dataclass(frozen=True)
class RealtimeSessionEvent:
    """Normalized event out of a realtime session, provider JSON keys already
    translated away (RFC §4.4 - the port carries audio, not provider shapes)."""

    type: str
    payload: Dict[str, Any]


class RealtimeSessionPort(ABC):
    """One live speech-to-speech session with a realtime provider.
    PROMPT_CACHE_BOUNDARY must be stripped from `instructions` before open()
    (RFC §4.4 - an Anthropic-only cut point with no meaning in a realtime
    session prompt set once).

    Each adapter declares the turn ownership it implements (VOICE_MULTI_PROVIDER_RFC §4.3).
    Under RELAY the provider never replies on its own, and the caller of this port starts every
    reply and owns barge-in. Under PROVIDER the provider replies and handles interruptions
    itself."""

    supported_turn_ownership: ClassVar[FrozenSet[TurnOwnership]]
    # Whether the provider speaks a tool result submitted after the caller spoke since its tool call (a late answer,
    # VOICE_COMPANION_RFC §4.7 amendment). False: the late answer goes in as a fresh system message instead, because the
    # provider drops such a function_call_output silently (spike 0.1, OpenAI). True: it goes in as the call's
    # function_call_output, because the provider ignores a late system note and speaks the tool result (xAI probe).
    late_tool_result_after_caller_turn: ClassVar[bool] = False
    # Whether the speed of the voice can be set: at open(), and in mid-call by update_session(). The caller passes a
    # `pace` only to such an adapter.
    takes_pace: ClassVar[bool] = False
    # Whether the wait before a reply can be changed in mid-call: by update_session() where the provider owns the turns;
    # where the relay does, the relay waits by itself and sends nothing. open() never takes one: a call starts as ever.
    takes_pause: ClassVar[bool] = False

    @abstractmethod
    async def open(self, instructions: str, reasoning_effort: str, tools: List[Any],
                   resume_handle: Optional[str] = None, mcp_servers: Sequence[RemoteToolServer] = (),
                   pace: Optional[VoicePace] = None) -> None:
        """Connect and send the initial session.update. `instructions` must
        already have PROMPT_CACHE_BOUNDARY stripped by the caller.

        `resume_handle` asks a provider that supports it to continue an earlier conversation (VOICE_CALL_CONTROL_CHANNEL_RFC
        §6); the caller passes it only to such a provider. After open(), `resumed` says whether the provider honoured it.

        `mcp_servers` (LELIK_VOICE_MCP_RFC §4): remote MCP servers the provider calls by itself, each with the call's
        bearer token. They are sent in the session.update of every open, a resumed one included (the session.update
        follows the replay). An adapter whose provider does not take them refuses a non-empty list (ValueError).
        Neither the servers nor their tokens are ever logged.

        `pace` (`takes_pace` only): how fast the voice speaks from the first word; None leaves the provider's own speed.

        Speech events carry `item_id` (see receive_events): the caller's turn the speech becomes, which the "Ask
        Lelik" latch marks (VOICE_CALL_CONTROL_CHANNEL_RFC §5.4)."""

    @property
    def resumed(self) -> bool:
        """True when open() was given a resume_handle and the provider continued that conversation."""
        return False

    @abstractmethod
    async def send_audio(self, frame: AudioFrame) -> None:
        """Push one inbound audio frame into the session."""

    @abstractmethod
    def receive_events(self) -> AsyncIterator[RealtimeSessionEvent]:
        """Yield normalized events: audio_delta (payload: frame: AudioFrame,
        item_id - the provider's id for the assistant item this audio belongs to,
        needed to truncate it on barge-in),
        resume_handle (payload: handle - the provider's id of this conversation, kept to resume it after a drop;
        only a provider that supports resumption emits it),
        tool_call (payload: call_id, name, arguments), speech_started and
        speech_stopped (payload: item_id - the provider's id for the caller's
        turn this speech becomes once committed; None when the provider sends
        none), turn_committed (payload: item_id - the caller's turn is
        now a conversation item; under RELAY ownership the provider does not reply
        on its own and the caller of this port starts the reply), response_created, response_done (payload: usage -
        provider-native token usage dict, model - the provider's own model
        id, so callers can label usage without hardcoding a provider-specific
        model string; remote_tools - only when the response made remote MCP calls: calls (count), pending (ids of
        calls not finished yet), finished (labels of calls first seen finished in this response), continued (the
        response spoke after its last call), cancelled (the response was cut)),
        remote_tool_done (payload: item_id, label, ok - one remote MCP call the provider ran has finished; the
        provider does not speak its result until request_response()), user_transcript (payload: text - final transcript of
        the caller's speech, item_id - the caller's turn; None when the provider sends none),
        model_transcript_delta (payload: item_id, text - one phrase of the spoken reply's transcript as it streams,
        audio_offset_ms - where that phrase starts in its item's audio, in ms; None when the provider gives no offset),
        model_transcript (payload: text - final
        transcript of the model's spoken response), error (payload: message, already redacted for a log line),
        pace_changed (payload: pace - the VoicePace the provider confirmed after update_session(pace=...)),
        pace_refused (payload: message, already redacted: the provider answered that update with an error; the voice is
        as it was and the session goes on, so this is never an `error`),
        pause_changed (payload: pause - the WaitingPause) and pause_refused: the same for update_session(pause=...),
        instructions_changed (no payload) and instructions_refused: the same for update_session(instructions=...,
        answered=True),
        remote_tools_failed (payload: label - one of the session's `mcp_servers` labels or "unknown", reason - the
        provider's error text redacted for a log line: the provider could not list that server's tools, so the session
        runs without them; the session itself goes on)."""

    @abstractmethod
    async def submit_tool_result(self, call_id: str, output: str) -> None:
        """Submit a function_call_output for call_id, including late (RFC
        §4.7): after the caller spoke since the call only when the adapter declares
        late_tool_result_after_caller_turn. Does not itself call request_response()."""

    @abstractmethod
    async def submit_message(self, role: str, text: str) -> None:
        """Inject a fresh conversation item not tied to any tool call - the
        resolve_late_answer fresh-message branch (RFC §4.7), taken only by an adapter
        without late_tool_result_after_caller_turn."""

    @abstractmethod
    async def update_session(self, instructions: Optional[str] = None,
                             tools: Optional[Sequence[Dict[str, Any]]] = None,
                             pace: Optional[VoicePace] = None, pause: Optional[WaitingPause] = None,
                             answered: bool = False) -> None:
        """Replace the session's instructions, its FUNCTION tools and/or its pace mid-call, in one update; what is None
        stays as it is. `instructions` must already have PROMPT_CACHE_BOUNDARY stripped by the caller (an adapter strips it
        again). `tools` are function tools in the neutral shape open() takes; `tools=[]` removes all function tools,
        while what the provider runs itself (built-in tools, remote MCP servers from open()) stays.

        `pace` (`takes_pace` only): sent while no response is active, since a provider may take it between replies only,
        and one at a time. The provider's answer comes as an event, `pace_changed` or `pace_refused`; when neither
        comes, the change is not known to have been made.

        `pause` (`takes_pause` and provider-owned turns only): in the same way, never together with a pace; answered by
        `pause_changed` or `pause_refused`.

        `answered` (with `instructions` alone): the provider's answer comes in the same way, as `instructions_changed` or
        `instructions_refused`. Without it no answer is reported, and an error ends the call as any other does.

        Instructions are used by the interpreter's language pair (decisions/lelik_voice_modes.md) and by Lelik's manner
        (decisions/lelik_manner.md), tools by the interpreter. An adapter whose provider never runs either raises
        NotImplementedError for them; the call then goes on without them."""

    @abstractmethod
    async def request_response(self) -> None:
        """Trigger response.create. Caller is responsible for not calling
        this while a response is already active (RFC §4.7 corner-case table)."""

    @abstractmethod
    async def cancel_response(self) -> None:
        """Cancel the in-flight response (barge-in). Caller is responsible for
        not calling this when no response is active (RFC §4.7 corner-case
        table; the provider errors on a cancel with nothing active)."""

    @abstractmethod
    async def truncate(self, item_id: str, audio_end_ms: int) -> None:
        """Cut the assistant item down to the audio the caller actually heard, so
        the model's context holds what was said, not what was generated. Must not
        exceed the item's generated audio (the provider errors). `audio_end_ms` is time as heard; an adapter whose
        provider stretches a slowed voice after generating it answers for the difference."""

    @abstractmethod
    async def close(self) -> None:
        """Close the session. No retry, no reconnect (RFC §4.14)."""
