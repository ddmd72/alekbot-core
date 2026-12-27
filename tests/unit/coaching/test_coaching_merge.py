"""Merge and M3 (`src/domain/coaching/merge.py`, COACHING_PLATFORM_RFC §5.3.1; kernel concept §4.2, §4.3), on the
toy's belief `toy:level` (standings stated < tested; intake opens an epoch; `toy:shift` overrides)."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from src.domain.coaching.merge import Standing, day_answered, effective_standing, m3_replaces, merge_fields
from tests.fixtures.coaching_types.toy import VOCABULARY

LEVEL = VOCABULARY.attribute("toy:level")
KIT = VOCABULARY.attribute("toy:kit")


def test_fields_merge_onto_the_current_value_and_none_clears():
    assert merge_fields({"grade": 2, "note": "x"}, {"grade": 3, "note": None, "side": "left"}) == {
        "grade": 3, "side": "left"}


def test_a_standing_from_a_step_that_does_not_conclude_is_kept_provisional():
    assert effective_standing(LEVEL, "toy:retest_check", "tested") == "tested"
    assert effective_standing(LEVEL, "sitting", "tested") == "provisional"
    assert effective_standing(KIT, "sitting", "tested") == "tested"   # not a belief: M2 keeps what it is given


@pytest.mark.parametrize("current, proposed, replaces", [
    (Standing("tested", "epoch-1", "toy:retest_check"), Standing("stated", "epoch-1", "toy:retest_check"), False),
    (Standing("stated", "epoch-1", "toy:retest_check"), Standing("tested", "epoch-1", "toy:retest_check"), True),
    (Standing("tested", "epoch-1", "toy:retest_check"), Standing("tested", "epoch-1", "toy:retest_check"), True),
    (Standing("tested", "epoch-1", "toy:retest_check"), Standing("provisional", "epoch-2", "intake"), True),
    (Standing("tested", "epoch-1", "toy:retest_check"), Standing("stated", "epoch-1", "toy:shift"), True),
    (Standing("not_shown", "epoch-1", "toy:retest_check"), Standing("provisional", "epoch-1", "sitting"), True),
    (None, Standing("provisional", "epoch-1", "sitting"), True),
    # Review: a non-concluder's provisional never replaces a concluded level within the epoch; a new epoch does,
    # whoever writes in it.
    (Standing("stated", "epoch-1", "toy:retest_check"), Standing("provisional", "epoch-1", "sitting"), False),
    (Standing("tested", "epoch-1", "toy:retest_check"), Standing("stated", "epoch-2", "toy:retest_check"), True),
])
def test_m3_replaces_within_an_epoch_only_with_equal_or_stronger_standing(current, proposed, replaces):
    assert m3_replaces(LEVEL, current, proposed) is replaces


def test_m1_and_m2_always_replace():
    weaker = Standing("stated", "epoch-1", "sitting")
    assert m3_replaces(KIT, Standing("tested", "epoch-1", "sitting"), weaker)


def test_a_step_that_opens_the_epoch_may_say_not_shown_and_nothing_firmer():
    """Its exit is that every belief is placed or not shown; a level is still not its to conclude."""
    assert effective_standing(LEVEL, "intake", "not_shown") == "not_shown"
    assert effective_standing(LEVEL, "intake", "tested") == "provisional"
    assert effective_standing(LEVEL, "sitting", "not_shown") == "provisional"


DUE = date(2027, 3, 8)


@pytest.mark.parametrize("held, given, day, answered", [
    ({"again": DUE}, {"value": "steady"}, DUE, DUE), ({"again": DUE}, {"value": "steady"}, DUE + timedelta(days=9), DUE),
    ({"again": DUE}, {"value": "steady"}, DUE - timedelta(days=1), None),            # a day still ahead stands
    ({"again": DUE}, {"value": "steady", "again": DUE + timedelta(days=5)}, DUE, None),         # the write says itself
    ({"again": DUE}, {"value": "steady", "again": None}, DUE, None),
    ({"again": DUE}, {"rested": True}, DUE, None),                                   # no judgement answers nothing
    ({}, {"value": "steady"}, DUE, None),
])
def test_a_day_that_has_come_is_answered_by_the_next_judgement_that_names_none(held, given, day, answered):
    due = SimpleNamespace(due_field="again")
    assert day_answered(due, held, given, day) == answered
    assert day_answered(SimpleNamespace(due_field=""), held, given, day) is None     # an attribute with no due day


@pytest.mark.parametrize("found", ["provisional", "stated", "tested"])
def test_not_shown_takes_the_place_of_nothing_that_was_found_in_the_same_epoch(found):
    held, nothing = Standing(found, "epoch-1", "intake"), Standing("not_shown", "epoch-1", "intake")
    assert not m3_replaces(LEVEL, held, nothing)
    assert m3_replaces(LEVEL, held, Standing("not_shown", "epoch-2", "intake"))      # a new intake looks anew
    assert m3_replaces(LEVEL, nothing, held) and m3_replaces(LEVEL, nothing, nothing)
