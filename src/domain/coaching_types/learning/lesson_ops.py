"""`learner_record`'s op `lesson`, parsed (COACHING_PLATFORM_RFC §5.6.2). Pure: what the tutor sent, as the lesson's desk
(`services/coaching_types/learning/lesson_desk.py`) takes it. What each action does in each state of the evening is the
desk's table.

The evidence of a call is read apart from everything else in it (`lesson_evidence`), so a call whose other fields do not
read still gives the answers it brought. An item of it is the coaching tool's observe: its kind, its fields, a quote and
a note. Code fills what the tutor need not say: the op, the reason when none is given, the kind's package prefix, and
what the evidence is about when nothing is named (the item, can-do or task it answers; the lesson whose homework it is),
so the same turn run again finds each piece by what it is about, never one piece for another.

This module holds the shape and the parse of one op, waiving the one-public-class rule (RFC §4.1).

Public interface:
    LESSON_OP, ACTIONS (OPEN, RECORD, CLOSE, REPORT), the parameters' names
    LessonCall(action, line, day, fields, why)
    parse_lesson(args, today) -> LessonCall | str          why it does not read
    lesson_evidence(args, homework_of, known) -> tuple of observe items
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, Final, Iterable, List, Mapping, Optional, Tuple, Union

from ...coaching.api import NEXT_LINE_FIELD
from . import lesson_texts as texts
from .lesson_rule import CUT_SHORT, YES
from .vocabulary import HOMEWORK_DONE, PACKAGE

LESSON_OP: Final[str] = "lesson"
OPEN, RECORD, CLOSE, REPORT = "open", "record", "close", "report"
ACTIONS: Final[Tuple[str, ...]] = (OPEN, RECORD, CLOSE, REPORT)
ACTION_PARAM, LINE_PARAM, EVIDENCE_PARAM = "action", "line", "evidence"
LINE_RAN_PARAM, HOMEWORK_PARAM, DAY_PARAM, WHY_PARAM = "line_ran", "homework", "day", "why"
_OBSERVE_KEYS: Final[Tuple[str, ...]] = ("kind", "fields", "quote", "note", "about", "why")
_NAMED: Final[Tuple[str, ...]] = ("item", "can_do", "task")


@dataclass(frozen=True)
class LessonCall:
    """One lesson op: its action, the line it names ("" for none), the client day it is about, the record fields it
    reports (`ran`, `homework`, `next_line`, each only when given) and its reason."""

    action: str
    line: str
    day: date
    fields: Mapping[str, str] = field(default_factory=dict)
    why: str = ""


def _text(args: Mapping[str, Any], name: str) -> str:
    return str(args.get(name) or "").strip()


def parse_lesson(args: Mapping[str, Any], today: date) -> Union[LessonCall, str]:
    action = _text(args, ACTION_PARAM).lower()
    if action not in ACTIONS:
        return texts.REASON_ACTION
    ran = _text(args, LINE_RAN_PARAM).lower()
    if ran and ran not in (YES, CUT_SHORT):
        return texts.REASON_LINE_RAN
    day = today
    if _text(args, DAY_PARAM):
        try:
            day = date.fromisoformat(_text(args, DAY_PARAM))
        except ValueError:
            return texts.REASON_DAY
    if day > today or (day != today and action != REPORT):
        return texts.REASON_DAY
    given = {"ran": ran, "homework": _text(args, HOMEWORK_PARAM), NEXT_LINE_FIELD: _text(args, NEXT_LINE_FIELD).lower()}
    return LessonCall(action, _text(args, LINE_PARAM).lower(), day, {k: v for k, v in given.items() if v},
                      _text(args, WHY_PARAM))


def _fields(raw: Mapping[str, Any]) -> Dict[str, Any]:
    """The typed fields, also when they were sent beside the item's own keys; an empty one is not given."""
    inner = raw.get("fields")
    found = dict(inner) if isinstance(inner, dict) else {k: v for k, v in raw.items() if k not in _OBSERVE_KEYS}
    return {name: value for name, value in found.items() if value not in (None, "")}


def _as_known(fields: Dict[str, Any], known: Mapping[str, str]) -> Dict[str, Any]:
    """The fields with an id that differs from a known one by its case alone written as the known one."""
    return {name: known.get(str(value).strip().casefold(), value) if name in _NAMED else value
            for name, value in fields.items()}


def lesson_evidence(args: Mapping[str, Any], homework_of: Optional[str] = None,
                    known: Iterable[str] = ()) -> Tuple[Any, ...]:
    """The call's evidence as the coaching tool's observe items (module docstring), in order; an item that is no object
    is kept as it is, for the write to refuse by its number. `homework_of`: the lesson before this one, whose homework a
    `homework_done` is about. `known`: the ids the unit's plan names, as it writes them."""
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
