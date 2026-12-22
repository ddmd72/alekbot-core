"""References by name in a coach write (COACHING_PLATFORM_RFC §5.3.1): `cites` and `about` name the records a write
rests on or is about, and code resolves them, keeping the name given and the record it resolved to. Pure: stdlib and
domain.

The forms resolved here (P14):
- `<attribute>` and `<attribute>:<key>`: the value in force of the attribute (a single one), or of its part, list
  entry or key; the attribute by its stored name (a type's carries its package prefix, so the longest stored name that
  starts the text is the attribute);
- `sitting:today` and `sitting:today:<box>`: the client day's latest sitting of the box named, or of the box whose
  evidence kinds hold the observed kind, or of any box (`latest_sitting`);
- the plan lines `u<n>` (the programme plan's n-th unit) and `u<n>:l<m>` (the m-th line of unit `u<n>`'s plan):
  against the programme plan in force, or while none is, the newest saved one for the frame in force (PP-34); a line
  against the unit plan in force when it is the unit's, else the unit's newest saved one. Each is stamped with the
  plan's version and, when the unit is the one in force, its attempt (`unit_line`).
A `$label` names an earlier item of the call and resolves to its id there (`write_ops`); a record id, or any other text,
is kept as written. A name that does not resolve is kept as written too, answered as done and counted on the run line
(§5.3.1: an unresolved secondary reference), never refused and never a flag.

**The stored form** keeps both the name and the record: one string `<name>=<id>` (`resolved`), a plan line's name
stamped `<name>@v<version>[.a<attempt>]` (the plan id names the version; the stamp keeps it readable); an id named
directly is itself. `cited_ids` reads the ids back for a code check (the gate pages' cited window); `cited_findings` also counts a
finding named `finding:<id>`, whose resolved record is the answer to it (I7's cited findings).

Public interface:
    SITTING_TODAY, RESOLVED
    Reference(text, attribute, key, box, sitting, unit, line)
    parse_reference(text, attribute_names) -> Optional[Reference]
    resolved(name, record_id) -> str
    cited_ids(refs) -> tuple of ids, cited_findings(refs) -> tuple of finding ids
    latest_sitting(sittings, day, box) -> Optional[SittingRecord]
    outline_unit(programme, unit_id) -> the outline's entry of a unit, empty for none
    unit_line(ref, programme, unit_plan, unit_in_force) -> Optional[str]      a plan line's stored form
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable, Mapping, Optional, Sequence, Tuple

from .records import PlanRecord, SittingRecord, ValueRecord

SITTING_TODAY = "sitting:today"
RESOLVED = "="
FINDING_REF = "finding:"
_PLAN_LINE = re.compile(r"(u[1-9][0-9]*)(?::l([1-9][0-9]*))?")


@dataclass(frozen=True)
class Reference:
    """A reference by name: an attribute's value (`attribute`, `key`), today's sitting (`sitting`, `box`), or a plan
    line (`unit`, and `line` for a unit plan's line, 0 for the unit itself)."""

    text: str
    attribute: str = ""
    key: Optional[str] = None
    sitting: bool = False
    box: str = ""
    unit: str = ""
    line: int = 0


def parse_reference(text: str, attribute_names: Iterable[str]) -> Optional[Reference]:
    """The reference `text` names, or None for a form resolved elsewhere or kept as written (module docstring)."""
    text = text.strip()
    if not text or RESOLVED in text or text.startswith("$"):
        return None
    if text == SITTING_TODAY or text.startswith(SITTING_TODAY + ":"):
        return Reference(text, sitting=True, box=text[len(SITTING_TODAY) + 1:])
    for name in sorted(attribute_names, key=len, reverse=True):
        if text == name:
            return Reference(text, attribute=name)
        if text.startswith(name + ":") and len(text) > len(name) + 1:
            return Reference(text, attribute=name, key=text[len(name) + 1:])
    found = _PLAN_LINE.fullmatch(text)
    if found:
        return Reference(text, unit=found.group(1), line=int(found.group(2) or 0))
    return None


def resolved(name: str, record_id: str) -> str:
    """A resolved reference as stored: the name given and the record it resolved to."""
    return f"{name}{RESOLVED}{record_id}"


def cited_ids(refs: Iterable[str]) -> Tuple[str, ...]:
    """The record ids `refs` name: a resolved reference's record, any other entry as it is stored."""
    return tuple(ref.rsplit(RESOLVED, 1)[1] if RESOLVED in ref else ref for ref in refs)


def cited_findings(refs: Iterable[str]) -> Tuple[str, ...]:
    """The plan findings `refs` cite: by id (`cited_ids`), or by name as `finding:<id>`, whatever it resolved to."""
    named = tuple(ref.split(RESOLVED, 1)[0][len(FINDING_REF):] for ref in refs if ref.startswith(FINDING_REF))
    return cited_ids(refs) + named


def latest_sitting(sittings: Sequence[SittingRecord], day: date, boxes: Tuple[str, ...]) -> Optional[SittingRecord]:
    """The client day's latest sitting of one of `boxes` (any box when empty), or None."""
    today = [s for s in sittings if s.performed_on == day and (not boxes or s.box in boxes)]
    return max(today, key=lambda s: (s.opened_at, s.seq), default=None)


def outline_unit(programme: Optional[PlanRecord], unit_id: str) -> Mapping[str, Any]:
    """What `programme`'s outline says of `unit_id`: `u<n>` is its n-th unit; empty for any other id, or for none."""
    named = _PLAN_LINE.fullmatch(unit_id)
    if programme is None or named is None or named.group(2) or len(programme.outline) < int(unit_id[1:]):
        return {}
    return programme.outline[int(unit_id[1:]) - 1]


def unit_line(ref: Reference, programme: Optional[PlanRecord], unit_plan: Optional[PlanRecord],
              unit_in_force: Optional[ValueRecord]) -> Optional[str]:
    """A plan line's stored form (module docstring), or None when it names no line: `programme` is the programme
    plan the unit is read against, `unit_plan` the unit's plan a line is read against, `unit_in_force` the `unit`
    value in force."""
    attempt = ""
    if unit_in_force is not None and unit_in_force.fields.get("id") == ref.unit:
        attempt = f".a{unit_in_force.fields.get('attempt')}"
    if not ref.line:
        position = int(ref.unit[1:])
        if programme is None or len(programme.outline) < position:
            return None
        return resolved(f"{ref.text}@v{programme.version}{attempt}", programme.envelope.id)
    plan = unit_plan
    if plan is None or len(plan.outline) < ref.line:
        return None
    return resolved(f"{ref.text}@v{plan.version}{attempt}", plan.envelope.id)
