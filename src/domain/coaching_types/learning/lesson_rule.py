"""The lesson's rule (COACHING_PLATFORM_RFC §5.5.5, §5.6.2): what a close decides about the line a lesson runs, what was
taught, and the line after it. Pure.

A line is `done` when it was taught to its end: the tutor says so, and the record shows it. It never says that the
learner has learnt it. An item answered wrongly, or tried and not managed (`not_done`), counts as taught, since it was
gone through; what the learner can do is what the evidence says, and a weak item comes back by its own check.

**What a close decides.** An item is answered when a verdict, an error, an attempt at a can-do, a task's step or a check
task of this lesson names it. "The line's items are covered" when each was answered in this lesson or is on the record of
an earlier lesson that counts toward the same line (`SittingView.earlier`, the kernel's), at least one of them in this
one. A line that names no item, and the trial, are covered by any one piece of the learner's work in this lesson, or by
a phrase added in it.

| Who closes, and what was said | Outcome | Items recorded as taught | `ran` |
|---|---|---|---|
| the phrase sheet | judged as the tutor's `ran: yes`: sending it says that the line was run, and nothing more | as below | `yes` |
| the tutor, `ran: yes`, covered | `done` | the line's items answered | as said |
| the tutor, `ran: yes`, not covered | `partial`, flagged `yes_kept_partial`; `missing` names what has no answer | the same | as said |
| the tutor, `ran: cut_short`, or not saying | `partial` | the same | as said, or none |
| a pause | `partial` (the kernel's) | the same | `cut_short` |
| the day's end, something recorded in the lesson | `partial` | the same | `cut_short` |
| the day's end, nothing recorded | `unknown`: whether there was a lesson is asked, never guessed | none | none |
| an amendment | judged as the tutor's close, with everything the lesson holds now | the line's items answered | as it stands |

"Something recorded" is any evidence of the lesson, or a phrase added in it. The can-dos taught are those answered. The
phrases, their ids, the homework and the next line are on the record as they were given: the rule leaves them.

**What a line takes** of the day's answers (`takes`): a lesson that closed keeps these from a later lesson of that day;
every other one stays free for the line that names its item, whichever lesson was open when it was given.

| An answer | A line that names items, can-dos or check tasks | A line that names none |
|---|---|---|
| names an id of the line | taken | none is |
| names any other id | left: it is another line's | left: a line that names it later must not ask for it again |
| names no id (a sample, the homework) | taken | taken |

A line is read in the plan version it ran. The trial, and a lesson of another unit, take every answer (the kernel's).

What is left still counts for the lesson it was given in, where that lesson's line can use it: a line without items is
covered by it. So an answer may count in two lessons of a day, and is never asked for twice.

**The line after** is the one the tutor names (`next_line`), else the next of the plan; none after the last, and none for
the trial. When the pointer moves at all is the kernel's (`sittings.py`): never by an amendment that leaves the line
undone, never back.

What always holds: no line is `done` without the tutor's yes or the sheet, and none while one of its items has no answer
anywhere; the items recorded are the line's own, and each was answered.

Public interface:
    LESSON_RULE
    SHEET, TUTOR                     the closers; YES, CUT_SHORT  the values of `ran`
    missing(view) -> tuple of ids    the line's items with no answer in this lesson or an earlier one that counts
    named_by(fields) -> tuple of ids                   every id a plan line's fields name
    beside(view, written) -> tuple of ids              what the evidence `written` answers that the line does not name
    counts(view, written) -> bool                      whether any of `written` is work on the lesson's line
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Collection, Dict, Final, FrozenSet, Mapping, Optional, Tuple

from ...coaching.api import (NEXT_LINE_FIELD, Flag, Opener, Outcome, SittingEvidence, SittingLine, SittingRule, SittingView,
                             Verdict)
from .vocabulary import HOMEWORK_DONE, SENT_CALL_ORIGIN

SHEET: Final[str] = "sheet"
TUTOR: Final[str] = "tutor"
YES: Final[str] = "yes"
CUT_SHORT: Final[str] = "cut_short"
_DAY_END, _PAUSE = "day_end", "pause"
_NAMES: Final[Tuple[str, ...]] = ("item", "can_do", "task")      # the evidence fields that name what was answered


def _answered(view: SittingView, *names: str) -> Tuple[str, ...]:
    """The ids the lesson's evidence names in the fields `names`, each once, in the order answered."""
    found = [str(e.fields[name]) for e in view.evidence for name in names if e.fields.get(name)]
    return tuple(dict.fromkeys(found))


