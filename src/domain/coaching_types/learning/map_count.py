"""What a map of a level leaves out, and how much new it asks of a lesson, counted at every write of a programme plan and
told in its answer (COACHING_PLATFORM_RFC §5.5.7, §5.6.4). Pure.

A map promises every open point of its level a place or an honest excuse, and nobody else holds it to that: the plan's
checker reads one half-level ahead of each skill, and a mended map is checked by no one. So code names what has neither,
and refuses nothing, for only the coach knows what is left out on purpose:

- **The points** are those of the course's own copy: the can-dos of each skill, and the grammar, phrases and sounds of
  every half-level any skill still has before it, from where it stands until the frame ends (the frame A1 takes in A0, a level
  its half with a plus; what the pack has nothing at brings nothing). The skills
  the course leaves for later (`LATER_SKILLS`) are left out: a map takes none of their can-dos, as its text says.
- **A place** is the id in the `items` or `can_dos` of any unit. **With no place, but not missing**: a grammar point, phrase
  or sound whose label in any skill says known in use, too early or excused, or whose label in writing says known on
  paper; one held in part has a corner to come, so it is missing. Neither known label holds against one of speaking that says
  `unknown` or `shaky`: whole in writing it still has to be said. That it was said right (`said_right`) settles nothing for writing. A
  can-do done alone or excused.
- **New to a unit** is a grammar point, phrase or sound that no unit before it names and no label calls known, held in
  part, shaky or assumed. It stands beside the unit's size in lessons, for a load is the work, and only the coach can weigh it.

With no copy of a pack only the second is told, over the ids the map itself names.

Public interface:
    MAP_COUNT: PlanCount        `say(frame, facts, parts, outline)`, over what `reads` and `values` ask for
"""
from __future__ import annotations

from typing import Any, Dict, FrozenSet, List, Mapping, Sequence, Set, Tuple

from ...coaching.api import Facts, PackRecords, PlanCount
from .pack import HALVES, LEVELS, half_slug, level_of
from .pack_records import said, standing_at, taken
from .vocabulary import ASKED_SKILLS, CAN_DO, ITEM_LABEL, LEVEL

_TOO_EARLY, _IN_USE = frozenset({"too_early"}), frozenset({"known_use"})
_WHOLE, _WRITING = frozenset({"known_paper"}), "writing"           # typed whole: no lesson has to bring it
_NOT_SAID, _SPEAKING = frozenset({"unknown", "shaky"}), "speaking"
_KNOWN = frozenset({"known_use", "known_paper", "said_right", "in_part", "shaky", "assumed"})
_KINDS = ("grammar", "phrases", "sounds")

Outline = Sequence[Mapping[str, Any]]


def _to_the_end(frame: str, facts: Facts) -> Dict[str, FrozenSet[str]]:
    """The half-levels each skill has before it, its own included, to the end of `frame`; none for an unknown frame."""
    if frame not in LEVELS:
        return {}
    end = max(at for at, half in enumerate(HALVES) if level_of(half) == frame)
    found: Dict[str, FrozenSet[str]] = {}
    for skill in ASKED_SKILLS:
        now = standing_at(said(facts, LEVEL, skill), frame)
        found[skill] = frozenset(HALVES[HALVES.index(now):end + 1]) if now is not None else frozenset()
    return found


def _reads(frame: str, facts: Facts, held: Tuple[str, ...]) -> Tuple[str, ...]:
    halves = {half for some in _to_the_end(frame, facts).values() for half in some}
    asked = {f"{kind}-{half_slug(half)}" for kind in ("grammar", "cando") for half in halves} | {"phrases", "sounds"}
    return tuple(name for name in held if halves and name in asked)


def _labelled(facts: Facts, values: FrozenSet[str], excused: bool = False, skill: str = "") -> Set[str]:
    """The items a label of `skill`, of any for "" (its key is `<item>:<skill>`), calls one of `values`, or, with `excused`,
    excuses."""
    keyed = (((v.key or "").rpartition(":"), v.fields) for v in facts.values.get(ITEM_LABEL, ()))
    return {item for (item, _, of), fields in keyed if (not skill or of == skill)
            and (fields.get("value") in values or excused and fields.get("excused"))}


def _ids(entry: Mapping[str, Any], name: str) -> List[str]:
    given = entry.get(name)
    return [str(i) for i in given] if isinstance(given, (list, tuple)) else []


def _missing(frame: str, facts: Facts, parts: PackRecords, outline: Outline) -> str:
    by_skill = _to_the_end(frame, facts)
    halves = frozenset(half for some in by_skill.values() for half in some)
    placed = {i for entry in outline for name in ("items", "can_dos") for i in _ids(entry, name)}
    known = _labelled(facts, _IN_USE) | _labelled(facts, _WHOLE, skill=_WRITING)
    settled = placed | _labelled(facts, _TOO_EARLY, excused=True) | (known - _labelled(facts, _NOT_SAID, skill=_SPEAKING))
    done = placed | {v.key for v in facts.values.get(CAN_DO, ())
                     if v.fields.get("value") == "alone" or v.fields.get("excused")}
    groups: Dict[Tuple[str, str], List[str]] = {}
    for kind in _KINDS:
        for r in taken(parts, kind, halves):
            if r["id"] not in settled:
                groups.setdefault((r["half"], kind), []).append(r["id"])
    for r in taken(parts, "cando", halves):
        if r["half"] in by_skill.get(r["skill"], ()) and r["id"] not in done:
            groups.setdefault((r["half"], f"can-dos of {r['skill']}"), []).append(r["id"])
    if not any(taken(parts, kind, halves) for kind in (*_KINDS, "cando")):
        return ""
    if not groups:
        return "every point of the pack still ahead in this level has a unit or a label that settles it"
    named = "; ".join(f"{half} {kind} ({len(ids)}): {', '.join(ids)}" for (half, kind), ids in sorted(
        groups.items(), key=lambda g: HALVES.index(g[0][0])))
    return ("points of the level with no unit, and no label that says known in use, known on paper in writing, too early or "
            f"excused, or known but `unknown` or `shaky` in speaking (a can-do: done alone or excused): {named}. What is left out on purpose gets its excuse on its label, and the level need not "
            "be filled; what was forgotten gets a unit in the next version of this map, for a map under its check the one "
            "that answers the findings")


def _load(facts: Facts, outline: Outline) -> str:
    known = _labelled(facts, _KNOWN)
    rows, total = [], 0
    for n, entry in enumerate(outline, start=1):
        new = [i for i in dict.fromkeys(_ids(entry, "items")) if i not in known]
        known.update(new)
        size = entry.get("size")
        lessons = int(size) if isinstance(size, (int, float)) and not isinstance(size, bool) and size > 0 else 0
        total += lessons
        rows.append(f"u{n} {len(new)} in {lessons or 'no size given'}")
    if not rows:
        return ""
    return (f"new grammar points, phrases and sounds in each unit's lessons: {' · '.join(rows)}; {total} lessons in all. "
            "Weigh whether the lessons hold them beside what comes back")


def _say(frame: str, facts: Facts, parts: PackRecords, outline: Outline) -> str:
    return ". ".join(part for part in (_missing(frame, facts, parts, outline), _load(facts, outline)) if part)


MAP_COUNT = PlanCount(say=_say, reads=_reads, values=(ITEM_LABEL, CAN_DO))
