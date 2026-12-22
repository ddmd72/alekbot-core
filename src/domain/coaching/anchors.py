"""Anchors, the small projection a run reads instead of the log (COACHING_PLATFORM_RFC §5.2.5; ruling 21). Pure.

Each projection document (one attribute, or one key of it) carries, per step that wrote it (`by`), the id, `on` and
`at` of the latest record that step wrote, and per declared anchor value (`anchor_values` in the vocabulary) the
latest record holding that value. They are updated in the write's transaction by `with_record`. A record that
`supersedes` another takes its place: a superseded record is never an anchor (when the newer record no longer holds
an anchor value, that value's anchor is dropped, as the fold of the log drops it), and same-day order is `at`.

Exit writes read only the exiting step's anchor on its exit-write target (§5.3.7 item 2, `EXIT_WRITES`; R4): a write
by another step, or the step's interim write elsewhere (its `bound_for` on the way), never takes its due off the agenda
(`exit_anchor`). Every due kind's anchor is `max(anchor, the last intake's conclusion)`, so a re-intake restarts every
due (`not_before`).

Public interface:
    Anchor(id, on, at), Anchors(by_step, by_value)
    with_record(anchors, record, anchor_values) -> Anchors
    exit_anchor(anchors, step, target=None, every_entry=False) -> Optional[Anchor]
    not_before(anchor, intake) -> Optional[Anchor]
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, Mapping, Optional, Tuple

from .names import EXIT_WRITES
from .records import ValueRecord


@dataclass(frozen=True)
class Anchor:
    id: str
    on: date
    at: datetime


@dataclass(frozen=True)
class Anchors:
    by_step: Mapping[str, Anchor] = field(default_factory=dict)
    by_value: Mapping[Tuple[str, str], Anchor] = field(default_factory=dict)


def _later(new: Anchor, old: Optional[Anchor]) -> bool:
    return old is None or (new.on, new.at) >= (old.on, old.at)


def with_record(anchors: Anchors, record: ValueRecord, anchor_values: Tuple[Tuple[str, str], ...] = ()) -> Anchors:
    """`anchors` after `record` is written."""
    env = record.envelope
    new = Anchor(env.id, env.on, env.at)
    values = record.fields
    replaced = record.supersedes
    by_step: Dict[str, Anchor] = {step: a for step, a in anchors.by_step.items() if a.id != replaced}
    if _later(new, by_step.get(env.by)):
        by_step[env.by] = new
    by_value: Dict[Tuple[str, str], Anchor] = {k: a for k, a in anchors.by_value.items() if a.id != replaced}
    for field_name, value in anchor_values:
        if values.get(field_name) == value and _later(new, by_value.get((field_name, value))):
            by_value[(field_name, value)] = new
    return Anchors(by_step=by_step, by_value=by_value)


def exit_anchor(anchors: Mapping[str, Anchors], step: str, target: Optional[str] = None,
                every_entry: bool = False) -> Optional[Anchor]:
    """The anchor that ends `step`'s due: that step's own latest write on its exit-write target (a kernel step's from
    `EXIT_WRITES`, an attribute or a record kind; a type step's `target` and `every_entry` are its
    `StepUse.exit_write`'s). `anchors` is keyed as `Facts.anchors` is: an attribute's (or key's) path, and a record
    kind's value for the store's exit anchors. None while the step has not exited, and for an exit on every entry
    answered: one answered entry is not the exit (R4), and "every entry
    answered" is computed over the entries, not read from one anchor (P14)."""
    if target is None:
        exit_write = EXIT_WRITES.get(step)
        if exit_write is None:
            return None
        # A record kind's exit (the plan record, a sitting's close) is anchored by the store beside the record, under
        # the record kind's value (`projection.with_exit`, P10); an attribute's on its projection document.
        target, every_entry = exit_write.target, exit_write.every_entry
    if every_entry:
        return None
    projection = anchors.get(target)
    return projection.by_step.get(step) if projection is not None else None


def not_before(anchor: Optional[Anchor], intake: Optional[Anchor]) -> Optional[Anchor]:
    """The later of a due's anchor and the last intake's conclusion (§5.4.3)."""
    if anchor is None:
        return intake
    if intake is None:
        return anchor
    return anchor if (anchor.on, anchor.at) >= (intake.on, intake.at) else intake
