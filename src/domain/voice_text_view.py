"""Whether the text of a tutor call was on the learner's screen, as facts the relay notes and the call's file tells
(VOICE_CALL_LIVE_TEXT_RFC §4.13). Pure: stdlib only.

The learner puts the text away and brings it back with a button on the call page. The relay notes each change as a
`TextMark`: its place among the call's turns (`VoiceCallBuffer.turns`), by what had been heard and not by what had been
generated. The marks travel with the call's end report under a key of their own, beside the turns, since a main service
that does not know a field of a turn refuses the whole call. In the call's file each becomes a line of its own.

| `during` | `words` | Where the change was |
|---|---|---|
| False | None | before anything of turn `turn` was heard: above the learner's words of that turn; with `turn` one past the last, at the end |
| False | AFTER | when the learner had said their words of that turn, before the reply to them was heard: between the two |
| False | WITHIN | while they were saying them, or between two parts of them: under them, in a line that says so |
| True | None | while the reply of turn `turn` was being heard |

`words` goes by when the learner was heard to speak and to stop, since the text of their words may come later. When that text
ends up in another turn, the mark stands above it: the file may then say that the text was back a little sooner than it was,
and never that it was away while it was not. A main service that does not know `words` reads such a mark as one without it.

The marks are kept in the order they were made, and their lines stand in the file in that order: one whose own place would be
before an earlier one's stands right after that one (`call_text_file`).

A call starts with its text shown, or away from the first line on, which is a mark as any other; so a call with no marks is one whose text was never put away, or whose page or relay
could not tell. Nothing here decides anything about the call.

Public interface:
    TEXT_VIEW_FIELD                                 the key in the end report and in the kept call
    Words, TextMark(turn, during, away, words=None)
    marks_to_record(marks) -> list, marks_from_record(raw) -> tuple      () for any other shape
    marks_joined(held, turns, more) -> tuple        a call of `turns` turns and the one that went on with it
    CALL_PAGE_LINE                                  how every such line begins
    mark_line(mark) -> str                          model text: the line of a mark in the call's file
    line_without_words(mark) -> str                 the same where its turn has no words of the learner
    without_mark_lines(text) -> str                 the file without them
"""
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Dict, Final, List, Optional, Sequence, Tuple

TEXT_VIEW_FIELD: Final[str] = "text_view"
CALL_PAGE_LINE: Final[str] = "[Call page: "
_TURN, _DURING, _AWAY, _WORDS = "turn", "during", "away", "words"
_LINES: Final[Dict[Tuple[bool, bool], str]] = {
    # (away, during)
    (True, False): f"{CALL_PAGE_LINE}from here on the call's text was away from the learner's screen.]",
    (True, True): f"{CALL_PAGE_LINE}the call's text was put away while Lelik was saying the line above.]",
    (False, False): f"{CALL_PAGE_LINE}from here on the call's text was on the learner's screen again.]",
    (False, True): f"{CALL_PAGE_LINE}the call's text came back to the learner's screen while Lelik was saying the line "
                   "above.]",
}
_WITHIN_LINES: Final[Dict[bool, str]] = {
    True: f"{CALL_PAGE_LINE}the call's text was put away while the learner was saying the line above.]",
    False: f"{CALL_PAGE_LINE}the call's text came back to the learner's screen while they were saying the line above.]",
}


class Words(str, Enum):
    """Where a change stands by the learner's words of its turn (module docstring)."""

    AFTER = "after"
    WITHIN = "within"


@dataclass(frozen=True)
class TextMark:
    """See the module docstring."""

    turn: int
    during: bool
    away: bool
    words: Optional[Words] = None


def marks_to_record(marks: Sequence[TextMark]) -> List[Dict[str, Any]]:
    return [{_TURN: mark.turn, _DURING: mark.during, _AWAY: mark.away,
             **({_WORDS: mark.words.value} if mark.words is not None else {})} for mark in marks]


def _mark(raw: Any) -> TextMark:
    turn, during, away = raw[_TURN], raw[_DURING], raw[_AWAY]
    if type(turn) is not int or turn < 0 or type(during) is not bool or type(away) is not bool or during and _WORDS in raw:
        raise ValueError("not a mark")
    return TextMark(turn, during, away, Words(raw[_WORDS]) if _WORDS in raw else None)


def marks_from_record(raw: Any) -> Tuple[TextMark, ...]:
    """All of them or none: a part of them could say that the text was away where it was not. The marks are a remark on
    the call, never a reason to lose the call they came with."""
    if not isinstance(raw, list):
        return ()
    try:
        return tuple(_mark(item) for item in raw)
    except (KeyError, TypeError, ValueError):
        return ()


def marks_joined(held: Sequence[TextMark], turns: int, more: Sequence[TextMark]) -> Tuple[TextMark, ...]:
    """A call dialled again starts anew, whatever the first one ended with: with its text shown, or away by a mark of its own. A mark past the first one's last
    turn leaves its `words` behind: the turn of that number is now another one, of the call that went on."""
    held = [replace(mark, words=None) if mark.turn >= turns else mark for mark in held]
    shown = (TextMark(turns, False, False),) if held and held[-1].away else ()
    return (*held, *shown, *(replace(mark, turn=mark.turn + turns) for mark in more))


def mark_line(mark: TextMark) -> str:
    return _WITHIN_LINES[mark.away] if mark.words is Words.WITHIN else _LINES[(mark.away, mark.during)]


def line_without_words(mark: TextMark) -> str:
    """The line of a mark whose turn has no words of the learner to stand under."""
    return mark_line(replace(mark, words=None))


def without_mark_lines(text: str) -> str:
    """Each line goes with the blank one under it. A line anybody said never begins so (`render_call_text_file`)."""
    for line in (*_LINES.values(), *_WITHIN_LINES.values()):
        text = text.replace(f"\n{line}\n", "")
    return text
