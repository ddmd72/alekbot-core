"""What a Learning course shows of itself (COACHING_PLATFORM_RFC §5.3.4, §5.5.5, §5.6.1): its pages (`pages.py`, and the
mistakes usual for the first language, `typical_mistakes.py`) and its sections of the turn summary. Pure.

How the course goes is the kernel's to say (its strands: the lines, the last lessons, the learner's dates and wishes;
what a line lacks an answer to, by the lesson box's named things). What is only of the language are these sections, which
the kernel sets among its strands:

| Section | Runs | What it says |
|---|---|---|
| `learning:now` | the chat, the day's message, a call's review | the stage; in the chat the levels held, the pace the learner last asked for in a call, with the lines planned before that whose calls would begin at another, and the slower pace after a break, the two paces alone with a lesson open; in a call's review how many words are due today, or that it was not computed |
| `learning:words`, `learning:kinds` | the chat, no lesson open | the words, the kinds of work (`strands.py`) |
| `learning:forms` | the same, and an ordinary day's message | the checks of forms |
| `learning:homework` | the chat, and an ordinary day's message | what came of the homework set last, or that nothing is recorded of it yet; with a lesson open the second alone |
| `learning:lesson` | the chat, a lesson open | the words of today, a check due on one of the line's forms |
| `learning:tasks` | the same | what the can-dos and check tasks of the plan's open parts ask for, in the pack's words |
| `learning:size` | the chat, no lesson open | how much the last lessons held, beside the length agreed (`lesson_size.py`) |
| `learning:ask_once` | the chat | the one-time questions of the plan's lines that still wait to be asked; with a lesson open those an earlier one left, its own standing in its line (`ask_once.py`) |
| `learning:call_found` | the chat; what happened in its scene also in an ordinary day's message | what the last reviewed call left for the next lesson, until one took it up, and what its review noted of its story (`call_found.py`) |
| `learning:call_unread` | every run that speaks to the learner, a small day's message and a reminder too | the sent calls nobody has read yet (`call_unread.py`), which also say so beside the plan line a call was held for |

The daily message's event already carries the day's words and the phrases of the last two lessons, so no section repeats
them there; and on the way back or in a pause none but the first and the unread calls stand, since what waits is no part of that one small
thing. What the homework was stands in the chat with the lesson that set it, and in an open lesson beside its state.
What the chat and the day's message read for them beside the facts, on every run
(`strands.READS`): the words file, the labels whose check falls due first, or those of the open line's items, and the evidence
of two weeks; a call's review
reads nothing more. The budgets are bytes, room for the fullest ordinary case; the kernel cuts what exceeds one and says
so. Text that a learner or the tutor wrote is quoted as data.

Public interface:
    SECTIONS
    views(layers, covers, things) -> Views                   layers: the names of the packs' first-language layers;
                                                     covers: `typical_mistakes.Cover` of each language they serve;
                                                     things: what the packs know of a line's things; the half-levels
                                                     they have are those of the pages of a pack's parts
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Final, Iterable, Tuple

from ...coaching.api import DayRow, EvidenceRecord, Facts, RunKind, SittingLine, StateView, SummarySection, Views
from . import ask_once as questions
from . import call_unread, strands
from .call_found import CALL_FOUND
from .call_scene import scene_text
from .call_unread import UNREAD_CALL
from .lesson_rule import CourseThings
from .lesson_size import lesson_size
from .pack import HALVES
from .pages import pages
from .typical_mistakes import Cover, mistakes_page
from .vocabulary import CALL_PACE, LEVEL, RETURN_PACE, STAGE

WORDS_BUDGET: Final[int] = 1300
FORMS_BUDGET: Final[int] = 600
KINDS_BUDGET: Final[int] = 400
LESSON_BUDGET: Final[int] = 1200
TASKS_BUDGET: Final[int] = 1000             # six tasks of the common length
HOMEWORK_BUDGET: Final[int] = 1500      # a message still to be given stands whole
NOW_BUDGET: Final[int] = 800
SIZE_BUDGET: Final[int] = 900
ASK_BUDGET: Final[int] = 900
_CHAT, _CALL_REVIEW, _DAY = RunKind.CHAT.value, RunKind.CALL_REVIEW.value, RunKind.DAY_MESSAGE.value
_PLANNING = RunKind.PLANNING.value          # decides what comes next as a chat does, and reads the same


@dataclass(frozen=True)
class _In:
    """A section of the runs named, of the day's message on an ordinary day alone. Compared by what it renders, so that two
    descriptors of one package are equal."""

    render: Callable[[Facts], str]
    runs: Tuple[str, ...] = (_CHAT, _PLANNING)

    def __call__(self, facts: Facts, run_kind: str) -> str:
        if run_kind not in self.runs or (run_kind == _DAY and (
                facts.day_message is None or facts.day_message.row is not DayRow.PRACTICE)):
            return ""
        return self.render(facts)


def _planned_before(facts: Facts, asked: EvidenceRecord) -> str:
    """The lines with a scene whose `pace` was planned before the learner asked for another, those still to come; with none
    left, the one the unit's final task takes its way of talking from (`call_course`), the last with a `call` before the last with a
    `practice`. A call goes by its
    line, so nothing but a new version of the plan brings the wish into it. A version saved since is the coach's own word."""
    standing = facts.standing
    plan = standing.plan if standing is not None and standing.unit else None
    if standing is None or plan is None or plan.envelope.at >= asked.envelope.at:
        return ""
    scenes = [(f"{plan.for_}:l{n}", line) for n, line in enumerate(plan.outline, start=1) if scene_text(line)]
    ahead = {line_id for line_id, _ in standing.ahead}
    last = [of for of in scenes if of[1].get("call")] or scenes
    coming = [of for of in scenes if of[0] in ahead] if ahead or standing.open_sitting is not None else last[-1:]
    other = [f"{line_id} {line['pace']}" for line_id, line in coming if line.get("pace") not in (None, "", asked.fields["value"])]
    return (f"; planned before that with another pace: {', '.join(other)}; a call begins at its line's pace until a new "
            "version of the unit's plan changes it (coach-call-brief)") if other else ""


