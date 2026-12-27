"""Whether an assessment of the learner is going on, and the mode a run of the course then has. Pure.

An assessment finds out what the learner can do; a hint on how to mend or practise what it finds turns the finding into a
drill. So while one is going on a run has the mode `learning-assessment` in place of the learner's stage, and only the cards
whose names list it are asked (`moment_vocabulary`). The stored mode stays the stage, and so does a call's.

**What counts as an assessment** is said in `assessment_going_on` alone: the intake, the first or a later one, from the
start's end to the intake's own.

Public interface:
    ASSESSMENT                          the mode's name
    assessment_going_on(facts) -> bool
    mode_now(facts) -> Optional[str]    the mode a run has in place of the stored one; None: the stored one
"""
from __future__ import annotations

from typing import Final, Optional

from ...coaching.api import Facts

ASSESSMENT: Final[str] = "learning-assessment"


def assessment_going_on(facts: Facts) -> bool:
    bound = facts.value("bound_for")
    return bound is not None and bound.fields.get("value") == "intake"


def mode_now(facts: Facts) -> Optional[str]:
    return ASSESSMENT if assessment_going_on(facts) else None
