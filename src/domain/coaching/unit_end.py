"""The end of a unit (COACHING_PLATFORM_RFC §5.3.1, §13 P15; kernel concept §3.8, PP-28): what a `unit_result` holds
and what follows it. Pure: stdlib and domain.

- **The result is of the unit attempt in force.** Code stamps the unit and the attempt; a result of an earlier attempt
  lends the new one nothing (its failing part least of all).
- **The part.** `not_met` names the failing part and `unscored` the part not run: the next unit plan carries it, so a
  result without it is refused, like a span without its typed fields. `met` names none.
- **The lineage rule.** A gate not met sends the failing part back to `unit_plan`, a second one in a row to `review`,
  a third writes a re-plan trigger; an unscored gate is run once more. The misses are counted by code from the log: the
  attempts of this unit whose latest result is `not_met` since the last `met`; an unscored attempt counts as no miss
  and ends no row. Nothing is stored: the answer of the write states the count and what follows.

Public interface:
    result_fields(current, unit, given) -> fields
    part_problem(fields) -> Optional[str]
    misses(results, fields) -> int
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, Optional

from . import coaching_tool_texts as texts
from .merge import merge_fields
from .names import UnitResult
from .records import ValueRecord

_NEEDS_PART = (UnitResult.NOT_MET.value, UnitResult.UNSCORED.value)


def result_fields(current: Optional[ValueRecord], unit: Optional[ValueRecord],
                  given: Mapping[str, Any]) -> Dict[str, Any]:
    """The result as stored: `given` over the result in force when that one is of the same attempt, stamped with the
    unit and attempt in force; `met` keeps no part."""
    stamp = {"unit": unit.fields.get("id"), "attempt": unit.fields.get("attempt")} if unit is not None else {}
    same = current is not None and all(current.fields.get(k) == v for k, v in stamp.items())
    fields = {**merge_fields(current.fields if same and current is not None else {}, given), **stamp}
    if fields.get("result") == UnitResult.MET.value:
        fields.pop("part", None)
    return fields


def part_problem(fields: Mapping[str, Any]) -> Optional[str]:
    """Why the result is refused: a gate not met, or not scored, without its part."""
    result = str(fields.get("result") or "")
    return texts.unit_part_missing(result) if result in _NEEDS_PART and not fields.get("part") else None


def misses(results: Iterable[ValueRecord], fields: Mapping[str, Any]) -> int:
    """How many attempts of the unit in a row were not met, `fields` (the result being written) the latest of them;
    0 when it is not `not_met`. `results` is the log of `unit_result`, oldest first."""
    latest: Dict[int, str] = {}
    for fields_ in [r.fields for r in results if r.fields.get("unit") == fields.get("unit")] + [fields]:
        latest[int(fields_.get("attempt") or 0)] = str(fields_.get("result") or "")
    if fields.get("result") != UnitResult.NOT_MET.value:
        return 0
    count = 0
    for attempt in sorted(latest, reverse=True):
        if latest[attempt] == UnitResult.MET.value:
            break
        count += latest[attempt] == UnitResult.NOT_MET.value
    return count