def _items(view: SittingView) -> Tuple[str, ...]:
    return tuple(view.line_fields.get("items") or ())


def missing(view: SittingView) -> Tuple[str, ...]:
    """The line's items with no answer (module docstring), in the line's order."""
    known = set(_answered(view, *_NAMES))
    known.update(item for lesson in view.earlier for item in lesson.record.get("items") or ())
    return tuple(item for item in _items(view) if item not in known)


def named_by(fields: Mapping[str, Any]) -> Tuple[str, ...]:
    return tuple(str(i) for name in ("items", "can_dos", "check_tasks") for i in fields.get(name) or ())


def beside(view: SittingView, written: Collection[str]) -> Tuple[str, ...]:
    """The ids answered in the evidence `written` (its ids) that the line does not name; none for a line that names no
    item, which any answer is part of."""
    if not _items(view):
        return ()
    answered = _answered(replace(view, evidence=tuple(e for e in view.evidence if e.id in written)), *_NAMES)
    return tuple(i for i in answered if i not in named_by(view.line_fields))


def _named(e: SittingEvidence) -> FrozenSet[str]:
    return frozenset(str(e.fields[name]) for name in _NAMES if e.fields.get(name))


def _takes(line_fields: Mapping[str, Any], evidence: SittingEvidence) -> bool:
    return _named(evidence) <= set(named_by(line_fields))


def counts(view: SittingView, written: Collection[str]) -> bool:
    """Whether any of the evidence `written` (its ids) is work on the lesson's line: homework is of the lesson before."""
    return any(not _items(view) or _takes(view.line_fields, e) for e in view.evidence
               if e.id in written and e.kind != HOMEWORK_DONE)


def _phrases(view: SittingView) -> bool:
    return bool(view.record.get("words") or view.record.get("phrases"))


def _covered(view: SittingView) -> bool:
    items = _items(view)
    if not items:
        return _phrases(view) or any(e.kind != HOMEWORK_DONE for e in view.evidence)
    return bool(set(items) & set(_answered(view, *_NAMES))) and not missing(view)


def _judge(view: SittingView) -> Verdict:
    items, answered = _items(view), _answered(view, *_NAMES)
    # A line that names no item is recorded by whatever pack items were answered in it.
    taught = tuple(i for i in items if i in answered) if items else _answered(view, "item")
    record: Dict[str, Any] = {"items": taught or None, "can_dos": _answered(view, "can_do") or None}   # None: cleared
    if view.closer in (_DAY_END, _PAUSE):
        if view.closer == _DAY_END and not (view.evidence or _phrases(view)):
            return Verdict(Outcome.UNKNOWN, record)
        return Verdict(Outcome.PARTIAL, {**record, "ran": CUT_SHORT})
    if view.closer == SHEET:
        record["ran"] = YES
    elif view.record.get("ran") != YES:
        return Verdict(Outcome.PARTIAL, record)
    return Verdict(Outcome.DONE, record) if _covered(view) else Verdict(Outcome.PARTIAL, record, (Flag.YES_KEPT_PARTIAL,))


def _advance(view: SittingView, verdict: Verdict) -> Optional[str]:
    named = view.record.get(NEXT_LINE_FIELD)
    if named in view.lines:
        return str(named)
    if not isinstance(view.line, SittingLine) or view.line.line not in view.lines:
        return None
    after = view.lines[view.lines.index(view.line.line) + 1:]
    return after[0] if after else None


LESSON_RULE: Final[SittingRule] = SittingRule(
    opens_on=(Opener("lesson", "chat"), Opener("lesson", "intake"), Opener("phrase_or_sheet", "fallback"),
              Opener("call_review", SENT_CALL_ORIGIN)),
    judge=_judge, advance=_advance, takes=_takes)
