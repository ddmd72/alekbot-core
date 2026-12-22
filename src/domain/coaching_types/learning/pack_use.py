"""What the kernel's `pack` point asks of Learning's packs (COACHING_PLATFORM_RFC §5.5.7, §5.6.4). Pure.

`pack_spec(packs)` answers, over the packs of the record layout alone (a pack of the first layout has no records and no
version, so a course on it runs with no pack and no copy, as one whose language is `other` does):

- **select**: the pack whose code is the course's `learning:language`.
- **copy**: that pack's version and its records by stored part (`pack.parts_of`), at `start` and at a frame's first plan.
- **part_for**: the content a plan for a frame is checked against, as text. For each skill, its current half-level and
  the next one: that skill's can-dos at both. For the course items, which belong to no one skill, every half-level any
  skill stands at or comes to next: the grammar, sounds and phrases taught there, and the typical errors of the
  learner's first language that belong there, when a layer covers it, and the order those half-levels are taught in,
  each step with its reason, for a plan that leaves the order has to give its own. A skill with no level yet is taken at the
  half-level its frame starts at; `pre_A1` stands at A1 (the pack starts there); B2 has no next half-level, and a skill
  past B2 (`beyond`) brings nothing. Each line is an id and its words, with the level a mistake is corrected from: the
  prompts, the sources and the retired records are left out, for the checker judges coverage by the words alone.
  It reads the programme's own copy, never the loaded pack: `part_reads` names the copy's parts at those half-levels
  (the sounds and phrases are one part each), about a dozen documents, read only when a plan is checked.

`select` and `copy` are small callables compared by the packs they hold, so two descriptors built from one package are
equal.

Public interface:
    pack_spec(packs) -> PackSpec
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Final, Iterable, List, Mapping, Optional, Set, Tuple

from ...coaching.api import PACK_COPY_AT_FRAME, PACK_COPY_AT_START, Facts, PackContent, PackRecords, PackSpec
from .course_pack import AnyPack
from .pack import GRAMMAR, HALVES, PACK_PARTS, PHRASE, SOUND_PRODUCE, SOUND_RECOGNISE, Pack, half_slug, parts_of
from .vocabulary import FIRST_LANGUAGE, LANGUAGE, LEVEL, SKILLS

_PRE_A1: Final[str] = "pre_A1"
_ITEMS: Final[Tuple[Tuple[str, str], ...]] = ((GRAMMAR, "grammar"), (SOUND_PRODUCE, "sounds to say"),
                                              (SOUND_RECOGNISE, "sounds to recognise"), (PHRASE, "phrases"))
_WHOLE: Final[Tuple[str, ...]] = ("sounds", "phrases")              # one part for every half-level
_BY_HALF: Final[Tuple[str, ...]] = ("grammar-", "cando-", "errors-", "order-")
_ORDER_TITLE: Final[str] = "the order the course teaches in; a plan may depart from it with a reason"


def _said(facts: Facts, attribute: str, key: Optional[str] = None) -> str:
    value = facts.value(attribute, key)
    return str(value.fields.get("value") or "") if value is not None else ""


def _halves(level: str, frame: str) -> Tuple[str, ...]:
    """The current half-level and the next one of a skill at `level` in a course aimed at `frame`."""
    now = HALVES[0] if level == _PRE_A1 else level or frame
    if now not in HALVES:
        return ()
    at = HALVES.index(now)
    return HALVES[at:at + 2]


def _line(record: Mapping[str, Any]) -> str:
    since = record.get("correct_from")
    return f"- {record['id']} · {record['half']} · {record['text']}" + (f" · corrected from {since}" if since else "")


def _by_skill(frame: str, facts: Facts) -> Dict[str, Tuple[str, ...]]:
    return {skill: _halves(_said(facts, LEVEL, skill), frame) for skill in SKILLS}


def _part_reads(frame: str, facts: Facts, held: Tuple[str, ...]) -> Tuple[str, ...]:
    """The copy's parts the content comes from: those of the half-levels it covers, and the parts that hold every one."""
    halves = {half for some in _by_skill(frame, facts).values() for half in some}
    ends = tuple(f"-{half_slug(half)}" for half in halves)
    return tuple(name for name in held if halves and (
        name in _WHOLE or name.startswith(_BY_HALF) and name.endswith(ends)))


def _taken(parts: PackRecords, kind: str, halves: Set[str]) -> List[Mapping[str, Any]]:
    """The records of one kind still taught at `halves`, the lower half-levels first."""
    found = [r for name, records in parts.items() if name.split("-")[0] == kind
             for r in records if r["half"] in halves and not r.get("retired")]
    return sorted(found, key=lambda r: HALVES.index(r["half"]))


def _part_for(frame: str, facts: Facts, parts: PackRecords) -> Optional[str]:
    by_skill = _by_skill(frame, facts)
    halves = {half for held in by_skill.values() for half in held}
    sections: List[Tuple[str, List[str]]] = []
    can_dos = _taken(parts, "cando", halves)
    for skill, held in by_skill.items():
        sections.append((f"{skill}, can-dos at {' and '.join(held)}",
                         [_line(r) for r in can_dos if r["skill"] == skill and r["half"] in held]))
    items = [r for kind in ("grammar", "sounds", "phrases") for r in _taken(parts, kind, halves)]
    for part, title in _ITEMS:
        sections.append((title, [_line(r) for r in items if r["part"] == part]))
    language = _said(facts, FIRST_LANGUAGE)
    sections.append((f"typical errors ({language})",
                     [_line(r) for r in _taken(parts, "errors", halves) if language in r["languages"]]))
    sections.append((_ORDER_TITLE, [_line(r) + (f" · why: {r['reason']}" if r.get("reason") else "")
                                    for r in _taken(parts, "order", halves)]))
    return "\n".join("\n".join([f"{title}:", *lines]) for title, lines in sections if lines) or None


@dataclass(frozen=True)
class _Packs:
    packs: Tuple[Pack, ...]

    def of(self, code: Optional[str]) -> Optional[Pack]:
        return next((pack for pack in self.packs if pack.code == code), None)


class _Select(_Packs):
    def __call__(self, facts: Facts) -> Optional[str]:
        pack = self.of(_said(facts, LANGUAGE))
        return pack.code if pack is not None else None


class _Copy(_Packs):
    def __call__(self, code: str) -> Optional[PackContent]:
        pack = self.of(code)
        return PackContent(pack.version, parts_of(pack)) if pack is not None else None


def pack_spec(packs: Iterable[AnyPack]) -> PackSpec:
    """The kernel's pack point over `packs` (module docstring)."""
    kept = tuple(pack for pack in packs if isinstance(pack, Pack))
    return PackSpec(select=_Select(kept), select_by=(LANGUAGE,), copy=_Copy(kept), part_for=_part_for,
                    part_reads=_part_reads, copy_points=(PACK_COPY_AT_START, PACK_COPY_AT_FRAME), parts=PACK_PARTS)
