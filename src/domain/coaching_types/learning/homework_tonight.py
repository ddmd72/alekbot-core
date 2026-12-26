"""Homework that the open lesson's line names and that is not set yet, as one line of the lesson's state
(COACHING_PLATFORM_RFC §5.3.4). Pure.

Homework set in the middle of the evening is still talked over with the learner; what is not set by the end the close owes
as a message of its own, after every lesson (`homework_kept.py`). So while the lesson is open its state says that the line
names homework and that none is on the lesson's record. The line of the plan stands whole beside it, so what the homework is
is not repeated.

| The open lesson | The line |
|---|---|
| its line names homework, and none is on its record | stands |
| homework is on its record, or that they want none tonight | gone |
| a closed lesson of the same line, in this attempt at the unit, set it | none: the learner has it, and the summary says how it stands |
| its line names none, or says that there is none; the trial | none |
| the learner's homework is agreed to be none (`learning:homework`: `load`, or `rules` when it names homework, since a bare "none" there is no rule) | none |
| anything else is agreed there | stands, with it quoted: the size tonight's is to have, and evenings a rule may spare, which code cannot tell |

With no lesson open there is nothing to say, so one closed because the learner was worn out has no such line.

**What says "none"** of an agreement is a text whose first clause is that and nothing more, in English, in which the plan and the records are
written. A narrower rule is not taken for one, nor one with an exception, and what is written in other words is shown: the tutor
reads what code did not. In a line and on a lesson's record every text that begins so is one (`lesson_ops.names_none`).

Public interface:
    homework_tonight(facts) -> str              the line, "" for none
    agreed_none(facts) -> bool                  the learner's homework is agreed to be none
"""
from __future__ import annotations

import re
from typing import Any, Final, Tuple

from ...code_signal import cut_at_word, signal_value
from ...coaching.api import Facts, SittingLine
from .lesson_ops import HOMEWORK_PARAM, homework_set, names_none, says_none
from .vocabulary import HOMEWORK

NOT_SET: Final[str] = "HOMEWORK TONIGHT · the lesson's line names homework; none is on this lesson's record yet"
AGREED: Final[str] = "; agreed for homework: {agreed}"
_AGREED_CAP: Final[int] = 160
_EXCEPTED = re.compile(r"\b(?:except|unless|but|only)\b", re.IGNORECASE)


def _names_homework(value: Any) -> bool:
    """A field of the tutor's own, so of any shape."""
    return not names_none(value) if isinstance(value, str) else bool(value)


def _agreed(facts: Facts, part: str) -> str:
    held = facts.value(HOMEWORK, part)
    return str(held.fields.get("text") or "").strip() if held is not None else ""


def _agreements(facts: Facts) -> Tuple[str, str]:
    return _agreed(facts, "load"), _agreed(facts, "rules")


def agreed_none(facts: Facts) -> bool:
    """Whether the learner's homework is agreed to be none (module docstring): then no lesson owes any."""
    load, rules = _agreements(facts)
    return any(says_none(text) and not _EXCEPTED.search(text)
               for text in (load, rules if "homework" in rules.casefold() else "") if text)


def homework_tonight(facts: Facts) -> str:
    standing = facts.standing
    held = standing.open_sitting if standing is not None else None
    if standing is None or held is None or held.record.get(HOMEWORK_PARAM) or not isinstance(held.line, SittingLine):
        return ""
    if not _names_homework((standing.fields_of(held.line) or {}).get(HOMEWORK_PARAM)):
        return ""
    now = standing.id_now(held.line)
    if any(homework_set(s.record) and (s.line == held.line or now is not None and isinstance(s.line, SittingLine)
                                       and standing.id_now(s.line) == now) for s in standing.held):
        return ""
    if agreed_none(facts):
        return ""
    quoted = ", ".join(signal_value(cut_at_word(text, _AGREED_CAP), _AGREED_CAP) for text in _agreements(facts) if text)
    return NOT_SET + (AGREED.format(agreed=quoted) if quoted else "")
