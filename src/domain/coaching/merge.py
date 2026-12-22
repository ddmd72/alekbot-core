"""Merge: how a write lands on the value in force (COACHING_PLATFORM_RFC §5.3.1; kernel concept §4.2, §4.3). Pure.

- **Fields.** A `set` merges its typed fields onto the current value; `None` clears a field.
- **M1 replace / M2 accumulate.** Both are a new record that `supersedes` nothing or the value it replaces; a list
  attribute (M2) keeps one value per entry key, so its merge is per entry.
- **M3 standing.** A standing written by a step that is not one of the belief's concluders is kept as `provisional`
  (the write is kept, its standing not applied), but for one: a step that opens the belief's epoch may say `not_shown`,
  since its exit is that every belief is placed or not shown. Within an epoch a value is replaced only by one of equal or stronger
  standing; a new epoch (opened by an intake) or an override step's conclusion replaces whatever the standing.
  `not_shown` is a conclusion with no evidence, ranked with the weakest level.

Public interface:
    merge_fields(current, given) -> dict
    effective_standing(attribute, by, standing) -> Optional[str]
    m3_replaces(attribute, current, proposed) -> bool
    Standing(standing, epoch, by)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional

from .extension.vocabulary import Attribute, MergeRule
from .names import NOT_SHOWN, PROVISIONAL


def merge_fields(current: Mapping[str, Any], given: Mapping[str, Any]) -> Dict[str, Any]:
    merged = dict(current)
    for name, value in given.items():
        if value is None:
            merged.pop(name, None)
        else:
            merged[name] = value
    return merged


def effective_standing(attribute: Attribute, by: str, standing: Optional[str]) -> Optional[str]:
    """The standing a write keeps (the module's M3): `provisional` from a step that does not conclude the belief, but
    for `not_shown` from a step that opens its epoch."""
    if attribute.merge is not MergeRule.STANDING or standing is None or by in attribute.concluders:
        return standing
    opens = attribute.standing is not None and by in attribute.standing.epoch_steps
    return NOT_SHOWN if opens and standing == NOT_SHOWN else PROVISIONAL


@dataclass(frozen=True)
class Standing:
    standing: Optional[str]
    epoch: Optional[str]
    by: str


def _rank(attribute: Attribute, standing: Optional[str]) -> int:
    levels = attribute.standing.levels if attribute.standing else ()
    if standing in levels:
        return levels.index(standing) + 1
    return 0   # provisional, not_shown, or no standing


def m3_replaces(attribute: Attribute, current: Optional[Standing], proposed: Standing) -> bool:
    """Whether `proposed` replaces `current` under M3 (always, for M1 and M2)."""
    if attribute.merge is not MergeRule.STANDING or current is None:
        return True
    scheme = attribute.standing
    if scheme is not None and proposed.by in scheme.override_steps:
        return True
    if proposed.epoch != current.epoch:
        return True
    if current.standing == NOT_SHOWN:
        return True
    return _rank(attribute, proposed.standing) >= _rank(attribute, current.standing)
