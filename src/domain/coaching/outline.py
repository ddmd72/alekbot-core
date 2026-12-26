"""The outline of a plan being written, from what the coach sent to the lines that are stored (COACHING_PLATFORM_RFC
§5.3.1). Pure: stdlib and domain.

A plan is always stored whole, as a new version, so every reader finds all of it in one record. Writing it whole is another
matter: a unit's lines are the longest text a coach writes, and most of a revision is what stood there before. So an entry
of the outline is one of two things:

| The entry | The line it gives |
|---|---|
| without `line` | a new one, as sent |
| with `line`, the number (or the id) a line has in the version `derived_from` names, the base | that line as it stands there, with the fields sent beside `line` in place of its own; null takes a field out |

The entries' order is the new plan's, and a line of the base no entry points at is not in it. The base's prose and cites are
taken over by every plan that derives from it, whether an entry points or not (`write_ops`). A first plan points at nothing:
with no version named and none saved, `line` is a number the coach gave its own lines, and is left out unread (`first_plan`).

**What a pointing entry is refused for** (`base_problem`, `unknown_lines`, `newer_version`): there is no base, it is no version
of this same plan (kind and `for`), it has no such line, or a newer version was made from it: a change of the older one would
lose, unseen, what the newer one changed. The answer says what to send instead. All of it is told only at the commit, once the
turn's earlier writes were looked through: a turn that is run again sends the same plan over what its first attempt saved.

**What does not hold of a line is never a reason to refuse it** (§5.3.1). A text over its field's length is cut
(`write_rules.within_limits`); any other field that does not hold is left out, and beside `line` the base's then stays. The
answer names each, by the entry's number. A field no line gets any more (`PlanFields.kept`) is left out the same way; the one
the base's line holds stays, or goes when null is sent. A line that stands as in the base is told nothing of: it was not written here.
A unit of a programme plan that stands under another number than in the base, and says nothing of its lineage, is named too
(`moved`): by its number it would carry on another unit's misses.

Public interface:
    Outline(lines, dropped, cut, missing, unchanged, moved)   the lines as stored, what the answer names, the numbers of the
                                                          lines that stand as they are in the base, and the units moved, each
                                                          with its number, the one it had and the lineage it had there
    points(raw) -> bool                                   whether an entry points at a line of the base
    first_plan(plans, named, kind, for_) -> bool          no version is named and none of this plan is saved
    base_problem(plans, base, named, kind, for_) -> str   why the version named gives no lines; "" when it does
    unknown_lines(raw, base) -> str
    newer_version(plans, base) -> Optional[PlanRecord]    the newest version made from `base`, or from one made from it
    read_outline(descriptor, raw, base) -> Outline
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Final, FrozenSet, List, Mapping, Optional, Set, Tuple

from . import coaching_tool_texts as texts
from .descriptor import TypeDescriptor
from .names import PROGRAMME_PLAN
from .records import PlanRecord
from .unit_end import lineage_of
from .write_rules import kept_fields, line_ids, registered_sets, within_limits

LINE: Final[str] = "line"
LINEAGE: Final[str] = "lineage"
_NOTHING: Final[Tuple[Any, ...]] = (None, "", [], ())


@dataclass(frozen=True)
class Outline:
    lines: Tuple[Dict[str, Any], ...] = ()
    dropped: Tuple[str, ...] = ()
    cut: Tuple[str, ...] = ()
    missing: Tuple[str, ...] = ()
    unchanged: FrozenSet[int] = frozenset()
    moved: Tuple[Tuple[int, int, str], ...] = ()


def _points(entry: Any) -> bool:
    return isinstance(entry, dict) and entry.get(LINE) not in (None, "")


def points(raw: Any) -> bool:
    return isinstance(raw, list) and any(map(_points, raw))


def _newest(plans: Mapping[str, PlanRecord], kind: str, for_: str) -> str:
    own = [p for p in plans.values() if (p.plan_kind, p.for_) == (kind, for_)]
    return max(own, key=lambda p: p.version).envelope.id if own else ""


def first_plan(plans: Mapping[str, PlanRecord], named: str, kind: str, for_: str) -> bool:
    return not named and not _newest(plans, kind, for_)


def base_problem(plans: Mapping[str, PlanRecord], base: Optional[PlanRecord], named: str, kind: str, for_: str) -> str:
    if base is None:
        return texts.outline_base_missing(named, _newest(plans, kind, for_))
    if (base.plan_kind, base.for_) != (kind, for_):
        return texts.outline_base_other(base.envelope.id, (base.plan_kind, base.for_), (kind, for_),
                                        _newest(plans, kind, for_))
    return ""


def newer_version(plans: Mapping[str, PlanRecord], base: PlanRecord) -> Optional[PlanRecord]:
    later = sorted((p for p in plans.values() if (p.plan_kind, p.for_) == (base.plan_kind, base.for_)
                    and p.version > base.version), key=lambda p: p.version)
    made: Dict[str, PlanRecord] = {base.envelope.id: base}
    for plan in later:                  # a version is made only from one saved before it
        if plan.derived_from in made:
            made[plan.envelope.id] = plan
    newest = max(made.values(), key=lambda p: p.version)
    return newest if newest is not base else None


def _number(raw: Any, base: PlanRecord) -> Optional[int]:
    """The number of the base's line that `raw` names, by its number or by its id."""
    named = str(int(raw)) if isinstance(raw, float) and raw.is_integer() else str(raw).strip()
    ids = ([f"u{n}" for n in range(1, len(base.outline) + 1)] if base.plan_kind == PROGRAMME_PLAN
           else line_ids(base.for_, base.outline))
    return next((n for n, id_ in enumerate(ids, start=1) if named in (str(n), id_)), None)


