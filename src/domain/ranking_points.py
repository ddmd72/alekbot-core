"""A point value read as a ranking judgement. Pure: stdlib and domain.

An engine that answers one number per item, not a distribution, still has to fill the port's one result shape
(`Judgement`). The number is read as a position on the table's ordered outcomes: it is clamped to the outcome range and
its mass is spread over the two neighbouring outcomes, so `expected` equals the number. For such an engine `at_least(k)`
is a function of the point alone (`project_chain_ranking_port.md`, "Why this shape"), and the service relies on one
consequence: on four grades `at_least(2) = clamp(x - 1, 0, 1)`, so a cutoff with `min_mass=1.0` keeps a point of 2.0 or more.

Public interface:
    point_judgement(value, outcome_count) -> Judgement
"""
from __future__ import annotations

import math

from .ranking import Judgement


def point_judgement(value: float, outcome_count: int) -> Judgement:
    """A point value read as a distribution over `outcome_count` ordered outcomes (port spec, "Point-value engines"):
    `value` clamped to [0, outcome_count - 1], then its mass spread over the two neighbouring outcomes so that
    `expected` equals the clamped value (a whole number is all mass on that outcome). Raises ValueError for a
    non-finite value or fewer than two outcomes."""
    if outcome_count < 2:
        raise ValueError(f"a point needs at least two outcomes, got {outcome_count}")
    if not math.isfinite(value):
        raise ValueError(f"a point value must be finite, got {value}")
    last = outcome_count - 1
    x = min(max(float(value), 0.0), float(last))
    probabilities = [0.0] * outcome_count
    if x == last:
        probabilities[last] = 1.0
    else:
        lower = math.floor(x)
        fraction = x - lower
        probabilities[lower] = 1.0 - fraction
        probabilities[lower + 1] = fraction
    return Judgement(tuple(probabilities))
