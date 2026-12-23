"""Learning's vocabulary: what a course stores (COACHING_PLATFORM_RFC §5.5.2, §5.6.1). Pure. The names, fields and
values are data, `src/skills/projects/types/learning/coaching/vocabulary.yaml`; this module parses them through the
kernel's parser and holds the names Learning's own code refers to.

The values of `learning:language` are the pack codes and `other`: code selects the course's pack by them, so a pack
with no value could never be chosen and a value with no pack would run the course without one. `learning_vocabulary`
refuses a difference, and startup with it.

Public interface:
    PACKAGE, LEVEL, LEVEL_CERTIFIED, STAGE, ITEM_LABEL, CAN_DO, HOMEWORK, LANGUAGE, FIRST_LANGUAGE, LESSON_LENGTH,
    RETURN_PACE
    SAMPLE, VERDICT, CAN_DO_ATTEMPT, TASK_STEP, CHECK_TASK, ERROR, HOMEWORK_DONE, CALL_RESULT, CALL_TASK (TASK_DONE,
    TASK_PARTLY), CALL_PACE, CALL_UNREAD, SENT_CALL_ORIGIN
    SKILLS                                       the four skills, the parts of `learning:level`
    LATER_SKILLS, ASKED_SKILLS                   those the course leaves for later, and those it asks for
    learning_vocabulary(data) -> Vocabulary      ValueError naming what does not fit
"""
from __future__ import annotations

from typing import Final, FrozenSet, Tuple

from ...coaching.api import TypeData, Vocabulary, parse_vocabulary

PACKAGE: Final[str] = "learning"
VOCABULARY_FILE: Final[str] = "vocabulary.yaml"

LEVEL: Final[str] = "learning:level"
LEVEL_CERTIFIED: Final[str] = "learning:level_certified"
STAGE: Final[str] = "learning:stage"
ITEM_LABEL: Final[str] = "learning:item_label"
CAN_DO: Final[str] = "learning:can_do"
HOMEWORK: Final[str] = "learning:homework"
LANGUAGE: Final[str] = "learning:language"
FIRST_LANGUAGE: Final[str] = "learning:first_language"
LESSON_LENGTH: Final[str] = "learning:lesson_length"
RETURN_PACE: Final[str] = "learning:return_pace"

SAMPLE: Final[str] = "learning:sample"
VERDICT: Final[str] = "learning:verdict"
CAN_DO_ATTEMPT: Final[str] = "learning:can_do_attempt"
TASK_STEP: Final[str] = "learning:task_step"
CHECK_TASK: Final[str] = "learning:check_task"
ERROR: Final[str] = "learning:error"
HOMEWORK_DONE: Final[str] = "learning:homework_done"
CALL_RESULT: Final[str] = "learning:call_result"
CALL_TASK: Final[str] = "learning:call_task"
TASK_DONE, TASK_PARTLY = "done", "partly"                # its `outcome`: held to its end, or broken off
CALL_PACE: Final[str] = "learning:call_pace"
CALL_UNREAD: Final[str] = "learning:call_unread"

SENT_CALL_ORIGIN: Final[str] = "learning:sent_call"     # the sent-call box's id too: one meaning, a call sent here
SKILLS: Final[Tuple[str, ...]] = ("listening", "reading", "speaking", "writing")
# Left for later by every step text, since nothing shows yet that a learner understood by ear (§5.6.1): it keeps its level,
# `not_shown`, and what is recorded of it counts, but no summary names it as missing and no step waits for a sample of it.
LATER_SKILLS: Final[Tuple[str, ...]] = ("listening",)
ASKED_SKILLS: Final[Tuple[str, ...]] = tuple(skill for skill in SKILLS if skill not in LATER_SKILLS)
OTHER: Final[str] = "other"                              # a language no pack (or no pack's layer) covers


def _pack_codes(data: TypeData) -> FrozenSet[str]:
    """The codes of the shipped packs: each folder of `packs/`."""
    return frozenset(path.split("/", 1)[0] for path in data.packs)


def learning_vocabulary(data: TypeData) -> Vocabulary:
    """The vocabulary the package's data declares (module docstring)."""
    text = data.coaching.get(VOCABULARY_FILE)
    if text is None:
        raise ValueError(f"coaching/{VOCABULARY_FILE}: missing")
    vocabulary = parse_vocabulary(data.load(text, f"coaching/{VOCABULARY_FILE}"))
    language = vocabulary.attribute(LANGUAGE)
    values = {value for spec in (language.fields if language else ()) for value in spec.values} - {OTHER}
    if values != _pack_codes(data):
        raise ValueError(f"coaching/{VOCABULARY_FILE}: {LANGUAGE} takes {sorted(values)}, the packs are "
                         f"{sorted(_pack_codes(data))}")
    return vocabulary
