"""The lesson's rule (COACHING_PLATFORM_RFC §5.5.5, §5.6.2): what a close decides about the line a lesson runs, what was
taught, and the line after it. Pure.

A line is `done` when it was taught to its end: the tutor says so, and the record shows it. It never says that the
learner has learnt it. An item answered wrongly, or tried and not managed (`not_done`), counts as taught, since it was
gone through; what the learner can do is what the evidence says, and a weak item comes back by its own check.

**What a close decides.** An item is answered when a verdict, an error, an attempt at a can-do, a task's step or a check
task of this lesson names it. "The line's items are covered" when each was answered in this lesson or is on the record of
an earlier lesson that counts toward the same line (`SittingView.earlier`, the kernel's), at least one of them in this
one. A line that names no item, and the trial, are covered by any one piece of the learner's work in this lesson.

| Who closes, and what was said | Outcome | Items recorded as taught | `ran` |
|---|---|---|---|
| the phrase sheet | `done`: sending it is the tutor's word that the lesson ended | all the line's | `yes` |
| the tutor, `ran: yes`, covered | `done` | the line's items answered | as said |
| the tutor, `ran: yes`, not covered | `partial`, flagged `yes_kept_partial`; `missing` names what has no answer | the same | as said |
| the tutor, `ran: cut_short`, or not saying | `partial` | the same | as said, or none |
| a pause | `partial` (the kernel's) | the same | `cut_short` |
| the day's end, something recorded in the lesson | `partial` | the same | `cut_short` |
| the day's end, nothing recorded | `unknown`: whether there was a lesson is asked, never guessed | none | none |
| an amendment of a lesson the sheet closed | `done`, unless it says `cut_short` | all the line's | as it stands |
| any other amendment | judged as the tutor's close, with everything the lesson holds now | the line's items answered | as it stands |

"Something recorded" is any evidence of the lesson, or a phrase added in it. The can-dos taught are those answered. The
phrases, their ids, the homework and the next line are on the record as they were given: the rule leaves them.

**The line after** is the one the tutor names (`next_line`), else the next of the plan; none after the last, and none for
the trial. When the pointer moves at all is the kernel's (`sittings.py`): never by an amendment that leaves the line
undone, never back.

What always holds: no line is `done` without the tutor's yes or the sheet; none by the tutor's yes while one of its items
has no answer anywhere; the items recorded are the line's own.

Public interface:
    LESSON_RULE
    SHEET, TUTOR                     the closers; YES, CUT_SHORT  the values of `ran`
    missing(view) -> tuple of ids    the line's items with no answer in this lesson or an earlier one that counts
"""
from __future__ import annotations

from typing import Any, Dict, Final, Optional, Tuple

from ...coaching.api import (NEXT_LINE_FIELD, Flag, Opener, Outcome, SittingLine, SittingRule, SittingView, Verdict)
from .vocabulary import HOMEWORK_DONE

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


def _covered(view: SittingView) -> bool:
    items = _items(view)
    if not items:
        return any(e.kind != HOMEWORK_DONE for e in view.evidence)
    return bool(set(items) & set(_answered(view, *_NAMES))) and not missing(view)


def _judge(view: SittingView) -> Verdict:
    items, answered, ran = _items(view), _answered(view, *_NAMES), view.record.get("ran")
    by_sheet = (view.closer or view.closed_by) == SHEET and ran != CUT_SHORT
    # A line that names no item is recorded by whatever pack items were answered in it.
    taught = tuple(i for i in items if by_sheet or i in answered) if items else _answered(view, "item")
    record: Dict[str, Any] = {"items": taught or None, "can_dos": _answered(view, "can_do") or None}   # None: cleared
    if by_sheet:
        return Verdict(Outcome.DONE, {**record, "ran": YES})
    if view.closer in (_DAY_END, _PAUSE):
        held = bool(view.evidence or view.record.get("words") or view.record.get("phrases"))
        if view.closer == _DAY_END and not held:
            return Verdict(Outcome.UNKNOWN, record)
        return Verdict(Outcome.PARTIAL, {**record, "ran": CUT_SHORT})
    if ran != YES:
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
    opens_on=(Opener("lesson", "chat"), Opener("lesson", "intake"), Opener("phrase_or_sheet", "fallback")),
    judge=_judge, advance=_advance)
