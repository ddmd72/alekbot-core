"""The turn-start chain selection: the cutoff that decides which ranked chains are kept, and what the ranking returns.
Pure: stdlib and domain.

Cards that name a list (`Moment.card_list`, Learning's own) are cut list by list (`ListCutoff`): each list gives its
one best card, on that card's own judgement, whatever the other lists gave. The lists' best cards may then be cut once
more against each other (`ListCutoff.across`), as moment files are. A list may stand beside the others
(`ListCutoff.beside`): its card takes none of their places. Cards without a list keep the ordinary rank
cut, and a ranking without a listed card is the ordinary one, untouched.

An added card (`Moment.added`) never holds its list's place: the next card of the list does. One that came out on top of
its list, over the bar the first card kept has to reach, is named in `ChainSelection.added`, several in their order, and
the bot gets its sentence; one below another card, or below the bar, is nowhere.

This module holds four small public classes on purpose (the two cutoffs, the selection they produce and a ranked chain
before the merge), waiving the one-public-class rule: they are read together.

Public interface:
    TURN_START_INPUT                  the input value (a key of `moment_vocabulary.INPUTS`) of a turn start
    Cutoff(outcome, min_mass, max_moments, top_min=0.0, gaps=None)
    ListCutoff(in_list, max_moments, beside=frozenset(), across=None)
    ChainSelection(chains, unavailable, kinds, added)    .paths, .kind_of(index)
    RankedChain(chain, expected, kind, mass)
    chain_identity(chain) -> (contour path, moment path)
    cap_moments(ranked, max_moments) -> list[RankedChain]
    cut_moments(ranked, cutoff) -> list[RankedChain]
    merge_ranked(groups, cutoff, lists=None) -> ChainSelection
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from .moment_cut import Chain
from .moment_playbook import Moment
from .moment_vocabulary import INPUTS

TURN_START_INPUT = "owner-message"

# Masses are sums of probabilities: a gap or a bar met exactly must not fail on the last float digit.
_TOLERANCE = 1e-9


@dataclass(frozen=True)
class Cutoff:
    """Which ranked chains are kept, in two steps.

    A chain passes when its judgement puts at least `min_mass` on grade `outcome` and above (its mass).

    The passing chains' distinct moment files, ordered by their best chain's mass, are then cut by rank: the first file
    is kept when its mass is at least `top_min`; the file at position i (i >= 1) is kept when the one before it was kept
    and the mass it falls below that one is at most `gaps[i - 1]`; never more than `max_moments` files. `gaps=None`
    sets no gap, so the files are kept down to `max_moments` (the absolute-threshold cutoff, `top_min` 0.0). A kept
    file keeps every chain of it that passed, so one moment on several contours is one file (`cut_moments`)."""
    outcome: int
    min_mass: float
    max_moments: int
    top_min: float = 0.0
    gaps: Optional[tuple[float, ...]] = None

    def __post_init__(self) -> None:
        if self.gaps is not None and self.max_moments > len(self.gaps) + 1:
            raise ValueError(f"max_moments={self.max_moments} needs {self.max_moments - 1} gaps, got {self.gaps}")


@dataclass(frozen=True)
class ListCutoff:
    """Which ranked chains of the cards that name a list are kept: `in_list` cuts each list on its own, and once such a
    card is ranked the whole selection, the cards without a list included, holds at most `max_moments` files. What the
    lists named in `beside` give is neither counted there nor cut for it: it is placed beside the others. `across`: the
    rank cut over what the lists gave, one file each (None: each stands on its own)."""
    in_list: Cutoff
    max_moments: int
    beside: frozenset[str] = frozenset()
    across: Optional[Cutoff] = None


@dataclass(frozen=True)
class ChainSelection:
    """The chosen chains, best first; `unavailable` holds the failure message when the ranking engine failed (then
    `chains` is empty). `kinds`: each chosen chain's input kind line, parallel to `chains`; empty means every chain
    was read on the owner's message. `added`: the added cards that came out on top, in ranking order, none among `chains`."""
    chains: tuple[Chain, ...] = ()
    unavailable: Optional[str] = None
    kinds: tuple[str, ...] = ()
    added: tuple[Moment, ...] = ()

    @property
    def paths(self) -> tuple[str, ...]:
        """Each chosen chain's moment path, in chain order, each once."""
        return tuple(dict.fromkeys(chain.moment.path for chain in self.chains))

    def kind_of(self, index: int) -> str:
        """The input kind line the chain at `index` was read on."""
        return self.kinds[index] if self.kinds else INPUTS[TURN_START_INPUT].phrase


@dataclass(frozen=True)
class RankedChain:
    """One chain with its expected grade, the input kind line it was read on and its mass (the judgement's
    probability of the cutoff's `outcome` and above)."""
    chain: Chain
    expected: float
    kind: str
    mass: float


def chain_identity(chain: Chain) -> tuple[tuple[str, ...], str]:
    """What "the same chain" means across calls and inside a run: its contour path and its moment path."""
    return (chain.contour.path, chain.moment.path)


