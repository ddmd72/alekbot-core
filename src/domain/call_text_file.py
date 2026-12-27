"""
The request to keep a web call's text as one file (VOICE_CALL_LIVE_TEXT_RFC §4.11), and its parsing.

For the chat and the drive the page sends the call's lines it holds in memory: a translation pair
`{source, translation, interrupted?}` or a Lelik block `{question, answer}`, in conversation order. Parsing is strict:
a body of any other shape is refused whole, never repaired.

The `project` target (a tutor call's "to the project" button, alek-ops `designs/learning_type_build_plan.md` §2.7) is
the server's own record of the call: the main service builds its entries from the turns the relay reported at the
call's end (`entries_from_turns`), so a lesson reaches the project word for word whichever way the learner sent it (the
button, or asking Lelik during the call). A body for it may carry the page's entries (the app still sends them); they
are not read. The request's `opening` and `started` are never the body's either: the main service sets them from what
the call opened with (`domain.call_opening.CallOpening`, the type's own value: Learning's
`domain.coaching_types.learning.tutor_lesson_opening`), so the call review scores the list the call was given.

This module holds the request's small value objects together (the one-public-class rule is waived on purpose:
the entry, the request, the outcome and the two errors are one concept).
"""
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from .call_opening import CallOpening
from .voice_call_buffer import FINISH_INTERRUPTED
from .voice_mode import VOICE_MODES_WITH_CALL_FILE, VoiceMode
from .voice_text_view import TextMark, line_without_words, mark_line

MAX_CALL_TEXT_BODY_BYTES = 512 * 1024
MAX_CALL_TEXT_ENTRIES = 2000
MAX_CALL_DURATION_S = 6 * 3600

# A mark's place in its turn, in the file's order: before what was said, between it and the reply, after the reply.
_ABOVE, _BETWEEN, _BELOW = range(3)

TARGET_PROJECT = "project"
CALL_TEXT_TARGETS = frozenset({"drive", "chat", TARGET_PROJECT})

_PAIR_KEYS = frozenset({"source", "translation"})
_PAIR_OPTIONAL = frozenset({"interrupted"})
_LELIK_KEYS = frozenset({"question", "answer"})
# The fields of one turn of the relay's end-of-call report (`HttpCallControlPlaneAdapter.submit_transcript`).
_TURN_TEXTS = ("request_text", "response_text")
_TURN_OPTIONAL = frozenset({"started_at", "ended_at", "finish_reason"})

# The summarizer turn's `kind` (its prompts name both values): a line heard on the call and Lelik's line after it
# (a translation on the interpreter page, the teacher's reply on the tutor page), or an "Ask Lelik" block.
TURN_KIND_EXCHANGE = "exchange"
TURN_KIND_ASK = "ask"


@dataclass(frozen=True)
class CallTextEntry:
    """One line of the file: what was said (`source`) and the reply (`text`); `lelik` marks a question/answer block.
    `above`, `between`, `below`: lines of code's own that stand before what was said, between it and the reply, and after the
    reply (`voice_text_view.mark_line`)."""

    source: str
    text: str
    interrupted: bool = False
    lelik: bool = False
    above: Tuple[str, ...] = ()
    between: Tuple[str, ...] = ()
    below: Tuple[str, ...] = ()


@dataclass(frozen=True)
class CallTextRequest:
    target: str
    mode: VoiceMode
    duration_s: float
    entries: Tuple[CallTextEntry, ...]
    # Set by the main service, never parsed from the body: what the bound call opened with (the type's value, which only
    # the type's call file source reads; None: not known), and when the call started (None: not known).
    opening: Optional[CallOpening] = None
    started: Optional[datetime] = None


class CallTextTooLarge(ValueError):
    """The request holds more entries than the cap."""


@dataclass(frozen=True)
class CallTextFileOutcome:
    """`reason` is one of not_connected | refused | no_chat | no_project | no_call | busy | failed when `saved` is False
    (`no_call`: a tutor call sent to its project with no call kept to send; `busy`: another send of the user's lesson
    calls is going, press again; both `TutorCallHandoff`)."""

    saved: bool
    path: str = ""
    reason: str = ""


def _entry(raw: Any) -> CallTextEntry:
    """One entry of the page's body; any other shape refused."""
    if not isinstance(raw, dict):
        raise ValueError("entry is not an object")
    keys = set(raw)
    if _LELIK_KEYS == keys:
        question, answer = raw["question"], raw["answer"]
        if not isinstance(question, str) or not isinstance(answer, str):
            raise ValueError("entry texts must be strings")
        return CallTextEntry(source=question, text=answer, lelik=True)
    if _PAIR_KEYS <= keys <= (_PAIR_KEYS | _PAIR_OPTIONAL):
        source, translation = raw["source"], raw["translation"]
        interrupted = raw.get("interrupted", False)
        if not isinstance(source, str) or not isinstance(translation, str):
            raise ValueError("entry texts must be strings")
        if not isinstance(interrupted, bool):
            raise ValueError("interrupted must be a boolean")
        return CallTextEntry(source=source, text=translation, interrupted=interrupted)
    raise ValueError("entry has neither shape")


