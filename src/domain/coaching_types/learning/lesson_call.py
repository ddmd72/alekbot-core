"""A lesson call kept in the owner inbox (decisions/lesson_calls_in_owner_inbox.md): a tutor call bound to a Learning
project, kept for a week whether or not it is sent, and sent to its project only on the owner's press (the call page's
button, Lelik's `send_call_to_project`, or Send on its Cabinet card). Pure: stdlib and domain.

The item's payload is the call as the relay reported it at its end: its `turns` (`VoiceTurnSegment` as
`submit_transcript` sends them), the `opening` it began with (`LessonOpening.to_record`: the project's slug and the
must-say words), when it `started` (ISO 8601 UTC) and how long it ran (`duration_s`), the `pace` Lelik spoke at with
every change the learner asked for (`CallPace.to_record`; absent when the relay reported none; `request` puts it into words
for the coach), the `text_view` marks of where the call's text left the learner's screen and came back
(`voice_text_view.py`; absent when there are none; `request` puts them among the lines), plus the `title` the type's prepare writes afterwards (the tutor summarizer's; absent until then, or when
it failed). Only a bound call becomes an
item: an unbound call has no project to go to.

**A call broken off and gone on with is one call.** A re-dial within `RESUME_TTL_S` goes on with the same talk
(`domain/voice_resume.py`), and its end is reported as a call of its own. When both opened with the same sheet of the same
lesson (it does, sent or not: `lesson_sheet.sheet_waiting`), and the first is still here unsent, the second's turns are put after the first's (`goes_on_with`, `joined_payload`), so the
review reads one call. The payload then names the sources of the calls it took in (`joined`), by which a second report of one
of them is known, and the item the page of the second call asks for is found.

`lesson_call_payload` builds the payload a receipt stores and refuses a call above `MAX_LESSON_CALL_BYTES`
(`LessonCallTooLarge`): the call page's own body cap, well under a Firestore document's 1 MiB, so an item is never a
write the store refuses later. `LessonCall.from_payload` reads it back strictly. `call_span` is when a call started and
how long it ran, from its reported turns.

The policy (`LESSON_CALL_POLICY`): the owner's own words from his own call (`owner_device`), never a wake-up of the bot,
handed on only by the owner's press (`press_only`, on demand), every open item dropped a week after the call
(`pending_keep`, the owner's number), a sent one kept a day so its row shows "sent" until tomorrow.

Public interface:
    LESSON_CALL_TYPE_ID, LESSON_CALL_KEEP, LESSON_CALL_POLICY, MAX_LESSON_CALL_BYTES
    LessonCallTooLarge
    call_span(turns, now) -> (started, duration_s)
    lesson_call_payload(turns, opening, started, duration_s, pace=None, text_marks=()) -> dict
    payload_hash(payload) -> str
    resumes(held, at) -> bool                       whether a call that begins at `at` goes on with the talk of the kept one
    goes_on_with(held, opening, started) -> bool    whether a call that began at `started` goes on with the kept one
    joined_payload(payload, source, turns, started, duration_s, pace=None, text_marks=()) -> dict      the kept call with the turns of `source`
    sources_joined(payload) -> tuple of source ids
    LessonCall.from_payload(payload) -> LessonCall
    LessonCall.request() -> CallTextRequest;  LessonCall.lines() -> tuple of InboxCardLine
"""
import hashlib
import json
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ...call_text_file import MAX_CALL_TEXT_BODY_BYTES, TARGET_PROJECT, CallTextRequest, entries_from_turns
from ...owner_inbox_cabinet_view import InboxCardLine, Speaker
from ...owner_inbox_policy import InboxInvariants, InboxSchedule, InboxSettings, InboxTypePolicy, Provenance
from .call_pace import paces_of, pace_told
from .tutor_lesson_opening import LessonOpening
from ...voice_call_pace import CallPace
from ...voice_mode import VoiceMode
from ...voice_resume import RESUME_TTL_S
from ...voice_text_view import TEXT_VIEW_FIELD, TextMark, marks_from_record, marks_joined, marks_to_record

