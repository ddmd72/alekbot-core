"""The table of `src/domain/coaching/sittings.py` (COACHING_PLATFORM_RFC §5.3.2), walked: short sequences of openers,
evidence, closes, days, pauses, late reports, amendments and plan versions, each step checked against the walk's own
books (`sitting_walk.py`)."""
import random
from itertools import product

import pytest

from .sitting_walk import Walk

BOTH = ("left", "right")
STEPS = (
    ("open",), ("record", "left"), ("record", "right"), ("close",), ("close", BOTH, True), ("next_day",), ("pause",),
    ("resume",), ("report", 1, BOTH, True), ("report", 1, ("left",), True, 0), ("plan", "revision", 2),
)


@pytest.mark.slow
def test_no_order_of_the_steps_breaks_what_the_table_holds():
    for steps in product(STEPS, repeat=4):
        walk = Walk()
        walk.take(("open",))
        for step in steps:
            walk.take(step)


def _random_step(rng):
    sides, yes, name = rng.choice([(), ("left",), ("right",), BOTH]), rng.random() < 0.7, rng.choice([-1, -1, -1, 0, 2])
    return rng.choice([
        ("open", rng.choice([-1, -1, 1]), rng.choice(["", "left"])), ("record", rng.choice(BOTH)),
        ("close", sides, yes, name), ("close", BOTH, True), ("next_day", rng.choice([1, 2])), ("settle",), ("pause",),
        ("resume",), ("report", rng.choice([0, 1, 2]), sides, yes, name, rng.random() < 0.1),
        ("plan", rng.choice(["unit", "attempt", "revision"]), rng.choice([1, 2, 3]))])


def test_a_seeded_sample_of_longer_sequences_holds_too():
    rng = random.Random(20270308)
    done = emptied = 0
    for _ in range(600):
        walk = Walk()
        for _ in range(rng.randint(6, 12)):
            walk.take(_random_step(rng))
        done += sum(s.outcome is not None and s.outcome.value == "done" for s in walk.sittings.values())
        emptied += walk.pointer.line is None
    assert done > 50 and emptied > 0        # the sample does reach finished lines and finished units
