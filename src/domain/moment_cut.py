"""The cut: which moments are possible on which contour for one input, by facts alone. Pure: stdlib and domain.

A **contour** is the address a moment applies on: the project or one of its subprojects, by display names root first,
with the type code assigned to it and, when one is assigned, its mode. A **chain** is one contour x one moment that
passed the cut: the moment's input restriction allows the input that arrived, and its mode restriction allows the
contour's mode (`mode_allows`; for a contour without a mode the type itself is its value: a list names it when it holds
every mode of the type). Which of the possible chains matter now is the ranking's question (`domain/ranking.py`), never the
cut's.

The chain phrase is what both the ranking engine and the main model read of a chain:
`<contour path joined by " → "> (<type>[, <mode word>]) · <input phrase> · <moment part, hyphens as spaces>`, e.g.
`Household → Garden shed (goal, dispatcher) · web search result · step reported`, or `(goal)` without a mode.

This module holds two public classes on purpose (a contour and a chain over it), waiving the one-public-class rule:
the cut builds chains from contours and nothing else.

Public interface:
    Contour(path, type, mode=None)                     refuses a mode not of its type
    Chain(contour, moment, key)
    mode_allows(restriction, contour) -> bool          the one mode-matching rule
    input_allows(restriction, input_value) -> bool     the one input-matching rule (None: no vocabulary word)
    cut(playbook, table, contours, input_value) -> tuple[Chain, ...]
    contour_kind(contour) -> str                       `goal` or `goal, dispatcher`
    chain_phrase(chain, input_value) -> str            chain_phrase_with(chain, input_kind) gives the input part as text
    chain_item(chain, input_value) -> RankingItem      chain_item_with(chain, input_kind) likewise
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from .moment_name import Restriction, RestrictionKind
from .moment_playbook import Moment, MomentPlaybook
from .moment_vocabulary import INPUTS, MODE_DIMENSION, MODES, OWN_CARDS_ONLY, ContourType
from .ranking import RankingItem

_PATH_JOIN = " → "
_PART_JOIN = " · "


@dataclass(frozen=True)
class Contour:
    """A project or subproject as the cut reads it: its display names root first, its type and its mode (a mode of
    that type), or None when no mode is assigned."""
    path: tuple[str, ...]
    type: ContourType
    mode: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.path:
            raise ValueError("a contour has an empty path")
        if self.mode is None:
            return
        if self.mode not in MODES:
            raise ValueError(f"{self.mode!r} is not a mode")
        if MODES[self.mode].type is not self.type:
            raise ValueError(f"the mode {self.mode!r} is not of the {self.type.value} type")


@dataclass(frozen=True)
class Chain:
    """One contour x one moment that passed the cut; `key` is unique within the cut and the same on every run."""
    contour: Contour
    moment: Moment
    key: str


def cut(playbook: MomentPlaybook, table: str, contours: Sequence[Contour],
        input_value: Optional[str]) -> tuple[Chain, ...]:
    """Every contour x moment of `table` whose input restriction allows `input_value` (None: an input the
    vocabulary has no word for, see `input_allows`) and whose mode restriction allows the contour's mode, in contour
    order, then moment path order."""
    if input_value is not None and input_value not in INPUTS:
        raise ValueError(f"{input_value!r} is not an input")
    moments = playbook.tables[table]
    return tuple(
        Chain(contour=contour, moment=moment, key=f"c{index}:{moment.tag}")
        for index, contour in enumerate(contours)
        for moment in moments
        if input_allows(moment.name.input, input_value) and mode_allows(moment.name.mode, contour)
    )


def input_allows(restriction: Restriction, input_value: Optional[str]) -> bool:
    """True when a moment's input restriction allows the input. A value: the restriction allows it. None (an input the
    vocabulary has no word for): an `only` list never names it, so it refuses; a `not` list never excludes it, so it
    allows; the same reasoning as `mode_allows` for a type without modes."""
    if input_value is None:
        return restriction.kind is not RestrictionKind.ONLY
    return restriction.allows(input_value)


def mode_allows(restriction: Restriction, contour: Contour) -> bool:
    """True when a moment's mode restriction allows the contour. A contour with a mode: the restriction allows that
    mode. A contour without a mode: its type is its value, which a list names only when it holds every mode of the
    type (`for_goal`, `not-for_area` and `not-for_goal-shaping` allow a goal without a mode; `for_goal-shaping`,
    `for_area` and `not-for_goal` do not). A contour whose type has no modes (`work`, `case`) has no value for a list
    to name: an ANY or a NOT restriction allows it, an ONLY one refuses it (an `only` list names modes of other types; a
    `not` list never names this type, for the same reason as below). Why `not` lets it through: a `not` moment is a general moment wrong in one
    place, and while every contour is mode-less a conservative rule would silence such moments everywhere.

    A contour of a type in `OWN_CARDS_ONLY` (Learning) is first held to its own cards: only an `only` list passes it (a
    general moment and a `not` list never do), and that list must allow it by the rules above, so it names this type's
    modes."""
    if contour.type in OWN_CARDS_ONLY and restriction.kind is not RestrictionKind.ONLY:
        return False
    if contour.mode is not None:
        return restriction.allows(contour.mode)
    if restriction.kind is RestrictionKind.ANY:
        return True
    if contour.type.value not in MODE_DIMENSION.groups:
        return restriction.kind is RestrictionKind.NOT
    named = restriction.values.issuperset(MODE_DIMENSION.groups[contour.type.value])
    return named is (restriction.kind is RestrictionKind.ONLY)


def chain_phrase(chain: Chain, input_value: str) -> str:
    """The chain as one line, the input part being the vocabulary phrase of `input_value`."""
    return chain_phrase_with(chain, INPUTS[input_value].phrase)


def contour_kind(contour: Contour) -> str:
    """The contour's type, with its mode word when it has a mode: `goal` or `goal, dispatcher`."""
    if contour.mode is None:
        return contour.type.value
    return f"{contour.type.value}, {MODES[contour.mode].word}"


def chain_phrase_with(chain: Chain, input_kind: str) -> str:
    """The chain as one line (`` `Household → Garden shed` (goal, dispatcher) · web search result · step reported ``): the path is
    backticked, as in the ranker's PROJECT TREE, since a title may hold quotes or ` · ` but never a backtick."""
    contour = chain.contour
    where = f"`{_PATH_JOIN.join(contour.path)}` ({contour_kind(contour)})"
    return _PART_JOIN.join((where, input_kind, chain.moment.name.moment.replace("-", " ")))


def chain_item(chain: Chain, input_value: str) -> RankingItem:
    """The chain as a ranking item: its key, its phrase, and the moment's condition (`Rank:`, else `When:`)."""
    return chain_item_with(chain, INPUTS[input_value].phrase)


def chain_item_with(chain: Chain, input_kind: str) -> RankingItem:
    """As `chain_item`, the input part given as text. The ranker reads the moment's `Rank:` line when it has one, else
    its `When:` line (`Moment.ranked_when`)."""
    return RankingItem(key=chain.key, name=chain_phrase_with(chain, input_kind), fits_when=chain.moment.ranked_when)