LESSON_CALL_TYPE_ID = "lesson_call"
LESSON_CALL_KEEP = timedelta(days=7)          # an unsent call is dropped a week after it happened (owner, 2026-12-18)
MAX_LESSON_CALL_BYTES = MAX_CALL_TEXT_BODY_BYTES

LESSON_CALL_POLICY = InboxTypePolicy(
    settings=InboxSettings(schedule=InboxSchedule.ON_DEMAND, expire_days=LESSON_CALL_KEEP.days),
    invariants=InboxInvariants(provenance=Provenance.OWNER_DEVICE, wakes_bot=False, press_only=True,
                               pending_keep=LESSON_CALL_KEEP, purge_after_final=timedelta(days=1), run_max_items=1))

_TURNS, _OPENING, _STARTED, _DURATION, _TITLE = "turns", "opening", "started", "duration_s", "title"
_PACE = "pace"
_JOINED = "joined"


class LessonCallTooLarge(ValueError):
    """The call's payload is above `MAX_LESSON_CALL_BYTES`: it is not kept."""


def _moment(raw: Any) -> Optional[datetime]:
    """A reported turn time as an aware datetime (naive is UTC); None when absent or unreadable."""
    if not isinstance(raw, str):
        return None
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def call_span(turns: Sequence[Any], now: datetime) -> Tuple[datetime, float]:
    """When the call started and how long it ran: the first turn's start to the last turn's end, read from the report;
    `now` (the report's arrival, the call's end) stands in for a time the report lacks."""
    first = _moment(turns[0].get("started_at")) if turns and isinstance(turns[0], dict) else None
    last = _moment(turns[-1].get("ended_at")) if turns and isinstance(turns[-1], dict) else None
    started = first or now
    ended = last or now
    return started, max(0.0, (ended - started).total_seconds())


