import asyncio
import base64
import json
import random
from datetime import datetime, timezone
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, AsyncIterator, Awaitable, Callable, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple, Union

from src.domain.llm import build_persona_anchor
from src.domain.log_redaction import redact_exception, redact_for_log
from src.domain.remote_tool_server import RemoteToolServer
from src.domain.request_context import RequestContext
from src.domain.country_language import country_language
from src.domain.geo_mark import GeoMark, GeoPlace, GeoSource, accuracy_band, call_place_text, render_call_note
from src.domain.voice_ask_latch import AskLatch, AskReason, AskState, AskStep
from src.domain.voice_mcp_servers import VOICE_MCP_SERVERS_FIELD, VOICE_MCP_TOKENS_FIELD, pair_session_servers
from src.domain.voice_audio_frame import AudioFrame
from src.domain.voice_control_protocol import (
    ASK_ARM, ASK_DISARM, FEATURE_ASK, FEATURE_GEO, FEATURE_GEO_START, FEATURE_TEXT, FEATURE_TEXT_VIEW, GEO, GEO_REASON_BAD,
    GEO_REASON_NOT_READY, GEO_REASON_RATE, GEO_START, LOCATION_AT_START_FIELD, ask_state_frame, command_seq, geo_state_frame, parse_geo_command,
    TEXT_VIEW, parse_text_view,
)
from src.domain.call_local_tool import (
    CALL_LOCAL_TOOLS_FIELD, Collect, ServeList, collect as collect_note, serve as serve_list,
    tools_from_config,
)
from src.domain.voice_errand import delegation_arguments, is_errand
from src.domain.voice_language_pair import (
    INTERPRETER_LANGUAGES_FIELD, PAIR_TOOL_ALREADY, PAIR_TOOL_BAD, PAIR_TOOL_REFUSED, SET_LANGUAGE_PAIR, LanguagePair,
    default_language_pair, language_pair_tool_declaration, parse_language_pair,
)
from src.domain.voice_listening_tools import (
    CLOSE_LISTENING_TEXT, LISTENING_TOOLS, TEXT_CLOSED, TEXT_CLOSED_LATE, TEXT_NOT_CLOSED,
    TEXT_NOT_OPENED, TEXT_OPENED,
    listening_tool_declarations, parse_listening_text,
)
from src.domain.voice_live_text_pacer import LiveTextPacer
from src.domain.voice_manner import DEFAULT_MANNER, MANNER_FIELD, Manner, MannerSlots, MannerTurn, apply_manner
from src.domain.voice_mode import VOICE_MODES_WITH_LIVE_TEXT, VoiceMode
from src.domain.voice_call_pace import PACE_CONFIG_FIELD, CallPace, PaceChange, PaceOutcome, PaceWish, pace_of
from src.domain.voice_call_buffer import FINISH_INTERRUPTED, VoiceCallBuffer, VoiceTurnSegment
from src.domain.voice_call_to_project import SEND_CALL_TO_PROJECT, SEND_CALL_TO_PROJECT_OK
from src.domain.voice_pace import VoicePace
from src.domain.voice_pace_tool import (
    PACE_TOOL_BAD, SET_SPEAKING_PACE, pace_tool_answer, pace_tool_declaration, parse_pace_wish, step as pace_step,
)
from src.domain.voice_pause import PAUSE_FIELD, WaitingPause, added_s, pause_of
from src.domain.voice_pause_tool import (
    PAUSE_TOOL_BAD, SET_WAITING_PAUSE, PauseWish, parse_pause_wish, pause_step, pause_tool_answer, pause_tool_declaration,
)
from src.domain.voice_playback_tracker import PlaybackTracker
from src.domain.voice_provider_profile import LEGACY_VOICE_SESSION
from src.domain.voice_relay_call_options import VoiceRelayCallOptions
from src.domain.voice_resume import RESUME_CONFIG_FIELD
from src.domain.voice_session_spec import VoiceSessionSpec
from src.domain.voice_text_view import TextMark, Words
from src.domain.voice_tools_in_translation import WISH_IN_TRANSLATION, with_translation
from src.domain.voice_turn_ownership import TurnOwnership
from src.ports.alert_sink import AlertSinkPort
from src.ports.call_control_plane_port import CallControlPlanePort
from src.ports.reverse_geocoding_port import ReverseGeocodingPort
from src.ports.realtime_session_port import RealtimeSessionPort
from src.domain.secret_digest import fingerprint
from src.domain.voice_opening import VOICE_OPENING_FIELD
from src.utils.logger import logger

if TYPE_CHECKING:  # type-only: services/ do not import each other at runtime (REQ-ARCH-22)
    from src.services.call_control_hub import CallControlHub, CallControlLink

_UNKNOWN_MODEL_LABEL = "unknown"
# SPOKEN_DELIVERY's `silence` rule reacts to this exact kind of note.
_SILENCE_NOTE = "[The caller has been silent for {seconds} seconds.]"
# Lelik placed the call, so he speaks first. The caller's own "hello?" usually falls into the
# few seconds before the media stream exists and is never heard, and waiting for another
# one left both sides silent for 10-20 s on every live call (2026-09-23).
_PICKUP_NOTE = "[The caller has just picked up the phone you called. Speak first.]"
# The web page (VOICE_WEB_TRANSPORT_RFC §5.3 #6): the caller pressed "call"; Lelik still opens.
# "Greet them in one short sentence": with "Speak first." alone the provider answered a bare one-word "listening"
# (owner, 2026-11-08: a short greeting sentence, as before).
_WEB_PICKUP_NOTE = ("[The caller has just connected to you from the web page. Speak first: greet them in one short "
                    "sentence.]")
# "Ask Lelik" (VOICE_CALL_CONTROL_CHANNEL_RFC §5.3, owner Q2): the caller pressed the button on the interpreter page,
# and this note goes in when their next words start, so it lands right before the turn it marks. A system-role item
# like the pickup note; it never enters a user message, and it is not deleted afterwards (a delete of a missing item
# is a call-ending provider error).
_ASK_NOTE = ("[The caller's next words are addressed to you, not for translation: a question or a remark for you, such "
             "as where they are or which language to use. Answer the caller in their language; do not translate "
             "these words.]")
# Its twin on every other utterance of an interpreter call, from either side (owner, after the live test 2026-11-08:
# without the button the model still answered phrases it took for questions to it). Same path and placement as
# _ASK_NOTE; worded for both speakers.
_TRANSLATE_NOTE = ("[The next words are for translation only: say them in the language of the person they are "
                   "addressed to, in the first person, as the speaker; do not answer or comment on them, even if they "
                   "sound like a question or a request to you.]")
# One accepted `geo` fix per call per this many seconds (GEO_MARKS_RFC §4.7); the address is looked up in this language.
_GEO_MIN_INTERVAL_S = 10.0
# How long an automatic `geo_start` fix waits for the provider session to open before it is refused `not_ready`: the
# page's socket is welcomed while the session is still opening, and the automatic fix is sent once, so it is held
# rather than lost (NATIVE_CALL_APP_RFC §5.6).
_GEO_START_WAIT_S = 15.0
# The control task's beat: page commands are handled at once; timeouts and the consume loop's state frames go out on it.
_ASK_TICK_S = 0.25
# The live text task's beat (VOICE_CALL_LIVE_TEXT_RFC §4.3): how often the played audio is checked for text to release.
_LIVE_TEXT_TICK_S = 0.1
# Whether the call's text is on the learner's screen (VOICE_CALL_LIVE_TEXT_RFC §4.13): facts, with no reply asked for.
# The first says that this page has the button at all: without it Lelik never speaks of one.
_TEXT_BUTTON_NOTE = ("[For you to know, with nothing to say to it: the learner's call page has a button, right under the "
                     "text of the call, that puts this text away and brings it back. Now the text is {state}.]")
_TEXT_ON_SCREEN, _TEXT_PUT_AWAY = "on their screen", "put away"
_TEXT_AWAY_NOTE = ("[For you to know, with nothing to say to it: the learner has put the text of the call away. They hear "
                   "you and cannot read your words until a note says that the text is back.]")
_TEXT_BACK_NOTE = ("[For you to know, with nothing to say to it: the learner has brought the text of the call back. They "
                   "can read your words again, also those you said while it was away.]")
# A resumed call (VOICE_CALL_CONTROL_CHANNEL_RFC §6.2): describes the situation and gives no lines to say, so Lelik
# opens in his own words and shows he is still in the topic.
_RESUME_NOTE = ("[The call dropped and the caller has just dialled back. The conversation above is the same one, "
                "continuing. Speak first, in your own words, and show you know where it stopped.]")
_WATCHDOG_TICK_S = 0.25
# A call in which nobody has spoken and Lelik has played no reply audio for this long is ended by the relay (owner,
# 2026-12-12: «таймаут 5 минут»). Calls go on in the background on purpose, so a forgotten one stayed open, and the
# realtime provider bills its minutes even on a silent line. Every mode and every transport, whoever owns the turns.
_IDLE_HANGUP_S = 300.0
# Thinking cue: 20 ms μ-law frames, paced in real time with a short lead, so stopping it
# never leaves more than ~100 ms queued in front of Lelik's first word.
_CUE_FRAME_BYTES = 160
_CUE_LEAD_BYTES = 800
_CUE_TICK_S = 0.02
_MULAW_BYTES_PER_S = 8000
# Replies to the caller or to an arriving answer; the greeting and the watchdog's own
# notes are Lelik's initiative, so a "thinking" sound before them would be noise.
_CUE_REASONS = frozenset({"turn", "answer"})
_DELEGATION_TIMEOUT_S = 90.0
# Attached to every delegation by the relay, never left to the model's retention (RFC §4.7).
_CALL_CONTEXT_TURNS = 12  # the caller's own words are Alek's source of truth (RFC §4.15.4)
_LATE_ANSWER_NOTE = "[The answer to your earlier request ({request}) just arrived: {output}]"
# Distinct from _LATE_ANSWER_NOTE: formatting the timeout/failure sentinels into it read as
# self-contradicting ("just arrived: No answer arrived in time...").
# The relay stopped waiting, not the main service: the answer still comes, to the user's chat
# (the main side posts it once the relay abandons the delegation, owner 2026-09-28).
_LATE_TIMEOUT_NOTE = ("[Your earlier request ({request}) is taking long. Tell the caller in one line "
                      "that the answer will come to their chat.]")
_LATE_FAILURE_NOTE = ("[Your earlier request ({request}) failed. Tell the caller in one line that it "
                      "did not go through.]")
_REQUEST_LABEL_CHARS = 120
_DELEGATION_TIMED_OUT = "The answer is taking long. Tell the caller in one line that it will come to their chat."
# Abandoning is best effort and runs during call teardown: bounded, so it never holds the call up.
_ABANDON_TIMEOUT_S = 5.0
_DELEGATION_FAILED = "The request failed. Tell the caller in one line that it did not go through."
# Signals only: how to fill the pause lives once, in COGNITIVE_PROCESS_LELIK. Notes that each
# said "riff on it with your humor, a few sentences" produced a monologue per note, and "from
# this conversation" left nothing to draw on early in a call (owner, 2026-09-28).
_WAITING_NOTE = "[Still waiting for the answer to your request.]"
# A barge-in cancels the response, but its function_call_arguments.done can still arrive a few ms
# later (live, 2026-09-24 09:29:09) — the function_call item still needs an output or it is left
# dangling for the next turn, but running it would spend ~30s of Smart on half a question.
_CANCELLED_TOOL_CALL = "Not run: the caller interrupted before this request was complete."
# The provider runs remote MCP calls itself and normally reports each one finished; a call it never reports must not
# leave its result unspoken for good. Our MCP servers answer in seconds.
_REMOTE_TOOL_WAIT_S = 15.0
# How long a change of the pace or the pause waits for the provider's answer before Lelik is told that it was not made.
# The caller hears nothing meanwhile, so it is short; the probe (scripts/voice/pace_probe.py) is answered well within it.
_CHANGE_ANSWER_WAIT_S = 2.0


def _config_secrets(config: object) -> tuple:
    """The call's tokens still on a raw session config, for redaction only; () when there are none."""
    tokens = config.get(VOICE_MCP_TOKENS_FIELD) if isinstance(config, dict) else None
    return tuple(t for t in tokens.values() if isinstance(t, str)) if isinstance(tokens, dict) else ()


def _request_label(arguments: dict) -> str:
    return f"{arguments.get('intent', '')}: {arguments.get('query', '')}"[:_REQUEST_LABEL_CHARS]


def _code_or_none(value: object) -> Optional[str]:
    """A language code read from the ticket's default pair; None when it is not a string."""
    return value if isinstance(value, str) else None


class _Answer(NamedTuple):
    call_id: str
    output: str
    dispatched_at: int  # caller_turns at dispatch: "interrupted" is judged when injected, not when queued.
    request: str  # A system note has no call_id, so it names the request it answers.


class _VoiceWish(NamedTuple):
    call_id: str
    wish: Union[PaceWish, PauseWish]
    at: datetime
    by_caller: bool


class _MannerChange(NamedTuple):
    manner: Manner
    instructions: str


@dataclass
class _CallManner:
    """The manner of a companion call that follows the talk (decisions/lelik_manner.md)."""

    base: str  # the instructions the session opened with: every manner is built from these, never from a changed text
    slots: MannerSlots
    current: Manner = DEFAULT_MANNER
    reply: Manner = DEFAULT_MANNER  # in force when the latest response started: the one it is said in
    turns: List[MannerTurn] = field(default_factory=list)
    task: Optional[asyncio.Task] = None  # the ranking after the latest turn
    waiting: Optional[_MannerChange] = None  # the newest one not sent yet
    # What the session is known to hold: None from the moment a change is sent until one is confirmed. A refusal does not
    # settle it: an error may answer something else, or an earlier change, so the next choice is always sent.
    held: Optional[Manner] = DEFAULT_MANNER
    asked: Optional[_MannerChange] = None  # the one sent last, until the provider answers it, however late
    deadline: Optional[asyncio.Task] = None  # set while the answer is waited for: no other change goes out


