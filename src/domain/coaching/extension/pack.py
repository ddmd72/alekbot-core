"""Extension point 7, `pack` (COACHING_PLATFORM_RFC §5.5.7; kernel concept §8.8). Pure.

`parse(files)` of the type's `packs/<code>/` files, `select(facts)` (which pack, once the facts tell), `part_for(frame,
facts)` (the part a plan must cover, which the plan checker receives) and the copy points (PP-39: at `start` and at a
frame's first plan, a `pack_copy` by part). `parts` names the parts a copy is stored in
(`<pack copy id>/parts/<part>`): each a stored name, or its shape with the varying piece in angle brackets
(`list-<level>`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Tuple

from ..facts import Facts


def _no_pack(facts: Facts) -> Optional[str]:
    return None


def _no_part(frame: str, facts: Facts) -> Any:
    return None


@dataclass(frozen=True)
class PackSpec:
    parse: Callable[[Mapping[str, str]], Any] = dict
    select: Callable[[Facts], Optional[str]] = _no_pack
    part_for: Callable[[str, Facts], Any] = _no_part
    copy_points: Tuple[str, ...] = ()
    parts: Tuple[str, ...] = ()
