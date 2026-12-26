"""The one-time question of a plan's line (`ask_once`): a thing about the lessons that only the learner can say, asked once
and kept until it was (COACHING_PLATFORM_RFC §5.3.4). Pure.

A question kept for a lesson's end falls out with the end. While the lesson is open the question stands in its line, which
the state shows whole, with whether it is recorded as asked; a lesson that ends without it hands it on to the planning of the
next, and it stays in sight while that one is open. The mark is on a lesson's record
(`asked_once`) and holds the question's words: a line's id belongs to one version of the plan, its question goes on into
the next, and a question worded anew is another one. Nothing but this question is carried so.

| State | What is said |
|---|---|
| a lesson open, its line has a question | beside the line, `asked` or `not asked yet` |
| a lesson open, an earlier one closed without its question | the question, quoted, with the line and the day it was left, as a plain line, unless tonight's line or one still to come holds it |
| a lesson closed without its question | the question, quoted, with the line and the day, before the next lesson, unless a line still to come holds it |
| no lesson open, the next line's question was asked already | that, so that it is not asked again |

Public interface:
    ASK_ONCE, ASKED_ONCE                        the line's field; the record's field, and the parameter of `learner_record`
    Question(name, text, on, own)               one that waits: how the tutor names it, its words, the day it was left
    question_of(fields) -> str                  a line's question; "" for none
    waiting(facts) -> tuple[Question, ...]      the open lesson's own first, then those left by closed ones, oldest first
    named(value, facts, lines) -> Question | None   the one a mark names; `lines`: the plan's lines as they stand now
    marked(record, text) -> dict                the record's field with `text` among what was asked
    ask_once(facts) -> str                      the section's text, "" for none
    beside_line(facts, line) -> str             what the open lesson's line says of its question; "" for any other line
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Final, List, Mapping, Optional, Sequence, Tuple

from ...code_signal import cut_at_word, signal_value
from ...coaching.api import Facts, SittingLine, SittingRecord, Standing
from .lesson_ops import ASKED_ONCE, says_none
from .practice import LESSON

ASK_ONCE: Final[str] = "ask_once"
_CAP: Final[int] = 320                          # of a quoted question; the plan's page holds it whole
ASKED: Final[str] = "ASK ONCE · the question of {name} was asked on {day}, and is not asked again"
LEFT: Final[str] = "ASK ONCE · left unasked by the lesson of {day}, as {name}: {text}"
LEFT_BEFORE: Final[str] = "question of {name}, left from the lesson of {day}, not asked yet: {text}"      # with a lesson open
OWN_ASKED, OWN_NOT_ASKED = "its ask_once question: asked", "its ask_once question: not asked yet"


@dataclass(frozen=True)
class Question:
    name: str
    text: str
    on: Optional[date] = None
    own: bool = False


def _same(text: str) -> str:
    return " ".join(text.casefold().split())


def question_of(fields: Optional[Mapping[str, Any]]) -> str:
    text = " ".join(str((fields or {}).get(ASK_ONCE) or "").split())
    return "" if says_none(text) else text


def _lessons(standing: Standing) -> Tuple[SittingRecord, ...]:
    """Every lesson read, once, oldest first."""
    read = standing.points.sittings if standing.points is not None else ()
    held = {s.envelope.id: s for s in (*read, *standing.sittings) if s.box == LESSON}
    return tuple(sorted(held.values(), key=lambda s: (s.performed_on, s.opened_at)))


def _asked_on(text: str, lessons: Sequence[SittingRecord]) -> Optional[date]:
    return next((s.performed_on for s in lessons if _same(text) in _same(str(s.record.get(ASKED_ONCE) or ""))), None)


def _name(line: SittingLine, standing: Standing) -> str:
    """The id the line has in the plan in force; one that is not in it is told by its plan too."""
    return standing.id_now(line) or f"{line.line} of {line.plan}"


def waiting(facts: Facts) -> Tuple[Question, ...]:
    standing = facts.standing
    if standing is None:
        return ()
    lessons, held = _lessons(standing), standing.open_sitting
    to_come = {_same(question_of(fields)) for _, fields in standing.ahead}
    found: Dict[str, Question] = {}
    for lesson in ([held] if held is not None else []) + [s for s in lessons if s.closed_at is not None]:
        if not isinstance(lesson.line, SittingLine):        # the trial has no line
            continue
        text = question_of(standing.fields_read(lesson.line))
        own = lesson is held
        if not text or _same(text) in found or _asked_on(text, lessons) or not own and _same(text) in to_come:
            continue
        found[_same(text)] = Question(_name(lesson.line, standing), text, None if own else lesson.performed_on, own)
    return tuple(found.values())


def named(value: str, facts: Facts, lines: Mapping[str, Mapping[str, Any]]) -> Optional[Question]:
    """By its name as the state gives it, by its words, or as the only one there is: a question not told apart is none."""
    kept = waiting(facts)
    said = _same(value)
    known = [*kept, *(Question(name, question_of(fields)) for name, fields in lines.items() if question_of(fields))]
    return next((q for q in known if said in (_same(q.name), _same(q.text))), kept[0] if len(kept) == 1 else None)


def marked(record: Mapping[str, Any], text: str) -> Dict[str, Any]:
    before = str(record.get(ASKED_ONCE) or "")
    return {ASKED_ONCE: before if _same(text) in _same(before) else " | ".join(p for p in (before, text) if p)}


def beside_line(facts: Facts, line: SittingLine) -> str:
    standing = facts.standing
    if standing is None or standing.open_sitting is None or standing.open_sitting.line != line:
        return ""
    text = question_of(standing.fields_read(line))
    return "" if not text else OWN_ASKED if _asked_on(text, _lessons(standing)) else OWN_NOT_ASKED


def ask_once(facts: Facts) -> str:
    standing = facts.standing
    if standing is None:
        return ""
    said: List[str] = []
    in_lesson, line = standing.open_sitting is not None, standing.line
    if isinstance(line, SittingLine) and not in_lesson:
        text = question_of(standing.fields_read(line))
        asked = _asked_on(text, _lessons(standing)) if text else None
        if asked is not None:
            said.append(ASKED.format(name=_name(line, standing), day=asked.isoformat()))
    for question in (q for q in waiting(facts) if not q.own):       # the open lesson's own stands in its line
        said.append((LEFT_BEFORE if in_lesson else LEFT).format(
            day=question.on.isoformat() if question.on is not None else "", name=question.name,
            text=signal_value(cut_at_word(question.text, _CAP), _CAP)))
    return "\n".join(said)