def unknown_lines(raw: Any, base: PlanRecord) -> str:
    unknown = [(n, str(e[LINE])) for n, e in enumerate(raw, start=1) if _points(e) and _number(e[LINE], base) is None]
    return texts.outline_lines_unknown(unknown, base.envelope.id, len(base.outline)) if unknown else ""


def read_outline(descriptor: TypeDescriptor, raw: Any, base: Optional[PlanRecord]) -> Outline:
    """The lines `raw` gives (module docstring); `base` is what its pointing entries point into, all of them at a line it has."""
    if raw and not isinstance(raw, list):
        return Outline(dropped=(texts.OUTLINE_NOT_LIST,))
    plan = descriptor.vocabulary.plan_fields
    registered, declared = registered_sets(descriptor), {spec.name for spec in plan.line_fields}
    lines: List[Dict[str, Any]] = []
    dropped: List[str] = []
    cut: List[str] = []
    missing: List[str] = []
    unchanged: Set[int] = set()
    moved: List[Tuple[int, int, str]] = []
    for n, entry in enumerate(raw or (), start=1):
        if not isinstance(entry, dict):
            dropped.append(texts.outline_line_dropped(n, texts.LINE_NOT_OBJECT))
            continue
        number = _number(entry[LINE], base) if base is not None and _points(entry) else None
        stood: Dict[str, Any] = dict(base.outline[number - 1]) if base is not None and number is not None else {}
        old = [k for k in plan.kept if entry.get(k) not in _NOTHING]
        sent, cuts = within_limits(plan.line_fields, {k: v for k, v in entry.items() if k != LINE and k not in old})
        kept, reasons = kept_fields(plan.line_fields, sent, registered)
        line = {**stood, **{k: v for k, v in sent.items() if k not in declared}, **kept}
        if number is not None:
            line = {k: v for k, v in line.items() if v is not None}
        lines.append(line)
        if (base is not None and base.plan_kind == PROGRAMME_PLAN and number not in (None, len(lines))
                and LINEAGE not in entry and not line.get(LINEAGE)):
            moved.append((len(lines), number, lineage_of(base, f"u{number}")))
        dropped.extend(texts.outline_line_dropped(n, reason) for reason in (*reasons, *map(texts.line_field_gone, old)))
        cut.extend(texts.outline_line_cut(n, *of) for of in cuts)
        if number is not None and line == stood:
            unchanged.add(len(lines))
            continue
        there = {**stood, **sent}           # a field sent and left out is named already, not missing too
        for name, needed in plan.line_needs:
            absent = [other for other in needed if there.get(other) in _NOTHING]
            if line.get(name) and absent:
                missing.append(texts.outline_line_needs(n, name, absent))
    return Outline(tuple(lines), tuple(dropped), tuple(cut), tuple(missing), frozenset(unchanged),
                   tuple(moved))
