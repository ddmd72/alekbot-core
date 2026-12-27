"""Extension point 2, `steps` (COACHING_PLATFORM_RFC §5.5.3, §5.3.7; kernel concept §8.2). Pure.

A type's own steps (a check kind, a sub-step inside a kernel step, or a decision after a check), with the text each is
run by, what it concludes, its role, whether it takes the phase and how its result maps to `check_progress`; the
kernel milestones it turns off and its own milestones (a `when` predicate named by data, what is checked, the checker
input by attribute key); a checker input for each kernel milestone it keeps; its client waits (a step, and the
evidence kind whose arrival ends it); the intake-complete fact. Per step it runs (each kernel step and each of its
own): its `skill` (a system skill scoped to the type, or `common`), a type step's exit write, an optional
checklist (§5.3.7), and what rests while the programme is bound for it (`Rests`). Validated at startup as the one step list (`validation.py`).

This module holds the frozen shapes of one extension point, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping, Optional, Tuple

from ..names import CheckProgress


class TypeStepKind(str, Enum):
    CHECK = "check"
    SUB_STEP = "sub_step"
    DECISION = "decision"


@dataclass(frozen=True)
class TypeStep:
    id: str
    kind: TypeStepKind
    text: str
    concludes: Tuple[str, ...] = ()
    role: str = ""
    takes_phase: bool = False
    within: Optional[str] = None                                  # a sub-step's kernel step
    progress: Mapping[str, CheckProgress] = field(default_factory=dict)   # a check's result -> check_progress


@dataclass(frozen=True)
class ExitWrite:
    """The write that concludes a step (§5.3.7 item 2): the attribute it writes, read through the exiting step's
    anchor; `every_entry` when the exit is every entry of the attribute answered (`plan_check`: every finding)."""

    attribute: str
    every_entry: bool = False


class ChecklistKind(str, Enum):
    ATTRIBUTE = "attribute"
    EVIDENCE = "evidence"
    TYPE_FACT = "type_fact"
    ENTRIES = "entries"             # a `keyed: open` attribute with nothing in force at all: said while it is so
    TOLD = "told"                   # what only the client can say: a list or a single value; `start` and `intake` end with it


@dataclass(frozen=True)
class Held:
    """That a step does not end without an `EVIDENCE` item's `count`. What the client cannot or will not show must not hold
    them for ever, so the belief the evidence is for (`attribute`, `key`) closes the item when it is written on a later day
    than the last thing any held item counted: a value where anything they showed of it is on record, `not_shown` always."""

    attribute: str
    key: Optional[str] = None


@dataclass(frozen=True)
class ChecklistItem:
    """One thing a step gathers. `words` say it plainly where the stored name would not: what a `TOLD` or a held item is
    (required), or until when an `ATTRIBUTE` stays open. `held`: of an `EVIDENCE` item of `intake` alone."""

    kind: ChecklistKind
    name: str
    key: Optional[str] = None
    count: int = 1
    words: str = ""
    held: Optional[Held] = None


@dataclass(frozen=True)
class Rests:
    """What of the type's own is left out while the programme is bound for a step, since it would call for work the step is
    not there for: `sections`, the ids of summary sections, and, with `practice`, the practice of the day's message. That
    text stands in its place on a day that speaks without it (an invitation, a question, a welcome, a comeback); on any other it
    says nothing."""

    sections: Tuple[str, ...] = ()
    practice: str = ""


@dataclass(frozen=True)
class StepUse:
    step: str
    skill: str
    exit_write: Optional[ExitWrite] = None
    checklist: Tuple[ChecklistItem, ...] = ()
    rests: Rests = Rests()


@dataclass(frozen=True)
class Milestone:
    id: str
    when: str                                   # the name of a predicate the descriptor exports
    checks: str                                 # `programme_plan`, or a unit plan's name
    checker_input: Tuple[str, ...] = ()         # type attributes by key


@dataclass(frozen=True)
class ClientWait:
    step: str
    evidence_kind: str


@dataclass(frozen=True)
class StepsSpec:
    type_steps: Tuple[TypeStep, ...] = ()
    uses: Tuple[StepUse, ...] = ()
    milestones: Tuple[Milestone, ...] = ()
    milestones_off: Tuple[str, ...] = ()
    checker_inputs: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)   # kernel milestone -> attributes
    client_waits: Tuple[ClientWait, ...] = ()
    intake_complete: Optional[str] = None       # a type fact

    def use(self, step: str) -> Optional[StepUse]:
        return next((u for u in self.uses if u.step == step), None)
