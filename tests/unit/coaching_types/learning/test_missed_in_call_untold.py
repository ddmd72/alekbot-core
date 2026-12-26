"""A call's miss on a day the phrase was answered right, where the line cannot tell the step before that pass
(`item_clock.missed_in_call`): the miss counts from the lower of the possible steps, and the pass never stands. Every value
is invented."""
from dataclasses import replace
from datetime import date, timedelta
from itertools import product

import pytest

from src.domain.coaching_types.learning.item_clock import (HOLD_STEP, answered, corrected, missed_in_call, on_hold,
                                                           said_after_the_round)
from src.domain.coaching_types.learning.ledger_rules import clock_problem
from src.domain.coaching_types.learning.word_schedule import LAST_STEP, WordClock, WordResult, new_word, reset

DAY = date(2026, 3, 2)
PASS, FAIL = WordResult.PASS, WordResult.FAIL


def _day(clock: WordClock, early: bool = False) -> date:
    free = max(clock.history[-1].day if clock.history else clock.added, clock.corrected or clock.added) + timedelta(days=1)
    return free if early else max(clock.due, free)


def _went(*events: str) -> WordClock:
    clock = new_word(DAY)
    for event in events:
        day = _day(clock, event in ("early", "corrected"))
        clock = (corrected(clock, day) if event == "corrected" else reset(clock, day) if event == "reset"
                 else answered(clock, FAIL if event == "missed" else PASS, day, in_call=event == "in a call"))
    return clock


def _missed_after(before: WordClock, today: str, early: bool = False):
    """The clock after the day's pass and the call's miss, and the one that never had the pass."""
    day = _day(before, early)
    now, never = answered(before, PASS, day, in_call=today == "a call"), answered(before, FAIL, day)
    if today == "a round, then a call":
        now = said_after_the_round(now, day)
    if today == "a correction":
        now, never = corrected(now, day), corrected(never, day)
    return missed_in_call(now, day), never, day


@pytest.mark.parametrize("early", [False, True])
@pytest.mark.parametrize("today", ["a round", "a call", "a round, then a call", "a correction"])
def test_the_pass_never_stands_and_no_miss_counts_from_a_higher_step_than_the_right_one(today, early):
    for passes, tail in product(range(7), product(("due", "early", "missed", "corrected", "in a call"), repeat=3)):
        before = _went(*("due",) * passes, *tail)
        got, never, day = _missed_after(before, today, early)
        assert got is not None and got.history == never.history, before
        assert (got.due, got.recheck, got.lapses) == (never.due, never.recheck, never.lapses)
        assert clock_problem(got.fields()) is None and (on_hold(got) or not on_hold(never))
        if tail.count("corrected") + (today == "a correction") < 2:     # an earlier correction has no day on the line
            assert max(got.step, 1) <= max(never.step, 1), (before, got, never)


@pytest.mark.parametrize("step, lower", [(3, 1), (4, 1), (5, 1), (6, 1)])
def test_a_phrase_corrected_that_day_at_the_step_a_hold_stops_at_counts_from_the_lowest_that_leads_there(step, lower):
    before = _went(*("due",) * step)
    got, never, day = _missed_after(before, "a correction")
    assert (got.step, got.corrected, on_hold(got)) == (lower, day, True) and got.step <= never.step


def test_a_phrase_said_in_a_call_after_an_answer_that_may_have_been_one_is_missed_on_hold():
    before = _went("due", "due", "due", "due", "corrected", "due")
    got, never, _ = _missed_after(before, "a round, then a call")
    assert before.step == HOLD_STEP and (got.step, never.step) == (1, 2)
    assert on_hold(got) and got.said_in_call is None


def test_a_phrase_at_the_last_step_said_in_two_calls_since_its_correction_counts_from_the_step_below():
    before = _went(*("due",) * 4, "corrected", "in a call", "in a call")
    assert before.step == LAST_STEP
    got, never, _ = _missed_after(before, "a round")
    assert (got.step, never.step) == (3, 4)


def test_a_phrase_once_put_back_whose_days_lead_elsewhere_is_missed_all_the_same():
    before = _went("due", "due", "due", "due", "corrected", "reset", "due", "due", "due")
    got, never, _ = _missed_after(before, "a round")
    assert got is not None and got.step <= never.step


def test_a_line_whose_days_cannot_have_led_to_its_step_is_missed_from_the_step_below():
    passed = answered(new_word(DAY), PASS, DAY)
    got = missed_in_call(replace(passed, step=5, due=DAY + timedelta(days=60)), DAY)
    assert (got.step, got.due) == (2, DAY + timedelta(days=1))


def test_a_second_miss_of_the_day_changes_nothing():
    got, _, day = _missed_after(_went(*("due",) * 4), "a correction")
    assert missed_in_call(got, day) is None and missed_in_call(replace(got, said_in_call=None), day) is None
