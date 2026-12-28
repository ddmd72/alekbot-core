"""`learner_record`'s op `lesson`, parsed (COACHING_PLATFORM_RFC §5.6.2). Pure: what the tutor sent, as the lesson's desk
(`services/coaching_types/learning/lesson_desk.py`) takes it. What each action does in each state of the evening is the
desk's table.

The evidence of a call is read apart from everything else in it (`lesson_evidence`), so a call whose other fields do not
read still gives the answers it brought. An item of it is the coaching tool's observe: its kind, its fields, a quote and
a note. Code fills what the tutor need not say: the op, the reason when none is given, the kind's package prefix, and
what the evidence is about when nothing is named (the item, can-do or task it answers; the lesson whose homework it is),
so the same turn run again finds each piece by what it is about, never one piece for another.

**The sheet of the lesson's call** (`call_sheet`, `lesson_sheet.py`) is handed on as it came too, for the desk to read against
the ids it knows. A piece with nothing in it is none.

**The task of an intake's call** (`call_steps`, `call_steps.py`) is one text, taken with its line breaks, which are part of it. One that
only says that there is none, as a model fills in an optional parameter, is none: a call would play it.

**The lesson's plan** (`lesson_plan`) is the kernel's piece of a tool, `sitting_plan.plan_schema`: it is handed on as it
came, and what does not hold in it the kernel says. Here it is only told whether one was sent at all: a piece with nothing
in it is none, since a model may fill in an optional parameter empty. What stands in the tool's own `plan`, of a topic
block, is none either.

This module holds the shape and the parse of one op, waiving the one-public-class rule (RFC §4.1).

Public interface:
    LESSON_OP, ACTIONS (OPEN, RECORD, CLOSE, REPORT), the parameters' names
    LessonCall(action, line, day, fields, why, plan, asked, sheet, steps)
    parse_lesson(args, today) -> LessonCall | str          why it does not read
    says_none(text) -> bool                                whether a text says "none", and nothing narrower
    names_none(text) -> bool                               the same of a line's homework or a record's: it may go on
    wants_none(message) -> bool                            the same of the homework message a fold writes
    MESSAGE_PARAM                                          that message's name in the fold's answer
    homework_set(record) -> str                            the homework a lesson's record holds
    lesson_evidence(args, homework_of, known) -> tuple of observe items
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, Final, Iterable, List, Mapping, Optional, Tuple, Union

from ...coaching.api import NEXT_LINE_FIELD, RAN_FIELD, STOPPED, STOPPED_FIELD, STOPPED_WORDS_FIELD
from . import lesson_texts as texts
from .call_steps import STEPS_FIELD
from .lesson_rule import CUT_SHORT, SHEET_FIELD, YES
from .vocabulary import HOMEWORK_DONE, PACKAGE

LESSON_OP: Final[str] = "lesson"
OPEN, RECORD, CLOSE, REPORT = "open", "record", "close", "report"
ACTIONS: Final[Tuple[str, ...]] = (OPEN, RECORD, CLOSE, REPORT)
ACTION_PARAM, LINE_PARAM, EVIDENCE_PARAM = "action", "line", "evidence"
LINE_RAN_PARAM, HOMEWORK_PARAM, DAY_PARAM, WHY_PARAM = "line_ran", "homework", "day", "why"
PLAN_PARAM: Final[str] = "lesson_plan"
SHEET_PARAM: Final[str] = SHEET_FIELD
STEPS_PARAM: Final[str] = STEPS_FIELD
ASKED_ONCE: Final[str] = "asked_once"          # the one-time question asked (`ask_once.py`); the record's field too
MESSAGE_PARAM: Final[str] = "homework_message"
_OBSERVE_KEYS: Final[Tuple[str, ...]] = ("kind", "fields", "quote", "note", "about", "why")
_NAMED: Final[Tuple[str, ...]] = ("item", "can_do", "task")


@dataclass(frozen=True)
class LessonCall:
    """One lesson op: its action, the line it names ("" for none), the client day it is about, the record fields it
    reports (`ran`, `stopped`, `stopped_words`, `homework`, `next_line`, each only when given), its reason, and the
    lesson's plan or a change of it as it came (None: none was sent); `asked`: the one-time question it says was asked, as
    it names it ("": none), which the desk turns into the field of the record; `sheet`: the
    sheet of the lesson's call as it came (None: none was sent); `steps`: the task of an intake's call ("": none was sent)."""

    action: str
    line: str
    day: date
    fields: Mapping[str, str] = field(default_factory=dict)
    why: str = ""
    plan: Optional[Mapping[str, Any]] = None
    asked: str = ""
    sheet: Optional[Mapping[str, Any]] = None
    steps: str = ""


def _text(args: Mapping[str, Any], name: str) -> str:
    return str(args.get(name) or "").strip()


def _piece(args: Mapping[str, Any], name: str) -> Optional[Mapping[str, Any]]:
    """The plan or the sheet sent. One that is no object is handed on under a name nobody knows, never dropped: whoever
    reads it then says what it is made of."""
    sent = args.get(name)
    if isinstance(sent, Mapping):
        return dict(sent) if any(v not in (None, "", [], {}) for v in sent.values()) else None
    return {name: sent} if sent not in (None, "", []) else None


def parse_lesson(args: Mapping[str, Any], today: date) -> Union[LessonCall, str]:
    action = _text(args, ACTION_PARAM).lower()
    if action not in ACTIONS:
        return texts.REASON_ACTION
    ran = _text(args, LINE_RAN_PARAM).lower()
    if ran and ran not in (YES, CUT_SHORT):
        return texts.REASON_LINE_RAN
    stopped = _text(args, STOPPED_FIELD).lower()
    if stopped and stopped not in STOPPED:
        return texts.REASON_STOPPED
    day = today
    if _text(args, DAY_PARAM):
        try:
            day = date.fromisoformat(_text(args, DAY_PARAM))
        except ValueError:
            return texts.REASON_DAY
    if day > today or (day != today and action != REPORT):
        return texts.REASON_DAY
    given = {RAN_FIELD: ran, STOPPED_FIELD: stopped, STOPPED_WORDS_FIELD: _text(args, STOPPED_WORDS_FIELD),
             "homework": _text(args, HOMEWORK_PARAM), NEXT_LINE_FIELD: _text(args, NEXT_LINE_FIELD).lower()}
    asked = _text(args, ASKED_ONCE)
    return LessonCall(action, _text(args, LINE_PARAM).lower(), day, {k: v for k, v in given.items() if v},
                      _text(args, WHY_PARAM), _piece(args, PLAN_PARAM), "" if says_none(asked) else asked,
                      _piece(args, SHEET_PARAM), _steps(args))


def _fields(raw: Mapping[str, Any]) -> Dict[str, Any]:
    """The typed fields, also when they were sent beside the item's own keys; an empty one is not given."""
    inner = raw.get("fields")
    found = dict(inner) if isinstance(inner, dict) else {k: v for k, v in raw.items() if k not in _OBSERVE_KEYS}
    return {name: value for name, value in found.items() if value not in (None, "")}


