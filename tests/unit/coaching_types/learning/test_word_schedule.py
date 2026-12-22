"""The word clock (`domain/coaching_types/learning/word_schedule.py`): steps 1/4/10/25/60/150, a fail's recheck and two
steps down, nothing
leaving review, and the round `due_today` composes."""
from datetime import date, timedelta

import pytest

from src.domain.coaching_types.learning.word_schedule import (
    LAST_STEP,
    NEW_STEP,
    ROUND_CAP,
    STEP_DAYS,
    DueWord,
    HistoryEntry,
    WordClock,
    WordResult,
    apply_result,
    clock_from_fields,
    clock_problem,
    due_today,
    new_word,
    parse_history,
)

DAY = date(2026, 3, 2)
PASS, FAIL = WordResult.PASS, WordResult.FAIL


def _at_step(step: int, due: date = DAY) -> WordClock:
    """A word on `step`, due on `due`, with one pass recorded before (so today's result is its own)."""
    return WordClock(added=due - timedelta(days=400), step=step, due=due, recheck=None, lapses=0,
                     history=(HistoryEntry(due - timedelta(days=STEP_DAYS[max(step, 1) - 1]), PASS),))


def test_the_steps_are_the_methods_intervals():
    assert STEP_DAYS == (1, 4, 10, 25, 60, 150) and LAST_STEP == 6 and NEW_STEP == 0


def test_a_new_word_is_due_the_day_it_is_added_and_not_yet_passed():
    clock = new_word(DAY)
    assert (clock.step, clock.due, clock.recheck, clock.lapses, clock.history) == (0, DAY, None, 0, ())


@pytest.mark.parametrize("step, next_step, pause", [
    (0, 1, 1), (1, 2, 4), (2, 3, 10), (3, 4, 25), (4, 5, 60), (5, 6, 150),
    (6, 6, 150),    # the last step repeats: nothing leaves review
])
def test_a_pass_on_a_due_word_moves_it_one_step_up(step, next_step, pause):
    after = apply_result(_at_step(step), PASS, DAY)
    assert (after.step, after.due, after.recheck, after.lapses) == (next_step, DAY + timedelta(days=pause), None, 0)
    assert after.history[-1] == HistoryEntry(DAY, PASS)


@pytest.mark.parametrize("step, continues_at", [
    (6, 4), (5, 3), (4, 2), (3, 1),
    (2, 1), (1, 1),   # never below the first step
    (0, 0),           # a word not yet passed stays new
])
def test_a_fail_checks_the_word_tomorrow_and_lowers_it_two_steps(step, continues_at):
    after = apply_result(_at_step(step), FAIL, DAY)
    tomorrow = DAY + timedelta(days=1)
    assert (after.step, after.due, after.recheck, after.lapses) == (continues_at, tomorrow, tomorrow, 1)


def test_a_fail_at_sixty_days_continues_from_ten_after_its_recheck():
    failed = apply_result(_at_step(5), FAIL, DAY)
    tomorrow = DAY + timedelta(days=1)
    rechecked = apply_result(failed, PASS, tomorrow)
    assert (rechecked.step, rechecked.due, rechecked.recheck) == (3, tomorrow + timedelta(days=10), None)
    # From there the word climbs again from that step.
    again = apply_result(rechecked, PASS, rechecked.due)
    assert (again.step, again.due) == (4, rechecked.due + timedelta(days=25))


def test_a_failed_recheck_is_checked_again_the_next_day_at_the_same_step():
    failed = apply_result(_at_step(5), FAIL, DAY)
    second = apply_result(failed, FAIL, DAY + timedelta(days=1))
    two_days = DAY + timedelta(days=2)
    assert (second.step, second.due, second.recheck, second.lapses) == (3, two_days, two_days, 2)


def test_a_new_word_failed_then_rechecked_takes_its_first_step():
    failed = apply_result(new_word(DAY), FAIL, DAY)
    rechecked = apply_result(failed, PASS, DAY + timedelta(days=1))
    assert (rechecked.step, rechecked.due, rechecked.recheck) == (1, DAY + timedelta(days=2), None)


def test_a_pass_before_the_word_is_due_is_recorded_and_keeps_the_schedule():
    clock = _at_step(3, due=DAY + timedelta(days=5))
    after = apply_result(clock, PASS, DAY)
    assert (after.step, after.due) == (3, DAY + timedelta(days=5)) and after.history[-1] == HistoryEntry(DAY, PASS)


def test_a_second_result_the_same_day_is_refused():
    once = apply_result(_at_step(2), PASS, DAY)
    assert once.answered_on(DAY)
    with pytest.raises(ValueError):
        apply_result(once, FAIL, DAY)
    with pytest.raises(ValueError):
        apply_result(once, PASS, DAY - timedelta(days=1))


def test_the_fields_round_trip_and_a_broken_clock_is_named():
    clock = apply_result(apply_result(_at_step(4), FAIL, DAY), PASS, DAY + timedelta(days=1))
    fields = clock.fields()
    assert clock_problem(fields) is None and clock_from_fields(fields) == clock
    assert fields["recheck"] == "" and fields["history"].endswith(f"{(DAY + timedelta(days=1)).isoformat()} pass")
    for name, value in (("step", "7"), ("lapses", "0"), ("recheck", "2026-01-01"), ("due", "soon"),
                        ("history", f"{DAY.isoformat()} pass, {DAY.isoformat()} fail")):
        assert clock_problem({**fields, name: value}) is not None, name
        assert clock_from_fields({**fields, name: value}) is None


def test_history_parses_one_result_a_day_oldest_first():
    assert parse_history("") == ()
    assert parse_history("2026-03-01 pass, 2026-03-02 fail") == (
        HistoryEntry(date(2026, 3, 1), PASS), HistoryEntry(date(2026, 3, 2), FAIL))
    for broken in ("2026-03-02 fail, 2026-03-01 pass", "2026-03-01 maybe", "yesterday pass"):
        assert parse_history(broken) is None


def _due(record_id: str, due: date, answered: bool = False) -> DueWord:
    history = (HistoryEntry(DAY, PASS),) if answered else ()
    return DueWord(record_id, f"wort{record_id}", WordClock(added=DAY - timedelta(days=90), step=2, due=due,
                                                            recheck=None, lapses=0, history=history))


def test_due_today_puts_the_most_overdue_first_and_leaves_out_the_rest():
    words = [_due("W1", DAY), _due("W2", DAY - timedelta(days=3)), _due("W3", DAY + timedelta(days=1)),
             _due("W4", DAY - timedelta(days=3)), _due("W5", DAY, answered=True)]
    today, later = due_today(words, DAY)
    assert [w.record_id for w in today] == ["W2", "W4", "W1"] and later == ()


def test_due_today_holds_at_most_the_cap_and_the_rest_waits_for_tomorrow():
    words = [_due(f"W{n}", DAY - timedelta(days=n)) for n in range(1, ROUND_CAP + 6)]
    today, later = due_today(words, DAY)
    assert ROUND_CAP == 20 and len(today) == ROUND_CAP and len(later) == 5
    assert today[0].record_id == f"W{ROUND_CAP + 5}"                       # the most overdue
    assert {w.record_id for w in later} == {f"W{n}" for n in range(1, 6)}  # the least overdue wait
