"""What a Learning course shows of itself (COACHING_PLATFORM_RFC §5.3.4, §5.5.5, §5.6.1): its pages (`pages.py`, and the
mistakes usual for the first language, `typical_mistakes.py`) and its sections of the turn summary. Pure.

How the course goes is the kernel's to say (its strands: the lines, the last lessons, the learner's dates and wishes;
what a line lacks an answer to, by the lesson box's named things). What is only of the language are these sections, which
the kernel sets among its strands:

| Section | Runs | What it says |
|---|---|---|
| `learning:now` | the chat, the day's message, a call's review | the stage; in the chat the levels held, the pace the learner last asked for in a call, and the slower pace after a break, the two paces alone with a lesson open |
| `learning:marks` | the chat, and in fewer words a planning run; only while lessons are read once more after their fold, in a course whose pack has forms and phrases | that the reading says how these stand in writing, so the tutor labels none, whatever a step's text asks; what stays the tutor's. Without the instruction on `client/now.md` and in the fold, which has its own. A call's review is asked for no label, so it has no such line |
| `learning:level_count` | the chat of an intake, once its tasks of reading and of writing are in and no meeting is open, until both levels are written | what they add up to, for the moment the levels are written (`level_count.py`); on `client/now.md` and in the fold without the words on its use |
| `learning:words_due` | a call's review | how many words are due today, or that it was not computed |
| `learning:words`, `learning:kinds` | the chat, no lesson open | the words, the kinds of work (`strands.py`) |
| `learning:forms` | the same, and an ordinary day's message | the checks of forms |
| `learning:homework` | the chat, and an ordinary day's message | of the lessons without a call of their own, what came of the homework set last, or that nothing is recorded of it yet; with a lesson open the second alone |
| `learning:on_hold` | the chat | the phrases on hold, for whoever writes a call's sheet |
| `learning:call_sheet` | the chat | what the open lesson's call is for and looks for; else the sheet that waits, with what its lesson left open; the whole sheet on `client/now.md` and in the fold. In a meeting of the intake, which has no sheet, whether the task of its call is written (`call_steps.py`) |
| `learning:lesson_forms` | the chat, a lesson open | a check due on one of the line's forms, or on what its plan works on; the corner not seen of one held in part |
| `learning:lesson` | the same | the words of today |
| `learning:tasks` | the same | what the can-dos and check tasks of the plan's open parts ask for, in the pack's words |
| `learning:size` | the chat, no lesson open | how much the last lessons held, beside the length agreed (`lesson_size.py`) |
| `learning:ask_once` | the chat | the one-time questions of the plan's lines that still wait to be asked; with a lesson open those an earlier one left, its own standing in its line (`ask_once.py`) |
| `learning:call_found` | the chat; what happened in its scene also in an ordinary day's message | what the last reviewed call left for the next lesson, until one took it up, and what its review noted of its story (`call_found.py`) |
| `learning:call_unread` | every run that speaks to the learner, a small day's message and a reminder too | the sent calls nobody has read yet (`call_unread.py`), which also say so beside the plan line a call was held for |

**Under the next line**, in a chat in which a lesson may be opened, stands how each thing the line names stands with this learner
(`Views.line_state`, `line_state.py`): it is no section, since the kernel puts it with the line and never cuts it.

While the course is in its intake the words, the checks, the phrases on hold and the lessons' size rest (`Rests`, `steps.py`).

The daily message's event already carries the day's words and the phrases of the last two lessons, so no section repeats
them there; and on the way back or in a pause none but the first and the unread calls stand, since what waits is no part of that one small
thing. What the homework was stands in the chat with the lesson that set it, and in an open lesson beside its state.
What the chat and the day's message read for them beside the facts, on every run
(`strands.READS`): the words file, the labels whose check falls due first, or those of the open line's items; with no lesson open also the
labels and can-do values of the next line's things; and the evidence of two weeks, the answers back to the look-back; a call's review
reads nothing more. The budgets are bytes, room for the fullest ordinary case; the kernel cuts what exceeds one and says
so. Text that a learner or the tutor wrote is quoted as data.

Public interface:
    SECTIONS
    MARKS, MARKS_PLANNING, MARKS_ALONE               that text: the chat's, a planning run's, and what is true for every reader
    views(layers, covers, things, lessons_read=False) -> Views                   layers: the names of the packs' first-language layers;
                                                     covers: `typical_mistakes.Cover` of each language they serve;
                                                     things: what the packs know of a line's things; the half-levels
                                                     they have are those of the pages of a pack's parts;
                                                     lessons_read: whether the section `learning:marks` is there
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Final, Iterable, Tuple

from ...coaching.api import DayRow, Facts, RunKind, SittingLine, StateView, SummarySection, Views
from . import ask_once as questions
from . import call_unread, strands
from .answers_since import AnswersSince
from .assessment import assessment_going_on
from .call_found import CALL_FOUND
from .call_steps import STEPS_FIELD, of_intake
from .call_unread import UNREAD_CALL
from .lesson_rule import CourseThings
from .lesson_size import lesson_size
from .level_count import LevelSection
from .line_state import LineState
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
LEVEL_BUDGET: Final[int] = 2000             # its rule, and a line of either skill at its fullest
SIZE_BUDGET: Final[int] = 1200
HOLD_BUDGET: Final[int] = 900
SHEET_BUDGET: Final[int] = 2000             # what a call is for and six things, in an alphabet of two bytes
ASK_BUDGET: Final[int] = 900
_CHAT, _CALL_REVIEW, _DAY = RunKind.CHAT.value, RunKind.CALL_REVIEW.value, RunKind.DAY_MESSAGE.value
_NOW: Final[str] = "the course now:"
MARKS_ALONE: Final[str] = (
    "MARKS: how each form and phrase of the course (G and F ids) stands in writing is counted after the sitting from what the "
    "learner wrote, by a reading that goes through the whole talk; in speaking, from the text of a sent call of the intake.")
_NO_LABEL: Final[str] = "So write no `learning:item_label` for one in writing or from such a call"
_CONTRADICTS: Final[str] = "a second judge of the same words would only contradict it."
MARKS: Final[str] = (
    f"{MARKS_ALONE} {_NO_LABEL}, also where a step's text asks for it: {_CONTRADICTS} The reading also sets the day on which what "
    "was missed in a lesson is checked again; where a text asks for its place on a later line, give it all the same. What the count needs from you is every "
    "answer and mistake recorded with its item. A label in speaking is counted anew after a lesson's call. A first one from there, "
    "labels of other skills, and of spelling and sounds, stay yours, and so does excusing an item. To the learner `in_part` is \"one side shown\".")
MARKS_PLANNING: Final[str] = f"{MARKS_ALONE} {_NO_LABEL}, except to excuse it: {_CONTRADICTS}"
MARKS_BUDGET: Final[int] = 900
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


def _now(facts: Facts, run_kind: str) -> str:
    if run_kind not in (_CHAT, _PLANNING, _CALL_REVIEW, _DAY) or (run_kind == _DAY and facts.day_message is None):
        return ""
    lines = []
    stage, pace = facts.value(STAGE), facts.value(RETURN_PACE)
    in_lesson = facts.standing is not None and facts.standing.open_sitting is not None
    if stage is not None and not in_lesson:
        lines.append(f"- stage: {stage.fields.get('value')} (since {stage.envelope.on.isoformat()})")
    if run_kind != _CALL_REVIEW:
        levels = [f"{v.key} {v.fields.get('value')}" for v in facts.values.get(LEVEL, ()) if v.fields.get("value")]
        if levels and not in_lesson:
            lines.append(f"- levels: {', '.join(levels)}")
        asked = facts.latest_evidence.get(CALL_PACE) if run_kind in (_CHAT, _PLANNING) else None
        if asked is not None and asked.fields.get("value"):
            lines.append(f"- pace in calls: {asked.fields['value']}, as they last asked for it (in a call of "
                         f"{asked.envelope.on.isoformat()})")
        if pace is not None and pace.fields.get("value") == "on":
            lines.append(f"- return pace: on since {pace.envelope.on.isoformat()}")
    return "\n".join([_NOW, *lines]) if lines else ""


def _words_due(facts: Facts) -> str:
    """The last line of `_now` in a call's review, a section of its own since it rests in an intake; with the heading when
    `_now` has nothing to put one over."""
    due = facts.type_facts.typed.get("words_due")
    line = f"- words due today: {'not computed' if due is None else due}"
    return line if _now(facts, _CALL_REVIEW) else f"{_NOW}\n{line}"


SECTIONS: Final[Tuple[SummarySection, ...]] = (
    SummarySection("learning:now", NOW_BUDGET, _now, inside=True),
    SummarySection("learning:words_due", NOW_BUDGET, _In(_words_due, (_CALL_REVIEW,))),
    SummarySection("learning:words", WORDS_BUDGET, _In(strands.words)),
    SummarySection("learning:forms", FORMS_BUDGET, _In(strands.forms, (_CHAT, _PLANNING, _DAY))),
    SummarySection("learning:kinds", KINDS_BUDGET, _In(strands.kinds_of_work)),
    SummarySection("learning:homework", HOMEWORK_BUDGET, _In(strands.homework, (_CHAT, _PLANNING, _DAY)), inside=True),
    SummarySection("learning:lesson_forms", FORMS_BUDGET, _In(strands.lesson_forms), outside=False, inside=True),
    SummarySection("learning:lesson", LESSON_BUDGET, _In(strands.lesson), outside=False, inside=True),
    SummarySection("learning:size", SIZE_BUDGET, _In(lesson_size)),
    SummarySection("learning:ask_once", ASK_BUDGET, _In(questions.ask_once), inside=True),
    SummarySection("learning:on_hold", HOLD_BUDGET, _In(strands.on_hold_words, (_CHAT,)), inside=True),
)


@dataclass(frozen=True)
class _Marks:
    """Said only of a course with something to count: with no pack for its language no reading marks anything, and every label is
    the tutor's."""

    things: CourseThings
    chat: str
    planning: str

    def __call__(self, facts: Facts, run_kind: str) -> str:
        said = {_CHAT: self.chat, _PLANNING: self.planning}.get(run_kind, "")
        return said if said and self.things.bricks_of(facts) else ""