def _as_known(fields: Dict[str, Any], known: Mapping[str, str]) -> Dict[str, Any]:
    """The fields with an id that differs from a known one by its case alone written as the known one."""
    return {name: known.get(str(value).strip().casefold(), value) if name in _NAMED else value
            for name, value in fields.items()}


_CLAUSE_END = re.compile(r"[,;:.!()\n]|\s[-–—]\s")
_NONE = re.compile(r"(?:.*\b(?:wants?|wanted|asked for|asks for|agreed on) )?(?:none|nothing|no)(?: homework)?(?: at all| ever| for now)?"
                   r"|without homework|[-–—]?", re.DOTALL)
_BEGINS_NONE = re.compile(r"\s*(?:none|no homework)\b", re.IGNORECASE)


def says_none(text: str) -> bool:
    clause = _CLAUSE_END.split(text.strip(), maxsplit=1)[0]
    return _NONE.fullmatch(" ".join(clause.casefold().split())) is not None


def names_none(text: str) -> bool:
    return _BEGINS_NONE.match(text) is not None or says_none(text)


def _steps(args: Mapping[str, Any]) -> str:
    sent = _text(args, STEPS_PARAM)
    return "" if _BEGINS_NONE.match(sent) or not any(c.isalnum() for c in sent) else sent


def wants_none(message: str) -> bool:
    """Whether a homework message says that the learner wants none, and is no message to them. It begins with that word:
    one that begins with a sign, such as a list's or an emoji's, is a message."""
    return message[:1].isalpha() and names_none(message)


def homework_set(record: Mapping[str, Any]) -> str:
    """The homework a lesson's record holds; "" for none, also when the record says that none was set."""
    text = str(record.get(HOMEWORK_PARAM) or "").strip()
    return "" if names_none(text) else text


def lesson_evidence(args: Mapping[str, Any], homework_of: Optional[str] = None,
                    known: Iterable[str] = ()) -> Tuple[Any, ...]:
    """The call's evidence as the coaching tool's observe items (module docstring), in order; an item that is no object
    is kept as it is, for the write to refuse by its number. `homework_of`: the lesson whose homework
    waits for an answer (`homework_kept.answered_of`): what a `homework_done` is about. `known`: the ids the unit's plan
    names, as it writes them."""
    by_case = {i.casefold(): i for i in known}
    raw = args.get(EVIDENCE_PARAM)
    found: List[Any] = []
    for item in raw if isinstance(raw, list) else [raw] if raw else []:
        if not isinstance(item, dict):
            found.append(item)
            continue
        fields, kind = _as_known(_fields(item), by_case), _text(item, "kind")
        kind = f"{PACKAGE}:{kind}" if kind and ":" not in kind else kind
        about = item.get("about") or [str(fields[name]) for name in _NAMED if name in fields]
        if not about and kind == HOMEWORK_DONE and homework_of:
            about = [homework_of]
        found.append({"op": "observe", "kind": kind, "fields": fields, "about": about,
                      "why": _text(item, "why") or texts.EVIDENCE_WHY,
                      **{name: item[name] for name in ("quote", "note") if item.get(name)}})
    return tuple(found)
