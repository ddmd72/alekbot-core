"""Learning's boxes (COACHING_PLATFORM_RFC §5.5.5, §5.6.1, §5.6.3): the kinds of contact a course has, with the text of
each, what it may record and what counts as the learner's activity and presence. Pure.

- **The lesson** is the one box that makes sitting records, so the days with a lesson are the days that hold one. It is
  held: while a lesson is open, its text is named on every turn. It is opened with the tutor's plan for it (`Planned`),
  but for the lesson code opens (a phrase was added or a sheet sent and nobody had opened one) and the one a sent call
  leaves; the tutor may give the first of these a plan later. What Learning's own record keeps is the words added, the
  phrases as the learner saw them, the homework set, the one-time questions asked, the sheet of the lesson's call
  (`lesson_sheet.py`) and whether that call is in, and, of a meeting of the intake, the task of its call
  (`call_steps.py`); what of the line was answered, the tutor's word on it, why it stopped short and the line named next
  are the kernel's fields (`line_rule.RECORD_FIELDS`). The sheet, that task and the call's state
  say nothing of the learner (`Box.by_code`), and Learning's own section says them.
- **A call sent here** leaves evidence, and **the daily practice** leaves word results in the words ledger; neither
  is a lesson, so neither makes a record. The learner did something in both, but was in the chat in neither: activity
  yes, presence no.

What a close of a lesson decides, and the line after it, is the kernel's rule over what `lesson_rule.py` declares. What
a daily message practises is `practice.compose`'s.

Public interface:
    LESSON, SENT_CALL, PRACTICE, BOXES
    LESSON_WORD                      what a sitting is called in the texts for the tutor
    LESSON_BOX                       the lesson's box, for what the kernel works out over one (`missing_things`)
"""
from __future__ import annotations

from typing import Final, Tuple

from ...coaching.api import Box, FieldKind, FieldSpec, Planned, with_line_rule
from .call_steps import STEPS_FIELD
from .lesson_ops import ASKED_ONCE
from .lesson_rule import CALL_FIELD, FOLD, IN, LESSON_RULE, LESSON_THINGS, OWED, SHEET, SHEET_FIELD, TUTOR
from .practice import LESSON, compose
from .vocabulary import (CALL_RESULT, CALL_TASK, CAN_DO_ATTEMPT, CHECK_TASK, ERROR, HOMEWORK_DONE, SAMPLE,
                         SENT_CALL_ORIGIN, TASK_STEP, VERDICT)

__all__ = ["LESSON", "SENT_CALL", "PRACTICE", "LESSON_BOX", "LESSON_WORD", "BOXES"]

SENT_CALL: Final[str] = SENT_CALL_ORIGIN
PRACTICE: Final[str] = "learning:practice"
LESSON_WORD: Final[str] = "lesson"              # what the coach's texts call a sitting

_LEARNT = (SAMPLE, VERDICT, CAN_DO_ATTEMPT, TASK_STEP, CHECK_TASK, ERROR)

LESSON_BOX: Final[Box] = with_line_rule(Box(
    LESSON, texts=("coach-lesson", "coach-call-brief"), activity=True, presence=True, held=True, makes_sittings=True,
    evidence_kinds=_LEARNT + (HOMEWORK_DONE,), origins=("chat", "intake", "fallback", SENT_CALL_ORIGIN),
    closers=(SHEET, TUTOR, FOLD), named=LESSON_THINGS, plan=Planned(LESSON_WORD, unplanned=("fallback", SENT_CALL_ORIGIN), turns=True),
    record_fields=(FieldSpec("words", FieldKind.IDS), FieldSpec("phrases"), FieldSpec("homework"),
                   FieldSpec(ASKED_ONCE), FieldSpec(SHEET_FIELD), FieldSpec(CALL_FIELD, FieldKind.ENUM, (OWED, IN)),
                   FieldSpec(STEPS_FIELD)),
    by_code=(SHEET_FIELD, CALL_FIELD, STEPS_FIELD)), LESSON_RULE)

BOXES: Tuple[Box, ...] = (
    LESSON_BOX,
    Box(SENT_CALL, texts=("lang-call-review",), activity=True, presence=False, evidence_kinds=_LEARNT + (CALL_RESULT, CALL_TASK)),
    Box(PRACTICE, texts=("lang-word-review",), activity=True, presence=False, compose=compose),
)
