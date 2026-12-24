"""The scene that waits with Lelik once a lesson closed, as the close's answer hands it to the coach (COACHING_PLATFORM_RFC
§5.6.2). Pure: stdlib and domain.

The learner rings whenever they like, so the coach ends a lesson by saying in a sentence whom they get if they do. Which
scene that is, is what a call begun now would be given (`call_scene.waiting`, `call_scene.last_lessons`), over what the
lesson's own read holds; after the unit's last line, the final task.

**Handed once.** A `call` nobody held, and the scene of a line broken off, wait over several lessons. The close of an
earlier one handed the scene over already when that lesson ran the scene's line or a line after it, and so did today's
first close when the lesson is judged again. Then the answer says no more than that it was, since whether the coach passed
it on is on no record. A lesson that code closed handed nothing; nor did one held while the call sent for the line was still to be
read, since the scene did not wait then.

Nothing is said of a lesson of another day, of the trial, in a pause, or when no scene waits: a plan from before lines had
one.

Public interface:
    scene_handed(facts, standing, record, fields, next_line, amended) -> str
        `standing`: as it was before the close; `record`: the lesson as closed; `fields`: those of its line; `next_line`: the
        line that comes after it, None when none is left
"""
from __future__ import annotations

from typing import Any, Mapping, Optional

from ...coaching.api import Facts, SittingLine, SittingRecord, SittingStanding
from . import lesson_texts as texts
from .call_scene import CourseLine, UnitPlan, agreed_call, agreed_line, last_lessons, waiting
from .call_unread import unread_lines
from .lesson_rule import SHEET, TUTOR
from .vocabulary import SENT_CALL_ORIGIN


def _unit_plan(facts: Facts, standing: SittingStanding, record: SittingRecord, here: CourseLine) -> UnitPlan:
    at, read = standing.pointer, facts.standing
    plan = read.plan if read is not None and at is not None and read.plan is not None and read.plan.envelope.id == at.plan else None

    def id_of(line: SittingLine) -> str:
        """An older version's line by its words, as far as that version was read."""
        if at is not None and line.plan == at.plan:
            return line.line
        return (read.id_now(line) if read is not None and plan is not None else None) or ""

    held = (*(s for s in standing.sittings if s.envelope.id != record.envelope.id), record)
    ran = tuple((id_of(s.line), s) for s in held if isinstance(s.line, SittingLine) and at is not None
                and (s.line.unit, s.line.attempt) == (here[0].unit, at.attempt))
    lines = tuple((stamped, fields) for name, fields in zip(standing.lines, standing.outline)
                  if (stamped := standing.at(name)) is not None)
    return UnitPlan(standing.plan_day, lines, ran, plan.cites if plan is not None else (), (here, record),
                    unread_lines(facts))


def _handed_before(unit: UnitPlan, scene: CourseLine, record: SittingRecord) -> bool:
    ids = [at.line for at, _ in unit.lines]
    name, over = unit.id_of(scene[0]), unit.left_unread(scene[0])
    return name in ids and any(i in ids and ids.index(i) >= ids.index(name) for i, s in unit.ran
                               if s.envelope.id != record.envelope.id and s.closed_by in (TUTOR, SHEET)
                               and s.origin != SENT_CALL_ORIGIN and (over is None or s.performed_on > over))


def scene_handed(facts: Facts, standing: SittingStanding, record: SittingRecord, fields: Mapping[str, Any],
                 next_line: Optional[str], amended: bool) -> str:
    if record.performed_on != standing.today or not isinstance(record.line, SittingLine) or not standing.active:
        return ""
    here = (record.line, fields)
    unit = _unit_plan(facts, standing, record, here)
    coming = next((line for line in unit.lines if line[0].line == next_line), None)
    scene = waiting(facts, unit, here, True, coming, agreed_line(facts, unit, coming, agreed_call(facts, unit)))
    if scene is None and next_line is None:
        return texts.FINAL_TASK_WAITS
    scene = scene or last_lessons(unit, here, coming)
    if scene is None:
        return ""
    name = scene.line[0].line
    if amended or _handed_before(unit, scene.line, record):
        return texts.scene_waits_still(name)
    return texts.scene_waits(name, scene.text, scene.practice, unit.left_unread(scene.line[0]) is not None)
