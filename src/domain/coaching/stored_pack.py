"""A type's pack as the store keeps it, apart from any programme (decisions/coaching_packs_in_firestore.md). Pure.

A pack belongs to no user: it is what a type teaches from. The kernel stores it whole, by code and version, and reads
neither its records nor `about`; the type turns its own pack into this shape and back.

- `StoredPack`: one version. `layout` is the number of the shape its type wrote it in; `about` a map the type fills (what
  belongs to the pack and to no record); `ids` every record id, in the pack's own order; `parts` the records by part, in
  the shape a programme's own copy has. A version never changes once stored.
- `PackPassport`: what stands for the pack itself: the names it goes by, the highest version ever stored, and which
  version is in force **for each layout**. Code reads the pointer of the highest layout it knows (`version_for`), so a
  version of a newer layout never reaches code that cannot read it, in whatever order code and packs arrive.
- `moved`: the one rule of that pointer. Putting a version in force moves its own layout's pointer and every higher one
  (newer code reads the older layouts too), never a lower one.

This module holds the shapes of one concept, waiving the one-public-class rule.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Tuple

from .extension.pack import PackRecords


@dataclass(frozen=True)
class StoredPack:
    code: str
    version: int
    names: Tuple[str, ...]
    layout: int
    about: Mapping[str, Any]
    ids: Tuple[str, ...]
    parts: PackRecords


@dataclass(frozen=True)
class PackPassport:
    code: str
    names: Tuple[str, ...]
    highest: int
    in_force: Mapping[int, int] = field(default_factory=dict)        # layout -> version

    def version_for(self, layout: int) -> Optional[int]:
        """The version in force for code that reads the layouts up to `layout`; None when it can read none."""
        readable = [known for known in self.in_force if known <= layout]
        return self.in_force[max(readable)] if readable else None


def moved(in_force: Mapping[int, int], layout: int, version: int) -> Dict[int, int]:
    """The pointers once `version`, stored in `layout`, is in force (module docstring)."""
    return {**{known: version if known > layout else now for known, now in in_force.items()}, layout: version}


class AddOutcome(Enum):
    ADDED = "added"
    ALREADY_THERE = "already_there"
    CONFLICT = "conflict"


class PackNotStored(LookupError):
    """The version asked for is not in the store."""


class PackNotWhole(PackNotStored):
    """The version is there and a part it names is missing."""


class PassportBroken(Exception):
    """The pack's passport cannot be read, or is missing while versions of the pack are stored."""
