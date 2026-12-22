"""The leech threshold (`domain/coaching_types/learning/word_leech.py`, method P5) at its boundaries: three fails after
the first spaced pass,
more than four fails in the last ten after five or more results, raised again only after two new fails."""
from datetime import date, timedelta

from src.domain.coaching_types.learning.word_leech import LeechReason, first_spaced_pass, leech_finding
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult

ADDED = date(2026, 3, 1)


def _history(results: str, start: date = ADDED) -> tuple:
    """One result a day from `start`: `p` pass, `f` fail."""
    return tuple(HistoryEntry(start + timedelta(days=i), WordResult.PASS if r == "p" else WordResult.FAIL)
                 for i, r in enumerate(results))


def test_a_pass_on_the_day_the_word_was_added_bridges_no_pause():
    assert first_spaced_pass(ADDED, _history("pp")) == 1
    assert first_spaced_pass(ADDED, _history("fp", start=ADDED + timedelta(days=1))) == 1
    assert first_spaced_pass(ADDED, _history("p", start=ADDED + timedelta(days=1))) == 0
    assert first_spaced_pass(ADDED, _history("ff")) is None


def test_three_fails_after_the_first_spaced_pass_make_a_leech_and_two_do_not():
    assert leech_finding(ADDED, _history("pp" + "ff")) is None
    found = leech_finding(ADDED, _history("pp" + "fpff"))
    assert found is not None and (found.reason, found.fails) == (LeechReason.FAILS_AFTER_PASS, 3)


def test_fails_before_the_first_spaced_pass_do_not_count():
    # The pass on the day it was added proves nothing; the first spaced pass is the last one.
    assert leech_finding(ADDED, _history("pffp")) is None


def test_more_than_four_fails_in_the_last_ten_after_five_results():
    # Never passed after a pause: only the second rule can fire.
    assert leech_finding(ADDED, _history("ffff")) is None                 # four results: too few
    found = leech_finding(ADDED, _history("fffff"))
    assert found is not None and (found.reason, found.fails) == (LeechReason.RECENT_FAILS, 5)


def test_the_window_is_the_last_ten_results():
    # No fail follows the first spaced pass, so only the window can fire: five fails in the last ten do, four do not.
    found = leech_finding(ADDED, _history("fffff" + "ppppp"))
    assert found is not None and (found.reason, found.fails) == (LeechReason.RECENT_FAILS, 5)
    assert leech_finding(ADDED, _history("fffff" + "pppppp")) is None


def test_after_a_raise_only_two_new_fails_raise_it_again():
    history = _history("pp" + "fff" + "pf")
    raised_on = ADDED + timedelta(days=4)
    assert leech_finding(ADDED, history, last_measure_on=raised_on) is None          # one fail since
    again = leech_finding(ADDED, history + _history("f", start=ADDED + timedelta(days=7)), last_measure_on=raised_on)
    assert again is not None and (again.reason, again.fails) == (LeechReason.FAILED_AGAIN, 2)
