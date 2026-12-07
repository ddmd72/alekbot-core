"""The turn-start chain selection: the cutoff that decides which ranked chains are kept, and what the ranking returns.
Pure: stdlib and domain.

This module holds three small public classes on purpose (the cutoff, the selection it produces and a ranked chain
before the merge), waiving the one-public-class rule: they are read together.

Public interface:
    TURN_START_INPUT                  the input value (a key of `moment_vocabulary.INPUTS`) of a turn start
    Cutoff(outcome, min_mass, max_moments)
    ChainSelection(chains, unavailable, kinds)    .paths, .kind_of(index)
    RankedChain(chain, expected, kind)
    chain_identity(chain) -> (contour path, moment path)
    cap_moments(ranked, max_moments) -> list[RankedChain]
    merge_ranked(groups, max_moments) -> ChainSelection
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from .moment_cut import Chain
from .moment_vocabulary import INPUTS

TURN_START_INPUT = "owner-message"


@dataclass(frozen=True)
class Cutoff:
    """Which ranked chains are kept: a chain is kept when its judgement puts at least `min_mass` on grade `outcome`
    and above; the kept chains touch at most `max_moments` distinct moment files, best chain first (`cap_moments`)."""
    outcome: int
    min_mass: float
    max_moments: int


@dataclass(frozen=True)
class ChainSelection:
    """The chosen chains, best first; `unavailable` holds the failure message when the ranking engine failed (then
    `chains` is empty). `kinds`: each chosen chain's input kind line, parallel to `chains`; empty means every chain
    was read on the owner's message."""
    chains: tuple[Chain, ...] = ()
    unavailable: Optional[str] = None
    kinds: tuple[str, ...] = ()

    @property
    def paths(self) -> tuple[str, ...]:
        """Each chosen chain's moment path, in chain order, each once."""
        return tuple(dict.fromkeys(chain.moment.path for chain in self.chains))

    def kind_of(self, index: int) -> str:
        """The input kind line the chain at `index` was read on."""
        return self.kinds[index] if self.kinds else INPUTS[TURN_START_INPUT].phrase


@dataclass(frozen=True)
class RankedChain:
    """One chain with its expected grade and the input kind line it was read on."""
    chain: Chain
    expected: float
    kind: str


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


def merge_ranked(groups: Sequence[Sequence[RankedChain]], max_moments: int) -> ChainSelection:
    """One chain per (contour path, moment path) across all groups, the highest `expected` kept (ties: the earlier
    group, then the earlier position); ordered by `expected` descending (stable); capped to `max_moments` distinct
    moment files (`cap_moments`)."""
    best: dict[tuple[tuple[str, ...], str], RankedChain] = {}
    for group in groups:
        for ranked in group:
            key = chain_identity(ranked.chain)
            if key not in best or ranked.expected > best[key].expected:
                best[key] = ranked
    ordered = cap_moments(sorted(best.values(), key=lambda ranked: -ranked.expected), max_moments)
    return ChainSelection(chains=tuple(r.chain for r in ordered), kinds=tuple(r.kind for r in ordered))
