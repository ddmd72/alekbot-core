"""What the kernel's `pack` point asks of Learning's packs (COACHING_PLATFORM_RFC §5.5.7, §5.6.4). Pure.

`pack_spec(packs)` answers, over the packs of the record layout alone (a pack of the first layout has no records and no
version, so a course on it runs with no pack and no copy, as one whose language is `other` does):

- **select**: the pack whose code is the course's `learning:language`.
- **copy**: that pack's version and its records by stored part (`pack.parts_of`), at `start` and at a frame's first plan.
- **part_for**: the content a plan for a frame is checked against, as text. For each skill, its current half-level and
  the next one: that skill's can-dos at both. For the course items, which belong to no one skill, every half-level any
  skill stands at or comes to next: the grammar, sounds and phrases taught there, and the typical errors of the
  learner's first language that belong there, when a layer covers it. A skill with no level yet is taken at the
  half-level its frame starts at; `pre_A1` stands at A1 (the pack starts there); B2 has no next half-level, and a skill
  past B2 (`beyond`) brings nothing. Each line is an id and its words, with the level a mistake is corrected from: the
  prompts, the sources and the retired records are left out, for the checker judges coverage by the words alone.
  It reads the loaded pack, not the programme's own copy, until P16e brings the reader of the copy's parts: only a
  frame's later plans after a new pack version can differ, and nothing calls it live before the switch (P18).

Each is a small callable compared by the packs it holds, so two descriptors built from one package are equal.

Public interface:
    pack_spec(packs) -> PackSpec
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Iterable, List, Optional, Tuple

from ...coaching.api import PACK_COPY_AT_FRAME, PACK_COPY_AT_START, Facts, PackContent, PackSpec
from .course_pack import AnyPack
from .pack import GRAMMAR, HALVES, PACK_PARTS, PHRASE, SOUND_PRODUCE, SOUND_RECOGNISE, Pack, parts_of
from .vocabulary import FIRST_LANGUAGE, LANGUAGE, LEVEL, SKILLS

_PRE_A1: Final[str] = "pre_A1"
_ITEMS: Final[Tuple[Tuple[str, str], ...]] = ((GRAMMAR, "grammar"), (SOUND_PRODUCE, "sounds to say"),
                                              (SOUND_RECOGNISE, "sounds to recognise"), (PHRASE, "phrases"))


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


def _line(id_: str, half: str, text: str, correct_from: Optional[str] = None) -> str:
    return f"- {id_} · {half} · {text}" + (f" · corrected from {correct_from}" if correct_from else "")


def _content(pack: Pack, frame: str, facts: Facts) -> Optional[str]:
    by_skill = {skill: _halves(_said(facts, LEVEL, skill), frame) for skill in SKILLS}
    halves = {half for held in by_skill.values() for half in held}
    if not halves:
        return None
    sections: List[Tuple[str, List[str]]] = []
    for skill, held in by_skill.items():
        sections.append((f"{skill}, can-dos at {' and '.join(held)}", [
            _line(c.id, c.half, c.text) for c in pack.can_dos if c.skill == skill and c.half in held and not c.retired]))
    for part, title in _ITEMS:
        sections.append((title, [_line(i.id, i.half, i.text, i.correct_from) for i in pack.items
                                 if i.part == part and i.half in halves and not i.retired]))
    language = _said(facts, FIRST_LANGUAGE)
    sections.append((f"typical errors ({language})", [
        _line(e.id, e.half, e.text, e.correct_from) for e in pack.errors
        if language in e.languages and e.half in halves and not e.retired]))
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


class _PartFor(_Packs):
    def __call__(self, frame: str, facts: Facts) -> Optional[str]:
        pack = self.of(_said(facts, LANGUAGE))
        return _content(pack, frame, facts) if pack is not None else None


def pack_spec(packs: Iterable[AnyPack]) -> PackSpec:
    """The kernel's pack point over `packs` (module docstring)."""
    kept = tuple(pack for pack in packs if isinstance(pack, Pack))
    return PackSpec(select=_Select(kept), select_by=(LANGUAGE,), copy=_Copy(kept), part_for=_PartFor(kept),
                    copy_points=(PACK_COPY_AT_START, PACK_COPY_AT_FRAME), parts=PACK_PARTS)
