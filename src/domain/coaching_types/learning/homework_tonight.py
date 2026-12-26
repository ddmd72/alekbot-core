"""Whether the learner's homework is agreed to be none (`learning:homework`: `load`, or `rules` when it names homework, since a
bare "none" there is no rule): then no lesson owes any (COACHING_PLATFORM_RFC §5.3.4). Pure.

**What says "none"** of an agreement is a text whose first clause is that and nothing more, in English, in which the plan and the records are
written. A narrower rule is not taken for one, nor one with an exception. In a line and on a lesson's record every text that
begins so is one (`lesson_ops.names_none`).

Public interface:
    agreed_none(facts) -> bool                  the learner's homework is agreed to be none
"""
from __future__ import annotations

import re
from typing import Tuple

from ...coaching.api import Facts
from .lesson_ops import says_none
from .vocabulary import HOMEWORK

_EXCEPTED = re.compile(r"\b(?:except|unless|but|only)\b", re.IGNORECASE)


def _agreed(facts: Facts, part: str) -> str:
    held = facts.value(HOMEWORK, part)
    return str(held.fields.get("text") or "").strip() if held is not None else ""


def _agreements(facts: Facts) -> Tuple[str, str]:
    return _agreed(facts, "load"), _agreed(facts, "rules")


def agreed_none(facts: Facts) -> bool:
    """Whether the learner's homework is agreed to be none (module docstring): then no lesson owes any."""
    load, rules = _agreements(facts)
    return any(says_none(text) and not _EXCEPTED.search(text)
               for text in (load, rules if "homework" in rules.casefold() else "") if text)
