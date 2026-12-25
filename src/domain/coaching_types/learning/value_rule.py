"""What Learning asks of a value beyond its fields, where only the packs held can tell (COACHING_PLATFORM_RFC §5.6.1,
§5.6.4). Pure. The kernel asks at the write (`TypeDescriptor.value_rule`); what was stored before is never judged again.

- **`learning:language` `other` with the name of a language there is a pack for** is refused, and the refusal names the code.
  `other` is always a valid value, so nothing else would show that the course runs without the pack it could have had:
  no can-dos, no order, no typical mistakes. The name is held to the pack's own names and its code as a whole, never word
  by word: a language whose name only contains another's is another language.
- **`frame` above the last level of the course's pack** is refused, and the refusal names that level: a level the pack does not
  reach has nothing to plan from and nothing to check. It goes by the pack held, not by the course's copy, since the first
  plan of a level copies the pack held. A course with no pack plans its content itself and may aim at any level. The kernel
  asks the same of the level a programme plan is `for`.
- **`learning:level` at a half-level the course's pack lacks** is refused, and the refusal names those next to it that the pack
  has. The pages list the half-levels of every pack held, so one that only another language's pack has can be seen and
  taken; the check of a plan and the count of a map would then go by the pack's next half-level and leave out what the
  skill still lacks. The two ends of the scale, `pre_A1` and `beyond`, and a course with no pack are free.

Public interface:
    value_rule(packs) -> ValueRule
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Mapping, Tuple

from ...coaching.api import Facts, ValueRule
from .pack import HALVES, LEVELS, Pack, level_of
from .vocabulary import LANGUAGE, LEVEL, OTHER

_FRAME: Final[str] = "frame"


@dataclass(frozen=True)
class _Problem:
    """Compared by the packs it holds, so that two descriptors built from one package are equal."""

    packs: Tuple[Pack, ...]

    def __call__(self, attribute: str, fields: Mapping[str, Any], facts: Facts) -> str:
        if attribute == LANGUAGE:
            return self._language(fields)
        value, halves = str(fields.get("value") or ""), self._halves(facts)
        if not halves:
            return ""
        return _level_lacked(value, halves) if attribute == LEVEL else _past_the_end(value, halves)

    def _halves(self, facts: Facts) -> Tuple[str, ...]:
        """The half-levels of the pack held for the course's language; none for a course with no pack."""
        language = facts.value(LANGUAGE)
        code = language.fields.get("value") if language is not None else None
        return next((p.halves for p in self.packs if p.code == code), ())

    def _language(self, fields: Mapping[str, Any]) -> str:
        name = str(fields.get("name") or "").strip()
        held = next((p for p in self.packs if name.casefold() in (p.code, *p.names)), None)
        if fields.get("value") != OTHER or held is None:
            return ""
        return (f"there is a course pack for {name}: write `value` {held.code} and leave `name` out. `{OTHER}` is for a language "
                "with no pack, and a course on it has no can-dos, no order and no typical mistakes to work from")


def _past_the_end(frame: str, halves: Tuple[str, ...]) -> str:
    last = level_of(halves[-1])
    if frame not in LEVELS or LEVELS.index(frame) <= LEVELS.index(last):
        return ""
    return (f"the course's pack ends with {last}, so nothing of {frame} could be planned or checked: the highest level a "
            f"course on it may work towards is {last}")


def _level_lacked(level: str, halves: Tuple[str, ...]) -> str:
    if level not in HALVES or level in halves:
        return ""
    at = HALVES.index(level)
    near = (*[h for h in halves if HALVES.index(h) < at][-1:], *[h for h in halves if HALVES.index(h) > at][:1])
    return (f"the course's pack has no {level}: the nearest it has {'is' if len(near) == 1 else 'are'} {' and '.join(near)}. "
            f"A skill below {halves[0]} is `pre_A1`, one past {halves[-1]} is `beyond`")


def value_rule(packs: Tuple[Pack, ...]) -> ValueRule:
    return ValueRule(reads={LANGUAGE: (), LEVEL: (LANGUAGE,), _FRAME: (LANGUAGE,)}, problem=_Problem(packs))
