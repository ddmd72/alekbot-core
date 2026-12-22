"""Extension point 4, `boxes` (COACHING_PLATFORM_RFC §5.5.5; kernel concept §8.4). Pure.

A box is a sitting kind or a contact kind a type declares behind its demands: its texts, whether an open sitting of
it is `held` (it then carries an anchor line naming its text, §5.3.7), its slice, the evidence kinds it may write,
whether it makes sitting records, its `activity` and `presence` flags (an origin it registers may override them),
its closers (what may close its sitting beside the kernel's `day_end` and `pause`, stored as `closed_by`), its record
fields (the "what was done" a close and an amendment write), and its sitting rule and day content:
- `opens_on`: the openers the type's services raise, each with its origin;
- `outcome(line, records)` decides `done` · `partial` · `unknown` (also at the day-end close);
- `record(line, records)` writes "what was done";
- `advance(pointer, outcome, record)` names the next line, only a line of the unit plan in force;
- `compose(facts, plan) -> lines`: the content of the practice rows (the ladder's "smaller" and a span's practice).

This module holds the frozen shapes of one extension point, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Tuple, Union

from ..day_plan import DayPlan
from ..facts import Facts
from .vocabulary import FieldSpec
from ..names import Outcome
from ..records import SittingLine

Line = Union[SittingLine, str]
Written = Tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class Opener:
    id: str
    origin: str


@dataclass(frozen=True)
class SittingRule:
    opens_on: Tuple[Opener, ...]
    outcome: Callable[[Line, Written], Outcome]
    record: Callable[[Line, Written], Mapping[str, Any]]
    advance: Callable[[Optional[str], Outcome, Mapping[str, Any]], Optional[str]]


def _nothing(facts: Facts, plan: DayPlan) -> Tuple[str, ...]:
    return ()


@dataclass(frozen=True)
class Box:
    id: str
    texts: Tuple[str, ...]
    activity: bool
    presence: bool
    held: bool = False
    slice: Tuple[str, ...] = ()
    evidence_kinds: Tuple[str, ...] = ()
    makes_sittings: bool = False
    origins: Tuple[str, ...] = ()
    closers: Tuple[str, ...] = ()
    rule: Optional[SittingRule] = None
    record_fields: Tuple[FieldSpec, ...] = ()
    compose: Callable[[Facts, DayPlan], Tuple[str, ...]] = _nothing
