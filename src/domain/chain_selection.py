"""The turn-start chain selection: the cutoff that decides which ranked chains are kept, and what the ranking returns.
Pure: stdlib and domain.

This module holds two small public classes on purpose (the cutoff and the selection it produces), waiving the
one-public-class rule: they are read together.

Public interface:
    TURN_START_INPUT                  the input value (a key of `moment_vocabulary.INPUTS`) of a turn start
    Cutoff(outcome, min_mass, max_chains)
    ChainSelection(chains, unavailable)    .paths
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .moment_cut import Chain

TURN_START_INPUT = "owner-message"


@dataclass(frozen=True)
class Cutoff:
    """Which ranked chains are kept: a chain is kept when its judgement puts at least `min_mass` on grade `outcome`
    and above; at most `max_chains` are kept, highest expected grade first."""
    outcome: int
    min_mass: float
    max_chains: int


@dataclass(frozen=True)
class ChainSelection:
    """The chosen chains, best first; `unavailable` holds the failure message when the ranking engine failed (then
    `chains` is empty)."""
    chains: tuple[Chain, ...] = ()
    unavailable: Optional[str] = None

    @property
    def paths(self) -> tuple[str, ...]:
        """Each chosen chain's moment path, in chain order, each once."""
        return tuple(dict.fromkeys(chain.moment.path for chain in self.chains))
