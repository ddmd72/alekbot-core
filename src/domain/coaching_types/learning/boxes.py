"""Learning's boxes (COACHING_PLATFORM_RFC §5.5.5, §5.6.1, §5.6.3): the kinds of contact a course has, with the text of
each, what it may record and what counts as the learner's activity and presence. Pure.

- **The lesson** is the one box that makes sitting records, so the days with a lesson are the days that hold one. It is
  held: while a lesson is open, its text is named on every turn. Its record says what was taught: the pack items and
  can-dos, the words added and the phrases as the learner saw them, the homework set, whether the line was run
  to its end by the tutor's word (`ran`), and the line to take next when the tutor names one.
- **A call sent here** leaves evidence, and **the daily practice** leaves word results in the words ledger; neither
  is a lesson, so neither makes a record. The learner did something in both, but was in the chat in neither: activity
  yes, presence no.

What a close of a lesson decides, and the line after it, is `lesson_rule.py`'s. What a daily message practises is
`practice.compose`'s.

Public interface:
    LESSON, SENT_CALL, PRACTICE, BOXES
"""
from __future__ import annotations

from typing import Final, Tuple

from ...coaching.api import Answer, Box, FieldKind, FieldSpec, NamedThings
from .lesson_rule import CUT_SHORT, LESSON_RULE, SHEET, TUTOR, YES
from .pages import CAN_DOS_PAGE, ITEMS_FOLDER
from .practice import LESSON, compose
from .vocabulary import (CALL_RESULT, CAN_DO_ATTEMPT, CHECK_TASK, ERROR, HOMEWORK_DONE, SAMPLE, SENT_CALL_ORIGIN,
                         TASK_STEP, VERDICT)

__all__ = ["LESSON", "SENT_CALL", "PRACTICE", "BOXES"]

SENT_CALL: Final[str] = SENT_CALL_ORIGIN
PRACTICE: Final[str] = "learning:practice"

_LEARNT = (SAMPLE, VERDICT, CAN_DO_ATTEMPT, TASK_STEP, CHECK_TASK, ERROR)

# What a lesson's line works on and what shows it. A check task has a score and no verdict, so an answer to one says that
# it was answered and not how well.
_MANAGED = ("alone", "with_help")
_NAMED = NamedThings(
    line_fields=("items", "can_dos", "check_tasks"), evidence_fields=("item", "can_do", "task"),
    answers=(Answer(VERDICT, "verdict", ("right",)), Answer(CAN_DO_ATTEMPT, "help", _MANAGED),
             Answer(TASK_STEP, "help", _MANAGED), Answer(CHECK_TASK), Answer(ERROR, right=())),
    pages=(ITEMS_FOLDER, CAN_DOS_PAGE))

BOXES: Tuple[Box, ...] = (
    Box(LESSON, texts=("coach-lesson",), activity=True, presence=True, held=True, makes_sittings=True,
        evidence_kinds=_LEARNT + (HOMEWORK_DONE,), origins=("chat", "intake", "fallback", SENT_CALL_ORIGIN),
        closers=(SHEET, TUTOR), rule=LESSON_RULE,
        record_fields=(FieldSpec("items", FieldKind.IDS), FieldSpec("can_dos", FieldKind.IDS),
                       FieldSpec("words", FieldKind.IDS), FieldSpec("phrases"), FieldSpec("homework"),
                       FieldSpec("ran", FieldKind.ENUM, (YES, CUT_SHORT)), FieldSpec("next_line")),
        ending_field="ran", named=_NAMED),
    Box(SENT_CALL, texts=("lang-call-review",), activity=True, presence=False, evidence_kinds=_LEARNT + (CALL_RESULT,)),
    Box(PRACTICE, texts=("lang-word-review",), activity=True, presence=False, compose=compose),
)
