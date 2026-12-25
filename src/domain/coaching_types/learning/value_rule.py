"""What Learning asks of a value beyond its fields, where only the packs held can tell (COACHING_PLATFORM_RFC §5.6.1,
§5.6.4). Pure. The kernel asks at the write (`TypeDescriptor.value_rule`); what was stored before is never judged again.

- **`learning:language` `other` with the name of a language there is a pack for** is refused, and the refusal names the code.
  `other` is always a valid value, so nothing else would show that the course runs without the pack it could have had:
  no can-dos, no order, no typical mistakes. The name is held to the pack's own names and its code as a whole, never word
  by word: a language whose name only contains another's is another language.
- **`frame` above the last level of the course's pack** is refused, and the refusal names that level: a level the pack does not
  reach has nothing to plan from and nothing to check. It goes by the pack held, not by the course's copy, since the first
  plan of a level copies the pack held. A course with no pack plans its content itself and may aim at any level.

Public interface:
    value_rule(packs) -> ValueRule
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Mapping, Tuple

from ...coaching.api import Facts, ValueRule
from .pack import LEVELS, Pack, level_of
from .vocabulary import LANGUAGE, OTHER

_FRAME: Final[str] = "frame"


@dataclass(frozen=True)
class _Problem:
    """Compared by the packs it holds, so that two descriptors built from one package are equal."""

    packs: Tuple[Pack, ...]

    def __call__(self, attribute: str, fields: Mapping[str, Any], facts: Facts) -> str:
        return self._language(fields) if attribute == LANGUAGE else self._frame(fields, facts)

    def _language(self, fields: Mapping[str, Any]) -> str:
        name = str(fields.get("name") or "").strip()
        held = next((p for p in self.packs if name.casefold() in (p.code, *p.names)), None)
        if fields.get("value") != OTHER or held is None:
            return ""
        return (f"there is a course pack for {name}: write `value` {held.code} and leave `name` out. `{OTHER}` is for a language "
                "with no pack, and a course on it has no can-dos, no order and no typical mistakes to work from")

    def _frame(self, fields: Mapping[str, Any], facts: Facts) -> str:
        language, frame = facts.value(LANGUAGE), str(fields.get("value") or "")
        code = language.fields.get("value") if language is not None else None
        taught = next((p.halves for p in self.packs if p.code == code), ())
        if not taught or frame not in LEVELS:
            return ""
        last = level_of(taught[-1])
        if LEVELS.index(frame) <= LEVELS.index(last):
            return ""
        return (f"the course's pack ends with {last}, so nothing of {frame} could be planned or checked: the highest level a "
                f"course on it may work towards is {last}")


def value_rule(packs: Tuple[Pack, ...]) -> ValueRule:
    return ValueRule(reads={LANGUAGE: (), _FRAME: (LANGUAGE,)}, problem=_Problem(packs))