def _marks_section(things: CourseThings) -> SummarySection:
    return SummarySection("learning:marks", MARKS_BUDGET, _Marks(things, MARKS, MARKS_PLANNING), inside=True, kept=True,
                          whole=_Marks(things, MARKS_ALONE, MARKS_ALONE))


def _steps_state(facts: Facts) -> str:
    """Of the open meeting of an intake, whether the task of its call is on its record; whoever is in the talk wrote it."""
    held = facts.standing.open_sitting if facts.standing is not None else None
    if held is None or not of_intake(held.line, "intake" if assessment_going_on(facts) else ""):
        return ""
    return f"TASK OF THIS MEETING'S CALL ({STEPS_FIELD}): {'written' if held.record.get(STEPS_FIELD) else 'not written yet'}"


def _call_sheet(facts: Facts) -> str:
    return _steps_state(facts) or strands.call_sheet(facts)


def _whole_call_sheet(facts: Facts) -> str:
    return _steps_state(facts) or strands.whole_call_sheet(facts)


SHEET_SECTION: Final[SummarySection] = SummarySection(
    "learning:call_sheet", SHEET_BUDGET, _In(_call_sheet, (_CHAT,)), inside=True, whole=_In(_whole_call_sheet, (_CHAT,)))


def _beside_line(facts: Facts, line: SittingLine) -> str:
    return "; ".join(said for said in (
        questions.beside_line(facts, line), call_unread.beside_line(facts, line), strands.beside_line(facts, line)) if said)


def views(layers: Iterable[str], covers: Iterable[Cover] = (), things: CourseThings = CourseThings(()),
          lessons_read: bool = False) -> Views:
    tasks = SummarySection("learning:tasks", TASKS_BUDGET, _In(strands.Tasks(things)), outside=False, inside=True)
    level = SummarySection("learning:level_count", LEVEL_BUDGET, _In(LevelSection(things), (_CHAT,)),
                           whole=_In(LevelSection(things, whole=True), (_CHAT,)))
    held = {half for pack in things.packs for half in pack.halves}
    halves = tuple(half for half in HALVES if half in held)
    return Views(pages=(mistakes_page(covers, halves), *pages(layers, halves, AnswersSince(things))), sections=(
        *SECTIONS[:1], level, *([_marks_section(things)] if lessons_read else []), *SECTIONS[1:], tasks, CALL_FOUND, UNREAD_CALL, SHEET_SECTION),
                 page_by="skill", state=StateView(reads=strands.READS), beside_line=_beside_line, line_state=LineState(things))
