"""References by name in a coach write (COACHING_PLATFORM_RFC §5.3.1): `cites` and `about` name the records a write
rests on or is about, and code resolves them, keeping the name given and the record it resolved to. Pure: stdlib and
domain.

The forms resolved here (P14):
- `<attribute>` and `<attribute>:<key>`: the value in force of the attribute (a single one), or of its part, list
  entry or key; the attribute by its stored name (a type's carries its package prefix, so the longest stored name that
  starts the text is the attribute);
- `sitting:today` and `sitting:today:<box>`: the client day's latest sitting of the box named, or of the box whose
  evidence kinds hold the observed kind, or of any box (`latest_sitting`).
A `$label` names an earlier item of the call and resolves to its id there (`write_ops`); a record id, or any other text,
is kept as written. A name that does not resolve is kept as written too, answered as done and counted on the run line
(§5.3.1: an unresolved secondary reference), never refused and never a flag.

**The stored form** keeps both the name and the record: one string `<name>=<id>` (`resolved`); an id named directly is
itself. `cited_ids` reads the ids back for a code check (the gate pages' cited window, I7's cited findings).

Public interface:
    SITTING_TODAY, RESOLVED
    Reference(text, attribute, key, box, sitting)
    parse_reference(text, attribute_names) -> Optional[Reference]
    resolved(name, record_id) -> str
    cited_ids(refs) -> tuple of ids
    latest_sitting(sittings, day, box) -> Optional[SittingRecord]
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable, Optional, Sequence, Tuple

from .records import SittingRecord

SITTING_TODAY = "sitting:today"
RESOLVED = "="


@dataclass(frozen=True)
class Reference:
    """A reference by name: an attribute's value (`attribute`, `key`), or today's sitting (`sitting`, `box`)."""

    text: str
    attribute: str = ""
    key: Optional[str] = None
    sitting: bool = False
    box: str = ""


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
    return None


def resolved(name: str, record_id: str) -> str:
    """A resolved reference as stored: the name given and the record it resolved to."""
    return f"{name}{RESOLVED}{record_id}"


def cited_ids(refs: Iterable[str]) -> Tuple[str, ...]:
    """The record ids `refs` name: a resolved reference's record, any other entry as it is stored."""
    return tuple(ref.rsplit(RESOLVED, 1)[1] if RESOLVED in ref else ref for ref in refs)


def latest_sitting(sittings: Sequence[SittingRecord], day: date, boxes: Tuple[str, ...]) -> Optional[SittingRecord]:
    """The client day's latest sitting of one of `boxes` (any box when empty), or None."""
    today = [s for s in sittings if s.performed_on == day and (not boxes or s.box in boxes)]
    return max(today, key=lambda s: (s.opened_at, s.seq), default=None)
