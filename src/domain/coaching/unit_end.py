"""A unit's attempts and its end (COACHING_PLATFORM_RFC §5.3.1, §5.3.6 item 6, §13 P15; kernel concept §3.8, PP-28):
which lineage and attempt a unit plan in force opens, what a `unit_result` holds and what follows it. Pure: stdlib and
domain.

- **The attempt** is counted per unit id over the log of `unit`: the current one while its unit runs with no result,
  else one more than the unit ever had, whatever units ran between. So a unit id and an attempt name one stretch of
  work for good: its results, its evidence pages and its plan-line stamps.
- **The lineage** comes from the outline (§5.3.6 item 6): the unit's entry in the programme plan it stands in names it
  (`lineage`), and says nothing when the unit's id is its lineage. An outline is one frame's (a programme plan is `for`
  a frame value, §5.2.3), so a lineage is a name within a frame: `u1` of one frame and `u1` of another are two units.
  The unit's record cites the programme plan its lineage was read from, which tells the frame later.

- **The result is of the unit attempt in force.** Code stamps the unit and the attempt; a result of an earlier attempt
  lends the new one nothing (its failing part least of all).
- **The part.** `not_met` names the failing part and `unscored` the part not run: the next unit plan carries it, so a
  result without it is refused, like a span without its typed fields. `met` names none.
- **The lineage rule.** A gate not met sends the failing part back to `unit_plan`, a second one in a row to `review`,
  a third writes a re-plan trigger. An unscored gate is run once more on its first unscored attempt alone, unless its
  part is missing because a call was never sent (that part goes into the next unit); a second unscored attempt is
  decided on the evidence there is. Both are counted by code from the log: the attempts of this lineage whose latest
  result is `not_met` (or `unscored`) since the last `met`, in the order they ran; an unscored attempt counts as no
  miss and ends no row. Nothing is stored: the answer of the write states the count and what follows.

Public interface:
    UnitAttemptId = (unit id, attempt), LineageKey = (frame, lineage)
    lineage_of(programme, unit_id) -> str, lineage_key(unit, plans) -> LineageKey
    entry_at(programme, unit, plans) -> Optional[int]       where a unit that was opened stands in an outline
    opened_attempt(units, result, unit_id, key, plans) -> int
    lineage_attempts(units, plans) -> tuple of UnitAttemptId        those of the latest unit's lineage
    result_fields(current, unit, given) -> fields
    part_problem(fields) -> Optional[str]
    misses(results, fields, attempts) -> int, unscored(results, fields, attempts) -> int
"""
from __future__ import annotations

from itertools import takewhile
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple

from . import coaching_tool_texts as texts
from .merge import merge_fields
from .names import PROGRAMME_PLAN, UnitResult
from .records import PlanRecord, ValueRecord
from .references import outline_unit

UnitAttemptId = Tuple[str, int]
LineageKey = Tuple[Optional[str], str]

_NEEDS_PART = (UnitResult.NOT_MET.value, UnitResult.UNSCORED.value)


def _attempt_id(fields: Mapping[str, Any], unit: str) -> UnitAttemptId:
    return str(fields.get(unit) or ""), int(fields.get("attempt") or 1)


def lineage_of(programme: Optional[PlanRecord], unit_id: str) -> str:
    """The lineage `programme`'s outline gives the unit, or the unit's id when it names none."""
    return str(outline_unit(programme, unit_id).get("lineage") or "").strip() or unit_id


def lineage_key(unit: ValueRecord, plans: Mapping[str, PlanRecord]) -> LineageKey:
    """The lineage of a `unit` value with the frame it is a name in, None when no programme plan was there."""
    cited = (plans.get(c) for c in unit.cites)
    frame = next((p.for_ for p in cited if p is not None and p.plan_kind == PROGRAMME_PLAN), None)
    return frame, str(unit.fields.get("lineage") or unit.fields.get("id") or "")


def entry_at(programme: PlanRecord, unit: ValueRecord, plans: Mapping[str, PlanRecord]) -> Optional[int]:
    """The place in `programme`'s outline of the unit a `unit` value opened, by its lineage, since a later version may
    number its units anew; None: no unit of this plan."""
    frame, lineage = lineage_key(unit, plans)
    if frame != programme.for_:
        return None
    return next((n for n in range(len(programme.outline)) if lineage_of(programme, f"u{n + 1}") == lineage), None)


def opened_attempt(units: Sequence[ValueRecord], result: Optional[ValueRecord], unit_id: str, key: LineageKey,
                   plans: Mapping[str, PlanRecord]) -> int:
    """The attempt a unit plan in force opens `unit_id` with (module docstring): `units` is the log of `unit`, oldest
    first, `result` the `unit_result` in force, `key` the lineage being opened."""
    earlier = [_attempt_id(u.fields, "id")[1] for u in units if u.fields.get("id") == unit_id]
    if not earlier:
        return 1
    running = _attempt_id(units[-1].fields, "id")
    closed = result is not None and _attempt_id(result.fields, "unit") == running
    if running[0] == unit_id and not closed and lineage_key(units[-1], plans) == key:
        return running[1]
    return max(earlier) + 1


def lineage_attempts(units: Sequence[ValueRecord], plans: Mapping[str, PlanRecord]) -> Tuple[UnitAttemptId, ...]:
    """Every attempt, under whatever unit id, of the lineage of the latest of `units` (not empty, oldest first)."""
    key = lineage_key(units[-1], plans)
    return tuple(_attempt_id(u.fields, "id") for u in units if lineage_key(u, plans) == key)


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


def _row(results: Iterable[ValueRecord], fields: Mapping[str, Any],
         attempts: Optional[Iterable[UnitAttemptId]]) -> Tuple[str, ...]:
    """The latest outcome of each attempt of the lineage since its last `met`, newest first, `fields` (the result
    being written) among them: an attempt judged again counts by its last result alone."""
    own = None if attempts is None else {*attempts, _attempt_id(fields, "unit")}
    latest: Dict[UnitAttemptId, str] = {}
    for logged in [r.fields for r in results] + [fields]:
        ran = _attempt_id(logged, "unit")
        if ran in own if own is not None else logged.get("unit") == fields.get("unit"):
            latest[ran] = str(logged.get("result") or "")
    newest = reversed(tuple(latest.values()))               # in the order the attempts were first concluded
    return tuple(takewhile(lambda outcome: outcome != UnitResult.MET.value, newest))


def misses(results: Iterable[ValueRecord], fields: Mapping[str, Any],
           attempts: Optional[Iterable[UnitAttemptId]] = None) -> int:
    """How many attempts of the lineage in a row were not met, `fields` (the result being written) the latest of them;
    0 when it is not `not_met`. `results` is the log of `unit_result`, oldest first; `attempts` the lineage's, every
    attempt of the unit's id when not given."""
    return _count(UnitResult.NOT_MET, results, fields, attempts)


def unscored(results: Iterable[ValueRecord], fields: Mapping[str, Any],
             attempts: Optional[Iterable[UnitAttemptId]] = None) -> int:
    """How many attempts of the lineage since its last `met` stand unscored, this result the latest of them; 0 when it
    is not `unscored`. Its arguments are those of `misses`."""
    return _count(UnitResult.UNSCORED, results, fields, attempts)


def _count(outcome: UnitResult, results: Iterable[ValueRecord], fields: Mapping[str, Any],
           attempts: Optional[Iterable[UnitAttemptId]]) -> int:
    return _row(results, fields, attempts).count(outcome.value) if fields.get("result") == outcome.value else 0
