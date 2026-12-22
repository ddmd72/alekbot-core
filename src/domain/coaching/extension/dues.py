"""Extension point 3, `dues` (COACHING_PLATFORM_RFC §5.4.3, §5.5.4; kernel concept §8.3). Pure.

A due kind is a pure function over the facts, `evaluate(facts) -> DueLine | RankedCard | None`, with `ends_with`
(the write that ends it) and `waits_for` (the waits it waits on); kernel and type due kinds share the protocol. Ranked
cards (`CardKind`) go to the host's code-signal seam, never into the agenda. `return_sign(facts)` is the type's
warning sign for PP-4's band. They read only `Facts`, the type facts by declared name.

This module holds the frozen shapes of one extension point, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Mapping, Optional, Tuple, Union

from ..facts import Facts

RETURN_WAIT = "return"     # the wait a return entry past PP-2 opens (§5.4.6); a due may wait for it


@dataclass(frozen=True)
class DueLine:
    kind: str
    since: date
    source: str                                       # the record or attribute it rests on
    ends_with: str
    fields: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RankedCard:
    kind: str
    card_file: str
    fields: Mapping[str, Any] = field(default_factory=dict)


Evaluation = Optional[Union[DueLine, RankedCard]]


@dataclass(frozen=True)
class DueKind:
    id: str
    evaluate: Callable[[Facts], Evaluation]
    ends_with: str                                    # an attribute or a record/evidence kind
    waits_for: Tuple[str, ...] = ()


@dataclass(frozen=True)
class CardKind:
    id: str
    evaluate: Callable[[Facts], Optional[RankedCard]]
    card_file: str


def _no_sign(facts: Facts) -> bool:
    return False


@dataclass(frozen=True)
class DuesSpec:
    due_kinds: Tuple[DueKind, ...] = ()
    cards: Tuple[CardKind, ...] = ()
    return_sign: Callable[[Facts], bool] = _no_sign
