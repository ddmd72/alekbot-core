"""A call's miss on a day the phrase was already answered right (`item_clock.missed_in_call`): over many courses of a
phrase, the clock is the one of a phrase that never had the day's pass and was missed, or a lower one where that clock cannot
be told (`test_missed_in_call_untold.py`). The pass never stands. Every value is invented."""
from dataclasses import replace
from datetime import date, timedelta
from itertools import product

import pytest

from src.domain.coaching_types.learning.item_clock import (HOLD_STEP, answered, corrected, missed_in_call, on_hold,
                                                           said_after_the_round)
from src.domain.coaching_types.learning.ledger_rules import clock_problem
from src.domain.coaching_types.learning.word_schedule import LAST_STEP, WordClock, WordResult, drop, new_word, park, reset

DAY = date(2026, 3, 2)
PASS, FAIL = WordResult.PASS, WordResult.FAIL


def _next(clock: WordClock, early: bool = False) -> date:
    """The day of the next answer: the one the phrase is due, or the first that is free."""
    last = clock.history[-1].day if clock.history else clock.added
    return last + timedelta(days=1) if early else max(clock.due, last + timedelta(days=1))


def _step(clock: WordClock, event: str) -> WordClock:
    if event == "corrected":
        return corrected(clock, max(_next(clock, early=True), clock.corrected or clock.added))
    day = max(_next(clock, early=event == "early"), clock.corrected or clock.added)
    return answered(clock, FAIL if event == "missed" else PASS, day, in_call=event == "in a call")


def _courses():
    """A phrase passed so often when due, then every three of these events."""
    events = ("due", "early", "missed", "corrected", "in a call")
    for passes, tail in product(range(7), product(events, repeat=3)):
        clock = new_word(DAY)
        for event in ("due",) * passes + tail:
            clock = _step(clock, event)
        yield clock, tail.count("corrected")


def _as_met(clock: WordClock) -> WordClock:
    """What of a clock anything goes by: a phrase missed at the start and one missed on the first step go on alike, and a
    call's day says nothing but whether the hold is over."""
    return replace(clock, step=max(clock.step, 1), said_in_call=None)


@pytest.mark.parametrize("early", [False, True])
@pytest.mark.parametrize("today", ["a round", "a call", "a round, then a call", "a round, then a correction"])
def test_the_miss_counts_as_if_the_days_pass_had_never_been(today, early):
    told = 0
    for before, corrections in _courses():
        day = max(_next(before, early), before.corrected or before.added)
        now, never = answered(before, PASS, day, in_call=today == "a call"), answered(before, FAIL, day)
        if today == "a round, then a call":
            now = said_after_the_round(now, day)
        elif today == "a round, then a correction":
            now, never = corrected(now, day), corrected(never, day)
        got = missed_in_call(now, day)
        assert got is not None and clock_problem(got.fields()) is None, (before, now)
        assert (got.due, got.recheck, got.lapses, got.history) == (never.due, never.recheck, never.lapses, never.history)
        if _as_met(got) != _as_met(never) or on_hold(got) != on_hold(never):
            hidden = now.said_in_call == day and now.corrected is not None and now.corrected < day
            lost = corrections + (today == "a round, then a correction") > 1        # only the last one has its day
            capped = now.corrected == day and now.step == HOLD_STEP or now.corrected is not None and now.step == LAST_STEP
            assert hidden or lost or capped, (before, now)
            assert lost or max(got.step, 1) <= max(never.step, 1) and on_hold(got) >= on_hold(never), (before, now)
            continue
        told += 1
    assert told > 300


@pytest.mark.parametrize("passes, step", [(1, 1), (2, 1), (3, 1), (4, 1), (5, 2), (6, 3), (7, 4)])
def test_a_phrase_passed_when_due_goes_two_steps_below_the_one_it_was_on(passes, step):
    clock = new_word(DAY)
    for _ in range(passes):
        day = _next(clock)
        before, clock = clock, answered(clock, PASS, day)
    missed = missed_in_call(clock, day)
    assert _as_met(missed) == _as_met(answered(before, FAIL, day)) and max(missed.step, 1) == step
    assert (missed.due, missed.recheck, missed.lapses, missed.history[-1].result) == (
        day + timedelta(days=1), day + timedelta(days=1), 1, FAIL)
    assert missed_in_call(missed, day) is None                  # the day's answer is a miss now


def test_a_phrase_on_hold_at_its_last_step_is_told_by_the_days_it_was_answered():
    clock = new_word(DAY)
    for _ in range(4):
        clock = _step(clock, "due")
    held = corrected(clock, _next(clock, early=True))
    again = _step(held, "due")                                  # 25 days on: the same step, from the same step
    assert (held.step, again.step) == (HOLD_STEP, HOLD_STEP)
    assert missed_in_call(again, again.history[-1].day).step == 2


def test_nothing_changes_without_a_pass_of_that_day():
    passed = answered(new_word(DAY), PASS, DAY)
    assert missed_in_call(passed, DAY + timedelta(days=1)) is None and missed_in_call(new_word(DAY), DAY) is None
    assert missed_in_call(answered(new_word(DAY), FAIL, DAY), DAY) is None
    assert missed_in_call(drop(passed, DAY), DAY) is None


def test_a_miss_ends_a_parking_of_the_same_day_and_counts_after_a_reset():
    clock = _step(_step(_step(new_word(DAY), "due"), "due"), "due")
    day = clock.history[-1].day
    missed = missed_in_call(park(clock, day + timedelta(days=40), day), day)
    assert (missed.parked_until, missed.due, missed.step) == (None, day + timedelta(days=1), 1)
    back = reset(clock, day + timedelta(days=1))
    again = _step(back, "due")
    missed = missed_in_call(again, again.history[-1].day)
    assert (missed.step, missed.lapses) == (1, 1)


def test_a_call_that_came_too_late_to_tell_the_hold_leaves_the_miss_and_the_hold():
    held = corrected(_step(new_word(DAY), "due"), DAY + timedelta(days=1))
    said = _step(held, "in a call")
    day = said.history[-1].day
    missed = missed_in_call(said, day)
    assert (missed.step, missed.due, missed.history[-1].result) == (1, day + timedelta(days=1), FAIL)
    assert on_hold(missed) and (missed.corrected, missed.said_in_call) == (held.corrected, None)
    fresh = _step(_step(new_word(DAY), "due"), "in a call")     # never corrected: there is no hold to tell
    assert missed_in_call(fresh, fresh.history[-1].day).said_in_call is None