@dataclass
class _CallState:
    """Turn state shared by the event loop and the silence watchdog of one call."""

    playback: PlaybackTracker
    ticket: str
    response_active: bool = False
    # The active response was barged into (explains an empty transcript; its tool calls are not run).
    response_cancelled: bool = False
    # Speech over Lelik waiting to prove it is an interruption, not a blip (barge_in_min_speech_s).
    pending_barge_in: Optional[asyncio.Task] = None
    # The caller's last speech was too short to interrupt Lelik: its committed turn gets no reply.
    speech_dismissed: bool = False
    response_reason: str = ""
    response_audible: bool = False  # the active response has sent its first audio
    response_started_at: float = 0.0
    greeting_audible_at: Optional[float] = None
    speech_in_greeting_guard: bool = False
    # loop.time() until which cue audio may still be queued at Twilio: cleared before speech.
    cue_tail_until: float = 0.0
    caller_speaking: bool = False
    silence_prompted: bool = False
    # The service clock's reading of the call's last activity (speech started by anyone on the line, or reply audio):
    # the idle hang-up counts from it (_IDLE_HANGUP_S).
    active_at: float = 0.0
    item_id: Optional[str] = None
    item_start_bytes: int = 0
    # Built once per call from the session instructions; None when the prompt carries
    # no persona sections to point at.
    persona_anchor: Optional[str] = None
    # Per call (VOICE_MULTI_PROVIDER_RFC §4.3): one relay serves users on different providers.
    turn_ownership: TurnOwnership = TurnOwnership.RELAY
    # The caller's audio reaches the provider only once the greeting is requested: Lelik always speaks first.
    inbound_open: bool = False
    inbound_dropped: int = 0  # frames dropped while the gate was shut (logged when it opens)
    inbound_started_at: float = 0.0
    caller_turns: int = 0  # speech_started count: "did the caller speak since dispatch?"
    # A tool result (a delegation answer, a remote MCP call) is in the provider's context and no reply has started
    # since: the loop time it landed; None when nothing is owed. No provider speaks a tool result by itself, so an owed
    # reply is started as soon as the floor is free (no response active, the caller not speaking).
    reply_owed_since: Optional[float] = None
    # The reply that took up an owed result: its first audio is logged as the tool round trip, then this is cleared.
    reply_after_tool_since: Optional[float] = None
    # Remote (MCP) calls of an ended response that the provider has not reported finished: the owed reply waits for
    # them, at most remote_tool_wait_s (the deadline task).
    remote_tools_pending: Set[str] = field(default_factory=set)
    remote_tools_deadline: Optional[asyncio.Task] = None
    # Answers being injected and not yet replied to: the watchdog holds off, or its note takes the slot.
    answers_in_flight: int = 0
    queued_answers: List[_Answer] = field(default_factory=list)
    delegations: Set[asyncio.Task] = field(default_factory=set)
    # Delegation task -> realtime call_id, while the relay still waits for its answer. What is left
    # here when the call ends is abandoned, so the main service posts those answers to chat.
    pending_delegations: Dict[asyncio.Task, str] = field(default_factory=dict)
    # send_to_chat errands (RFC §4.15.2): tracked for teardown only. They are not "delegations" —
    # nothing waits for them, so no dispatch filler, no waiting notes, no abandon.
    errands: Set[asyncio.Task] = field(default_factory=set)
    # "Ask Lelik" (interpreter calls with a control link only): the latch, its link, and the `ask_state` frames the
    # consume loop produced for the control task to send (the consume loop never waits on the page's socket).
    ask: Optional[AskLatch] = None
    ask_link: Optional["CallControlLink"] = None
    ask_outbox: List[dict] = field(default_factory=list)
    # The open provider session, once `open()` returned (the control task's `geo` note goes there), and the clock
    # reading of the last accepted `geo` fix (the 1 per 10 s limit).
    session: Optional[RealtimeSessionPort] = None
    geo_last_at: Optional[float] = None
    # Set when `session` is: an automatic `geo_start` fix that arrived earlier waits on it. `geo_start_done`: the one
    # automatic fix of the call was taken (a reconnect's second one is refused).
    session_open: asyncio.Event = field(default_factory=asyncio.Event)
    geo_start_done: bool = False
    # The relay offered `geo_start` to the page (the ticket carried the Cabinet switch): an automatic fix of a call that
    # did not offer it is refused as a second one.
    geo_start_offered: bool = False
    # Where the call was made from, in words (never coordinates), reported with the transcript; it goes with a kept
    # call note to the owner's memory inbox (decisions/lelik_call_summary_keep.md): the automatic call-start position wins, else the
    # last position the caller shared. Never logged.
    place_at_start: Optional[str] = None
    place_last_shared: Optional[str] = None
    # Live call text (mode calls with a control link only): the pacer and the link its frames go to. The pacer lives
    # here, never in the provider session: a resume is a re-dial, a new call with a fresh state (RFC §4.9).
    text: Optional[LiveTextPacer] = None
    text_link: Optional["CallControlLink"] = None
    # Frames `tick()` built and the link has not yet taken: the pacer counts them as shown, so a frame is dropped from
    # here only after its send returned, and the teardown flush sends what a cancelled beat left, first.
    text_outbox: List[dict] = field(default_factory=list)
    # The call declared the listening text tools (a tutor call with live text): only then are they answered here.
    listening_tools: bool = False
    # The caller's turn in which a silent opening of a text, and a refused closing, last got a reply: one each per turn,
    # or a partner who only repeats the call would be asked for reply after reply.
    opening_replied_turn: Optional[int] = None
    refusal_replied_turn: Optional[int] = None
    # Whether the learner has put the call's text away, as the page last said (None: it never did, so it has no such
    # button), what Lelik was last told of it, and every change with its place in the call, reported with the transcript.
    text_away: Optional[bool] = None
    text_away_told: Optional[bool] = None
    text_marks: List[TextMark] = field(default_factory=list)
    # (turn, byte) per reply that has audio: the number of its turn in the buffer and where it starts in the outbound stream.
    reply_starts: List[Tuple[int, int]] = field(default_factory=list)
    # The turn the learner's latest speech belongs to (None: none yet), and whether they have stopped: a mark's place by
    # their words, whose text may come later. Kept apart from `caller_speaking`, which a longer waiting pause also holds.
    words_turn: Optional[int] = None
    words_ended: bool = False
    # The provider's conversation id (xAI), reported with the transcript so a re-dial can resume.
    resume_handle: Optional[str] = None
    # The notes the call's `collect` tools took (a tutor call's `lesson_note`), in call order: answered at once, kept
    # here and sent to the page as `note` lines. Never logged as text.
    notes: List[str] = field(default_factory=list)
    # The learner asked Lelik to send this call to their Learning project (`send_call_to_project`): reported with the
    # transcript, and the main service sends the call's turns there. Never unset once set.
    send_to_project: bool = False
    # The call's call-local tools (`domain/call_local_tool.py`), by name, read from its config at the start: each
    # `serve_list` with the keys it already served in this call (so asking again brings the next items), and each
    # `collect`. Answered here at once, never delegated; a name not here has no such tool in this call. Call-local,
    # never logged as text.
    serve_lists: Dict[str, ServeList] = field(default_factory=dict)
    served: Dict[str, Set[str]] = field(default_factory=dict)
    collects: Dict[str, Collect] = field(default_factory=dict)
    # A turn's recorded reply is what the caller was shown (`_cut_reply`, the one place a barge-in records a cut). The
    # call's buffer; `reply_cut`: the active response was cut, so its response_done records it as cut, with the item
    # its line is bound to (None: the latest reply line); `last_reply`: the last recorded turn that played audio, which
    # a cut after its response_done rewrites, with its item.
    buffer: Optional[VoiceCallBuffer] = None
    reply_cut: bool = False
    reply_cut_item: Optional[str] = None
    last_reply: Optional[VoiceTurnSegment] = None
    last_reply_item: Optional[str] = None
    # The interpreter's language pair (decisions/lelik_voice_modes.md § Interpreter behaviour): opened from the ticket's
    # default, or set by the caller through "Ask Lelik" with the one tool the relay offers while an Ask cycle is open;
    # call-local, never stored.
    language_pair: Optional[LanguagePair] = None
    # The default pair's inputs from the ticket (`INTERPRETER_LANGUAGES_FIELD`: the caller's language and the Cabinet
    # target): the call opens with the pair they give, and a place the call learns can change its other language.
    # `pair_from_caller`: the caller set the pair through Lelik, and no place replaces it from then on.
    pair_default: Optional[dict] = None
    pair_from_caller: bool = False
    # The open provider session the offer and the instructions update go to (interpreter calls, set after open()), and
    # what the session opened with: the pair block is appended to those instructions, and a withdraw restores the tools.
    pair_session: Optional[RealtimeSessionPort] = None
    pair_base_instructions: str = ""
    pair_base_tools: List[dict] = field(default_factory=list)
    # The gate: caller turns committed since the latest arm (recorded while the latch is not idle), and whether a call
    # was accepted since that arm.
    pair_items_since_arm: List[str] = field(default_factory=list)
    pair_accepted_since_arm: bool = False
    # Whether the tool is on offer now; an accepted call's follow-up reply keeps it on offer until that reply is done
    # (`started`: the reply has begun, so the next response_done is its end).
    pair_tool_offered: bool = False
    pair_followup_pending: bool = False
    pair_followup_started: bool = False
    # The provider session cannot change its tools mid-call: the tool is never offered on this call.
    pair_unsupported: bool = False
    # The speed of Lelik's voice (decisions/lelik_voice_modes.md § The speed of his voice). `pace_tool`: this call's
    # provider can change it, so the tool is declared and answered here. `pace` is where the next step is taken from,
    # `voice_pace` what the provider has confirmed: they part only when a change was kept for the next call
    # (`pace_remembered`) and not made in this one.
    pace_tool: bool = False
    pace_remembered: bool = False
    pace_started: VoicePace = VoicePace.NATURAL
    # What "as before" goes back to: the pace a course's block named (also in a call that resumed at another), else natural.
    pace_usual: VoicePace = VoicePace.NATURAL
    pace: VoicePace = VoicePace.NATURAL
    voice_pace: VoicePace = VoicePace.NATURAL
    # The pause before Lelik answers (the same record, § The pause before he answers). Where the relay owns the turns it
    # waits the added time itself (`pause_reply`, the reply being held back), else the provider does.
    pause_tool: bool = False
    pause: WaitingPause = WaitingPause.USUAL
    pause_reply: Optional[asyncio.Task] = None
    # The wishes about either still to be tried, in call order, and the one out at the provider with its aim: one at a
    # time, answered by the provider's event or by the deadline, whichever comes first.
    voice_wishes: List[_VoiceWish] = field(default_factory=list)
    voice_asked: Optional[Tuple[_VoiceWish, Union[VoicePace, WaitingPause]]] = None
    voice_deadline: Optional[asyncio.Task] = None
    pace_changes: List[PaceChange] = field(default_factory=list)
    # Whether the running response is the first since the caller spoke: a wish in it is taken for theirs.
    reply_to_caller: bool = False
    caller_turns_replied: int = 0
    # Debug only (`VoiceRelayCallOptions.debug_transcript_users`): this call logs `voice debug` lines, timed from `debug_t0` (loop time).
    debug: bool = False
    debug_t0: float = 0.0
    debug_latch: str = AskState.IDLE.value
    # Serialises the offer/withdraw and the instructions update: the control task and the consume loop both sync the
    # offer, and an Ask note must never reach the provider before the offer it depends on.
    pair_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # None: the call keeps one manner. Never set on an interpreter call, whose instructions the pair updates.
    manner: Optional[_CallManner] = None


@dataclass(frozen=True)
class VoiceControl:
    """What a web call's control channel needs (a second public class on purpose: it exists only for this service's
    constructor): the hub that opens a call's control link, and the optional nearest-address lookup of the page's `geo`
    button (GEO_MARKS_RFC §4.7; None: the call's note names no address)."""
    hub: "CallControlHub"
    reverse_geocoder: Optional[ReverseGeocodingPort] = None


