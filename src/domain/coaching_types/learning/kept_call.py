"""What code reads back from a kept call file, and the part it writes for the call's task (COACHING_PLATFORM_RFC §5.3.1,
§5.6.2). Pure: stdlib and domain.

A sent call is kept as the file `call_text_markdown.render_call_text_file` writes, with the parts code adds under it: the
call's task, when it had one, then the words due (`tutor_call_review_texts.with_must_say`). Two things are read back:

- **The learner's own lines**, the only words a review may quote as theirs. The renderer writes each of them as one line
  that opens with `> `, and never opens another line so: what the voice partner said, whatever it begins with, is not
  among them, nor is the title, the time or a part of code's. A quote's place then counts within these lines.
- **The call's task**: as the call was given it, with the plan line and version it is of, when it is a line's
  (`call_course.py` says which calls get another). The review judges against it and not against what the course has
  reached by then, so a line taught in the chat between the call and its review never puts another task in its place. The
  part is read only where code writes it, right before the last one, in its own exact form: the renderer puts an empty
  line after everything said in the call, so no words of a call can form it.

A task may be a measure (`call_measure.py`); a check's also names the check tasks of its line, which the review scores. A
task of no plan line is always one.

Public interface:
    TASK_MAX, TASK_FIELD                    TASK_FIELD: where a run's file carries the task (`RunFile.about`)
    CallTask(text, line, measure=None, checks=())   `line` None: a task of no plan line
                                .to_record() -> dict, CallTask.from_record(value) -> Optional[CallTask]
    with_task(text, task) -> str
    task_of(text) -> Optional[CallTask]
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
from .tutor_call_review_texts import MUST_SAY_HEADING, TASK_HEADING

TASK_MAX: Final[int] = CALL_MAX         # a task is at most what a plan line's `call` part holds
TASK_FIELD: Final[str] = "task"
_RULE = "\n---\n"
_SAID = "> "
_NO_LINE = "of no plan line"
_TASK_LINE = re.compile(r"- (?:(?P<line>\S+) \((?P<plan>\S+), version (?P<version>\d+), attempt (?P<attempt>\d+)\)"
                        rf"|{_NO_LINE}): (?P<text>\".*\")(?:\n- a measure, (?P<measure>\S+): (?P<checks>\[.*\]))?")
_TEXT, _LINE, _PLAN, _VERSION, _ATTEMPT = "text", "line", "plan", "version", "attempt"
_MEASURE, _CHECKS = "measure", "checks"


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

    def to_record(self) -> Dict[str, Any]:
        of_line = {_LINE: self.line.line, _PLAN: self.line.plan, _VERSION: self.line.version,
                   _ATTEMPT: self.line.attempt} if self.line is not None else {}
        measure = {_MEASURE: self.measure.value, _CHECKS: list(self.checks)} if self.measure is not None else {}
        return {_TEXT: self.text, **of_line, **measure}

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
        if _MEASURE not in value and _CHECKS not in value:
            return CallTask(text, held) if held is not None else None
        return _measured(CallTask(text, held), value.get(_MEASURE), value.get(_CHECKS))


def _measured(task: CallTask, measure: Any, checks: Any) -> Optional[CallTask]:
    """`task` as a measure; None when the two do not read as one."""
    if measure not in {m.value for m in Measure} or not isinstance(checks, list) or not all(
            isinstance(c, str) and c for c in checks):
        return None
    return CallTask(task.text, task.line, Measure(measure), tuple(checks))


def with_task(text: str, task: Optional[CallTask]) -> str:
    """The call file with the task's part under it; the file as it is without one."""
    if task is None:
        return text
    held = task.line
    of = (f"{held.line} ({held.plan}, version {held.version}, attempt {held.attempt})" if held is not None else _NO_LINE)
    part = [f"- {of}: {json.dumps(' '.join(task.text.split()), ensure_ascii=False)}"]
    if task.measure is not None:
        part.append(f"- a measure, {task.measure.value}: {json.dumps(list(task.checks), ensure_ascii=False)}")
    return "\n".join([text.rstrip("\n"), "", "---", "", TASK_HEADING, "", *part]) + "\n"


def task_of(text: str) -> Optional[CallTask]:
    """The task the kept file `text` names; None when it names none."""
    before, last, _ = text.rpartition(f"{_RULE}\n{MUST_SAY_HEADING}\n")
    if not last:
        return None
    _, heading, part = before.rpartition(f"{_RULE}\n{TASK_HEADING}\n")
    found = _TASK_LINE.fullmatch(part.strip("\n")) if heading else None
    if found is None:
        return None
    line = (_stamped(found["line"], found["plan"], int(found["version"]), int(found["attempt"]))
            if found["line"] is not None else None)
    try:
        task = CallTask(json.loads(found["text"]), line)
        if found["measure"] is None:
            return task if line is not None else None
        return _measured(task, found["measure"], json.loads(found["checks"]))
    except ValueError:
        return None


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
