"""Extension point 7, `pack` (COACHING_PLATFORM_RFC §5.5.7; kernel concept §8.8). Pure.

A type that teaches from content of its own says here which of its packs a programme works by, what a copy of it holds
and what of it a plan must cover. The kernel makes the copy and never reads into it.

- `parse(files)`: the type's `packs/<code>/` files. The kernel never calls it: a type parses its packs in its
  descriptor factory.
- `select(facts)`: which pack, once the facts tell, else None. It reads only the values of `select_by`, the attributes
  whose write may make it answer: the kernel asks again when one of them is written, and only then.
- `copy(code)`: what a copy of that pack holds now (`PackContent`), None for a pack that is not copied.
- `copy_points` (PP-39): `start`, the write that first makes `select` name a pack while the programme has no copy; and
  `frame`, a frame's first programme plan. The copy (`pack_copy` and its parts) is written in that same commit.
- `parts`: the parts a copy is stored in (`<pack copy id>/parts/<part>`): each a stored name, or its shape with the
  varying piece in angle brackets (`list-<level>`).
- `part_for(frame, facts, parts)`: the content a plan for the frame must cover, which the plan checker receives (text,
  or a value rendered as JSON). `parts` is what the programme's own copy holds under the names `part_reads` chose
  ({part: its records}), so a plan is checked against the version its frame runs on, never a newer loaded pack.
- `part_reads(frame, facts, held)`: the parts `part_for` needs, out of the names `held` by the copy. Only the check of a
  plan reads them.
- `plan_count`: what code counts of a programme plan at each write of it, told in the answer and never a refusal
  (`PlanCount`): the write is the one moment every version passes, the mended one too, which no check reads.

This module holds the point's shapes, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Sequence, Tuple

from ..facts import Facts

PackRecords = Mapping[str, Tuple[Mapping[str, Any], ...]]       # records by part name, each a map stored as given


@dataclass(frozen=True)
class PackContent:
    """What a copy of a pack holds: its version, and by part name its records, each a map the kernel stores as given."""

    version: int
    parts: PackRecords = field(default_factory=dict)


def _no_pack(facts: Facts) -> Optional[str]:
    return None


def _no_part(frame: str, facts: Facts, parts: PackRecords) -> Any:
    return None


def _no_reads(frame: str, facts: Facts, held: Tuple[str, ...]) -> Tuple[str, ...]:
    return ()


def _no_copy(code: str) -> Optional[PackContent]:
    return None


@dataclass(frozen=True)
class PlanCount:
    """`say(frame, facts, parts, outline)`: the count of a programme plan's outline in words, "" for nothing to say. The facts
    hold every entry of the keyed attributes in `values` beside the others, with no type facts; `parts` is what the
    programme's copy holds under the names `reads` chose, {} with no copy. The outline is as saved, so any field of an
    entry may be missing or odd."""

    say: Callable[[str, Facts, PackRecords, Sequence[Mapping[str, Any]]], str]
    reads: Callable[[str, Facts, Tuple[str, ...]], Tuple[str, ...]] = _no_reads
    values: Tuple[str, ...] = ()


@dataclass(frozen=True)
class PackSpec:
    parse: Callable[[Mapping[str, str]], Any] = dict
    select: Callable[[Facts], Optional[str]] = _no_pack
    part_for: Callable[[str, Facts, PackRecords], Any] = _no_part
    part_reads: Callable[[str, Facts, Tuple[str, ...]], Tuple[str, ...]] = _no_reads
    copy_points: Tuple[str, ...] = ()
    parts: Tuple[str, ...] = ()
    select_by: Tuple[str, ...] = ()
    copy: Callable[[str], Optional[PackContent]] = _no_copy
    plan_count: Optional[PlanCount] = None
