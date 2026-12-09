"""The turn-start chain selection: the cutoff that decides which ranked chains are kept, and what the ranking returns.
Pure: stdlib and domain.

This module holds three small public classes on purpose (the cutoff, the selection it produces and a ranked chain
before the merge), waiving the one-public-class rule: they are read together.

Public interface:
    TURN_START_INPUT                  the input value (a key of `moment_vocabulary.INPUTS`) of a turn start
    Cutoff(outcome, min_mass, max_moments, top_min=0.0, gaps=None)
    ChainSelection(chains, unavailable, kinds)    .paths, .kind_of(index)
    RankedChain(chain, expected, kind, mass)
    chain_identity(chain) -> (contour path, moment path)
    cap_moments(ranked, max_moments) -> list[RankedChain]
    cut_moments(ranked, cutoff) -> list[RankedChain]
    merge_ranked(groups, cutoff) -> ChainSelection
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from .moment_cut import Chain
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


def merge_ranked(groups: Sequence[Sequence[RankedChain]], cutoff: Cutoff) -> ChainSelection:
    """One chain per (contour path, moment path) across all groups, the best kept: the higher mass, then the higher
    `expected` (ties: the earlier group, then the earlier position); ordered the same way, best first (stable); cut by
    the cutoff's rank cut (`cut_moments`)."""
    def score(ranked: RankedChain) -> tuple[float, float]:
        return (ranked.mass, ranked.expected)

    best: dict[tuple[tuple[str, ...], str], RankedChain] = {}
    for group in groups:
        for ranked in group:
            key = chain_identity(ranked.chain)
            if key not in best or score(ranked) > score(best[key]):
                best[key] = ranked
    ordered = cut_moments(sorted(best.values(), key=lambda ranked: (-ranked.mass, -ranked.expected)), cutoff)
    return ChainSelection(chains=tuple(r.chain for r in ordered), kinds=tuple(r.kind for r in ordered))
