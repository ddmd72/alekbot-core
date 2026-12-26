"""What code reads back from a kept call file, and the part it writes for the call's task (COACHING_PLATFORM_RFC §5.3.1,
§5.6.2). Pure: stdlib and domain.

A sent call is kept as the file `call_text_markdown.render_call_text_file` writes, with the parts code adds under it: the
call's sheet or its task, when it had one, and, in the file of a call that was given words to say, those words last
(`tutor_call_review_texts.with_must_say`). Three things are read back:

- **The learner's own lines**, the only words a review may quote as theirs. The renderer writes each of them as one line
  that opens with `> `, and never opens another line so: what the voice partner said, whatever it begins with, is not
  among them, nor is the title, the time or a part of code's. A quote's place then counts within these lines.
- **The call's task**: as the call was given it, with the plan line and version it is of, when it is a line's
  (`call_course.py` says which calls get another). The review judges against it and not against what the course has
  reached by then, so a line taught in the chat between the call and its review never puts another task in its place. The
  part is read only where code writes it, as the last of the file or right before the words, in its own exact form. Nothing
  said in one turn can form it, and nothing said earlier in the call is read for it.
- **The call's sheet** (`OpenedSheet`), of a call that played a lesson's: with the lesson's key, by which its review finds the
  lesson whatever the day, and the plan line. Its part stands before the task's place, in its own exact form too. It is
  written for the review alone; the copy of the call that the learner's channel holds goes without it, since it tells the
  surprise.

A task may be a measure (`call_measure.py`); a check's also names the check tasks of its line, which the review scores. A
task of no plan line is one, or a talk or a scene that measures nothing, or a `practice`: a scene the learner plays at their own will beside the lessons, evidence and
never a lesson. A revision from before practices reads a file with one as a call without a task, which is what it is to the
course.

Public interface:
    TASK_MAX, TASK_FIELD                    TASK_FIELD, SHEET_OPENED: where a run's file carries the task and the sheet
                                            (`RunFile.about`)
    CallTask(text, line, measure=None, checks=(), practice=False)   `line` None: a task of no plan line
                                .to_record() -> dict, CallTask.from_record(value) -> Optional[CallTask]
    with_task(text, task) -> str
    task_of(text) -> Optional[CallTask]
    with_sheet(text, opened) -> str             before `with_task`
    opened_of(text) -> Optional[OpenedSheet]
    opened_record(opened) -> dict, opened_from(value) -> Optional[OpenedSheet]      as an opening and a run's file carry it
    line_words(line) -> str, line_from(words) -> Optional[SittingLine]       how a file, and code's mark of it, name a plan line
    learner_lines(text) -> str
    longest_line(lines) -> str                  the line of `learner_lines` that stands for the call as a whole
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, Final, Optional, Tuple

from ...coaching.api import SittingLine
from .call_measure import Measure
from .call_talk import CALL_MAX
from .lesson_sheet import OpenedSheet, sheet_of, sheet_text
from .tutor_call_review_texts import MUST_SAY_HEADING, TASK_HEADING

TASK_MAX: Final[int] = CALL_MAX         # a task is at most what a plan line's `call` part holds
TASK_FIELD: Final[str] = "task"
SHEET_OPENED: Final[str] = "sheet"
SHEET_HEADING: Final[str] = "**The call's sheet**"
_RULE = "\n---\n"
_SAID = "> "
_NO_LINE = "of no plan line"
_PRACTICE_LINE = f"{_NO_LINE}, a practice"
_PLAN_LINE = r"(?P<line>\S+) \((?P<plan>\S+), version (?P<version>\d+), attempt (?P<attempt>\d+)\)"
_TASK_LINE = re.compile(rf"- (?:{_PLAN_LINE}|{_NO_LINE}(?P<practice>, a practice)?): (?P<text>\".*\")"
                        r"(?:\n- a measure, (?P<measure>\S+): (?P<checks>\[.*\]))?")
_SHEET_LINE = re.compile(rf"- (?P<lesson>\S+), {_PLAN_LINE}: (?P<sheet>\{{.*\}})")
_LESSON, _SHEET, _OF = "lesson", "sheet", "of"
_TEXT, _LINE, _PLAN, _VERSION, _ATTEMPT = "text", "line", "plan", "version", "attempt"
_MEASURE, _CHECKS, _PRACTICE = "measure", "checks", "practice"


def _stamped(line: str, plan: str, version: int, attempt: int) -> SittingLine:
    return SittingLine(plan, version, line.rpartition(":")[0], attempt, line)


@dataclass(frozen=True)
class CallTask:
    """The task a call was given; the plan line it is part of, if any, stamped with the plan's version and the unit's
    attempt (a line's id names another line once the unit is planned again); and what it measures, if it is a measure."""

    text: str
    line: Optional[SittingLine]
    measure: Optional[Measure] = None
    checks: Tuple[str, ...] = ()
    practice: bool = False

    def to_record(self) -> Dict[str, Any]:
        of_line = {_LINE: self.line.line, _PLAN: self.line.plan, _VERSION: self.line.version,
                   _ATTEMPT: self.line.attempt} if self.line is not None else {}
        measure = {_MEASURE: self.measure.value, _CHECKS: list(self.checks)} if self.measure is not None else {}
        return {_TEXT: self.text, **of_line, **measure, **({_PRACTICE: True} if self.practice else {})}

    @staticmethod
    def from_record(value: Any) -> Optional["CallTask"]:
        """The task `to_record` wrote; None for any other shape (never repaired)."""
        if not isinstance(value, dict):
            return None
        text = value.get(_TEXT)
        if not (isinstance(text, str) and text):
            return None
        held: Optional[SittingLine] = None
        if {_LINE, _PLAN, _VERSION, _ATTEMPT} & set(value):
            line, plan, version, attempt = (value.get(k) for k in (_LINE, _PLAN, _VERSION, _ATTEMPT))
            if not (isinstance(line, str) and line and isinstance(plan, str) and plan):
                return None
            if type(version) is not int or type(attempt) is not int:
                return None
            held = _stamped(line, plan, version, attempt)
        if value.get(_PRACTICE) is True:
            return CallTask(text, None, practice=True) if set(value) == {_TEXT, _PRACTICE} else None
        if _MEASURE not in value and _CHECKS not in value:
            return CallTask(text, held)
        return _measured(CallTask(text, held), value.get(_MEASURE), value.get(_CHECKS))


def _measured(task: CallTask, measure: Any, checks: Any) -> Optional[CallTask]:
    """`task` as a measure; None when the two do not read as one."""
    if measure not in {m.value for m in Measure} or not isinstance(checks, list) or not all(
            isinstance(c, str) and c for c in checks):
        return None
    return CallTask(task.text, task.line, Measure(measure), tuple(checks))


def line_words(line: SittingLine) -> str:
    return f"{line.line} ({line.plan}, version {line.version}, attempt {line.attempt})"


def line_from(words: str) -> Optional[SittingLine]:
    """The plan line `line_words` wrote; None for any other text."""
    found = re.fullmatch(_PLAN_LINE, words)
    return _of_match(found) if found is not None else None


def _of_match(found: "re.Match[str]") -> SittingLine:
    return _stamped(found["line"], found["plan"], int(found["version"]), int(found["attempt"]))


def with_task(text: str, task: Optional[CallTask]) -> str:
    """The call file with the task's part under it; the file as it is without one."""
    if task is None:
        return text
    held = task.line
    of = line_words(held) if held is not None else _PRACTICE_LINE if task.practice else _NO_LINE
    part = [f"- {of}: {json.dumps(' '.join(task.text.split()), ensure_ascii=False)}"]
    if task.measure is not None:
        part.append(f"- a measure, {task.measure.value}: {json.dumps(list(task.checks), ensure_ascii=False)}")
    return "\n".join([text.rstrip("\n"), "", "---", "", TASK_HEADING, "", *part]) + "\n"


def task_of(text: str) -> Optional[CallTask]:
    """The task the kept file `text` names; None when it names none. Its part stands right before the words due, or is the
    last of the file."""
    before, last, _ = text.rpartition(f"{_RULE}\n{MUST_SAY_HEADING}\n")
    _, heading, part = (before if last else text).rpartition(f"{_RULE}\n{TASK_HEADING}\n")
    found = _TASK_LINE.fullmatch(part.strip("\n")) if heading else None
    if found is None:
        return None
    line = _of_match(found) if found["line"] is not None else None
    try:
        task = CallTask(json.loads(found["text"]), line, practice=found["practice"] is not None)
        if task.practice:
            return task if found["measure"] is None else None
        if found["measure"] is None:
            return task
        return _measured(task, found["measure"], json.loads(found["checks"]))
    except ValueError:
        return None


def opened_record(opened: OpenedSheet) -> Dict[str, Any]:
    return {_LESSON: opened.lesson, _OF: line_words(opened.line), _SHEET: sheet_text(opened.sheet)}


def opened_from(value: Any) -> Optional[OpenedSheet]:
    """The sheet `opened_record` wrote; None for any other shape (never repaired)."""
    if not isinstance(value, dict) or not all(isinstance(value.get(k), str) for k in (_LESSON, _OF, _SHEET)):
        return None
    line, sheet = line_from(value[_OF]), sheet_of(value[_SHEET])
    return OpenedSheet(value[_LESSON], line, sheet) if value[_LESSON] and line is not None and sheet is not None else None


def with_sheet(text: str, opened: Optional[OpenedSheet]) -> str:
    """The call file with its sheet's part under it; the file as it is without one."""
    if opened is None:
        return text
    part = f"- {opened.lesson}, {line_words(opened.line)}: {sheet_text(opened.sheet)}"
    return "\n".join([text.rstrip("\n"), "", "---", "", SHEET_HEADING, "", part]) + "\n"


def opened_of(text: str) -> Optional[OpenedSheet]:
    """The sheet the kept file `text` names; None when it names none. Its part stands right before one code writes after
    it, or is the last of the file."""
    before, last, _ = text.rpartition(f"{_RULE}\n{MUST_SAY_HEADING}\n")
    held = before if last else text
    before, last, _ = held.rpartition(f"{_RULE}\n{TASK_HEADING}\n")
    _, heading, part = (before if last else held).rpartition(f"{_RULE}\n{SHEET_HEADING}\n")
    found = _SHEET_LINE.fullmatch(part.strip("\n")) if heading else None
    if found is None:
        return None
    sheet = sheet_of(found["sheet"])
    return OpenedSheet(found["lesson"], _of_match(found), sheet) if sheet is not None else None


def learner_lines(text: str) -> str:
    """The learner's lines of the kept file `text`, in order, one a line, without their mark; "" when there is none."""
    said = text.partition(_RULE)[2].split("\n")
    return "\n".join(line[len(_SAID):] for line in said if line.startswith(_SAID))


def longest_line(lines: str) -> str:
    """The longest of the learner's `lines` that they said once (the first of equals), so that a quote of it is found in
    one place; all of them together when they said nothing once."""
    said = lines.split("\n")
    folded = [" ".join(line.split()).casefold() for line in said]
    once = [line for line, key in zip(said, folded) if folded.count(key) == 1]
    return max(once, key=len) if once else lines