def cap_moments(ranked: Sequence[RankedChain], max_moments: int) -> list[RankedChain]:
    """`ranked` (best first) cut to `max_moments` distinct moment files: a chain is admitted when its moment file is
    already admitted or fewer than `max_moments` files are; every chain of an admitted file stays, so one moment on
    several contours is one file with all its contour paths."""
    admitted: set[str] = set()
    kept: list[RankedChain] = []
    for item in ranked:
        path = item.chain.moment.path
        if path in admitted or len(admitted) < max_moments:
            admitted.add(path)
            kept.append(item)
    return kept


def _kept_files(masses: Sequence[float], cutoff: Cutoff) -> int:
    """How many of the distinct moment files (their best masses, best first) the cutoff's rank cut keeps."""
    kept = 0
    for position, mass in enumerate(masses[:cutoff.max_moments]):
        if position == 0:
            if mass < cutoff.top_min - _TOLERANCE:
                break
        elif cutoff.gaps is not None and masses[position - 1] - mass > cutoff.gaps[position - 1] + _TOLERANCE:
            break
        kept += 1
    return kept


def cut_moments(ranked: Sequence[RankedChain], cutoff: Cutoff) -> list[RankedChain]:
    """`ranked` (passing chains, best first by mass) cut by the cutoff's rank cut (`Cutoff`): each distinct moment file
    is read at its first, best chain's mass; the kept files keep all their chains (`cap_moments`)."""
    best: dict[str, float] = {}
    for item in ranked:
        best.setdefault(item.chain.moment.path, item.mass)
    return cap_moments(ranked, _kept_files(list(best.values()), cutoff))


def _cut_by_list(ranked: Sequence[RankedChain], cutoff: Cutoff, lists: ListCutoff) -> list[RankedChain]:
    """`ranked` (best first) cut list by list, then across the lists, the chains of cards without a list by `cutoff`; what
    is kept stays in `ranked`'s order and holds at most `lists.max_moments` files, those of `lists.beside` not counted."""
    by_list: dict[Optional[str], list[RankedChain]] = {}
    for item in ranked:
        by_list.setdefault(item.chain.moment.card_list, []).append(item)
    kept = {chain_identity(item.chain) for item in cut_moments(by_list.pop(None, []), cutoff)}
    best = {chain_identity(item.chain) for items in by_list.values() for item in cut_moments(items, lists.in_list)}
    if lists.across is not None:
        best = {chain_identity(item.chain) for item in cut_moments(
            [item for item in ranked if chain_identity(item.chain) in best], lists.across)}
    kept |= best
    chosen = [item for item in ranked if chain_identity(item.chain) in kept]
    placed = {chain_identity(item.chain) for item in cap_moments(
        [item for item in chosen if item.chain.moment.card_list not in lists.beside], lists.max_moments)}
    return [item for item in chosen
            if item.chain.moment.card_list in lists.beside or chain_identity(item.chain) in placed]


def _added(ranked: Sequence[RankedChain], lists: ListCutoff) -> tuple[Moment, ...]:
    """The added cards of `ranked` (best first) that stand above every other card of their list, over the bar."""
    bar = (lists.across or lists.in_list).top_min - _TOLERANCE
    taken: set[Optional[str]] = set()
    on_top: dict[str, Moment] = {}
    for item in ranked:
        moment = item.chain.moment
        if moment.added is None:
            taken.add(moment.card_list)
        elif moment.card_list not in taken and item.mass >= bar:
            on_top.setdefault(moment.path, moment)
    return tuple(on_top.values())


def merge_ranked(groups: Sequence[Sequence[RankedChain]], cutoff: Cutoff,
                 lists: Optional[ListCutoff] = None) -> ChainSelection:
    """One chain per (contour path, moment path) across all groups, the best kept: the higher mass, then the higher
    `expected` (ties: the earlier group, then the earlier position); ordered the same way, best first (stable); cut by
    the cutoff's rank cut (`cut_moments`), or list by list when `lists` is given and a chain's card names a list;
    the added cards are then taken out before the cut, and those on top named beside it (module docstring)."""
    def score(ranked: RankedChain) -> tuple[float, float]:
        return (ranked.mass, ranked.expected)

    best: dict[tuple[tuple[str, ...], str], RankedChain] = {}
    for group in groups:
        for ranked in group:
            key = chain_identity(ranked.chain)
            if key not in best or score(ranked) > score(best[key]):
                best[key] = ranked
    ordered = sorted(best.values(), key=lambda ranked: (-ranked.mass, -ranked.expected))
    added: tuple[Moment, ...] = ()
    if lists is not None and any(r.chain.moment.card_list is not None for r in ordered):
        added = _added(ordered, lists)
        ordered = _cut_by_list([r for r in ordered if r.chain.moment.added is None], cutoff, lists)
    else:
        ordered = cut_moments(ordered, cutoff)
    return ChainSelection(chains=tuple(r.chain for r in ordered), kinds=tuple(r.kind for r in ordered),
                          added=added)
