"""Learning's vocabulary: what a course stores (COACHING_PLATFORM_RFC §5.5.2, §5.6.1). Pure. The names, fields and
values are data, `src/skills/projects/types/learning/coaching/vocabulary.yaml`; this module parses them through the
kernel's parser and holds the names Learning's own code refers to.

The values of `learning:language` are the codes the data declares, those of the packs held beside them, and `other`: code
selects the course's pack by them. A pack that is held can so be chosen with no change of the data. A declared code with no
pack would run its course without one: `learning_vocabulary` refuses that, and startup with it.

Public interface:
    PACKAGE, LEVEL, LEVEL_CERTIFIED, STAGE, ITEM_LABEL, CAN_DO, HOMEWORK, LANGUAGE, FIRST_LANGUAGE, LESSON_LENGTH,
    RETURN_PACE, GAP_ANSWER
    SAMPLE, VERDICT, CAN_DO_ATTEMPT, TASK_STEP, CHECK_TASK, ERROR, HOMEWORK_DONE, CALL_RESULT, CALL_TASK (TASK_DONE,
    TASK_PARTLY), CALL_PACE, CALL_UNREAD, NOT_FOLLOWED, SENT_CALL_ORIGIN
    SKILLS                                       the four skills, the parts of `learning:level`
    LATER_SKILLS, ASKED_SKILLS                   those the course leaves for later, and those it asks for
    learning_vocabulary(data) -> Vocabulary      ValueError naming what does not fit
    vocabulary_with(data, held) -> Vocabulary    the same with the packs of `held`, whether or not a declared one is missing
"""
from __future__ import annotations

from dataclasses import replace
from typing import Final, Iterable, Mapping, Tuple

from ...coaching.api import FieldSpec, TypeData, Vocabulary, parse_vocabulary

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
GAP_ANSWER: Final[str] = "learning:gap_answer"            # the fold's own (`fold_gaps.py`)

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
NOT_FOLLOWED: Final[str] = "learning:not_followed"      # written before the review of its call: it shows no review

SENT_CALL_ORIGIN: Final[str] = "learning:sent_call"     # the sent-call box's id too: one meaning, a call sent here
SKILLS: Final[Tuple[str, ...]] = ("listening", "reading", "speaking", "writing")
# Left for later by every step text, since nothing shows yet that a learner understood by ear (§5.6.1): it keeps its level,
# `not_shown`, and what is recorded of it counts, but no summary names it as missing and no step waits for a sample of it.
LATER_SKILLS: Final[Tuple[str, ...]] = ("listening",)
ASKED_SKILLS: Final[Tuple[str, ...]] = tuple(skill for skill in SKILLS if skill not in LATER_SKILLS)
OTHER: Final[str] = "other"                              # a language no pack (or no pack's layer) covers


def _pack_codes(data: TypeData) -> Tuple[str, ...]:
    """The codes of the packs held: each folder of `packs/`, or each stored pack."""
    if isinstance(data.packs, Mapping):
        return tuple(sorted({path.split("/", 1)[0] for path in data.packs}))
    return tuple(pack.code for pack in data.packs)


def _declared(vocabulary: Vocabulary) -> Tuple[str, ...]:
    language = vocabulary.attribute(LANGUAGE)
    return tuple(value for spec in (language.fields if language else ()) for value in spec.values if value != OTHER)


def _with_codes(spec: FieldSpec, held: Iterable[str]) -> FieldSpec:
    """The language's field with the codes it does not declare put before `other`, by code."""
    new = sorted(set(held) - set(spec.values))
    at = spec.values.index(OTHER) if OTHER in spec.values else len(spec.values)
    return replace(spec, values=(*spec.values[:at], *new, *spec.values[at:])) if new and spec.values else spec


def _parsed(data: TypeData) -> Vocabulary:
    text = data.coaching.get(VOCABULARY_FILE)
    if text is None:
        raise ValueError(f"coaching/{VOCABULARY_FILE}: missing")
    return parse_vocabulary(data.load(text, f"coaching/{VOCABULARY_FILE}"))


def _holding(vocabulary: Vocabulary, held: Iterable[str]) -> Vocabulary:
    codes = tuple(held)
    return replace(vocabulary, attributes=tuple(
        replace(a, fields=tuple(_with_codes(spec, codes) for spec in a.fields)) if a.key == LANGUAGE else a
        for a in vocabulary.attributes))


def vocabulary_with(data: TypeData, held: Iterable[str]) -> Vocabulary:
    return _holding(_parsed(data), held)


def learning_vocabulary(data: TypeData) -> Vocabulary:
    """The vocabulary the package's data declares, over the packs held (module docstring)."""
    vocabulary, held = _parsed(data), _pack_codes(data)
    declared = _declared(vocabulary)
    missing = sorted(set(declared) - set(held))
    if missing or not declared:
        raise ValueError(f"coaching/{VOCABULARY_FILE}: {LANGUAGE} takes {sorted(declared)}, the packs are "
                         f"{sorted(held)}" + (f": no pack for {', '.join(missing)}" if missing else ""))
    return _holding(vocabulary, held)
