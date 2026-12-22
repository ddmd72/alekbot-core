"""Anchors, the small projection a run reads instead of the log (COACHING_PLATFORM_RFC §5.2.5; ruling 21). Pure.

Each projection document (one attribute, or one key of it) carries, per step that wrote it (`by`), the id, `on` and
`at` of the latest record that step wrote, and per declared anchor value (`anchor_values` in the vocabulary) the
latest record holding that value. They are updated in the write's transaction by `with_record`. A record that
`supersedes` another takes its place: a superseded record is never an anchor (when the newer record no longer holds
an anchor value, that value's anchor is dropped, as the fold of the log drops it), and same-day order is `at`.

Exit writes read the anchor of the exiting step (§5.3.7 item 2), and every due kind's anchor is `max(anchor, the last
intake's conclusion)`, so a re-intake restarts every due (`not_before`).

Public interface:
    Anchor(id, on, at), Anchors(by_step, by_value)
    with_record(anchors, record, anchor_values) -> Anchors
    not_before(anchor, intake) -> Optional[Anchor]
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, Mapping, Optional, Tuple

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


def with_record(anchors: Anchors, record: ValueRecord, anchor_values: Tuple[Tuple[str, str], ...]) -> Anchors:
    """`anchors` after `record` is written."""
    env = record.envelope
    new = Anchor(env.id, env.on, env.at)
    replaced = record.supersedes
    by_step: Dict[str, Anchor] = {step: a for step, a in anchors.by_step.items() if a.id != replaced}
    if _later(new, by_step.get(env.by)):
        by_step[env.by] = new
    by_value: Dict[Tuple[str, str], Anchor] = {k: a for k, a in anchors.by_value.items() if a.id != replaced}
    for field_name, value in anchor_values:
        if record.fields.get(field_name) == value and _later(new, by_value.get((field_name, value))):
            by_value[(field_name, value)] = new
    return Anchors(by_step=by_step, by_value=by_value)


def not_before(anchor: Optional[Anchor], intake: Optional[Anchor]) -> Optional[Anchor]:
    """The later of a due's anchor and the last intake's conclusion (§5.4.3)."""
    if anchor is None:
        return intake
    if intake is None:
        return anchor
    return anchor if (anchor.on, anchor.at) >= (intake.on, intake.at) else intake
