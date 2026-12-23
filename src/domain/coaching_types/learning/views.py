"""What a Learning course shows of itself (COACHING_PLATFORM_RFC §5.3.4, §5.5.5, §5.6.1): its pages (`pages.py`) and
its sections of the turn summary. Pure.

**The summary's sections**, after the kernel's own (which show the next line whole, the dates, the ids in force):

| Section | Runs | What it says |
|---|---|---|
| `learning:now` | the chat, a call's review | the stage; how many words are due today, or that it was not computed; the slower pace after a break while it is on (the chat) |
| `learning:last_lessons` | the chat | the last two lessons (`practice.last_lessons`): the day, the line, how it ended, what was taught, the homework set. Without it the tutor would not know what yesterday's lesson was. When the last lesson is older than the look-back (two weeks), it says so, with its day and the page that holds it, so that a break never reads as a course with no lesson yet |
| `learning:wishes` | a call's review | the learner's open wishes about how they are taught, which the review of a call is held against |

The daily message has none: its event already carries the day's words and the phrases of the last two lessons, and a
second list beside a small round would say how much waits. A section reads the facts alone, so none costs a read.
The budgets are bytes, room for the fullest ordinary case; the kernel cuts what exceeds one and says so. Text that a
learner or the tutor wrote is quoted as data.

What the course shows in the project block, with the unit's plan, is `typical_mistakes.py`'s.

Public interface:
    SECTIONS
    views(layers, covers) -> Views                   layers: the names of the packs' first-language layers;
                                                     covers: `typical_mistakes.Cover` of each language they serve
"""
from __future__ import annotations

from datetime import timedelta
from typing import Final, Iterable, List, Tuple

from ...code_signal import signal_value
from ...coaching.api import RECENT_DAYS, TRIAL_LINE, EntryStatus, Facts, SittingRecord, SummarySection, Views
from .pages import pages
from .practice import last_lessons
from .typical_mistakes import Cover, prompt_view
from .vocabulary import RETURN_PACE, STAGE

NOW_BUDGET: Final[int] = 300
LESSONS_BUDGET: Final[int] = 1200
WISHES_BUDGET: Final[int] = 600
_CHAT, _CALL_REVIEW = "chat", "call_review"         # the kernel's run kinds, as `render` receives them
_TEXT_CAP: Final[int] = 240                         # characters of one quoted text of a lesson's line

NO_RECENT_LESSON: Final[str] = ("the last lessons: none in the last {days} days; the latest one was on {day}, and "
                                "client/sittings/{month}.md holds it")


def _now(facts: Facts, run_kind: str) -> str:
    if run_kind not in (_CHAT, _CALL_REVIEW):
        return ""
    lines = []
    stage = facts.value(STAGE)
    if stage is not None:
        lines.append(f"- stage: {stage.fields.get('value')} (since {stage.envelope.on.isoformat()})")
    due = facts.type_facts.typed.get("words_due")
    lines.append(f"- words due today: {'not computed' if due is None else due}")
    pace = facts.value(RETURN_PACE)
    if run_kind == _CHAT and pace is not None and pace.fields.get("value") == "on":
        lines.append(f"- return pace: on since {pace.envelope.on.isoformat()}")
    return "\n".join(["the course now:", *lines])


def _lesson(lesson: SittingRecord) -> str:
    record = lesson.record
    taught = [str(item) for name in ("items", "can_dos") for item in record.get(name) or ()]
    parts = [lesson.performed_on.isoformat(), TRIAL_LINE if isinstance(lesson.line, str) else lesson.line.line,
             lesson.outcome.value if lesson.outcome is not None else "outcome unknown"]
    if taught:
        parts.append("taught " + ", ".join(taught))
    for name in ("phrases", "homework"):
        if str(record.get(name) or "").strip():
            parts.append(f"{name} {signal_value(str(record[name]), _TEXT_CAP)}")
    return "- " + " · ".join(parts)


def _last_lessons(facts: Facts, run_kind: str) -> str:
    if run_kind != _CHAT:
        return ""
    lines: List[str] = [_lesson(lesson) for lesson in last_lessons(facts)]
    if lines:
        return "\n".join(["the last lessons, the latest first:", *lines])
    last = facts.last_sitting_on        # only the lesson box makes sittings (`boxes.py`), so this is a lesson's day
    if last is None or last >= facts.day - timedelta(days=RECENT_DAYS):
        return ""
    return NO_RECENT_LESSON.format(days=RECENT_DAYS, day=last.isoformat(), month=last.strftime("%Y-%m"))


def _wishes(facts: Facts, run_kind: str) -> str:
    wishes = [f"- {w.key}: {signal_value(str(w.fields.get('value') or ''), _TEXT_CAP)}"
              for w in facts.values.get("how_coached", ()) if w.status != EntryStatus.ENDED.value]
    return "\n".join(["how the learner wants to be taught:", *wishes]) if wishes and run_kind == _CALL_REVIEW else ""


SECTIONS: Final[Tuple[SummarySection, ...]] = (
    SummarySection("learning:now", NOW_BUDGET, _now),
    SummarySection("learning:last_lessons", LESSONS_BUDGET, _last_lessons),
    SummarySection("learning:wishes", WISHES_BUDGET, _wishes),
)


def views(layers: Iterable[str], covers: Iterable[Cover] = ()) -> Views:
    return Views(pages=pages(layers), sections=SECTIONS, page_by="skill", prompt=prompt_view(covers))