class VoiceSessionService:
    """The relay's session loop (RFC §4.5). Not an agent - REQ-ARCH-03/-30
    forbid naming this *Agent (RFC §4.4)."""

    def __init__(
        self,
        realtime_session_factory: Callable[[VoiceSessionSpec], RealtimeSessionPort],
        control_plane: CallControlPlanePort,
        alert_sink: AlertSinkPort,
        reasoning_effort: Optional[str] = None,
        silence_timeout_s: float = 8.0,
        delegation_timeout_s: float = _DELEGATION_TIMEOUT_S,
        thinking_cue: bytes = b"",
        cue_grace_s: float = 0.7,
        barge_in_min_speech_s: float = 0.0,
        hangup_after_silence_s: Optional[float] = None,
        web_opening_enabled: bool = True,
        waiting_gap_max_s: Optional[float] = None,
        greeting_guard_s: float = 0.0,
        control: Optional["VoiceControl"] = None,
        ask_clock: Optional[Callable[[], float]] = None,
        ask_tick_s: float = _ASK_TICK_S,
        remote_tool_wait_s: float = _REMOTE_TOOL_WAIT_S,
        web_pickup_max_wait_s: float = 0.0,
        live_text_tick_s: float = _LIVE_TEXT_TICK_S,
        call_options: Optional[VoiceRelayCallOptions] = None,
    ) -> None:
        """The provider, its turn ownership, voice and effort come per call from the session
        config's "voice" spec (VOICE_MULTI_PROVIDER_RFC §4.2). `reasoning_effort`, when given,
        overrides the spec's.

        Under PROVIDER turn ownership the provider replies to the caller and stops when talked
        over. The relay then places no per-turn anchor, sends no silence or waiting notes, and on barge-in only drops
        the queued audio. It still starts the greeting and delivers delegation answers.

        `web_opening_enabled`: False = a web call ignores the call-opening note its session config carries and starts
        with the pickup note (the VOICE_WEB_CALLER_OPENING rollback lever); phone calls always use the opening.

        `control` (web calls only; its `hub` is VOICE_CALL_CONTROL_CHANNEL_RFC §4.3): a call whose session config carries
        `control_token_sha256` opens its control link there for the call's life. An interpreter call's link offers
        "Ask Lelik" (RFC §5): `ask_clock` is the latch's clock (the event loop's time when None; tests pass their
        own), `ask_tick_s` the control task's beat. The same clock and beat drive the `geo` rate limit and, on every
        call, the idle hang-up (_IDLE_HANGUP_S). `control.reverse_geocoder` (optional): the nearest street address of a
        position the caller shares with the page's `geo` button (GEO_MARKS_RFC §4.7); without it the call's note names
        no address.

        `remote_tool_wait_s`: how long the reply after a response's remote MCP calls waits for the provider to report
        them finished before it starts anyway.

        `web_pickup_max_wait_s`: web calls only; the greeting waits until the page says `listening` on the call's
        control link (it has subscribed to Lelik's audio), at most this long; a web call without a link waits all of
        it. 0 = no wait. Phone calls never wait.

        `live_text_tick_s` (web calls only, interpreter and tutor mode calls with a control link,
        VOICE_CALL_LIVE_TEXT_RFC §4.3): the beat on which text whose audio has been played is sent to the page.

        `call_options`: the relay's optional knobs read at boot, one bundle (`VoiceRelayCallOptions`: the live text's lag
        behind the played audio, and the users whose calls log debug lines with speech text); None = all off."""
        self._session_factory = realtime_session_factory
        self._control_plane = control_plane
        self._alert_sink = alert_sink
        self._reasoning_effort = reasoning_effort
        self._silence_timeout_s = silence_timeout_s
        self._delegation_timeout_s = delegation_timeout_s
        self._thinking_cue = thinking_cue
        self._cue_grace_s = cue_grace_s
        self._barge_in_min_speech_s = barge_in_min_speech_s
        self._hangup_after_silence_s = hangup_after_silence_s
        self._web_opening_enabled = web_opening_enabled
        self._waiting_gap_max_s = waiting_gap_max_s
        self._greeting_guard_s = greeting_guard_s
        self._control_hub = control.hub if control is not None else None
        self._reverse_geocoder = control.reverse_geocoder if control is not None else None
        self._ask_clock = ask_clock
        self._ask_tick_s = ask_tick_s
        self._remote_tool_wait_s = remote_tool_wait_s
        self._web_pickup_max_wait_s = web_pickup_max_wait_s
        self._live_text_tick_s = live_text_tick_s
        options = call_options or VoiceRelayCallOptions()
        self._live_text_lag_ms = options.live_text_lag_ms
        self._listening_tools = options.listening_tools
        self._debug_transcript_users = frozenset(options.debug_transcript_users)

    def _in_greeting_guard(self, state: "_CallState") -> bool:
        # The browser's echo canceller adapts over the first second or two of far-end audio, and
        # the greeting is the call's first sound: live web calls heard Lelik's own "Радий" back as
        # the caller ("Radi."), cut the greeting and greeted twice (2026-09-28). Speech that starts
        # this early in the greeting never interrupts it.
        if self._greeting_guard_s <= 0 or state.response_reason != "pickup" or state.greeting_audible_at is None:
            return False
        return asyncio.get_running_loop().time() - state.greeting_audible_at < self._greeting_guard_s

    def _next_waiting_gap(self) -> float:
        # While a delegation is out, notes at a fixed beat read as a metronome (owner, 2026-09-28):
        # each gap is drawn from [silence_timeout_s, waiting_gap_max_s].
        if self._waiting_gap_max_s is None or self._waiting_gap_max_s <= self._silence_timeout_s:
            return self._silence_timeout_s
        return random.uniform(self._silence_timeout_s, self._waiting_gap_max_s)

    async def handle_call(
        self,
        ticket: str,
        inbound_audio: AsyncIterator[AudioFrame],
        send_outbound_audio: Callable[[AudioFrame], Awaitable[None]],
        clear_outbound_audio: Callable[[], Awaitable[None]],
        playback: PlaybackTracker,
        send_cue_audio: Optional[Callable[[AudioFrame], Awaitable[None]]] = None,
    ) -> None:
        """`playback` is fed by the transport (bytes sent, marks echoed back); this
        loop only reads it. `send_cue_audio` plays filler that playback never counts."""
        config = fetched = await self._control_plane.fetch_session_config(ticket)
        # From here on the call has tokens (minted at the fetch): every path ends in submit_transcript, which also
        # revokes them (LELIK_VOICE_MCP_RFC §5.3). Until _run_call takes over, a failure is reported here.
        try:
            # The call's remote MCP servers with their tokens (§4): paired and bound here, then the tokens leave the
            # config, so the only holders for the call's life are the session object and its redaction.
            mcp_servers, dropped = pair_session_servers(config)
            config = {key: value for key, value in config.items() if key != VOICE_MCP_TOKENS_FIELD}
            for label in dropped:
                logger.warning(f"voice call {fingerprint(ticket)}: remote tool server {label} dropped")
            spec = VoiceSessionSpec.from_dict(config["voice"]) if config.get("voice") else LEGACY_VOICE_SESSION
            state = _CallState(playback=playback, ticket=ticket, turn_ownership=spec.turn_ownership,
                               persona_anchor=build_persona_anchor(config["instructions"]))
            context = RequestContext(user_id=config["user_id"], account_id=config["account_id"])
            if config["user_id"] in self._debug_transcript_users:
                state.debug = True
                state.debug_t0 = asyncio.get_running_loop().time()
                self._debug(state, f"call opened (mode={config.get('mode')}, provider={spec.provider})")
        except Exception as exc:
            logger.error(f"voice call {fingerprint(ticket)}: session config unusable: "
                         f"{redact_exception(exc, secrets=_config_secrets(fetched))}")
            await self._report_unopened_call(ticket, fetched)
            raise
        # The fetched config still holds the tokens: not kept for the call's life.
        del fetched
        async with context:
            await self._run_call(ticket, config, spec, inbound_audio, send_outbound_audio, clear_outbound_audio,
                                 state, send_cue_audio, mcp_servers=mcp_servers)

    async def _report_unopened_call(self, ticket: str, config: dict) -> None:
        """The call end for a call that failed before its session existed: the main side releases the one-call marker
        and revokes the call's tokens. Its own failure is logged and swallowed, so the original error propagates."""
        try:
            await self._control_plane.submit_transcript(
                call_id=ticket,
                user_id=str(config.get("user_id") or ""),
                account_id=str(config.get("account_id") or ""),
                buffer=VoiceCallBuffer(call_id=ticket),
            )
        except Exception as exc:
            logger.error(f"voice call {fingerprint(ticket)}: reporting the failed call end failed: "
                         f"{type(exc).__name__}")

    async def _run_call(
        self,
        ticket: str,
        config: dict,
        spec: VoiceSessionSpec,
        inbound_audio: AsyncIterator[AudioFrame],
        send_outbound_audio: Callable[[AudioFrame], Awaitable[None]],
        clear_outbound_audio: Callable[[], Awaitable[None]],
        state: _CallState,
        send_cue_audio: Optional[Callable[[AudioFrame], Awaitable[None]]] = None,
        *,
        mcp_servers: Sequence[RemoteToolServer] = (),
    ) -> None:
        buffer = VoiceCallBuffer(call_id=ticket)
        state.buffer = buffer
        session: Optional[RealtimeSessionPort] = None
        forward_task: Optional[asyncio.Task] = None
        consume_task: Optional[asyncio.Task] = None
        watchdog_task: Optional[asyncio.Task] = None
        idle_task: Optional[asyncio.Task] = None
        cue_task: Optional[asyncio.Task] = None
        control_task: Optional[asyncio.Task] = None
        text_task: Optional[asyncio.Task] = None
        control_link: Optional["CallControlLink"] = None
        # The call's tokens, only to scrub them by value from provider and exception text (§5.4).
        secrets = tuple(server.token for server in mcp_servers if server.token)

        try:
            # Inside the try: a factory that raises must still reach submit_transcript (the revoke) below.
            session = self._session_factory(spec)
            config = self._take_local_tools(config, state)
            # An interpreter call always has the latch: every utterance it does not mark for Lelik gets the
            # translate note, button or not (the control channel may be off).
            interpreter = config.get("mode") == VoiceMode.INTERPRETER.value
            start_pace = self._take_pace(session, config.get(PACE_CONFIG_FIELD), state)
            state.pause_tool = getattr(session, "takes_pause", False) is True
            # Every call, whatever its mode (owner, 2026-12-23): declared here, where the voice is.
            own_tools = [*([pace_tool_declaration()] if state.pace_tool else []),
                         *([pause_tool_declaration()] if state.pause_tool else [])]
            if own_tools:
                config = {**config, "tools": [*config.get("tools", []), *own_tools]}
            if interpreter:
                state.ask = AskLatch(self._ask_clock or asyncio.get_running_loop().time, translate_unmarked=True)
                state.pair_base_instructions = config["instructions"]
                state.pair_base_tools = list(config.get("tools", []))
                self._open_default_pair(state, config.get(INTERPRETER_LANGUAGES_FIELD))
            # First, so the page's control socket can attach while the provider session opens. Only an interpreter
            # call offers "Ask Lelik" (RFC §4.2 "Features per call"); its state is set before any socket can attach,
            # so the first `welcome` already carries `ask: "idle"`.
            if self._control_hub is not None and config.get("control_token_sha256"):
                features = {FEATURE_ASK, FEATURE_GEO} if interpreter else {FEATURE_GEO}
                if config.get(LOCATION_AT_START_FIELD) is True:
                    features.add(FEATURE_GEO_START)
                    state.geo_start_offered = True   # only a Lelik or interpreter call's ticket carries it (NATIVE_CALL_APP_RFC §5.6)
                live_text = config.get("mode") in {mode.value for mode in VOICE_MODES_WITH_LIVE_TEXT}
                if live_text:
                    features.add(FEATURE_TEXT)
                if config.get("mode") == VoiceMode.TUTOR.value:
                    features.add(FEATURE_TEXT_VIEW)
                control_link = self._control_hub.open(config["control_token_sha256"], fingerprint(ticket), features)
                if FEATURE_ASK in features and state.ask is not None:
                    state.ask_link = control_link
                    control_link.set_state(ask=AskState.IDLE.wire)
                # One control task per call: the page's commands by type (`ask_*` to the latch, `geo` to the note).
                control_task = asyncio.ensure_future(self._run_control(control_link, state))
                if live_text:
                    # Before any socket can attach: the first `welcome` is followed by this call's snapshot.
                    state.text = LiveTextPacer(state.playback.bytes_per_ms, self._live_text_lag_ms)
                    state.text_link = control_link
                    control_link.set_snapshot(state.text.snapshot)
                    if self._listening_tools and config.get("mode") == VoiceMode.TUTOR.value:
                        # Declared here, not by the main service: what they keep off the screen is in this call's pacer.
                        state.listening_tools = True
                        config = {**config, "tools": [*config.get("tools", []), *listening_tool_declarations()]}
                    text_task = asyncio.ensure_future(self._run_live_text(control_link, state))
            # open() is inside the try/finally, not before it: a failed open (e.g. a
            # transient connection error to the provider) must still reach close()
            # and submit_transcript() below - otherwise the relay's one-call-per-user
            # marker (RFC §3) only releases via TTL instead of immediately, and the
            # failure leaves no record on the main-service side.
            # Labels only: a server's URL and token are never logged (LELIK_VOICE_MCP_RFC §5.4).
            if mcp_servers:
                logger.info(f"voice call {fingerprint(ticket)}: remote tool servers offered: "
                            f"{', '.join(server.label for server in mcp_servers)}")
            elif config.get(VOICE_MCP_SERVERS_FIELD):
                logger.info(f"voice call {fingerprint(ticket)}: remote tool servers not offered (no call tokens)")
            resume_handle = (config.get(RESUME_CONFIG_FIELD) or {}).get("handle")
            try:
                # The handle and the servers go only when there are some: a provider without resumption or MCP never
                # sees the argument. A resumed session gets its servers too (its session.update follows the replay).
                # An interpreter call with a default pair opens with its block; `pair_base_instructions` stays the base,
                # so a later pair replaces the block, never stacks a second one.
                opening = (config["instructions"] if state.language_pair is None
                           else f"{config['instructions']}\n\n{state.language_pair.block()}")
                slots = MannerSlots.from_dict(config.get(MANNER_FIELD))
                if slots is not None and not interpreter:
                    state.manner = _CallManner(opening, slots)
                await session.open(instructions=opening,
                                   reasoning_effort=self._reasoning_effort or spec.reasoning_effort,
                                   tools=config.get("tools", []),
                                   **({"resume_handle": resume_handle} if resume_handle else {}),
                                   **({"mcp_servers": mcp_servers} if mcp_servers else {}),
                                   # Said on a resume too: which speed the earlier connection left there is not known.
                                   **({"pace": start_pace} if state.pace_tool and (
                                       resume_handle or start_pace is not VoicePace.NATURAL) else {}))
            except Exception as exc:
                # Type and a redacted message: an exception text may carry a URL, a header or a token (§5.4).
                logger.error(f"voice call {fingerprint(ticket)}: failed to open realtime session: "
                             f"{redact_exception(exc, secrets=secrets)}")
                raise
            state.session = session
            state.session_open.set()
            kept_pause = pause_of(config.get(PAUSE_FIELD))
            if kept_pause is not None and state.pause_tool:
                await self._keep_pause(session, state, kept_pause)
            if state.ask is not None:
                # From here the language pair tool can be offered; a press made while the session opened is offered now.
                state.pair_session = session
                await self._sync_pair_tool_offer(state)

            # Inbound forwarding and outbound event consumption are two independent
            # streams (inbound audio keeps arriving from the caller regardless of
            # provider turn boundaries) - they must run as real concurrent tasks,
            # not a fire-and-forget task raced against a synchronous loop. A bare
            # `asyncio.ensure_future(...)` followed by an immediate `.cancel()` on
            # loop exit never gives the forwarding task a chance to actually run
            # if nothing in the receive loop truly suspends the event loop first -
            # asyncio.wait() below is what forces that handoff.
            resumed = bool(resume_handle) and session.resumed
            if resume_handle:
                if resumed:
                    logger.info(f"voice call {fingerprint(ticket)}: resumed the earlier conversation")
                else:
                    # An unknown or expired id raises no error on the provider: the call is simply fresh.
                    logger.warning(f"voice call {fingerprint(ticket)}: resume: not honoured, opening fresh")
            if resumed:
                # The earlier conversation, the opening note included, is already in the provider's context.
                await self._system_note(session, state, _RESUME_NOTE)
            else:
                # Provider-owned turns get no per-turn anchor, so the persona anchor goes in once at the start.
                if state.turn_ownership is TurnOwnership.PROVIDER:
                    if state.persona_anchor is not None:
                        await self._system_note(session, state, state.persona_anchor)
                opening = config.get(VOICE_OPENING_FIELD)
                if opening and (self._web_opening_enabled or config.get("call_kind") != "web"):
                    # The main service's keyed call-opening note, as a user turn: a call has no user turn of its
                    # own, and a user item steered Lelik where system text did not (2026-09-25, 2026-11-21).
                    # It replaces the pickup note: the two would contradict (the pickup's "one short sentence").
                    await session.submit_message("user", opening)
                    self._debug(state, "opening inserted")
                else:
                    pickup_note = _WEB_PICKUP_NOTE if config.get("call_kind") == "web" else _PICKUP_NOTE
                    await self._system_note(session, state, pickup_note)
            state.inbound_started_at = asyncio.get_running_loop().time()
            forward_task = asyncio.ensure_future(self._forward_inbound(session, inbound_audio, state))
            consume_task = asyncio.ensure_future(
                self._consume_events(ticket, config, session, buffer, send_outbound_audio, clear_outbound_audio, state,
                                     secrets=secrets)
            )
            pick_up = True
            if config.get("call_kind") == "web" and self._web_pickup_max_wait_s > 0:
                # The browser subscribes to Lelik's track via /renegotiate after /connect; audio the relay sends
                # earlier is paced in real time and lost, and a greeting is shorter than /connect takes. The loops
                # above already run: the inbound loop consumes and drops caller audio until the greeting is requested
                # below, and a provider-owned reply that starts meanwhile is seen by the consumer (response_active),
                # which makes the pickup below a no-op instead of a second response.
                pick_up = await self._wait_for_web_listener(
                    ticket, control_link, [task for task in (forward_task, consume_task) if task is not None])
            if pick_up:
                await self._reply_to_turn(session, state, "pickup")
            self._open_inbound(ticket, state)
            # The watchdog never ends on its own; the call ends with the audio streams.
            if state.turn_ownership is TurnOwnership.RELAY:
                watchdog_task = asyncio.ensure_future(self._watch_silence(session, state))
            # Every call, whoever owns the turns: the silence watchdog above exists only under relay ownership.
            idle_task = asyncio.ensure_future(self._watch_idle(state))
            if self._thinking_cue and send_cue_audio is not None:
                cue_task = asyncio.ensure_future(self._play_cue(state, send_cue_audio))
            # The watchdog ends only to hang up after a long silence (hangup_after_silence_s), the idle watch only
            # after _IDLE_HANGUP_S with no activity: either ends the call like a hang-up, through the teardown below.
            call_loops = {task for task in (forward_task, consume_task, watchdog_task, idle_task) if task is not None}
            await asyncio.wait(call_loops, return_when=asyncio.FIRST_COMPLETED)
        finally:
            # 1. The call's own loops first, so nothing (the watchdog, a flush) starts a response
            #    on a call that is ending.
            loops = [task for task in (forward_task, consume_task, watchdog_task, idle_task, cue_task, control_task,
                                       text_task)
                     if task is not None]
            if state.pending_barge_in is not None:
                loops.append(state.pending_barge_in)
            if state.remote_tools_deadline is not None:
                loops.append(state.remote_tools_deadline)
            if state.manner is not None:
                loops += [task for task in (state.manner.task, state.manner.deadline) if task is not None]
            loops += [task for task in (state.voice_deadline, state.pause_reply) if task is not None]
            await self._cancel_all(ticket, loops, secrets=secrets)
            # The live text closes cleanly: what was played is shown, the rest dropped, the lines ended (the page's
            # after-call copy and save), before the ask release and the `bye`.
            if state.text is not None and state.text_link is not None:
                await self._finish_live_text(state, state.text_link)
            # A pressed or busy "Ask Lelik" button is released (`ask_state{idle, call_ended}`) before the `bye`.
            if state.ask is not None and control_link is not None:
                self._apply_ask(state, state.ask.end())
                await self._flush_ask(control_link, state)
            # The page learns the call ended (`bye{call_ended}`); its token is forgotten. Never raises.
            if control_link is not None and self._control_hub is not None:
                await self._control_hub.close(control_link)
            # 2. Abandon what the caller will not hear, before the delegations are cancelled: the
            #    main service posts those answers to the user's chat. Concurrently, so teardown
            #    waits one bound (_ABANDON_TIMEOUT_S), not one per delegation.
            abandoned = [call_id for task, call_id in state.pending_delegations.items() if not task.done()]
            # Arrived while a response was active and never spoken; timeouts and failures carry no answer.
            abandoned += [answer.call_id for answer in state.queued_answers
                          if answer.output not in (_DELEGATION_TIMED_OUT, _DELEGATION_FAILED)]
            if abandoned:
                logger.info(f"voice call {fingerprint(ticket)}: call ended with {len(abandoned)} unheard answers, abandoning")
                await asyncio.gather(*(self._abandon(ticket, call_id) for call_id in abandoned))
            # 3. In-flight delegations stop here: the abandoned ones reach chat from the main service.
            await self._cancel_all(ticket, list(state.delegations) + list(state.errands))
            # 4. Close the provider session, then report the call end. The report also revokes the
            #    call's voice MCP tokens (LELIK_VOICE_MCP_RFC §5.3), so a close that raises must not
            #    skip it: logged here, re-raised after the report.
            try:
                if session is not None:
                    await session.close()
            except Exception as exc:
                logger.error(f"voice call {fingerprint(ticket)}: closing the realtime session failed: "
                             f"{type(exc).__name__}", exc_info=True)
                raise
            finally:
                call_place = state.place_at_start or state.place_last_shared
                await self._control_plane.submit_transcript(
                    call_id=ticket,
                    user_id=config["user_id"],
                    account_id=config["account_id"],
                    buffer=buffer,
                    provider=spec.provider,
                    # Only a provider that issued a handle adds the arguments (other calls report exactly as before).
                    **({"resume_handle": state.resume_handle, "resume_provider": spec.provider}
                       if state.resume_handle else {}),
                    # Only a call with a known place adds it (likewise).
                    **({"call_place": call_place} if call_place else {}),
                    # Only a call the learner asked to send to their project adds it (likewise).
                    **({"send_to_project": True} if state.send_to_project else {}),
                    # Only a call that started at another pace than the usual, or was asked for one, adds it (likewise).
                    **({"pace": CallPace(state.pace_started, tuple(state.pace_changes))}
                       if state.pace_changes or {state.pace_started, state.pace_usual} != {VoicePace.NATURAL} else {}),
                    **({"pause": state.pause} if state.pause is not WaitingPause.USUAL else {}),
                    # Only a call whose text was put away adds it (likewise).
                    **({"text_marks": tuple(state.text_marks)} if state.text_marks else {}),
                )

    async def _wait_for_web_listener(self, ticket: str, link: Optional["CallControlLink"],
                                     call_loops: Sequence[asyncio.Task]) -> bool:
        """Hold a web call's greeting until the page says `listening` on its control link (it has subscribed to
        Lelik's audio), at most `web_pickup_max_wait_s`; without a link, the whole cap. False when a call loop ended
        meanwhile: the call is over and gets no greeting (its teardown is not held up by the rest of the wait)."""
        loop = asyncio.get_running_loop()
        started = loop.time()
        listened = asyncio.ensure_future(link.listened.wait()) if link is not None else None
        waiters = set(call_loops) | ({listened} if listened is not None else set())
        try:
            await asyncio.wait(waiters, timeout=self._web_pickup_max_wait_s, return_when=asyncio.FIRST_COMPLETED)
        finally:
            if listened is not None and not listened.done():
                listened.cancel()
        if any(task.done() for task in call_loops):
            return False
        if link is not None and link.listened.is_set():
            logger.info(f"voice call {fingerprint(ticket)}: pickup after the page listened "
                        f"({(loop.time() - started) * 1000:.0f} ms)")
        else:
            logger.info(f"voice call {fingerprint(ticket)}: pickup on the cap ({self._web_pickup_max_wait_s:g} s), "
                        f"no listening signal")
        return True

    async def _cancel_all(self, ticket: str, tasks: List[asyncio.Task], *, secrets: Sequence[str] = ()) -> None:
        for task in tasks:
            if not task.done():
                task.cancel()
        if not tasks:
            return
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for result in results:
            # Logged, not re-raised: this is a top-level call loop with no
            # caller to propagate to - the call simply ends here, which is
            # the correct outcome for a crashed forward/consume loop. The
            # "error" event path above already alerts on provider-side
            # failures; this only catches an unexpected bug in the loop
            # itself, and still needs to be visible in logs.
            if isinstance(result, Exception):
                logger.error(f"voice call {fingerprint(ticket)}: session loop crashed: "
                             f"{redact_exception(result, secrets=secrets)}")

    # ------------------------------------------------------------------ "Ask Lelik" (VOICE_CALL_CONTROL_CHANNEL_RFC §5)

    async def _run_control(self, link: "CallControlLink", state: _CallState) -> None:
        """The control task of a web call, one per call: page commands are dispatched by type. `geo` and `geo_start`
        go to `_handle_geo`, `text_view` to `_handle_text_view`. On an interpreter call `ask_*` drive the latch, its timeouts are checked on every beat, and every
        `ask_state` (its own and the consume loop's) goes to the page. Never ends on its own; the call's teardown
        cancels it."""
        latch = state.ask
        while True:
            try:
                command: Optional[dict] = await asyncio.wait_for(
                    link.commands.get(), timeout=self._ask_tick_s if latch is not None else None)
            except asyncio.TimeoutError:
                command = None
            if command is not None and command.get("type") in (GEO, GEO_START):
                await self._handle_geo(link, state, command)
            elif command is not None and command.get("type") == TEXT_VIEW:
                await self._handle_text_view(state, command)
            elif command is not None and latch is not None:
                before = latch.state
                seq = command_seq(command)
                if command.get("type") == ASK_ARM:
                    step = latch.arm(seq)
                elif command.get("type") == ASK_DISARM:
                    step = latch.disarm(seq)
                else:
                    step = AskStep()
                if before is AskState.IDLE and latch.state is AskState.ARMED:
                    logger.info(f"voice call {fingerprint(state.ticket)}: ask: armed")
                    # A new Ask cycle: the language pair gate starts over.
                    state.pair_items_since_arm = []
                    state.pair_accepted_since_arm = False
                self._apply_ask(state, step)
            if latch is not None:
                self._apply_ask(state, latch.tick())
                # Offered on arm, withdrawn when the cycle is over (a cancel, a timeout).
                await self._sync_pair_tool_offer(state)
                await self._flush_ask(link, state)

    async def _handle_geo(self, link: "CallControlLink", state: _CallState, command: dict) -> None:
        """One `geo` or `geo_start` frame (GEO_MARKS_RFC §4.7): a position becomes one system note of the running
        call, and the page gets `geo_state`. A `geo` frame is the caller's button press: a second one within
        `_GEO_MIN_INTERVAL_S` and a fix before the provider session is open are refused with a reason. A `geo_start`
        frame is the automatic share of the caller's Cabinet switch (NATIVE_CALL_APP_RFC §5.6): at most one per call
        (the next is refused `rate`, nothing noted), and one that arrives before the session opens waits for it up to
        `_GEO_START_WAIT_S`. A bad fix is refused with a reason in both. On an interpreter call with a default pair the
        place's country can change the pair's other language first (`_pair_from_place`). Never logs coordinates or the
        address."""
        seq = command_seq(command)
        try:
            fix = parse_geo_command(command)
        except ValueError:
            await link.send(geo_state_frame(False, seq, reason=GEO_REASON_BAD))
            return
        automatic = fix.source is GeoSource.CALL_START
        if automatic and (state.geo_start_done or not state.geo_start_offered):
            await link.send(geo_state_frame(False, seq, reason=GEO_REASON_RATE))
            return
        if automatic and state.session is None:
            try:
                await asyncio.wait_for(state.session_open.wait(), timeout=_GEO_START_WAIT_S)
            except asyncio.TimeoutError:
                logger.debug(f"[VoiceSession] geo_start: no provider session after {_GEO_START_WAIT_S}s")
        session = state.session
        if session is None:
            await link.send(geo_state_frame(False, seq, reason=GEO_REASON_NOT_READY))
            return
        now = (self._ask_clock or asyncio.get_running_loop().time)()
        if not automatic and state.geo_last_at is not None and now - state.geo_last_at < _GEO_MIN_INTERVAL_S:
            await link.send(geo_state_frame(False, seq, reason=GEO_REASON_RATE))
            return
        state.geo_last_at = now
        state.geo_start_done = state.geo_start_done or automatic
        place = GeoPlace.EMPTY
        if self._reverse_geocoder is not None:
            try:
                place = await self._reverse_geocoder.look_up(fix.latitude, fix.longitude)
            except Exception as exc:     # the port never raises; a broken adapter still never fails the share
                logger.warning(f"voice call {fingerprint(state.ticket)}: geo: geocoder raised {type(exc).__name__}")
        await self._pair_from_place(state, place.country_code)
        address = place.address
        mark = GeoMark(fix, address, place.landmarks, place.areas)
        await self._mid_call_note(session, state, render_call_note(mark))
        place_text = call_place_text(mark)
        if place_text is not None:
            if automatic:
                state.place_at_start = place_text
            else:
                state.place_last_shared = place_text
        logger.info(f"voice call {fingerprint(state.ticket)}: geo: note inserted, source {fix.source.value}, "
                    f"accuracy {accuracy_band(mark)}, "
                    f"address {'found' if address else 'none'}")
        await link.send(geo_state_frame(True, seq, address=address, accuracy=fix.accuracy_m))

    async def _handle_text_view(self, state: _CallState, command: dict) -> None:
        """One `text_view` frame (VOICE_CALL_LIVE_TEXT_RFC §4.13): whether the call's text is on the learner's screen. A
        change is kept with its place in the call, and Lelik is told by a note. A page says it again after every
        reconnect, so what is already known changes nothing. Before the first reply has been made the note waits for its
        end (`_consume_events`), so that it does not come between the opening and the greeting."""
        away = parse_text_view(command)
        if away is None:
            return
        if away != bool(state.text_away):
            state.text_marks.append(self._text_mark(state, away))
            logger.info(f"voice call {fingerprint(state.ticket)}: the call's text {'put away' if away else 'brought back'}")
        state.text_away = away
        if state.session is not None and state.buffer is not None and state.buffer.turns:
            await self._tell_text_view(state.session, state)

    async def _tell_text_view(self, session: RealtimeSessionPort, state: _CallState) -> None:
        """Tell Lelik where the text is, when he does not know it yet. Asks for no reply and cuts none."""
        away, told = state.text_away, state.text_away_told
        if away is None or away is told:
            return
        state.text_away_told = away      # before the await: the control task and the consume loop both come here
        if told is None:
            note = _TEXT_BUTTON_NOTE.format(state=_TEXT_PUT_AWAY if away else _TEXT_ON_SCREEN)
        else:
            note = _TEXT_AWAY_NOTE if away else _TEXT_BACK_NOTE
        await self._mid_call_note(session, state, note)

    @staticmethod
    def _text_mark(state: _CallState, away: bool) -> TextMark:
        """The change's place among the call's turns by what was heard: a reply is made long before it has been played,
        so the turn is the last one whose audio has begun, or the one after it when that audio is over. There the place is
        after the learner's words when they have been heard to say them, whether or not their text has come."""
        turns = len(state.buffer.turns) if state.buffer is not None else 0
        speaking = state.response_active and state.response_audible or not state.playback.caught_up
        played = state.playback.played_bytes
        heard = [turn for turn, start in state.reply_starts if start < played]
        ahead = [(turn, start) for turn, start in state.reply_starts if start >= played]
        if speaking and heard and not (ahead and ahead[0][1] == played):
            return TextMark(heard[-1], True, away)
        turn = ahead[0][0] if speaking and ahead else turns
        if state.words_turn != turn:
            return TextMark(turn, False, away)
        return TextMark(turn, False, away, Words.AFTER if state.words_ended else Words.WITHIN)

    @staticmethod
    def _words_begin(state: _CallState) -> None:
        """The learner starts to speak: their words belong to the turn after the one a reply is being made for. More words
        may join those of a turn not closed yet, so a change after its first ones is now between two parts of them."""
        turns = len(state.buffer.turns) if state.buffer is not None else 0
        state.words_turn, state.words_ended = turns + (1 if state.response_active else 0), False
        state.text_marks = [replace(mark, words=Words.WITHIN) if mark.words is Words.AFTER and mark.turn >= turns else mark
                            for mark in state.text_marks]

    async def _run_live_text(self, link: "CallControlLink", state: _CallState) -> None:
        """The live text task of a mode call: each beat sends the frames of the text whose audio has been played.
        Never ends on its own; the call's teardown cancels it. The consume loop never waits on the page's socket."""
        pacer = state.text
        if pacer is None:
            return
        while True:
            await asyncio.sleep(self._live_text_tick_s)
            state.text_outbox.extend(pacer.tick(state.playback.played_bytes))
            await self._send_text_outbox(link, state)

    @staticmethod
    async def _send_text_outbox(link: "CallControlLink", state: _CallState) -> None:
        while state.text_outbox:
            await link.send(state.text_outbox[0])  # never raises; a cancel here leaves the frame for the teardown flush
            state.text_outbox.pop(0)

    @staticmethod
    async def _finish_live_text(state: _CallState, link: "CallControlLink") -> None:
        """Teardown: cut at the played bytes, open a listening text nobody opened, send the final frames, log counts
        only (never text)."""
        pacer = state.text
        if pacer is None:
            return
        played = state.playback.played_bytes
        pacer.cut(played)
        pacer.open_text(call_over=True)
        state.text_outbox.extend(pacer.tick(played))
        await VoiceSessionService._send_text_outbox(link, state)
        stats = pacer.stats
        logger.info(f"voice call {fingerprint(state.ticket)}: live text: {stats['lines']} lines, "
                    f"{stats['phrases']} phrases ({stats['phrases_with_offset']} with offsets), "
                    f"{stats['released']} released, {stats['dropped']} dropped")

    @staticmethod
    def _ask_marked(state: _CallState, item_id: Optional[str]) -> bool:
        return state.ask is not None and state.ask.marked(item_id)

    async def _mark_ask(self, session: RealtimeSessionPort, state: _CallState, step: AskStep) -> None:
        # The language pair tool is on offer before the Ask note goes in (the latch has just left idle), whichever task
        # got there first: the lock holds the note until an offer in flight has been sent.
        await self._sync_pair_tool_offer(state)
        if step.insert_note:
            await self._mid_call_note(session, state, _ASK_NOTE)
            logger.info(f"voice call {fingerprint(state.ticket)}: ask: note inserted")
        elif step.insert_translate_note:
            # Once the caller set the pair, every translate note names it, so the direction never depends on guessing.
            note = state.language_pair.note() if state.language_pair is not None else _TRANSLATE_NOTE
            if state.pace_tool:
                # The note alone ("for translation only") would keep him from the tools for his own voice.
                note = f"{note.removesuffix(']')}{WISH_IN_TRANSLATION}]"
            await self._mid_call_note(session, state, note)
            # Every utterance of an interpreter call: DEBUG, not INFO.
            logger.debug(f"voice call {fingerprint(state.ticket)}: ask: translate note inserted")
        self._apply_ask(state, step)

    # ------------------------------------------------------------------ debug lines (`VoiceRelayCallOptions`)

    @staticmethod
    def _debug(state: _CallState, message: str) -> None:
        """One `voice debug` INFO line, only on a listed user's call; the only lines that may carry speech text."""
        if not state.debug:
            return
        elapsed_ms = round((asyncio.get_running_loop().time() - state.debug_t0) * 1000)
        logger.info(f"voice debug {fingerprint(state.ticket)}: +{elapsed_ms}ms {message}")

    @staticmethod
    def _note_kind(state: _CallState, text: str) -> str:
        if text == _ASK_NOTE:
            return "ask"
        if text.startswith(_TRANSLATE_NOTE.removesuffix("]")):
            return "translate"
        if state.language_pair is not None and text.startswith(state.language_pair.note().removesuffix("]")):
            return "pair"
        if text in (_PICKUP_NOTE, _WEB_PICKUP_NOTE):
            return "pickup"
        if state.persona_anchor is not None and text == state.persona_anchor:
            return "anchor"
        return "other"

    @classmethod
    async def _system_note(cls, session: RealtimeSessionPort, state: _CallState, text: str) -> None:
        """Every system note the relay inserts goes through here (the debug line names its kind, never its text)."""
        await session.submit_message("system", text)
        cls._debug(state, f"system note inserted: {cls._note_kind(state, text)}")

    @classmethod
    async def _mid_call_note(cls, session: RealtimeSessionPort, state: _CallState, text: str) -> None:
        """A system note inserted after the call has started.

        On a provider-owned call the provider starts the next reply itself and no per-turn anchor is placed, so a note
        would become the freshest system item before that reply; the persona anchor goes in right after it. On a
        relay-owned call every reply carries the anchor (`_start_response`), so the note goes in alone.
        """
        await cls._system_note(session, state, text)
        if state.turn_ownership is TurnOwnership.PROVIDER and state.persona_anchor is not None:
            await cls._system_note(session, state, state.persona_anchor)

    # ------------------------------------------------------------------ the interpreter's language pair

    @staticmethod
    def _pair_tool_wanted(state: _CallState) -> bool:
        """The tool is on offer while an Ask cycle is open: the latch is not idle, or an accepted call's follow-up reply
        has not finished yet."""
        return state.ask is not None and (state.ask.state is not AskState.IDLE or state.pair_followup_pending)

    async def _sync_pair_tool_offer(self, state: _CallState) -> None:
        """Offer or withdraw the language pair tool so the session matches `_pair_tool_wanted`. Cheap when nothing
        changes (no lock, no I/O); called after every place the latch or the follow-up can change."""
        if state.ask is None or state.pair_session is None or state.pair_unsupported:
            return
        if self._pair_tool_wanted(state) == state.pair_tool_offered:
            return
        async with state.pair_lock:
            wanted = self._pair_tool_wanted(state)
            if wanted == state.pair_tool_offered or state.pair_unsupported:
                return
            tools = [*state.pair_base_tools, language_pair_tool_declaration()] if wanted else list(state.pair_base_tools)
            if not await self._update_pair_session(state, tools=tools):
                return
            state.pair_tool_offered = wanted
            logger.debug(f"voice call {fingerprint(state.ticket)}: ask: language pair tool "
                         f"{'offered' if wanted else 'withdrawn'}")

    @staticmethod
    async def _update_pair_session(state: _CallState, instructions: Optional[str] = None,
                                   tools: Optional[List[dict]] = None) -> bool:
        """One mid-call session update for the pair; the caller holds `pair_lock`. False when the provider session
        cannot do it: logged, and the tool is never offered again on this call."""
        session = state.pair_session
        if session is None:
            return False
        try:
            await session.update_session(instructions=instructions, tools=tools)
            changed = []
            if instructions is not None:
                changed.append(f"instructions={len(instructions)} chars")
            if tools is not None:
                changed.append(f"tools=[{', '.join(str(tool.get('name')) for tool in tools)}]")
            VoiceSessionService._debug(state, f"session updated: {'; '.join(changed)}")
        except NotImplementedError:
            state.pair_unsupported = True
            logger.warning(f"voice call {fingerprint(state.ticket)}: ask: the provider session cannot be updated "
                           f"mid-call, no language pair tool on this call")
            return False
        return True

    @staticmethod
    def _open_default_pair(state: _CallState, languages: object) -> None:
        """The pair an interpreter call opens with, from the ticket's `INTERPRETER_LANGUAGES_FIELD`: the caller's
        language and, as the other one, the Cabinet target or English (no place is known yet). No field, or one with no
        usable language of the caller, opens with no pair, as before."""
        if not isinstance(languages, dict):
            return
        state.pair_default = languages
        state.language_pair = default_language_pair(_code_or_none(languages.get("mine")), None,
                                                     _code_or_none(languages.get("target")))
        if state.language_pair is not None:
            logger.info(f"voice call {fingerprint(state.ticket)}: language pair from settings "
                        f"({state.language_pair.caller}→caller, {state.language_pair.other}→other)")

    async def _pair_from_place(self, state: _CallState, country_code: Optional[str]) -> None:
        """A place the call learned (a `geo_start` or a mid-call `geo`) sets the other language of a default pair to the
        language of that country. Nothing changes when the call has no default, the caller set the pair through Lelik,
        the session cannot be updated, or the pair would stay the same. The pair changes only once the session took the
        new block; logs the pair codes only."""
        default = state.pair_default
        if default is None or state.pair_from_caller or state.pair_unsupported:
            return
        pair = default_language_pair(_code_or_none(default.get("mine")), country_language(country_code),
                                     _code_or_none(default.get("target")))
        if pair is None or pair == state.language_pair:
            return
        async with state.pair_lock:
            if state.pair_from_caller:
                return
            if not await self._update_pair_session(state, instructions=f"{state.pair_base_instructions}\n\n{pair.block()}"):
                return
            # The caller may have set a pair while the update was in flight: theirs stands, and its own update follows.
            if state.pair_from_caller:
                return
            state.language_pair = pair
        logger.info(f"voice call {fingerprint(state.ticket)}: geo: language pair from the place "
                    f"({pair.caller}→caller, {pair.other}→other)")

    async def _handle_language_pair(self, session: RealtimeSessionPort, state: _CallState, payload: dict) -> None:
        """A `set_language_pair` call of an interpreter call. Accepted only when its codes are two different ones of
        the closed set, one of the caller turns committed since the latest arm is the one the Ask note marked, and no
        call was accepted since that arm; decided here, never by the model. Every outcome gets its function_call_output
        and then a reply through the owed-reply path (no response.create while one is active)."""
        call_id = str(payload.get("call_id") or "")
        latch = state.ask
        pair = parse_language_pair(payload.get("arguments"))
        marked = latch is not None and any(latch.marked(item) for item in state.pair_items_since_arm)
        if not marked or state.pair_accepted_since_arm or pair is None:
            if not marked:
                reason, output = "not addressed to Lelik", PAIR_TOOL_REFUSED
            elif state.pair_accepted_since_arm:
                reason, output = "already set in this ask", PAIR_TOOL_ALREADY
            else:
                reason, output = "bad codes", PAIR_TOOL_BAD
            logger.info(f"voice call {fingerprint(state.ticket)}: ask: language pair refused ({reason})")
            self._debug(state, f"language pair refused ({reason}), arguments: {payload.get('arguments')}")
            await session.submit_tool_result(call_id, output)
            self._debug(state, f"tool output {call_id}: {output}")
            await self._reply_or_owe(session, state)
            return
        # Before any await: a place share running now must not replace the caller's pair.
        state.pair_from_caller = True
        state.language_pair = pair
        state.pair_accepted_since_arm = True
        state.pair_followup_pending = True
        state.pair_followup_started = False
        logger.info(f"voice call {fingerprint(state.ticket)}: ask: language pair set "
                    f"({pair.caller}→caller, {pair.other}→other)")
        self._debug(state, f"language pair set ({pair.caller}→caller, {pair.other}→other)")
        await session.submit_tool_result(call_id, pair.tool_ok())
        self._debug(state, f"tool output {call_id}: {pair.tool_ok()}")
        # The standing block too: a translate note placed on speech_started lands late when the speech starts in the
        # tail of Lelik's playback, and the instructions do not depend on that.
        async with state.pair_lock:
            await self._update_pair_session(state, instructions=f"{state.pair_base_instructions}\n\n{pair.block()}")
        await self._reply_or_owe(session, state)

    # ------------------------------------------------------------------ the manner that follows the talk

    def _follow_talk(self, session: RealtimeSessionPort, state: _CallState, config: dict,
                     segment: VoiceTurnSegment) -> None:
        """Add the finished turn to the talk and, when the caller spoke in it, ask for the next manner in the
        background: the event loop, and so the live audio, never waits for it. A newer turn replaces an unfinished ask."""
        manner = state.manner
        caller, reply = segment.request_text.strip(), segment.response_text.strip()
        if manner is None or not (caller or reply):
            return
        manner.turns.append(MannerTurn(caller, reply, manner.reply))
        if not caller:
            return
        if manner.task is not None:
            manner.task.cancel()
        manner.task = asyncio.ensure_future(self._change_manner(session, state, manner, config, list(manner.turns)))

    async def _change_manner(self, session: RealtimeSessionPort, state: _CallState, manner: _CallManner, config: dict,
                             turns: List[MannerTurn]) -> None:
        """Ask for the next manner; a changed one waits for its place among the changes of the session, instead of any
        that still waits. Any failure keeps the manner in force, with one warning; the call goes on."""
        try:
            chosen, texts = await self._control_plane.next_manner(
                state.ticket, config["user_id"], config["account_id"], turns, manner.current, manner.slots)
        except Exception as exc:
            logger.warning(f"voice call {fingerprint(state.ticket)}: manner not changed: {redact_exception(exc)}")
            return
        # A choice of the one that is out, and not answered yet, is on its way already.
        held = manner.asked.manner if manner.asked is not None and manner.deadline is not None else manner.held
        manner.waiting = (None if chosen == held else
                          _MannerChange(chosen, apply_manner(manner.base, manner.slots, texts)))
        await self._send_manner(session, state)

    async def _send_manner(self, session: RealtimeSessionPort, state: _CallState) -> None:
        """Send the waiting manner when nothing else is due: between replies, no change unanswered, no wish of the
        caller's waiting. Nobody asked for it, so no reply waits for it and Lelik is told nothing."""
        manner = state.manner
        if (manner is None or manner.waiting is None or manner.deadline is not None or state.response_active
                or state.voice_asked is not None or state.voice_wishes):
            return
        manner.asked, manner.waiting, manner.held = manner.waiting, None, None
        manner.deadline = asyncio.ensure_future(self._await_manner(session, state, manner))
        try:
            await session.update_session(instructions=manner.asked.instructions, answered=True)
        except Exception as exc:
            await self._manner_answered(session, state, manner, refused=redact_exception(exc))

    async def _await_manner(self, session: RealtimeSessionPort, state: _CallState, manner: _CallManner) -> None:
        await asyncio.sleep(_CHANGE_ANSWER_WAIT_S)
        manner.deadline = None
        logger.warning(f"voice call {fingerprint(state.ticket)}: manner not changed: the provider did not answer")
        try:
            await self._ask_next_change(session, state)
            await self._send_manner(session, state)
        except Exception as exc:
            logger.error(f"voice call {fingerprint(state.ticket)}: the change after the manner failed: "
                         f"{redact_exception(exc)}", exc_info=True)
            raise

    async def _manner_answered(self, session: RealtimeSessionPort, state: _CallState, manner: _CallManner,
                               refused: Optional[str] = None) -> None:
        """The provider's answer to the manner sent last, also a late one."""
        if manner.asked is None:
            return
        chosen, manner.asked = manner.asked.manner, None
        if manner.deadline is not None:
            manner.deadline.cancel()
            manner.deadline = None
        if refused is not None:
            logger.warning(f"voice call {fingerprint(state.ticket)}: manner not changed: {refused}")
        else:
            before, manner.current, manner.held = manner.current, chosen, chosen
            self._debug(state, f"manner changed: ({before.tone}; {before.role}) -> ({chosen.tone}; {chosen.role})")
        await self._ask_next_change(session, state)
        await self._send_manner(session, state)

    @staticmethod
    def _take_local_tools(config: dict, state: _CallState) -> dict:
        """Read the call's call-local tools into `state` and answer the config the call opens with
        (COACHING_PLATFORM_RFC §6.6): they are read from `CALL_LOCAL_TOOLS_FIELD`, and each the session's `tools` does
        not declare yet is declared from it; a config without the key has none (the older keys are no longer written
        since P8, nor read). An unreadable entry is logged and its tool is not answered in this call; nothing else
        changes."""
        new_shape = CALL_LOCAL_TOOLS_FIELD in config
        tools, problems = tools_from_config(config[CALL_LOCAL_TOOLS_FIELD]) if new_shape else ((), ())
        for problem in problems:
            logger.error(f"voice call {fingerprint(state.ticket)}: {problem}")
        for tool in tools:
            if isinstance(tool, ServeList):
                state.serve_lists[tool.name] = tool
                state.served[tool.name] = set()
            else:
                state.collects[tool.name] = tool
        if not new_shape:
            return config
        declared = list(config.get("tools", []))
        names = {d.get("name") for d in declared if isinstance(d, dict)}
        added = [dict(tool.declaration) for tool in tools if tool.name not in names]
        return {**config, "tools": [*declared, *added]} if added else config

    async def _take_note(self, session: RealtimeSessionPort, state: _CallState, tool: Collect, payload: dict) -> None:
        """A `collect` call (a tutor call's `lesson_note`): answered first with the tool's acknowledgement, with no
        response requested and nothing awaited before it; then the note is kept and queued for the page as a `note`
        line. An empty or malformed note is answered too and keeps nothing. The text is never logged."""
        call_id = payload.get("call_id")
        await session.submit_tool_result(call_id, tool.ack)
        note = collect_note(tool, payload.get("arguments"))
        if note is None:
            logger.info(f"voice call {fingerprint(state.ticket)}: {tool.name} {call_id} empty or malformed, answered")
            return
        state.notes.append(note)
        if state.text is not None:
            state.text.note(note)
        logger.info(f"voice call {fingerprint(state.ticket)}: {tool.name} {len(state.notes)} taken "
                    f"({len(note)} chars)")

    async def _close_listening_text(self, session: RealtimeSessionPort, state: _CallState, pacer: LiveTextPacer,
                                    payload: dict) -> bool:
        """A `close_listening_text` call: the text is closed before anything is awaited, then the call is answered. The
        reply that reads it is decided when this response ends (`response_done`), since the response may still read it
        itself. False when the call did not carry the words: it is refused and nothing is closed. The text is never
        logged."""
        call_id = payload.get("call_id")
        text = parse_listening_text(payload.get("arguments"))
        if not text:
            await session.submit_tool_result(call_id, TEXT_NOT_CLOSED)
            self._debug(state, f"tool output {call_id}: {TEXT_NOT_CLOSED}")
            logger.info(f"voice call {fingerprint(state.ticket)}: listening text not closed, no words given "
                        f"({call_id})")
            return False
        already_read = pacer.close_text(text)
        output = TEXT_CLOSED_LATE if already_read else TEXT_CLOSED
        await session.submit_tool_result(call_id, output)
        self._debug(state, f"tool output {call_id}: {output}")
        logger.info(f"voice call {fingerprint(state.ticket)}: listening text closed ({call_id}, {len(text)} chars"
                    f"{', after it was read' if already_read else ''})")
        return True

    async def _open_listening_text(self, session: RealtimeSessionPort, state: _CallState, pacer: LiveTextPacer,
                                   payload: dict) -> None:
        """An `open_listening_text` call: the text goes to the page at the next beat, or the call is refused while the
        caller has not spoken since they heard it. Answered with no reply of its own, like a note: it rides in the
        response that comments the answers, and a response that did nothing else owes a reply at its end."""
        call_id = payload.get("call_id")
        opened = pacer.open_text()
        output = TEXT_OPENED if opened else TEXT_NOT_OPENED
        await session.submit_tool_result(call_id, output)
        self._debug(state, f"tool output {call_id}: {output}")
        logger.info(f"voice call {fingerprint(state.ticket)}: listening text {'opened' if opened else 'not opened yet'} "
                    f"({call_id})")

    async def _mark_send_to_project(self, session: RealtimeSessionPort, state: _CallState, payload: dict) -> None:
        """A `send_call_to_project` call of a response the caller did not cut: answered at once with the OK text, the
        call marked (asking again marks nothing new), then a reply through the owed-reply path, since no provider speaks
        a tool result by itself (no response.create while one is active)."""
        call_id = payload.get("call_id")
        await session.submit_tool_result(call_id, SEND_CALL_TO_PROJECT_OK)
        self._debug(state, f"tool output {call_id}: {SEND_CALL_TO_PROJECT_OK}")
        again = state.send_to_project
        state.send_to_project = True
        logger.info(f"voice call {fingerprint(state.ticket)}: send to project {'asked again' if again else 'marked'} "
                    f"({call_id})")
        await self._reply_or_owe(session, state)

    async def _answer_list(self, session: RealtimeSessionPort, state: _CallState, tool: ServeList,
                           payload: dict) -> None:
        """A `serve_list` call (a lesson call's `learnt_phrases`) of a response the caller did not cut: answered at once
        from the list the call opened with (`call_local_tool.serve`), records nothing, then a reply through the
        owed-reply path. Only counts are logged, never an item."""
        call_id = payload.get("call_id")
        served = state.served.setdefault(tool.name, set())
        text, given = serve_list(tool, payload.get("arguments"), served)
        served.update(given)
        await session.submit_tool_result(call_id, text)
        self._debug(state, f"tool output {call_id}: {len(given)} {tool.name}")
        logger.info(f"voice call {fingerprint(state.ticket)}: {tool.name} answered with {len(given)} ({call_id})")
        await self._reply_or_owe(session, state)

    # ------------------------------------------------------------------ the speed of Lelik's voice, the pause before he answers

    @staticmethod
    def _take_pace(session: RealtimeSessionPort, named: object, state: _CallState) -> VoicePace:
        """Read what the ticket says of the call's pace (`PACE_CONFIG_FIELD`) into `state`; answers with the pace the
        call opens at. On a provider whose voice has one speed the call has no pace tool and reports none."""
        state.pace_tool = getattr(session, "takes_pace", False) is True
        if not state.pace_tool or not isinstance(named, dict):
            return VoicePace.NATURAL
        state.pace_remembered = named.get("remembered") is True
        state.pace_usual = pace_of(named.get("usual")) or VoicePace.NATURAL
        state.pace_started = state.pace = state.voice_pace = pace_of(named.get("start")) or VoicePace.NATURAL
        return state.pace_started

    async def _handle_voice_wish(self, session: RealtimeSessionPort, state: _CallState, payload: dict) -> None:
        """A `set_speaking_pace` or `set_waiting_pause` call: queued for the provider, and answered when the provider
        has answered (or did not in time), so Lelik never tells the caller of a change that was not made. Also when the caller cut the response
        that made the call: the wish stands. A call that cannot be read is answered at once."""
        call_id = str(payload.get("call_id") or "")
        of_pause = payload.get("name") == SET_WAITING_PAUSE
        wish = (parse_pause_wish if of_pause else parse_pace_wish)(payload.get("arguments"))
        if wish is None:
            logger.info(f"voice call {fingerprint(state.ticket)}: {payload.get('name')} refused (bad arguments)")
            bad = PAUSE_TOOL_BAD if of_pause else PACE_TOOL_BAD
            await self._answer_change(session, state, call_id,
                                      bad if state.ask is None else with_translation(bad, done=False))
            await self._reply_or_owe(session, state)
            return
        state.voice_wishes.append(_VoiceWish(call_id, wish, datetime.now(timezone.utc), state.reply_to_caller))
        await self._ask_next_change(session, state)

    async def _ask_next_change(self, session: RealtimeSessionPort, state: _CallState, answered: bool = False) -> None:
        """Send the next waiting wish to the provider, once no response is active (a provider may take a speed between
        replies only) and the change before it, a wish or a manner, is answered. One that would change nothing is answered here. When none is
        left and one was `answered`, Lelik goes on speaking: only then, since a reply would hold up the wishes behind it."""
        while state.voice_wishes and state.voice_asked is None and not self._manner_out(state):
            asked = state.voice_wishes[0]
            after: Union[VoicePace, WaitingPause]
            if isinstance(asked.wish, PauseWish):
                after = pause_step(state.pause, asked.wish)
                settled = (PaceOutcome.AT_LIMIT if after is state.pause else
                           PaceOutcome.NOW if state.turn_ownership is TurnOwnership.RELAY else None)
            else:
                after = pace_step(state.pace, asked.wish, state.pace_usual)
                settled = PaceOutcome.AT_LIMIT if after is state.pace and after is state.voice_pace else None
            if settled is not None:
                state.voice_wishes.pop(0)
                await self._settle_change(session, state, asked, after, settled)
                answered = True
                continue
            if state.response_active:
                return
            state.voice_wishes.pop(0)
            state.voice_asked = (asked, after)
            state.voice_deadline = asyncio.ensure_future(self._await_change(session, state))
            if isinstance(after, WaitingPause):
                await session.update_session(pause=after)
            else:
                await session.update_session(pace=after)
        if answered and not self._wish_out(state):
            await self._reply_or_owe(session, state)

    @staticmethod
    def _manner_out(state: _CallState) -> bool:
        return state.manner is not None and state.manner.deadline is not None

    @classmethod
    def _wish_out(cls, state: _CallState) -> bool:
        """A wish of the caller's is at the provider, or next in line behind a manner that is."""
        return state.voice_asked is not None or bool(state.voice_wishes) and cls._manner_out(state)

    async def _await_change(self, session: RealtimeSessionPort, state: _CallState) -> None:
        await asyncio.sleep(_CHANGE_ANSWER_WAIT_S)
        state.voice_deadline = None
        logger.warning(f"voice call {fingerprint(state.ticket)}: the provider did not answer the change of the voice")
        try:
            await self._change_answered(session, state, taken=False)
        except Exception as exc:
            logger.error(f"voice call {fingerprint(state.ticket)}: answering the change of the voice failed: "
                         f"{redact_exception(exc)}", exc_info=True)
            raise

    async def _change_answered(self, session: RealtimeSessionPort, state: _CallState, taken: bool) -> None:
        """The provider's answer to the change that is out (`taken` False: an error, or none in time)."""
        if state.voice_asked is None:
            return
        (asked, after), state.voice_asked = state.voice_asked, None
        if state.voice_deadline is not None:
            state.voice_deadline.cancel()
            state.voice_deadline = None
        outcome = (PaceOutcome.NOW if taken else PaceOutcome.NEXT_CALL
                   if state.pace_remembered and isinstance(after, VoicePace) else PaceOutcome.NOT_POSSIBLE)
        await self._settle_change(session, state, asked, after, outcome)
        await self._ask_next_change(session, state, answered=True)
        await self._send_manner(session, state)

    async def _settle_change(self, session: RealtimeSessionPort, state: _CallState, asked: _VoiceWish,
                             after: Union[VoicePace, WaitingPause], outcome: PaceOutcome) -> None:
        """Record what came of a wish and tell Lelik."""
        if isinstance(asked.wish, PauseWish):
            logger.info(f"voice call {fingerprint(state.ticket)}: waiting pause {state.pause.value} -> {after.value} "
                        f"({asked.wish.value}): {outcome.value}")
            if outcome is PaceOutcome.NOW:
                state.pause = WaitingPause(after)
            await self._answer_change(session, state, asked.call_id, pause_tool_answer(
                asked.wish, outcome, interpreting=state.ask is not None))
            return
        state.pace_changes.append(PaceChange(asked.at, asked.wish, state.pace, after, outcome, asked.by_caller))
        logger.info(f"voice call {fingerprint(state.ticket)}: pace {state.pace.value} -> {after.value} "
                    f"({asked.wish.value}): {outcome.value}")
        if outcome is PaceOutcome.NOW:
            state.voice_pace = after
        if outcome is not PaceOutcome.NOT_POSSIBLE:
            state.pace = after
        await self._answer_change(session, state, asked.call_id, pace_tool_answer(
            asked.wish, after, outcome, interpreting=state.ask is not None))

    async def _keep_pause(self, session: RealtimeSessionPort, state: _CallState, pause: WaitingPause) -> None:
        """A dropped line dialled again: the wait the caller had asked for, set beside the opening and not in it."""
        if state.turn_ownership is TurnOwnership.RELAY:
            state.pause = pause
        else:
            await session.update_session(pause=pause)       # `pause_changed` makes it known

    @staticmethod
    def _drop_held_reply(state: _CallState) -> None:
        if state.pause_reply is not None:
            state.pause_reply.cancel()
            state.pause_reply = None

    async def _reply_after_pause(self, session: RealtimeSessionPort, state: _CallState) -> None:
        """Relay-owned turns with a longer pause: the caller keeps the floor for the added time, so nothing else starts a
        reply meanwhile; their speaking on cancels this, and what they said so far is answered with the rest."""
        await asyncio.sleep(added_s(state.pause))
        state.pause_reply = None
        state.caller_speaking = False
        try:
            await self._reply_to_turn(session, state, "turn")
        except Exception as exc:
            logger.error(f"voice call {fingerprint(state.ticket)}: the reply after the pause failed: "
                         f"{redact_exception(exc)}", exc_info=True)
            raise

    async def _answer_change(self, session: RealtimeSessionPort, state: _CallState, call_id: str, output: str) -> None:
        await session.submit_tool_result(call_id, output)
        self._debug(state, f"tool output {call_id}: {output}")

    @staticmethod
    def _apply_ask(state: _CallState, step: AskStep) -> None:
        """Record a step's report for the page: the state a reconnecting page gets in `welcome`, and an `ask_state`
        frame for the control task to send. Synchronous: the consume loop never waits on the page's socket."""
        report = step.report
        if state.debug and state.ask is not None and state.ask.state.value != state.debug_latch:
            reason_text = f", reason={report.reason.value}" if report is not None and report.reason is not None else ""
            VoiceSessionService._debug(state, f"latch {state.debug_latch} -> {state.ask.state.value}{reason_text}")
            state.debug_latch = state.ask.state.value
        if report is None or state.ask_link is None:
            return
        state.ask_link.set_state(ask=report.state)
        reason = report.reason.value if report.reason is not None else None
        state.ask_outbox.append(ask_state_frame(report.state, seq=report.seq, reason=reason))
        if report.reason is AskReason.CANCELLED:
            logger.info(f"voice call {fingerprint(state.ticket)}: ask: cancelled")
        elif report.reason is not None:
            logger.info(f"voice call {fingerprint(state.ticket)}: ask: released ({reason})")

    @staticmethod
    async def _flush_ask(link: "CallControlLink", state: _CallState) -> None:
        frames, state.ask_outbox = state.ask_outbox, []
        for frame in frames:
            await link.send(frame)  # never raises; a frame lost with the socket is re-synced by the next `welcome`

    async def _consume_events(
        self,
        ticket: str,
        config: dict,
        session: RealtimeSessionPort,
        buffer: VoiceCallBuffer,
        send_outbound_audio: Callable[[AudioFrame], Awaitable[None]],
        clear_outbound_audio: Callable[[], Awaitable[None]],
        state: _CallState,
        *,
        secrets: Sequence[str] = (),
    ) -> None:
        turn_start: Optional[datetime] = None
        pending_request_text = ""
        pending_response_text = ""
        tool_called = False  # Per response: this or a barge-in explains an empty transcript.
        # Per response: it carried a lesson note or opened a listening text. Either is answered with no response of its
        # own, so a response that carried one and nothing else (no speech, no other tool call, not cut by the caller)
        # owes a reply.
        noted = False
        # Per response: it closed a listening text, which has to be read; its last closing call was refused; it opened
        # one or asked to.
        text_closed = close_refused = text_opened = False
        async for event in session.receive_events():
            if event.type == "response_created":
                self._debug(state, f"response_created (active={state.response_active}, reason={state.response_reason})")
                if not state.response_active:
                    # Only a provider that owns turns starts a reply the relay did not claim.
                    state.response_reason = "provider"
                    state.response_audible = False
                    state.response_started_at = asyncio.get_running_loop().time()
                    if state.reply_owed_since is not None and not state.remote_tools_pending:
                        # Its own reply (to the caller's turn) has the result in context: nothing left to trigger.
                        logger.info(f"voice call {fingerprint(ticket)}: reply started by the provider after tool "
                                    f"result (waited {self._owed_for(state):.1f}s)")
                        state.reply_after_tool_since = state.reply_owed_since
                        state.reply_owed_since = None
                turn_start = datetime.now(timezone.utc)
                state.reply_to_caller = state.caller_turns > state.caller_turns_replied
                state.caller_turns_replied = state.caller_turns
                state.response_active = True
                state.response_cancelled = False
                state.reply_cut = False
                if state.manner is not None:
                    state.manner.reply = state.manner.current
                tool_called = False
                noted = False
                text_closed = close_refused = text_opened = False
                if state.pair_followup_pending:
                    # The first response after an accepted pair call is its follow-up: its response_done ends the cycle.
                    state.pair_followup_started = True
                if state.ask is not None:
                    self._apply_ask(state, state.ask.response_created())
                if state.text is not None:
                    state.text.reply_started(
                        ask=state.ask is not None and state.ask.state is AskState.AWAITING_REPLY,
                        stretched=state.voice_pace is not VoicePace.NATURAL)
            elif event.type == "speech_started":
                state.active_at = self._now()  # anyone on the line: the caller, or another person in the room
                self._words_begin(state)
                self._debug(state, f"speech_started {event.payload.get('item_id')}")
                if state.ask is not None:
                    # First, before anything else is sent: a note created now lands right before the caller's turn
                    # (xAI probe, RFC §5.2), which is committed a second or more later.
                    await self._mark_ask(session, state, state.ask.speech_started(event.payload.get("item_id")))
                state.caller_turns += 1
                state.caller_speaking = True
                self._drop_held_reply(state)      # they were not done
                state.silence_prompted = False
                # The caller started talking over Lelik (RFC §4.7; mechanism validated in
                # scripts/voice/test_mulaw_relay_poc.py:154-170). Barge-in is ours alone -
                # the provider's auto-interrupt is off (OpenAIRealtimeAdapter._TURN_DETECTION).
                # "Talking" means audible, not generating: the provider finishes a reply
                # seconds before Twilio finishes playing it, so gating on response_active
                # alone let the whole tail play over the caller (first live call, 2026-09-22).
                state.speech_dismissed = False
                state.speech_in_greeting_guard = False
                if state.response_active or not state.playback.caught_up:
                    self._debug(state, f"barge-in: speech over Lelik (response_active={state.response_active}, "
                                       f"played={state.playback.played_bytes} B, sent={state.playback.sent_bytes} B)")
                    if self._in_greeting_guard(state):
                        state.speech_in_greeting_guard = True
                    elif state.turn_ownership is TurnOwnership.PROVIDER:
                        # The provider stops its own reply; what it already sent is still queued here.
                        self._cut_reply(state)  # before the clear: it counts the queue as played
                        await clear_outbound_audio()
                        logger.info(f"voice call {fingerprint(ticket)}: caller spoke over the reply, queued audio dropped")
                    elif self._barge_in_min_speech_s > 0:
                        # A line blip or an "uh-huh" also starts speech; only sustained speech
                        # interrupts (live, 2026-09-25: replies cut by 400 ms noises).
                        if state.pending_barge_in is None:
                            state.pending_barge_in = asyncio.ensure_future(
                                self._confirm_barge_in(session, state, clear_outbound_audio))
                    else:
                        await self._barge_in(session, state, clear_outbound_audio)
                elif self._cue_tail_queued(state):
                    await clear_outbound_audio()
                state.cue_tail_until = 0.0
            elif event.type == "speech_stopped":
                self._debug(state, f"speech_stopped {event.payload.get('item_id')}")
                if state.ask is not None:
                    self._apply_ask(state, state.ask.speech_stopped(event.payload.get("item_id")))
                if state.text is not None:
                    item = event.payload.get("item_id")
                    state.text.caller_turn(item, ask=self._ask_marked(state, item))
                state.caller_speaking = False
                state.words_ended = True
                if state.speech_in_greeting_guard:
                    state.speech_in_greeting_guard = False
                    state.speech_dismissed = True
                    logger.info(f"voice call {fingerprint(ticket)}: speech during the greeting's first seconds, not an interruption")
                elif state.pending_barge_in is not None and not state.pending_barge_in.done():
                    state.pending_barge_in.cancel()
                    state.pending_barge_in = None
                    state.speech_dismissed = True
                    logger.info(f"voice call {fingerprint(ticket)}: speech too short to interrupt, Lelik keeps talking")
            elif event.type == "resume_handle":
                # Kept for the end-of-call report, never logged (VOICE_CALL_CONTROL_CHANNEL_RFC §9).
                state.resume_handle = event.payload["handle"]
            elif event.type == "turn_committed":
                self._debug(state, f"turn_committed {event.payload.get('item_id')}")
                if state.ask is not None and state.ask.state is not AskState.IDLE and event.payload.get("item_id"):
                    # The language pair gate: a caller turn committed since the latest arm.
                    state.pair_items_since_arm.append(event.payload["item_id"])
                if state.text is not None and event.payload.get("item_id") is not None:
                    # Fallback only: the line was allocated at speech_stopped, so this is a no-op then.
                    item = event.payload["item_id"]
                    state.text.caller_turn(item, ask=self._ask_marked(state, item))
                if state.turn_ownership is TurnOwnership.PROVIDER:
                    # The provider is already replying (it starts before the commit arrives).
                    state.speech_dismissed = False
                elif state.speech_dismissed:
                    # Lelik is still mid-reply; the words stay in the conversation for his next turn.
                    state.speech_dismissed = False
                    logger.info(f"voice call {fingerprint(ticket)}: short turn over Lelik not answered")
                elif state.pause is not WaitingPause.USUAL:
                    self._drop_held_reply(state)
                    state.caller_speaking = True
                    state.pause_reply = asyncio.ensure_future(self._reply_after_pause(session, state))
                else:
                    await self._reply_to_turn(session, state, "turn")
                # A result that landed while the caller spoke is replied to after their turn, when nothing took it up.
                await self._reply_if_owed(session, state)
            elif event.type == "audio_delta":
                state.active_at = self._now()
                if not state.response_audible:
                    state.response_audible = True
                    state.reply_starts.append((len(buffer.turns), state.playback.sent_bytes))
                    if state.response_reason == "pickup":
                        state.greeting_audible_at = asyncio.get_running_loop().time()
                    elapsed_ms =round((asyncio.get_running_loop().time() - state.response_started_at) * 1000)
                    logger.info(f"voice call {fingerprint(ticket)}: first audio after {elapsed_ms} ms ({state.response_reason})")
                    self._debug(state, f"first audio {event.payload.get('item_id')} after {elapsed_ms} ms")
                    if state.reply_after_tool_since is not None:
                        after_tool_s = asyncio.get_running_loop().time() - state.reply_after_tool_since
                        logger.info(f"voice call {fingerprint(ticket)}: first audio after tool result: {after_tool_s:.1f}s")
                        state.reply_after_tool_since = None
                    if self._cue_tail_queued(state):
                        # Only cue audio can be queued here (the cue plays only once playback caught up).
                        await clear_outbound_audio()
                    state.cue_tail_until = 0.0
                item_id = event.payload.get("item_id")
                if item_id != state.item_id:
                    state.item_id = item_id
                    state.item_start_bytes = state.playback.sent_bytes
                    if state.text is not None:
                        state.text.reply_audio(item_id, state.item_start_bytes)
                if state.ask is not None:
                    self._apply_ask(state, state.ask.reply_audio())
                    await self._sync_pair_tool_offer(state)
                await send_outbound_audio(event.payload["frame"])
            elif event.type == "tool_call" and event.payload.get("name") in state.collects:
                # First, before the cancelled-response check and any delegation: a note is answered at once, even in a
                # response the caller cut (the function_call item needs its output), and never leaves the relay.
                noted = True
                await self._take_note(session, state, state.collects[event.payload["name"]], event.payload)
            elif (event.type == "tool_call" and state.listening_tools and state.text is not None
                  and event.payload.get("name") in LISTENING_TOOLS):
                # Before the cancelled-response check: a text closed in a response the caller cut stays closed for the
                # reply that comes next.
                if event.payload["name"] == CLOSE_LISTENING_TEXT:
                    tool_called = True
                    close_refused = not await self._close_listening_text(session, state, state.text, event.payload)
                    text_closed = text_closed or not close_refused
                else:
                    text_opened = True
                    await self._open_listening_text(session, state, state.text, event.payload)
            elif event.type == "tool_call":
                # Also for a language pair call: the response made a tool call, which explains an empty transcript.
                tool_called = True
                self._debug(state, f"tool call {event.payload.get('call_id')} {event.payload.get('name')}: "
                                   f"{event.payload.get('arguments')}")
                if (state.pace_tool and event.payload.get("name") == SET_SPEAKING_PACE
                        or state.pause_tool and event.payload.get("name") == SET_WAITING_PAUSE):
                    # Before the cancelled-response check: a wish the caller spoke over is still a wish.
                    await self._handle_voice_wish(session, state, event.payload)
                elif state.response_cancelled:
                    call_id = event.payload.get("call_id")
                    logger.info(f"voice call {fingerprint(ticket)}: delegation {call_id} skipped (response cancelled)")
                    await session.submit_tool_result(call_id, _CANCELLED_TOOL_CALL)
                    self._debug(state, f"tool output {call_id}: {_CANCELLED_TOOL_CALL}")
                elif event.payload.get("name") == SEND_CALL_TO_PROJECT:
                    # Call-local: answered at once and marked, never delegated; sent with the call's end report.
                    await self._mark_send_to_project(session, state, event.payload)
                elif event.payload.get("name") in state.serve_lists:
                    # Call-local: answered at once from the list the call opened with, never delegated.
                    await self._answer_list(session, state, state.serve_lists[event.payload["name"]], event.payload)
                elif state.ask is not None and event.payload.get("name") == SET_LANGUAGE_PAIR:
                    # Interpreter calls only: call-local state, never a delegation.
                    await self._handle_language_pair(session, state, event.payload)
                else:
                    self._start_delegation(ticket, config, session, state, buffer, event.payload, pending_request_text)
            elif event.type == "user_transcript":
                pending_request_text += event.payload["text"]
                self._debug(state, f"caller said ({event.payload.get('item_id')}): {event.payload['text']}")
                if state.text is not None:
                    item = event.payload.get("item_id")
                    state.text.caller_text(item, event.payload["text"], ask=self._ask_marked(state, item))
            elif event.type == "model_transcript_delta":
                if state.text is not None:
                    state.text.reply_delta(event.payload.get("item_id"), event.payload.get("text", ""),
                                           event.payload.get("audio_offset_ms"), state.playback.sent_bytes)
            elif event.type == "model_transcript":
                pending_response_text += event.payload["text"]
                self._debug(state, f"Lelik said: {event.payload['text']}")
            elif event.type == "response_done":
                status = event.payload.get("status")
                self._debug(state, "response_done" + (f" (status={status})" if status is not None else "")
                            + (" (cancelled)" if state.response_cancelled else ""))
                state.response_active = False
                if state.pair_followup_pending and state.pair_followup_started:
                    # The confirmation of an accepted pair has been given: the Ask cycle is over unless the latch holds.
                    state.pair_followup_pending = False
                    state.pair_followup_started = False
                if state.ask is not None:
                    self._apply_ask(state, state.ask.response_done())
                    await self._sync_pair_tool_offer(state)
                if state.text is not None:
                    state.text.reply_done(state.playback.sent_bytes)
                usage = event.payload.get("usage", {})
                if usage:
                    # The provider labels its own usage - VoiceSessionService is
                    # provider-agnostic (RealtimeSessionPort), so it must not
                    # hardcode a specific model string (REQ-ARCH-01 layer rule:
                    # provider-specific model ids live in adapters/, not services/).
                    buffer.add_usage(event.payload.get("model", _UNKNOWN_MODEL_LABEL), **usage)
                segment = VoiceTurnSegment(
                    request_text=pending_request_text,
                    response_text=pending_response_text,
                    started_at=turn_start or datetime.now(timezone.utc),
                    ended_at=datetime.now(timezone.utc),
                )
                if state.reply_cut:
                    # Cut while active (`_cut_reply`): the turn keeps what was shown up to the cut, not what the
                    # provider generated past it ("" when nothing was heard).
                    shown = state.text.reply_shown(state.reply_cut_item) if state.text is not None else None
                    if shown is not None:
                        segment.response_text = shown
                    segment.finish_reason = FINISH_INTERRUPTED
                buffer.add_turn(segment)
                self._follow_talk(session, state, config, segment)
                if state.response_audible and not state.reply_cut:
                    # Its audio may still be playing: a cut from here on rewrites this turn.
                    state.last_reply, state.last_reply_item = segment, state.item_id
                elif state.reply_cut:
                    state.last_reply = None
                if not (pending_response_text or tool_called or noted or text_opened or state.response_cancelled):
                    logger.info(f"voice call {fingerprint(ticket)}: response done with an empty transcript")
                if noted and not (pending_response_text or state.response_audible or tool_called
                                  or state.response_cancelled):
                    # The response only wrote a note: without a reply the caller would sit in silence. Owed here, before
                    # the queued answers and the remote calls below, so whichever reply starts first carries it and no
                    # second one follows (`_reply_if_owed` below starts it when nothing else did).
                    logger.info(f"voice call {fingerprint(ticket)}: response wrote a lesson note and said nothing, "
                                f"reply owed")
                    self._owe_reply(state)
                if (text_opened and state.opening_replied_turn != state.caller_turns and not (
                        pending_response_text or state.response_audible or tool_called or state.reply_cut)):
                    # It only opened a text, however many times: the same silence.
                    state.opening_replied_turn = state.caller_turns
                    self._owe_reply(state)
                if close_refused and state.refusal_replied_turn != state.caller_turns and not state.reply_cut:
                    # Also after an introduction: he waits for the answer before he reads.
                    state.refusal_replied_turn = state.caller_turns
                    self._owe_reply(state)
                if (text_closed and state.text is not None and not state.reply_cut
                        and state.text.reading_owes_reply()):
                    # The text is still to be read, or was the last thing said and its questions are to come: no
                    # provider goes on after a tool call by itself. A response the caller cut (`reply_cut`, whoever owns
                    # the turns) gets its reply from the caller's own turn.
                    self._owe_reply(state)
                noted = False
                text_closed = close_refused = text_opened = False
                pending_request_text = ""
                pending_response_text = ""
                # No dispatch filler after a delegating turn (removed 2026-09-29, RFC §4.15): the
                # turn's own acknowledgement ("checking") already tells the caller, and the extra
                # reply voiced a second "it's on its way". A long wait still gets the watchdog's
                # _WAITING_NOTE after _silence_timeout_s.
                # Remote calls first: when their results are in, the queued answers' reply speaks them too.
                self._note_remote_tools(session, state, event.payload.get("remote_tools"))
                # Before any reply below starts: this is the gap in which the voice may change.
                await self._ask_next_change(session, state)
                await self._flush_answers(session, state)
                await self._reply_if_owed(session, state)
                # After them: a reply that is due does not wait for a manner.
                await self._send_manner(session, state)
                await self._tell_text_view(session, state)
            elif event.type == "instructions_changed":
                if state.manner is not None:
                    await self._manner_answered(session, state, state.manner)
            elif event.type == "instructions_refused":
                if state.manner is not None:
                    await self._manner_answered(session, state, state.manner, refused=redact_for_log(
                        event.payload.get("message"), secrets=secrets))
            elif event.type in ("pace_changed", "pause_changed"):
                changed = event.payload["pause" if event.type == "pause_changed" else "pace"]
                if state.voice_asked is not None and state.voice_asked[1] is changed:
                    await self._change_answered(session, state, taken=True)
                else:
                    # Nobody waits for it: a resumed call's pause, or an answer after the deadline (Lelik has said
                    # otherwise, but it did change).
                    logger.info(f"voice call {fingerprint(ticket)}: {event.type} to {changed.value} outside a wish")
                    if isinstance(changed, WaitingPause):
                        state.pause = changed
                    else:
                        state.pace = state.voice_pace = changed
            elif event.type in ("pace_refused", "pause_refused"):
                # One refused setting never ends the call.
                logger.error(f"voice call {fingerprint(ticket)}: the provider answered with {event.type}: "
                             f"{redact_for_log(event.payload.get('message'), secrets=secrets)}")
                if state.voice_asked is not None and (
                        isinstance(state.voice_asked[1], WaitingPause) is (event.type == "pause_refused")):
                    await self._change_answered(session, state, taken=False)
            elif event.type == "remote_tool_done":
                await self._remote_tool_done(session, state, event.payload)
            elif event.type == "remote_tools_failed":
                # The provider could not list one server's tools (a refused token among others): the call goes on
                # without them. The label only, and the provider's text with any URL or token stripped (§5.4).
                logger.warning(f"voice call {fingerprint(ticket)}: remote tool server {event.payload.get('label')} "
                               f"unavailable, the call goes on without it: "
                               f"{redact_for_log(event.payload.get('reason', ''), secrets=secrets)}")
            elif event.type == "error":
                # The provider may echo the session payload: redacted again here, whatever the adapter did.
                message = redact_for_log(event.payload.get("message"), secrets=secrets)
                logger.error(f"voice call {fingerprint(ticket)}: provider error {message}")
                await self._alert_sink.post(f"Voice call {fingerprint(ticket)} provider error: {message}")
                return

    @staticmethod
    def _cut_reply(state: _CallState) -> None:
        """The caller cut Lelik (every barge-in, relay- or provider-owned; called BEFORE the outbound audio is cleared):
        the live text keeps what was played, and the call's record follows it, since a turn's recorded reply is what the
        caller was shown. A response still active is recorded as cut at its response_done; otherwise the last recorded
        turn that played audio is rewritten now, once."""
        if state.text is not None:
            state.text.cut(state.playback.played_bytes)
        if state.response_active:
            state.reply_cut = True
            # Its own item only once its audio began: before that `item_id` may still name the previous reply's.
            state.reply_cut_item = state.item_id if state.response_audible else None
            return
        if state.last_reply is not None and state.buffer is not None:
            shown = state.text.reply_shown(state.last_reply_item) if state.text is not None else None
            state.buffer.cut_reply(state.last_reply, shown)
            state.last_reply = None

    async def _barge_in(
        self, session: RealtimeSessionPort, state: _CallState,
        clear_outbound_audio: Callable[[], Awaitable[None]],
    ) -> bool:
        """Returns whether an in-flight response was cancelled."""
        # Order matters. Read what was heard BEFORE clearing: Twilio echoes the marks of
        # dropped audio after a clear, which would count unheard audio as played. Then
        # drain both buffers - Twilio's queued playback and the provider's generation -
        # and cut the item to the heard part, so the model resumes from where it was
        # actually interrupted instead of believing it finished the reply.
        heard_ms = state.playback.played_ms_since(state.item_start_bytes)
        self._cut_reply(state)  # same read, before the clear
        cancelled = state.response_active
        await clear_outbound_audio()
        # Guarded: response.cancel with nothing in flight is a provider error that would
        # end the call - a reply already fully generated is only still PLAYING.
        if state.response_active:
            await session.cancel_response()
            state.response_active = False
        if state.item_id:
            await session.truncate(state.item_id, heard_ms)
            # Truncated once; a second speech_started must not cut the same item again.
            state.item_id = None
        logger.info(f"voice call {fingerprint(state.ticket)}: barge-in, heard {heard_ms} ms, cancelled={cancelled}")
        state.response_cancelled = state.response_cancelled or cancelled
        return cancelled

    async def _confirm_barge_in(
        self, session: RealtimeSessionPort, state: _CallState,
        clear_outbound_audio: Callable[[], Awaitable[None]],
    ) -> None:
        await asyncio.sleep(self._barge_in_min_speech_s)
        state.pending_barge_in = None
        # Re-checked: Lelik may have finished (or the caller stopped) while we waited.
        if state.caller_speaking and (state.response_active or not state.playback.caught_up):
            try:
                await self._barge_in(session, state, clear_outbound_audio)
            except Exception as exc:
                logger.error(f"voice call {fingerprint(state.ticket)}: barge-in failed: {redact_exception(exc)}",
                             exc_info=True)
                raise

    async def _reply_to_turn(self, session: RealtimeSessionPort, state: _CallState, reason: str) -> None:
        # The provider does not reply on its own (create_response off), so every reply
        # starts here, with the persona anchor placed right after the caller's turn -
        # the realtime twin of the text path's per-turn persona anchor. Anchors are left
        # in the conversation rather than deleted: a delete of a missing item is a
        # provider error, and any provider error ends the call.
        # Provider-owned calls (the pickup and a late tool result reach here too) hold their anchor at the start and
        # after mid-call notes instead, so no per-reply anchor goes in there.
        anchor = state.persona_anchor if state.turn_ownership is TurnOwnership.RELAY else None
        await self._start_response(session, state, anchor, reason)

    async def _start_response(
        self, session: RealtimeSessionPort, state: _CallState, note: Optional[str], reason: str,
    ) -> None:
        # The only place a response starts. response.create while a response is active is a
        # call-ending error, so the slot is claimed before the first await: a concurrent
        # starter (watchdog, a second answer) sees it taken instead of racing past the guard.
        if state.response_active:
            logger.warning(f"voice call {fingerprint(state.ticket)}: a response is already active, not starting another ({reason})")
            return
        state.response_active = True
        if state.reply_owed_since is not None:
            # Any reply the relay starts carries the results already in context.
            state.reply_after_tool_since = state.reply_owed_since
            state.reply_owed_since = None
        state.response_reason = reason
        state.response_audible = False
        state.response_started_at = asyncio.get_running_loop().time()
        logger.info(f"voice call {fingerprint(state.ticket)}: starting response ({reason})")
        if note:
            await self._system_note(session, state, note)
        await session.request_response()

    async def _watch_silence(self, session: RealtimeSessionPort, state: _CallState) -> None:
        # The provider only speaks when a turn ends, so it cannot notice a caller who
        # has gone quiet (and its idle_timeout_ms is server_vad-only). Silence counts
        # from the moment Lelik's audio has finished PLAYING, not finished generating.
        # One prompt per silence, re-armed by the caller speaking; while a delegation is
        # pending every note re-arms it, so Lelik keeps the caller company until the answer.
        loop = asyncio.get_running_loop()
        quiet_since = loop.time()
        waiting_gap = self._next_waiting_gap()
        while True:
            await asyncio.sleep(_WATCHDOG_TICK_S)
            now = loop.time()
            busy = state.response_active or state.answers_in_flight or state.caller_speaking
            if busy or not state.playback.caught_up:
                quiet_since = now
                continue
            if (self._hangup_after_silence_s is not None and state.silence_prompted and not state.delegations
                    and now - quiet_since >= self._hangup_after_silence_s):
                # The one "still there?" went unanswered: a voicemail box or a phone put down.
                logger.info(f"voice call {fingerprint(state.ticket)}: hanging up after {round(now - quiet_since)} s of silence")
                return
            limit = waiting_gap if state.delegations else self._silence_timeout_s
            if (state.silence_prompted and not state.delegations) or now - quiet_since < limit:
                continue
            state.silence_prompted = True
            quiet_since = now
            if state.delegations:
                waiting_gap = self._next_waiting_gap()
                await self._start_response(session, state, _WAITING_NOTE, "waiting")
            else:
                note = _SILENCE_NOTE.format(seconds=round(self._silence_timeout_s))
                await self._start_response(session, state, note, "silence")

    def _now(self) -> float:
        """The service clock (`ask_clock`; the event loop's time when None)."""
        return (self._ask_clock or asyncio.get_running_loop().time)()

    async def _watch_idle(self, state: _CallState) -> None:
        """Returns, and so ends the call, once nobody has started speaking and no reply audio has come for
        _IDLE_HANGUP_S. Counted from the watch's start, and from each activity the event loop stamps on the state."""
        state.active_at = self._now()
        while True:
            await asyncio.sleep(self._ask_tick_s)
            idle_s = self._now() - state.active_at
            if idle_s >= _IDLE_HANGUP_S:
                logger.info(f"voice call {fingerprint(state.ticket)}: hanging up, reason=idle "
                            f"(no speech or reply audio for {round(idle_s)} s)")
                return

    @staticmethod
    def _cue_tail_queued(state: _CallState) -> bool:
        return asyncio.get_running_loop().time() < state.cue_tail_until

    @staticmethod
    def _cue_wanted(state: _CallState) -> bool:
        """Something is owed and nothing is audible: Lelik is thinking, or a delegation is out."""
        if state.caller_speaking or not state.playback.caught_up:
            return False
        speaking = state.response_active and state.response_audible
        thinking = state.response_active and not state.response_audible and state.response_reason in _CUE_REASONS
        waiting = bool(state.delegations or state.answers_in_flight) and not speaking
        return thinking or waiting

    async def _play_cue(self, state: _CallState, send_cue_audio: Callable[[AudioFrame], Awaitable[None]]) -> None:
        loop = asyncio.get_running_loop()
        clip = self._thinking_cue
        # Long enough that any 20 ms window starting inside the clip is one contiguous slice.
        looped = clip * (_CUE_FRAME_BYTES // len(clip) + 2)
        wanted_since: Optional[float] = None
        started_at: Optional[float] = None
        sent = position = 0
        while True:
            await asyncio.sleep(_CUE_TICK_S)
            now = loop.time()
            if not self._cue_wanted(state):
                if started_at is not None:
                    logger.info(f"voice call {fingerprint(state.ticket)}: cue stopped after {round((now - started_at) * 1000)} ms")
                wanted_since = started_at = None
                continue
            if wanted_since is None:
                wanted_since = now
            if now - wanted_since < self._cue_grace_s:
                continue
            if started_at is None:
                # Each pause starts the clip from its first sound, not mid-silence.
                started_at, sent, position = now, 0, 0
                kind = "thinking" if state.response_active else "waiting"
                logger.info(f"voice call {fingerprint(state.ticket)}: cue started ({kind})")
            while sent < (now - started_at) * _MULAW_BYTES_PER_S + _CUE_LEAD_BYTES and self._cue_wanted(state):
                chunk = looped[position:position + _CUE_FRAME_BYTES]
                await send_cue_audio(AudioFrame(
                    encoding="audio/pcmu", sample_rate_hz=8000,
                    payload=base64.b64encode(chunk).decode(), track="outbound",
                ))
                sent += _CUE_FRAME_BYTES
                position = (position + _CUE_FRAME_BYTES) % len(clip)
                state.cue_tail_until = started_at + sent / _MULAW_BYTES_PER_S

    async def _forward_inbound(self, session: RealtimeSessionPort, inbound_audio: AsyncIterator[AudioFrame],
                               state: _CallState) -> None:
        """Forward the caller's audio to the provider once the gate is open. Until the greeting is requested the stream
        is still consumed (the call's end shows as this task finishing, the transport must not back up) but its frames
        are dropped, never buffered: flushed audio would land during the greeting and could interrupt it."""
        async for frame in inbound_audio:
            if state.inbound_open:
                await session.send_audio(frame)
            else:
                state.inbound_dropped += 1

    def _open_inbound(self, ticket: str, state: _CallState) -> None:
        state.inbound_open = True
        held_ms = (asyncio.get_running_loop().time() - state.inbound_started_at) * 1000
        logger.info(f"voice call {fingerprint(ticket)}: caller audio forwarded from the greeting on "
                    f"({held_ms:.0f} ms held, {state.inbound_dropped} frames dropped)")

    def _start_delegation(
        self, ticket: str, config: dict, session: RealtimeSessionPort, state: _CallState,
        buffer: VoiceCallBuffer, payload: dict, pending_request_text: str,
    ) -> None:
        try:
            arguments = json.loads(payload.get("arguments") or "{}")
        except ValueError:
            arguments = {}
        call_context = buffer.recent_exchanges(_CALL_CONTEXT_TURNS)
        if pending_request_text:
            call_context.append({"role": "user", "text": pending_request_text})
        # Taken here, not when the task first runs: the event loop keeps consuming events
        # before the task starts, and a caller turn in between must count as an interruption.
        dispatched_at = state.caller_turns
        if not isinstance(arguments, dict):
            arguments = {}
        # The session's two tools run as one kind of delegation: send_to_chat becomes its errand intent here.
        arguments = delegation_arguments(payload.get("name"), arguments)
        logger.info(f"voice call {fingerprint(ticket)}: delegation {payload.get('call_id')} dispatched ({arguments.get('intent')})")
        # Tracked, never fire-and-forget (RUF006): the call's teardown cancels what is left.
        task = asyncio.ensure_future(self._run_delegation(
            ticket, config, session, state, payload.get("call_id"),
            arguments, call_context, dispatched_at,
        ))
        if is_errand(arguments):
            # Only the acknowledgement comes back, in well under a second: nothing to host a wait
            # for, and no answer to post to chat if the call ends first — the errand itself runs
            # on as a Cloud Task either way. UAT 2026-09-29: the filler made Lelik say it twice.
            state.errands.add(task)
            task.add_done_callback(state.errands.discard)
            return
        state.delegations.add(task)
        task.add_done_callback(state.delegations.discard)
        state.pending_delegations[task] = payload.get("call_id")
        task.add_done_callback(lambda done: state.pending_delegations.pop(done, None))

    async def _run_delegation(
        self, ticket: str, config: dict, session: RealtimeSessionPort, state: _CallState,
        call_id: str, arguments: dict, call_context: list, dispatched_at: int,
    ) -> None:
        loop = asyncio.get_running_loop()
        started = loop.time()
        try:
            output = await self._fetch_answer(ticket, config, state, call_id, arguments, call_context)
            elapsed_ms = round((loop.time() - started) * 1000)
            answer = _Answer(call_id, output, dispatched_at, _request_label(arguments))
            await self._resolve_late_answer(session, state, answer, elapsed_ms)
        except asyncio.CancelledError:
            logger.info(f"voice call {fingerprint(ticket)}: call ended, delegation {call_id} discarded")
            raise
        except Exception as exc:
            # Nothing gathers a finished delegation task, so an error here is logged or lost.
            logger.error(f"voice call {fingerprint(ticket)}: answer to delegation {call_id} not delivered: "
                         f"{redact_exception(exc)}", exc_info=True)

    async def _fetch_answer(
        self, ticket: str, config: dict, state: _CallState, call_id: str, arguments: dict, call_context: list,
    ) -> str:
        try:
            return await asyncio.wait_for(
                self._control_plane.delegate(
                    user_id=config["user_id"], account_id=config["account_id"],
                    arguments=arguments, call_context=call_context,
                    ticket=ticket, call_id=call_id, request=_request_label(arguments),
                ),
                timeout=self._delegation_timeout_s,
            )
        except asyncio.TimeoutError:
            logger.warning(f"voice call {fingerprint(ticket)}: delegation {call_id} timed out, its answer goes to chat")
            # Still pending until the abandon has landed: a call ending mid-abandon (which cancels
            # this task) abandons it again from teardown. Twice is harmless; never is a lost answer.
            await self._abandon(ticket, call_id)
            state.pending_delegations.pop(asyncio.current_task(), None)
            return _DELEGATION_TIMED_OUT
        except Exception as exc:
            # No retry: it re-runs the whole pipeline (double spend, double chat copy).
            logger.error(f"voice call {fingerprint(ticket)}: delegation {call_id} failed: {redact_exception(exc)}")
            return _DELEGATION_FAILED
        finally:
            # The answer (or its failure) is in the relay's hands: nothing left to abandon.
            state.pending_delegations.pop(asyncio.current_task(), None)

    async def _abandon(self, ticket: str, call_id: str) -> None:
        # The port promises never to raise; bounded and caught here anyway, since this runs in
        # call teardown and a slow OIDC token fetch is outside the adapter's own HTTP timeout.
        try:
            await asyncio.wait_for(self._control_plane.abandon_delegation(ticket, call_id), _ABANDON_TIMEOUT_S)
        except Exception as exc:
            logger.warning(f"voice call {fingerprint(ticket)}: abandoning delegation {call_id} failed: "
                           f"{redact_exception(exc)}")

    async def _resolve_late_answer(
        self, session: RealtimeSessionPort, state: _CallState, answer: _Answer, elapsed_ms: int,
    ) -> None:
        # The one seam RFC §4.7 names; swap the policy here, nowhere else.
        if state.response_active:
            # response.create during an active response is a call-ending provider error.
            logger.info(f"voice call {fingerprint(state.ticket)}: answer {answer.call_id} arrived after {elapsed_ms} ms, queued")
            state.queued_answers.append(answer)
            return
        logger.info(f"voice call {fingerprint(state.ticket)}: answer {answer.call_id} arrived after {elapsed_ms} ms, injecting")
        await self._deliver_answers(session, state, [answer])

    async def _deliver_answers(self, session: RealtimeSessionPort, state: _CallState, answers: List[_Answer]) -> None:
        # Marked before the first await: the watchdog re-arms while a delegation is pending, and
        # a waiting note slipped in mid-injection would take the reply slot and bury the answer.
        state.answers_in_flight += 1
        try:
            for answer in answers:
                await self._inject_answer(session, state, answer)
            # All answers in, then one reply: two response.create can never collide.
            await self._reply_or_owe(session, state)
        finally:
            state.answers_in_flight -= 1

    async def _inject_answer(self, session: RealtimeSessionPort, state: _CallState, answer: _Answer) -> None:
        # A late answer (the caller spoke since dispatch) takes the channel the provider speaks (RFC §4.7 amendment):
        # OpenAI drops a late function_call_output silently (spike 0.1), so it gets a system note; xAI ignores a late
        # system note and speaks the call's function_call_output, so it gets that, the timeout and failure texts too.
        late = state.caller_turns > answer.dispatched_at
        if late and getattr(type(session), "late_tool_result_after_caller_turn", False) is not True:
            if answer.output == _DELEGATION_TIMED_OUT:
                note = _LATE_TIMEOUT_NOTE.format(request=answer.request)
            elif answer.output == _DELEGATION_FAILED:
                note = _LATE_FAILURE_NOTE.format(request=answer.request)
            else:
                note = _LATE_ANSWER_NOTE.format(request=answer.request, output=answer.output)
            await self._mid_call_note(session, state, note)
            channel = "system note"
            self._debug(state, f"tool output {answer.call_id} (as a system note): {answer.output}")
        else:
            await session.submit_tool_result(answer.call_id, answer.output)
            self._debug(state, f"tool output {answer.call_id}: {answer.output}")
            channel = "late function_call_output" if late else "function_call_output"
        logger.info(f"voice call {fingerprint(state.ticket)}: answer {answer.call_id} injected as {channel}, "
                    f"{len(answer.output)} chars")
        logger.info(f"voice call {fingerprint(state.ticket)}: tool result submitted: kind=function call={answer.call_id}")

    async def _reply_or_owe(self, session: RealtimeSessionPort, state: _CallState) -> None:
        """The reply to answers just injected. Owed, not started, while the floor is taken: a caller mid-sentence keeps
        it (the reply follows their turn); a response the provider started while the answers went in is not cut (the
        reply follows its response_done); a change of the voice that is out is answered first (`_ask_next_change`)."""
        self._owe_reply(state)
        if state.caller_speaking or state.response_active or self._wish_out(state):
            return
        await self._trigger_owed_reply(session, state)

    @staticmethod
    def _owe_reply(state: _CallState) -> None:
        if state.reply_owed_since is None:
            state.reply_owed_since = asyncio.get_running_loop().time()

    @staticmethod
    def _owed_for(state: _CallState) -> float:
        since = state.reply_owed_since
        return 0.0 if since is None else asyncio.get_running_loop().time() - since

    async def _trigger_owed_reply(self, session: RealtimeSessionPort, state: _CallState) -> None:
        logger.info(f"voice call {fingerprint(state.ticket)}: reply triggered after tool result "
                    f"(waited {self._owed_for(state):.1f}s)")
        await self._reply_to_turn(session, state, "answer")

    async def _reply_if_owed(self, session: RealtimeSessionPort, state: _CallState) -> None:
        """Start the owed reply once the floor is free: nothing pending on the provider, no response active, the
        caller not speaking, no answer delivery mid-way (it starts its own reply), and no change of the voice out: its
        answer starts the one reply that carries both, already in the new voice."""
        if state.reply_owed_since is None or state.remote_tools_pending or state.answers_in_flight:
            return
        if self._wish_out(state):
            return
        if state.response_active or state.caller_speaking:
            return
        await self._trigger_owed_reply(session, state)

    def _note_remote_tools(self, session: RealtimeSessionPort, state: _CallState, remote: Optional[dict]) -> None:
        """A response ended holding remote MCP calls (the provider ran them): their results need a reply of their own,
        unless the response went on to speak after them, or the caller cut it (their own turn gets the reply)."""
        if not remote or not remote.get("calls"):
            return
        for label in remote.get("finished") or ():
            logger.info(f"voice call {fingerprint(state.ticket)}: tool result submitted: kind=mcp server={label}")
        if remote.get("continued") or remote.get("cancelled"):
            return
        state.remote_tools_pending.update(remote.get("pending") or ())
        if not state.remote_tools_pending:
            self._owe_reply(state)
        elif state.remote_tools_deadline is None:
            state.remote_tools_deadline = asyncio.ensure_future(self._await_remote_tools(session, state))

    async def _remote_tool_done(self, session: RealtimeSessionPort, state: _CallState, payload: dict) -> None:
        logger.info(f"voice call {fingerprint(state.ticket)}: tool result submitted: kind=mcp "
                    f"server={payload.get('label')}")
        item_id = payload.get("item_id")
        # A call that finished before its response ended is not pending: that response_done owes the reply.
        if item_id not in state.remote_tools_pending:
            return
        state.remote_tools_pending.discard(item_id)
        if state.remote_tools_pending:
            return
        if state.remote_tools_deadline is not None:
            state.remote_tools_deadline.cancel()
            state.remote_tools_deadline = None
        self._owe_reply(state)
        await self._reply_if_owed(session, state)

    async def _await_remote_tools(self, session: RealtimeSessionPort, state: _CallState) -> None:
        await asyncio.sleep(self._remote_tool_wait_s)
        state.remote_tools_deadline = None
        if not state.remote_tools_pending:
            return
        logger.warning(f"voice call {fingerprint(state.ticket)}: {len(state.remote_tools_pending)} remote tool calls "
                       f"not reported finished after {self._remote_tool_wait_s:.0f}s, replying anyway")
        state.remote_tools_pending.clear()
        self._owe_reply(state)
        try:
            await self._reply_if_owed(session, state)
        except Exception as exc:
            logger.error(f"voice call {fingerprint(state.ticket)}: reply after remote tools failed: "
                         f"{redact_exception(exc)}", exc_info=True)
            raise

    async def _flush_answers(self, session: RealtimeSessionPort, state: _CallState) -> None:
        if not state.queued_answers:
            return
        queued, state.queued_answers = state.queued_answers, []
        logger.info(f"voice call {fingerprint(state.ticket)}: flushing {len(queued)} queued answers")
        await self._deliver_answers(session, state, queued)
