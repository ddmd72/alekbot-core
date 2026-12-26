"""The value vocabulary of moment names (`domain/moment_name.py`): the two dimensions a moment may be restricted in, and
their values. Pure data: stdlib only.

A moment's file name restricts it in the **input** dimension (what brought the new text: role words `_by_` /
`_not-by_`) and the **mode** dimension (the contour's mode: role words `_for_` / `_not-for_`). Values are hyphenated
words named by meaning, never numbers, and none contains `or` as a hyphen-separated part, so a list joined by `-or-`
splits one way only. A mode belongs to one contour type (`goal`, `area`, `learning`; `work` and `case` have no modes); in a mode list the type's name stands for every
mode of that type. The order of the values here is the vocabulary order a list in a name follows.

A type in `OWN_CARDS_ONLY` gets only the moments written for it: the cut (`moment_cut.mode_allows`) admits on its
contour only a moment whose mode restriction is an `only` list naming its modes, so the general project-manager cards
(no `_for_`) never reach it. Learning is such a type: the bot there is a tutor, not a project manager (alek-ops build
plan `learning_type_build_plan.md` §2.3).

Each input carries the short phrase a pointer prints and its meaning (for the readable index); each mode its type, the
short word a pointer prints beside the type, and its meaning.

This module holds several small public classes on purpose (one vocabulary: the contour type, an input, a mode and a
dimension), waiving the one-public-class rule: they are read together and change together.

Public interface:
    ContourType                                       GOAL / AREA / WORK / CASE / LEARNING
    InputValue(value, phrase, meaning), INPUTS        value -> InputValue, vocabulary order
    ModeValue(value, type, word, meaning), MODES      value -> ModeValue, vocabulary order
    OWN_CARDS_ONLY                                    the types that get only the moments written for them
    Dimension(name, only_word, not_word, values, groups)
    INPUT_DIMENSION, MODE_DIMENSION, DIMENSIONS       DIMENSIONS in role order (input, then mode)
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Mapping


class ContourType(str, Enum):
    """The type assigned to a contour (a project or subproject); a mode belongs to exactly one type. `goal`, `area` and
    `learning` have modes; `work` and `case` have none yet (the values of `ProjectType`, which this stdlib-only module does not
    import: a test ties the two value sets)."""
    GOAL = "goal"
    AREA = "area"
    WORK = "work"
    CASE = "case"
    LEARNING = "learning"


@dataclass(frozen=True)
class InputValue:
    """One value of the input dimension: the name word, the short phrase a pointer prints, and what it means."""
    value: str
    phrase: str
    meaning: str


@dataclass(frozen=True)
class ModeValue:
    """One value of the mode dimension: the name word, its contour type, the short word a pointer prints beside the
    type, and what it means."""
    value: str
    type: ContourType
    word: str
    meaning: str


@dataclass(frozen=True)
class Dimension:
    """One dimension a moment may be restricted in: its name, the role words of an `only` and a `not` list, its
    concrete values in vocabulary order, and the group names that stand for several values (a contour type for its
    modes)."""
    name: str
    only_word: str
    not_word: str
    values: tuple[str, ...]
    groups: Mapping[str, tuple[str, ...]]


INPUTS: Mapping[str, InputValue] = MappingProxyType({v.value: v for v in (
    InputValue("owner-message", "owner message", "the owner's own message"),
    InputValue("file-read", "file read in the turn", "a file or attachment read inside the turn"),
    InputValue("worker-result", "outside worker's result", "the result an outside worker delivered"),
    InputValue("web-search", "web search result", "a web search result"),
    InputValue("specialist-answer", "specialist's answer",
               "the answer of one of the bot's own specialists (drive, mail, notes, calendar, reminders), distinct "
               "from an outside worker"),
    InputValue("checkpoint-due", "reminder fallen due",
               "a reminder the leading model set for itself, now fallen due"),
    InputValue("day-message", "day's message",
               "the day's one message of a coaching programme, which code starts while the person is not there"),
    InputValue("code-signal", "fact code counted",
               "a fact code counted in the project's records when the run started; its card is ranked like any "
               "other, with the fact in the ranker's context"),
    InputValue("lesson-state", "state of the lesson",
               "where the open lesson stands against its plan; no piece of new text brings it, so its card is reached "
               "by its title alone, on a message of the learner's while a lesson is open"),
)})

MODES: Mapping[str, ModeValue] = MappingProxyType({v.value: v for v in (
    ModeValue("goal-dispatcher", ContourType.GOAL, "dispatcher", "the goal is clear and the method is clear"),
    ModeValue("goal-engineer", ContourType.GOAL, "engineer", "the goal is clear, the method is not"),
    ModeValue("goal-shaping", ContourType.GOAL, "shaping", "the goal is not yet clear, the method is"),
    ModeValue("goal-mapping", ContourType.GOAL, "mapping", "neither the goal nor the method is clear"),
    ModeValue("area-standard", ContourType.AREA, "standard", "a standard kept on a cadence of checks"),
    ModeValue("area-topic", ContourType.AREA, "topic", "a topic followed without a standard"),
    ModeValue("learning-words", ContourType.LEARNING, "words",
              "the learner speaks in separate words and ready phrases, with few verbs"),
    ModeValue("learning-sentences", ContourType.LEARNING, "sentences",
              "the learner joins a few words in a basic order, says time with words, uses verbs mostly without endings"),
    ModeValue("learning-grammar", ContourType.LEARNING, "grammar",
              "endings, agreement and the language's own markers begin to appear in the learner's speech"),
    ModeValue("learning-independent", ContourType.LEARNING, "independent",
              "the learner orders words in longer sentences and does everyday tasks in live speech on their own"),
)})

# The types whose contour gets only the moments written for its modes (module docstring).
OWN_CARDS_ONLY: frozenset[ContourType] = frozenset({ContourType.LEARNING})

INPUT_DIMENSION = Dimension(
    name="input", only_word="by", not_word="not-by", values=tuple(INPUTS), groups=MappingProxyType({}),
)
MODE_DIMENSION = Dimension(
    name="mode", only_word="for", not_word="not-for", values=tuple(MODES),
    # A group only for a type that has modes: an empty group would read as "every mode of the type is listed" in any list.
    groups=MappingProxyType({
        t.value: tuple(m.value for m in MODES.values() if m.type is t)
        for t in ContourType if any(m.type is t for m in MODES.values())
    }),
)
# The dimensions in the fixed role order of a name: `_by_` before `_for_`.
DIMENSIONS: tuple[Dimension, ...] = (INPUT_DIMENSION, MODE_DIMENSION)
