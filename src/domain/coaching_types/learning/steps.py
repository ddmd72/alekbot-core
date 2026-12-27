"""Learning's steps (COACHING_PLATFORM_RFC §5.5.3, §5.6.1): the four checks and decisions of a course's level and the
homework step inside a unit's planning, the text each step of a course is run by, the checklists of `start` and
`intake`, the two milestones of its own and what the plan checker reads at every milestone, and its client waits. Pure.

- **The early check** places again, two weeks in, what the intake placed on little evidence; **the skill check**
  measures one skill after a stretch of study; **the level check** gathers the evidence of a full level and concludes
  nothing itself; **the level change** is the decision after either, and the one step whose conclusion on a level
  stands whatever is in force. Only the skill check's result can be a gain: the others place, they do not measure one.
- **Texts.** A step's text is a system skill scoped to the type, since `use_skill` serves nothing else; steps read
  together share one. The eight are `src/skills/smart/coach-*`, and `test_learning_step_texts.py` checks the
  names they use against the registry.
- **The milestones** hold from the record that raises them until the plan they check comes into force again:
  `learning:next_level`, the programme plan after a full level was certified; `learning:re_aim`, the unit plan after a
  half-level change of one skill, which moves neither the certified level nor the frame, so the map stays as it is.
  Each compares the time of the newest such record with the time of the plan in force. With no plan in force there is
  nothing to revise: the frame's first plan has the kernel's own milestone.
- **What a plan needs of the learner** is what the intake does not end without, one list for the text, the summary and the
  tool's refusal (`write_rules.held_at_end`). The coach sees levels in what they do; four things only the learner can say:
  what they want the language for and why now (the goals, and what success is), the situations that wait for them (what the
  units end in, and by when), what they learnt before (where the map looks first), what they like (its themes). The
  start ends with the whole week, since without its days and hour no daily message ever goes out.
- **The intake ends with what the learner did, not with beliefs about it** (`READING_TASKS`, `WRITING_TASKS`, `CALLS_READ`):
  attempts at can-dos of reading and of writing, managed or not, and calls that were read. A level can be written after one
  evening's talk, and the map, the units and every lesson are then made from that evening. A skill short of its tasks is
  closed by its level, written on a later day than the last task (`Held`), one rule for every skill and for a beginner. A
  course with no pack counts the same: an attempt names its can-do in the coach's own words, and nothing checks the name.
- **A meeting of the intake was held** (`intake_complete`, a type fact) once one was held to its end. It is computed from the sittings since the course was
  last bound for the intake, so a second intake never counts the first one's. The recent sittings reach two weeks
  back: past that, with none found, the fact is left out ("not computed"), never a no the records do not show. It says
  nothing of a course that is not in its intake. No step ends by it and no summary shows it: one meeting of several says
  nothing of whether the intake is done.
- **The checker's input** is one list for every milestone: what the course is for (the goals, their dates, the
  situations), what the week holds (the rhythm, the availability, the agreed dates, the study outside, how long a lesson
  is, the homework agreed, the slower pace after a break), what the learner can do (the levels, the item labels, the
  can-dos) and what they like, bring and wish for in how they are taught, which the texts of both plans ask the coach to
  plan from. A plan is wrong as often because it misses a date or asks for hours nobody has as because it skips a form,
  and the checker can see only what it is given: a theme taken from what they like reads as invented to one who was not
  shown it. What the coach believes of the learner (`patterns`, `engagement`) is left out: the checker is independent of
  the coach's own reading.

Public interface:
    EARLY_CHECK, SKILL_CHECK, LEVEL_CHECK, LEVEL_CHANGE, HOMEWORK_LOAD, NEXT_LEVEL, RE_AIM
    READING_TASKS, WRITING_TASKS, CALLS_READ
    CHECKER_INPUT, STEPS, PREDICATES
    INTAKE_COMPLETE, intake_complete(facts) -> Optional[bool]
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Callable, Final, Mapping, Optional, Tuple

from ...coaching.api import (COMMON_TEXT, RECENT_DAYS, TRIAL_LINE, CheckProgress, ChecklistItem, ChecklistKind, ClientWait, ExitWrite, Facts,
                             Held, Milestone, Outcome, Rests, StepsSpec, StepUse, TypeStep, TypeStepKind)
from .assessment import assessment_going_on
from .practice import ASSESSMENT_LINE
from .vocabulary import (ASKED_SKILLS, CALL_RESULT, CAN_DO, CAN_DO_ATTEMPT, FIRST_LANGUAGE, HOMEWORK, ITEM_LABEL, LANGUAGE, LESSON_LENGTH,
                         LEVEL, LEVEL_CERTIFIED, RETURN_PACE, SAMPLE, SKILLS, STAGE)

EARLY_CHECK: Final[str] = "learning:early_check"
SKILL_CHECK: Final[str] = "learning:skill_check"
LEVEL_CHECK: Final[str] = "learning:level_check"
LEVEL_CHANGE: Final[str] = "learning:level_change"
HOMEWORK_LOAD: Final[str] = "learning:homework_load"
NEXT_LEVEL: Final[str] = "learning:next_level"
RE_AIM: Final[str] = "learning:re_aim"
INTAKE_COMPLETE: Final[str] = "intake_complete"
READING_TASKS, WRITING_TASKS, CALLS_READ = 5, 3, 3        # what an intake is held by

_INTAKE_TEXT, _MAP_TEXT, _PLAN_CHECK_TEXT, _UNIT_TEXT = ("coach-intake", "coach-unit-map", "coach-plan-check",
                                                         "coach-unit-plan")
_UNIT_END_TEXT, _REVIEW_TEXT, _CHECK_TEXT, _RETURN_TEXT = ("coach-unit-end", "coach-review", "coach-block-check",
                                                           "coach-pause-return")

# A check's result, as the course states it, to the kernel's `check_progress` (the plateau counts its `no_gain`).
_NOT_COUNTED: Mapping[str, CheckProgress] = {result: CheckProgress.NOT_COUNTED for result in (
    "most", "some", "none", "not_shown", "too_early", "beyond")}
_MEASURED: Mapping[str, CheckProgress] = {**_NOT_COUNTED, "most": CheckProgress.GAINED, "some": CheckProgress.GAINED,
                                          "none": CheckProgress.NO_GAIN}

TYPE_STEPS: Tuple[TypeStep, ...] = (
    TypeStep(EARLY_CHECK, TypeStepKind.CHECK, _INTAKE_TEXT, concludes=(LEVEL,), progress=_NOT_COUNTED),
    TypeStep(SKILL_CHECK, TypeStepKind.CHECK, _CHECK_TEXT, concludes=(LEVEL, CAN_DO), takes_phase=True,
             progress=_MEASURED),
    TypeStep(LEVEL_CHECK, TypeStepKind.CHECK, _CHECK_TEXT, takes_phase=True, progress=_NOT_COUNTED),
    TypeStep(LEVEL_CHANGE, TypeStepKind.DECISION, _CHECK_TEXT, takes_phase=True,
             concludes=(LEVEL, LEVEL_CERTIFIED, STAGE, CAN_DO, "frame", "bound_for")),
    TypeStep(HOMEWORK_LOAD, TypeStepKind.SUB_STEP, _UNIT_TEXT, concludes=(HOMEWORK,), within="unit_plan"),
)


def _asked(name: str, key: Optional[str] = None, words: str = "") -> ChecklistItem:
    return ChecklistItem(ChecklistKind.ATTRIBUTE, name, key, words=words)


# The language is asked at the start: the course's pack is chosen by it, and the intake's samples name its items.
_START = (_asked("rhythm"), _asked("availability", "sittings"), _asked("availability", "window"),
          _asked(LESSON_LENGTH), _asked(LANGUAGE))
# The map is built from the labels of what the learner knows, so an intake that has written none says so. Every skill
# gets a level or `not_shown`; a sample is waited for in those the course asks for.
_TOLD = tuple(ChecklistItem(ChecklistKind.TOLD, name, words=words) for name, words in (
    ("goals", "what they want the language for and why now"),
    ("situations", "which real situations wait, with whom and how"),
    ("self_view", "what they learnt before"),
    ("interests", "what they like")))
_CALLS_IN: Final[str] = "the calls with Lelik are read, or they want none"


def _held(kind: str, key: Optional[str], count: int, words: str, skill: str) -> ChecklistItem:
    return ChecklistItem(ChecklistKind.EVIDENCE, kind, key, count, words, Held(LEVEL, skill))


_INTAKE = (_TOLD + (ChecklistItem(ChecklistKind.ENTRIES, ITEM_LABEL),)
           + tuple(_asked(LEVEL, skill, _CALLS_IN if skill == "speaking" else "") for skill in SKILLS)
           + (_asked(FIRST_LANGUAGE),)
           + tuple(ChecklistItem(ChecklistKind.EVIDENCE, SAMPLE, skill) for skill in ASKED_SKILLS)
           + (_held(CAN_DO_ATTEMPT, "reading", READING_TASKS, "reading", "reading"),
              _held(CAN_DO_ATTEMPT, "writing", WRITING_TASKS, "writing", "writing"),
              _held(CALL_RESULT, None, CALLS_READ, "calls with Lelik that were read", "speaking")))

# An intake finds out what they can do: practising it, or a check of what waits, would change what is being looked at.
# How much a lesson holds, new phrases with it, is for planning lessons: a meeting's own text says how long it is.
_NO_PRACTICE = Rests(sections=("learning:words", "learning:words_due", "learning:forms", "learning:lesson_forms", "learning:on_hold",
                               "learning:size"),
                     practice=ASSESSMENT_LINE)

USES: Tuple[StepUse, ...] = (
    StepUse("start", _INTAKE_TEXT, checklist=_START),
    StepUse("intake", _INTAKE_TEXT, checklist=_INTAKE, rests=_NO_PRACTICE),
    StepUse("goals", _INTAKE_TEXT),
    StepUse("plan", _MAP_TEXT),
    StepUse("plan_check", _PLAN_CHECK_TEXT),
    StepUse("unit_plan", _UNIT_TEXT),
    StepUse(HOMEWORK_LOAD, _UNIT_TEXT, exit_write=ExitWrite(HOMEWORK)),
    StepUse("sitting", COMMON_TEXT),                 # the open lesson shows its box's own text
    StepUse("unit_end", _UNIT_END_TEXT),
    StepUse("check", COMMON_TEXT),
    StepUse(EARLY_CHECK, _INTAKE_TEXT, exit_write=ExitWrite("check_progress")),
    StepUse(SKILL_CHECK, _CHECK_TEXT, exit_write=ExitWrite("check_progress")),
    StepUse(LEVEL_CHECK, _CHECK_TEXT, exit_write=ExitWrite("check_progress")),
    StepUse(LEVEL_CHANGE, _CHECK_TEXT, exit_write=ExitWrite("bound_for")),
    StepUse("plateau", _CHECK_TEXT),
    StepUse("review", _REVIEW_TEXT),
    StepUse("client_message", COMMON_TEXT),
    StepUse("pause", COMMON_TEXT),
    StepUse("return_entry", _RETURN_TEXT),
    StepUse("return_end", _RETURN_TEXT),
    StepUse("finish", _REVIEW_TEXT),
)

_Moment = Tuple[date, datetime]


def _in_force_since(facts: Facts, attribute: str) -> Optional[_Moment]:
    value = facts.value(attribute)
    return (value.envelope.on, value.envelope.at) if value is not None else None


def _certified(facts: Facts) -> Optional[_Moment]:
    """When a full level was last certified; a later `not_done`, the next level aimed at, does not hide it."""
    anchors = facts.anchors.get(LEVEL_CERTIFIED)
    done = anchors.by_value.get(("status", "done")) if anchors is not None else None
    return (done.on, done.at) if done is not None else None


def level_moved(facts: Facts) -> Optional[_Moment]:
    """The last write of a level by the step that moves it."""
    anchors = facts.anchors.get(LEVEL)
    moved = anchors.by_step.get(LEVEL_CHANGE) if anchors is not None else None
    return (moved.on, moved.at) if moved is not None else None


def level_certified_moved(facts: Facts) -> bool:
    certified, plan = _certified(facts), _in_force_since(facts, "programme_plan")
    return certified is not None and plan is not None and certified > plan


def half_level_moved(facts: Facts) -> bool:
    """A level change moved a skill since the unit plan came into force, and it is not part of a full-level change: the
    certified level and the frame have not moved since that plan either."""
    moved, plan = level_moved(facts), _in_force_since(facts, "unit_plan")
    if moved is None or plan is None or moved <= plan:
        return False
    full = (_certified(facts), _in_force_since(facts, "frame"))
    return all(since is None or since <= plan for since in full)


def intake_complete(facts: Facts) -> Optional[bool]:
    """Whether a meeting of this intake was held to its end; None when the facts do not tell (module docstring)."""
    bound = facts.value("bound_for")
    if bound is None or not assessment_going_on(facts):
        return None
    since = (bound.envelope.on, bound.envelope.at)
    if any(s.line == TRIAL_LINE and s.outcome is Outcome.DONE and (s.performed_on, s.opened_at) >= since
           for s in facts.recent_sittings):
        return True
    return False if bound.envelope.on >= facts.day - timedelta(days=RECENT_DAYS) else None


PREDICATES: Mapping[str, Callable[[Facts], bool]] = {
    "learning.level_certified_moved": level_certified_moved,
    "learning.half_level_moved": half_level_moved,
}

CHECKER_INPUT: Tuple[str, ...] = (
    "goals", "events", "situations", "requests", "span", "rhythm", "availability", "agreed_dates", "time_outside",
    LESSON_LENGTH, HOMEWORK, RETURN_PACE, "interests", "material", "how_coached",
    LEVEL, LEVEL_CERTIFIED, ITEM_LABEL, CAN_DO)

STEPS = StepsSpec(
    type_steps=TYPE_STEPS,
    uses=USES,
    milestones=(
        Milestone(NEXT_LEVEL, when="learning.level_certified_moved", checks="programme_plan",
                  checker_input=CHECKER_INPUT),
        Milestone(RE_AIM, when="learning.half_level_moved", checks="unit_plan", checker_input=CHECKER_INPUT),
    ),
    checker_inputs={milestone: CHECKER_INPUT for milestone in (
        "first_plan", "after_reintake", "setting_change", "plateau_option")},
    client_waits=(ClientWait("intake", SAMPLE), ClientWait(LEVEL_CHANGE, CALL_RESULT)),
)
