"""Extension point 3, `dues` (COACHING_PLATFORM_RFC §5.4.3, §5.5.4; kernel concept §8.3). Pure.

A due kind is a pure function over the facts, `evaluate(facts) -> DueLine | RankedCard | None`, with `ends_with`
(the write that ends it) and `waits_for` (the waits it waits on); kernel and type due kinds share the protocol.
`return_sign(facts)` is the type's warning sign for PP-4's band. They read only `Facts`, the type facts by declared name.

**A card kind** is a card whose moment code counts: no reader of the talk could be sure of it, so the records say that it
came. Its declaration holds all of it:
- `evaluate(facts)`: what it found, one `RankedCard` or several (one per thing it is about), None while there is nothing;
- `card_file`: the card's path in the host's playbook tree;
- `fact`: the sentence the ranker and the coach read, one line, with the names of `RankedCard.fields` in braces. A value
  taken from a record is quoted before it is put there (`code_signal.signal_value`);
- `runs`: the kinds of run it is counted in; in any other it is not evaluated.

The kernel evaluates them at the start of a run, on the facts it has read, and hands them to the host as code signals
(`RunStart.cards`); there the host's own ranking, cut and placement decide, beside every other card, whether one is
shown. So no card kind places a card, and a card is never part of the summary or the agenda. Nothing is stored: a card
is pending while its fact holds in the records and is over the moment it does not, so each kind says in its own words
what ends it. Of many that stand at once the kernel hands over a few, those that began last first (`cards.foremost`), so a
card says since when its fact holds.

This module holds the frozen shapes of one extension point, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Mapping, Optional, Tuple, Union

from ..facts import Facts
from ..run_kind import RunKind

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
    fields: Mapping[str, Any] = field(default_factory=dict)     # what the kind's sentence names
    subject: str = ""                                           # what it is about, by its record's id
    since: Optional[date] = None                                # the day its fact began; None: this run's own day


Evaluation = Optional[Union[DueLine, RankedCard]]
CardsFound = Union[None, RankedCard, Tuple[RankedCard, ...]]


@dataclass(frozen=True)
class DueKind:
    id: str
    evaluate: Callable[[Facts], Evaluation]
    ends_with: str                                    # an attribute or a record/evidence kind
    waits_for: Tuple[str, ...] = ()


@dataclass(frozen=True)
class CardKind:
    id: str
    evaluate: Callable[[Facts], CardsFound]
    card_file: str
    fact: str                                         # the sentence, `RankedCard.fields` in braces
    runs: Tuple[RunKind, ...] = (RunKind.CHAT,)


def _no_sign(facts: Facts) -> bool:
    return False


@dataclass(frozen=True)
class DuesSpec:
    due_kinds: Tuple[DueKind, ...] = ()
    cards: Tuple[CardKind, ...] = ()
    return_sign: Callable[[Facts], bool] = _no_sign
