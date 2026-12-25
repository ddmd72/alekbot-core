"""What the readings of a course's own copy of its pack share (`pack_use.py`: the content a plan is checked against;
`map_count.py`: what a map leaves out). Pure.

Public interface:
    said(facts, attribute, key=None) -> the value in force as text, "" for none
    standing_at(level, frame) -> the half-level a skill with that `learning:level` stands at in a course aimed at `frame`,
        None past the last one: `pre_A1` is the first there is, and no level yet is the frame's first. It is a place on
        the scale, and a pack may have nothing there: a skill then stands at the next half-level the pack has
    taken(parts, kind, halves) -> the records of one kind still taught at `halves`, the lower half-levels first
"""
from __future__ import annotations

from typing import AbstractSet, Any, Final, List, Mapping, Optional

from ...coaching.api import Facts, PackRecords
from .pack import HALVES, level_of

_PRE_A1: Final[str] = "pre_A1"


def said(facts: Facts, attribute: str, key: Optional[str] = None) -> str:
    value = facts.value(attribute, key)
    return str(value.fields.get("value") or "") if value is not None else ""


def standing_at(level: str, frame: str) -> Optional[str]:
    now = HALVES[0] if level == _PRE_A1 else level or next((half for half in HALVES if level_of(half) == frame), frame)
    return now if now in HALVES else None


def taken(parts: PackRecords, kind: str, halves: AbstractSet[str]) -> List[Mapping[str, Any]]:
    found = [r for name, records in parts.items() if name.split("-")[0] == kind
             for r in records if r["half"] in halves and not r.get("retired")]
    return sorted(found, key=lambda r: HALVES.index(r["half"]))