def _size(payload: Mapping[str, Any]) -> int:
    return len(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def lesson_call_payload(turns: Sequence[Any], opening: LessonOpening, started: datetime,
                        duration_s: float, pace: Optional[CallPace] = None,
                        text_marks: Sequence[TextMark] = ()) -> Dict[str, Any]:
    """The payload a receipt stores. `LessonCallTooLarge` above the cap; a malformed report raises `ValueError` (the
    turns are read as `entries_from_turns` reads them)."""
    entries_from_turns(turns)
    payload = {_TURNS: list(turns), _OPENING: opening.to_record(),
               _STARTED: started.astimezone(timezone.utc).isoformat(), _DURATION: float(duration_s),
               **({_PACE: pace.to_record()} if pace is not None else {}),
               **({TEXT_VIEW_FIELD: marks_to_record(text_marks)} if text_marks else {})}
    return _within_the_cap(payload)


def _within_the_cap(payload: Dict[str, Any]) -> Dict[str, Any]:
    size = _size(payload)
    if size > MAX_LESSON_CALL_BYTES:
        raise LessonCallTooLarge(f"{size} bytes")
    return payload


def payload_hash(payload: Mapping[str, Any]) -> str:
    """The receipt's body hash: the call as reported (the title the prepare adds is not part of it), so a repeated
    report of one call is a duplicate."""
    body = {k: v for k, v in payload.items() if k != _TITLE}
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def with_title(payload: Mapping[str, Any], title: str) -> Dict[str, Any]:
    """The payload with the prepare's title (an empty one leaves no title)."""
    out = {k: v for k, v in payload.items() if k != _TITLE}
    if title.strip():
        out[_TITLE] = title.strip()
    return out


def sources_joined(payload: Mapping[str, Any]) -> Tuple[str, ...]:
    held = payload.get(_JOINED)
    return tuple(source for source in held if isinstance(source, str)) if isinstance(held, list) else ()


@dataclass(frozen=True)
class LessonCall:
    turns: Tuple[Dict[str, Any], ...]
    opening: LessonOpening
    started: datetime
    duration_s: float
    title: Optional[str] = None
    pace: Optional[CallPace] = None
    text_marks: Tuple[TextMark, ...] = ()

    @staticmethod
    def from_payload(payload: Mapping[str, Any]) -> "LessonCall":
        """The stored call; `ValueError` for anything but the shape `lesson_call_payload` writes."""
        turns = payload.get(_TURNS)
        if not isinstance(turns, list) or not all(isinstance(t, dict) for t in turns):
            raise ValueError("turns must be a list of objects")
        entries_from_turns(turns)
        opening = LessonOpening.from_record(payload.get(_OPENING))
        if opening is None:
            raise ValueError("a lesson call names its opening")
        started = _moment(payload.get(_STARTED))
        duration = payload.get(_DURATION)
        if started is None or isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration < 0:
            raise ValueError("started and duration_s are required")
        title = payload.get(_TITLE)
        return LessonCall(tuple(turns), opening, started, float(duration),
                          title.strip() if isinstance(title, str) and title.strip() else None,
                          CallPace.from_record(payload.get(_PACE)), marks_from_record(payload.get(TEXT_VIEW_FIELD)))

    def request(self) -> CallTextRequest:
        """The project request this call is sent as: its turns verbatim with the marks of its text at their places,
        its opening with what is to be told of its pace, its start."""
        opening = replace(self.opening, told=pace_told(self.opening.pace, self.pace, self.started),
                          paces=paces_of(self.pace, self.started))
        return CallTextRequest(target=TARGET_PROJECT, mode=VoiceMode.TUTOR, duration_s=self.duration_s,
                               entries=entries_from_turns(list(self.turns), self.text_marks), opening=opening,
                               started=self.started)

    def lines(self) -> Tuple[InboxCardLine, ...]:
        """The call as the Cabinet card shows it, in order: what the owner said, then Lelik's reply, per turn; an empty
        side is left out."""
        out: List[InboxCardLine] = []
        for entry in entries_from_turns(list(self.turns)):
            if entry.source:
                out.append(InboxCardLine(Speaker.OWNER, entry.source))
            if entry.text:
                out.append(InboxCardLine(Speaker.LELIK, entry.text))
        return tuple(out)


def resumes(held: LessonCall, at: datetime) -> bool:
    """The time between them is counted from the last word reported of the kept call."""
    return held.started < at <= held.started + timedelta(seconds=held.duration_s + RESUME_TTL_S)


def goes_on_with(held: LessonCall, opening: LessonOpening, started: datetime) -> bool:
    """See the module docstring."""
    if opening.sheet is None or held.opening.slug != opening.slug or held.opening.sheet != opening.sheet:
        return False
    return resumes(held, started)


def joined_payload(payload: Mapping[str, Any], source: str, turns: Sequence[Any], started: datetime, duration_s: float,
                   pace: Optional[CallPace] = None, text_marks: Sequence[TextMark] = ()) -> Dict[str, Any]:
    """The kept call of `payload` with what was said in the call `source` after it: one call from the start of the first to the
    end of the second, with its title and its opening. `LessonCallTooLarge` above the cap."""
    held = LessonCall.from_payload(payload)
    entries_from_turns(turns)
    ended = started + timedelta(seconds=duration_s)
    spoken = replace(held.pace, changes=held.pace.changes + pace.changes) if held.pace and pace else held.pace or pace
    marks = marks_joined(held.text_marks, len(held.turns), text_marks)
    return _within_the_cap({
        **payload, _TURNS: [*held.turns, *turns], _DURATION: max(held.duration_s, (ended - held.started).total_seconds()),
        _JOINED: [*sources_joined(payload), source], **({_PACE: spoken.to_record()} if spoken is not None else {}),
        **({TEXT_VIEW_FIELD: marks_to_record(marks)} if marks else {})})