def parse_call_text_request(body: Any) -> CallTextRequest:
    """The request a page body describes. `CallTextTooLarge` for too many entries; `ValueError` for anything malformed.
    A `project` request comes back with no entries, whether or not the body carried any: the main service fills them
    from the call's own turns (`entries_from_turns`)."""
    if not isinstance(body, dict):
        raise ValueError("body is not an object")
    target = body.get("target")
    if target not in CALL_TEXT_TARGETS:
        raise ValueError("unknown target")
    try:
        mode = VoiceMode(body.get("mode"))
    except ValueError:
        raise ValueError("unknown mode") from None
    if mode not in VOICE_MODES_WITH_CALL_FILE:
        raise ValueError("mode has no call file")
    if target == TARGET_PROJECT and mode is not VoiceMode.TUTOR:
        raise ValueError("only a tutor call goes to a project")
    duration = body.get("duration_s")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 0 <= duration <= MAX_CALL_DURATION_S:
        raise ValueError("duration_s out of range")
    if target == TARGET_PROJECT:
        return CallTextRequest(target=target, mode=mode, duration_s=float(duration), entries=())
    entries = body.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ValueError("entries must be a non-empty list")
    if len(entries) > MAX_CALL_TEXT_ENTRIES:
        raise CallTextTooLarge(f"{len(entries)} entries")
    return CallTextRequest(target=target, mode=mode, duration_s=float(duration),
                           entries=tuple(_entry(raw) for raw in entries))


def _turn_entry(raw: Any) -> CallTextEntry:
    """One reported turn as an entry; any other shape refused."""
    if not isinstance(raw, dict):
        raise ValueError("turn is not an object")
    keys = set(raw)
    if not set(_TURN_TEXTS) <= keys <= (set(_TURN_TEXTS) | _TURN_OPTIONAL):
        raise ValueError("turn has unknown or missing fields")
    request_text, response_text = raw["request_text"], raw["response_text"]
    if not isinstance(request_text, str) or not isinstance(response_text, str):
        raise ValueError("turn texts must be strings")
    finish_reason = raw.get("finish_reason", "")
    if not isinstance(finish_reason, str):
        raise ValueError("finish_reason must be a string")
    return CallTextEntry(source=request_text, text=response_text, interrupted=finish_reason == FINISH_INTERRUPTED)


def _mark_lines(marks: Sequence[TextMark], said: Sequence[CallTextEntry]) -> Dict[Tuple[int, int], List[str]]:
    """The marks' lines by (turn, place in it), in the order the marks were made: the last line a reader meets is always how
    the text was left. What the relay heard can place a mark before an earlier one (the learner speaks on while a reply is
    being made); such a mark stands right after that one. No reply was heard whole between the two then, so none is told as
    heard with the text away that was not."""
    lines: Dict[Tuple[int, int], List[str]] = {}
    last = (0, _ABOVE)
    for mark in marks:
        if mark.turn >= len(said):
            own = (len(said), _ABOVE)
        elif mark.during:
            own = (mark.turn, _BELOW)
        else:
            own = (mark.turn, _BETWEEN if mark.words is not None and said[mark.turn].source.strip() else _ABOVE)
        if own < last:
            line = mark_line(TextMark(mark.turn, False, mark.away))
        else:
            line = line_without_words(mark) if own[1] == _ABOVE else mark_line(mark)
            last = own
        lines.setdefault(last, []).append(line)
    return lines


def entries_from_turns(turns: Any, marks: Sequence[TextMark] = ()) -> Tuple[CallTextEntry, ...]:
    """The call's file entries from the turns the relay reported at its end (`VoiceTurnSegment` as sent by
    `submit_transcript`): one exchange per turn, what was said then Lelik's reply, cut off when the turn's
    `finish_reason` says the caller interrupted it. A turn with neither text (a response that only called a tool) is
    left out. Strict: a list of turns of that shape or `ValueError`, never repaired; `CallTextTooLarge` past the cap.
    `marks`: where the call's text left the screen and came back, each a line at its place; one of a turn left out
    stands before the next entry, one after the last turn at the end, and one placed by the learner's words above the reply
    when the turn has none. Their lines keep the order the marks were made in (`_mark_lines`)."""
    if not isinstance(turns, Sequence) or isinstance(turns, (str, bytes)):
        raise ValueError("turns must be a list")
    if len(turns) > MAX_CALL_TEXT_ENTRIES:
        raise CallTextTooLarge(f"{len(turns)} turns")
    said = [_turn_entry(raw) for raw in turns]
    lines = _mark_lines(marks, said)
    entries: List[CallTextEntry] = []
    waiting: List[str] = []
    for number, entry in enumerate(said):
        above, between, below = (lines.get((number, place), []) for place in (_ABOVE, _BETWEEN, _BELOW))
        waiting += above
        if entry.source or entry.text:
            entries.append(replace(entry, above=tuple(waiting), between=tuple(between), below=tuple(below)))
            waiting = []
        else:
            waiting += below
    waiting += lines.get((len(said), _ABOVE), [])
    if entries and waiting:
        entries[-1] = replace(entries[-1], below=(*entries[-1].below, *waiting))
    return tuple(entries)


def summarizer_turns(entries: Tuple[CallTextEntry, ...]) -> List[Dict[str, Union[str, bool]]]:
    """The summarizer's input contract: `request_text` is what was said, `response_text` Lelik's line after it, and
    `kind` which of the two shapes the turn is; an exchange also says whether Lelik's line was cut off."""
    turns: List[Dict[str, Union[str, bool]]] = []
    for e in entries:
        if e.lelik:
            turns.append({"kind": TURN_KIND_ASK, "request_text": e.source, "response_text": e.text})
        else:
            turns.append({"kind": TURN_KIND_EXCHANGE, "request_text": e.source, "response_text": e.text,
                          "interrupted": e.interrupted})
    return turns