def _now(facts: Facts, run_kind: str) -> str:
    if run_kind not in (_CHAT, _PLANNING, _CALL_REVIEW, _DAY) or (run_kind == _DAY and facts.day_message is None):
        return ""
    lines = []
    stage, pace = facts.value(STAGE), facts.value(RETURN_PACE)
    in_lesson = facts.standing is not None and facts.standing.open_sitting is not None
    if stage is not None and not in_lesson:
        lines.append(f"- stage: {stage.fields.get('value')} (since {stage.envelope.on.isoformat()})")
    if run_kind == _CALL_REVIEW:
        due = facts.type_facts.typed.get("words_due")
        lines.append(f"- words due today: {'not computed' if due is None else due}")
    else:
        levels = [f"{v.key} {v.fields.get('value')}" for v in facts.values.get(LEVEL, ()) if v.fields.get("value")]
        if levels and not in_lesson:
            lines.append(f"- levels: {', '.join(levels)}")
        asked = facts.latest_evidence.get(CALL_PACE) if run_kind in (_CHAT, _PLANNING) else None
        if asked is not None and asked.fields.get("value"):
            lines.append(f"- pace in calls: {asked.fields['value']}, as they last asked for it (in a call of "
                         f"{asked.envelope.on.isoformat()}){_planned_before(facts, asked)}")
        if pace is not None and pace.fields.get("value") == "on":
            lines.append(f"- return pace: on since {pace.envelope.on.isoformat()}")
    return "\n".join(["the course now:", *lines]) if lines else ""


SECTIONS: Final[Tuple[SummarySection, ...]] = (
    SummarySection("learning:now", NOW_BUDGET, _now, inside=True),
    SummarySection("learning:words", WORDS_BUDGET, _In(strands.words)),
    SummarySection("learning:forms", FORMS_BUDGET, _In(strands.forms, (_CHAT, _PLANNING, _DAY))),
    SummarySection("learning:kinds", KINDS_BUDGET, _In(strands.kinds_of_work)),
    SummarySection("learning:homework", HOMEWORK_BUDGET, _In(strands.homework, (_CHAT, _PLANNING, _DAY)), inside=True),
    SummarySection("learning:lesson", LESSON_BUDGET, _In(strands.lesson), outside=False, inside=True),
    SummarySection("learning:size", SIZE_BUDGET, _In(lesson_size)),
    SummarySection("learning:ask_once", ASK_BUDGET, _In(questions.ask_once), inside=True),
)


def _beside_line(facts: Facts, line: SittingLine) -> str:
    return "; ".join(said for said in (questions.beside_line(facts, line), call_unread.beside_line(facts, line)) if said)


def views(layers: Iterable[str], covers: Iterable[Cover] = (), things: CourseThings = CourseThings(())) -> Views:
    tasks = SummarySection("learning:tasks", TASKS_BUDGET, _In(strands.Tasks(things)), outside=False, inside=True)
    held = {half for pack in things.packs for half in pack.halves}
    halves = tuple(half for half in HALVES if half in held)
    return Views(pages=(mistakes_page(covers, halves), *pages(layers, halves)), sections=(*SECTIONS, tasks, CALL_FOUND, UNREAD_CALL),
                 page_by="skill", state=StateView(reads=strands.READS), beside_line=_beside_line)
