"""The item clock (`domain/coaching_types/learning/item_clock.py`): the ladder with the hold on a corrected phrase, each
row of the module's table, and the same rule as `learner_record` applies it to a line of words.md."""
from dataclasses import replace
from datetime import date, timedelta
from itertools import product

import pytest

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.coaching_types.learning.item_clock import (
    HOLD_STEP,
    answered,
    corrected,
    on_hold,
    said_after_the_round,
)
from src.domain.coaching_types.learning.learner_record_write import write_learner_record
from src.domain.coaching_types.learning.ledger_rules import clock_problem
from src.domain.coaching_types.learning.word_schedule import (
    HistoryEntry,
    ORIGIN_CALL,
    WordClock,
    WordResult,
    apply_result,
    clock_from_fields,
    drop,
    park,
    reset,
    step_days,
)
from src.domain.project_registry import read_registry
from src.domain.project_template import ProjectType, RegistryRole

DAY = date(2026, 3, 2)
PASS, FAIL = WordResult.PASS, WordResult.FAIL


def _on(days: int) -> date:
    return DAY + timedelta(days=days)


def _at(step: int, due: date = DAY, **more) -> WordClock:
    return WordClock(**{"added": _on(-400), "step": step, "due": due, "recheck": None, "lapses": 0, "history": (),
                        **more})


def test_the_hold_stops_at_the_step_of_25_days():
    assert step_days(HOLD_STEP) == 25


@pytest.mark.parametrize("step", range(7))
@pytest.mark.parametrize("result", [PASS, FAIL])
@pytest.mark.parametrize("due", [_on(-3), DAY, _on(5)])
def test_a_phrase_never_corrected_moves_as_the_ladder_alone_moves_it(step, result, due):
    clock = _at(step, due)
    assert answered(clock, result, DAY) == apply_result(clock, result, DAY)
    assert answered(clock, result, DAY, in_call=True) == replace(
        apply_result(clock, result, DAY), said_in_call=DAY if result is PASS else None)


@pytest.mark.parametrize("step, day_due, expected", [
    (0, 0, (0, 0)), (3, 7, (3, 7)), (4, 20, (4, 20)),          # up to the 25-day step nothing moves
    (5, 60, (4, 25)), (6, 150, (4, 25)), (5, 9, (4, 9)),       # past it: back to it, an earlier day kept
])
def test_a_correction_brings_a_phrase_back_to_the_25_day_step_and_no_lower(step, day_due, expected):
    after = corrected(_at(step, _on(day_due)), DAY)
    assert (after.step, after.due, after.corrected) == (expected[0], _on(expected[1]), DAY) and on_hold(after)


def test_a_correction_keeps_a_pending_recheck_and_a_parking_day():
    recheck = corrected(_at(1, _on(1), recheck=_on(1)), DAY)
    assert (recheck.recheck, recheck.due) == (_on(1), _on(1))
    parked = corrected(park(_at(5, _on(60)), _on(90), DAY), DAY)
    assert (parked.step, parked.due, parked.parked_until) == (4, _on(90), _on(90))


def test_a_phrase_on_hold_comes_back_every_25_days_until_it_is_said_in_a_call():
    clock = corrected(_at(3), DAY)
    for days in (0, 25, 50, 75):
        clock = answered(clock, PASS, _on(days))
        assert (clock.step, clock.due) == (4, _on(days + 25))
    clock = answered(clock, PASS, _on(100), in_call=True)
    assert (clock.step, clock.due, clock.said_in_call, on_hold(clock)) == (5, _on(160), _on(100), False)


def test_a_call_before_the_phrase_is_due_ends_the_hold_and_keeps_the_schedule():
    after = answered(corrected(_at(4, _on(9)), _on(-1)), PASS, DAY, in_call=True)
    assert (after.step, after.due, on_hold(after)) == (4, _on(9), False)


def test_a_phrase_missed_in_a_call_was_not_said_right_and_stays_on_hold():
    after = answered(corrected(_at(4), _on(-1)), FAIL, DAY, in_call=True)
    assert (after.step, after.recheck, after.said_in_call, on_hold(after)) == (2, _on(1), None, True)


@pytest.mark.parametrize("call_day, held", [(-1, True), (0, True), (1, False)])
def test_only_a_call_on_a_later_day_than_the_correction_ends_the_hold(call_day, held):
    assert on_hold(_at(4, corrected=DAY, said_in_call=_on(call_day))) is held


def test_a_second_correction_puts_the_phrase_on_hold_again():
    clock = answered(corrected(_at(4), _on(-1)), PASS, DAY, in_call=True)
    again = corrected(clock, _on(3))
    assert on_hold(again) and (again.step, again.due, again.said_in_call) == (4, _on(28), DAY)


def test_measures_keep_the_two_days_and_a_dropped_phrase_takes_no_correction():
    clock = corrected(_at(4), DAY)
    assert all(on_hold(c) for c in (park(clock, _on(30), DAY), reset(clock, DAY), drop(clock, DAY)))
    with pytest.raises(ValueError, match="dropped"):
        corrected(drop(clock, DAY), _on(1))


def test_a_break_of_months_changes_no_clock_and_the_first_answer_after_it_moves_one_step():
    late = answered(corrected(_at(2), DAY), PASS, _on(300))
    assert (late.step, late.due) == (3, _on(310))


def _missed_and_corrected(clock: WordClock, day: date) -> WordClock:
    return corrected(answered(clock, FAIL, day), day)


_EVENTS = {
    "pass": lambda c, day: answered(c, PASS, day), "fail": lambda c, day: answered(c, FAIL, day),
    "corrected": corrected, "missed and corrected": _missed_and_corrected, "reset": reset,
    "said in a call": lambda c, day: answered(c, PASS, day, in_call=True),
    "parked": lambda c, day: park(c, day + timedelta(days=90), day),
}


@pytest.mark.parametrize("step, due", [(0, 0), (4, 0), (5, 40), (6, 100)])
@pytest.mark.parametrize("pause", [1, 30, None])             # None: the day the phrase is due
def test_whatever_happens_a_phrase_on_hold_comes_back_within_25_days_and_the_hold_is_the_two_days_alone(
        step, due, pause):
    """Every run of three events, the hold followed by a count of its own: a correction puts it on, a call's pass of a
    later day takes it off, nothing else touches it. A parked phrase alone may wait longer, until it is asked again."""
    for events in product(_EVENTS, repeat=3):
        clock, day, held = _at(step, _on(due)), DAY, False
        for event in events:
            day = max(clock.due, day + timedelta(days=1)) if pause is None else day + timedelta(days=pause)
            clock = _EVENTS[event](clock, day)
            held = event in ("corrected", "missed and corrected") or (held and event != "said in a call")
            assert on_hold(clock) is held, events
            assert not held or clock.step <= HOLD_STEP, events
            parked = clock.parked_until is not None and clock.parked_until > day
            assert not held or parked or (clock.due - day).days <= 25, events
            assert not parked or event in ("parked", "corrected"), events               # an answer ends the parking


@pytest.mark.parametrize("step", [1, 4, 5])
def test_a_phrase_on_hold_answered_before_its_parking_ends_is_due_within_25_days(step):
    parked = park(corrected(_at(step), _on(-1)), _on(90), DAY)
    back = answered(parked, PASS, _on(1))
    assert (back.step, back.due, back.parked_until) == (min(step, HOLD_STEP), _on(26), None) and on_hold(back)
    assert answered(park(_at(step), _on(90), DAY), PASS, _on(1)).due == _on(90)         # never corrected: the ladder's


def test_a_call_after_the_days_round_ends_the_hold_and_moves_nothing_else():
    asked = answered(corrected(_at(4), _on(-1)), PASS, DAY)
    called = said_after_the_round(asked, DAY)
    assert called == replace(asked, said_in_call=DAY) and not on_hold(called)
    assert (answered(called, PASS, _on(25)).step, answered(asked, PASS, _on(25)).step) == (5, 4)


@pytest.mark.parametrize("clock", [
    _at(1, history=(HistoryEntry(DAY, FAIL),)),                              # missed that day
    _at(1, history=(HistoryEntry(_on(-1), PASS), HistoryEntry(_on(1), PASS))),        # no answer of that day
    _at(1, history=(HistoryEntry(DAY, PASS),), said_in_call=DAY),            # kept already
    _at(1, history=(HistoryEntry(DAY, PASS), HistoryEntry(_on(1), PASS)), said_in_call=_on(1)),      # never backwards
])
def test_a_call_that_has_nothing_to_keep_changes_nothing(clock):
    assert said_after_the_round(clock, DAY) is None


# --- on a line of words.md, through learner_record ---------------------------------------------------------------------

TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS = TEMPLATE.ledgers_with_role(RegistryRole.WORDS)[0]


def _write(text: str, today: date = DAY, origin: str = "lesson", **args):
    return write_learner_record(TEMPLATE, WORDS, text, "", args, today=today, origin=origin)


def _clock(text: str) -> WordClock:
    record = next(r for r in read_registry(text, WORDS) if r.record_id == "W1")
    clock = clock_from_fields(record.fields or {})
    assert clock is not None
    return clock


@pytest.mark.parametrize("flag", [True, "true"])
def test_a_phrase_given_as_a_correction_is_added_on_hold(flag):
    out = _write("", op="add", word="das Haus", is_correction=flag)
    assert out.written and _clock(out.text).corrected == DAY and on_hold(_clock(out.text))
    assert _clock(_write("", op="add", word="das Haus", is_correction=False).text).corrected is None


def test_a_word_corrected_later_needs_no_other_field_and_a_call_lifts_the_hold():
    text = _write("", op="add", word="das Haus").text
    held = _write(text, _on(1), op="update", id="W1", is_correction=True)
    assert held.written and _clock(held.text).corrected == _on(1)
    asked = _write(held.text, _on(2), op="update", id="W1", result="pass")
    assert on_hold(_clock(asked.text))
    called = _write(asked.text, _on(3), origin=ORIGIN_CALL, op="update", id="W1", result="pass")
    assert called.written and _clock(called.text).said_in_call == _on(3) and not on_hold(_clock(called.text))


def _answered_then_called(first: str, second: str = "pass", origin: str = ORIGIN_CALL):
    """A corrected phrase answered in the day's round, then given a result of the same day by a run of `origin`."""
    held = _write(_write("", op="add", word="das Haus").text, _on(1), op="update", id="W1", is_correction=True).text
    asked = _write(held, _on(2), op="update", id="W1", result=first).text
    return asked, _write(asked, _on(2), origin=origin, op="update", id="W1", result=second)


def test_a_call_in_the_evening_of_a_day_already_answered_ends_the_hold():
    asked, called = _answered_then_called("pass")
    assert called.written and _clock(called.text) == replace(_clock(asked), said_in_call=_on(2))
    assert not on_hold(_clock(called.text))
    again = _write(called.text, _on(2), origin=ORIGIN_CALL, op="update", id="W1", result="pass")
    assert not again.written and "already has today's result, pass" in again.message and again.text == called.text


@pytest.mark.parametrize("first, second, origin", [
    ("fail", "pass", ORIGIN_CALL), ("fail", "fail", ORIGIN_CALL), ("pass", "pass", "lesson"), ("pass", "fail", "lesson")])
def test_any_other_second_result_of_a_day_is_refused_as_before(first, second, origin):
    """A miss in a call beside the day's pass is written: `test_call_word_results.py`."""
    asked, out = _answered_then_called(first, second, origin)
    assert not out.written and f"already has today's result, {first}" in out.message and out.text == asked


def test_an_answer_and_a_correction_in_one_update_count_the_answer_first():
    text = _write("", op="add", word="das Haus").text
    out = _write(text, _on(1), op="update", id="W1", result="fail", is_correction=True)
    clock = _clock(out.text)
    assert (clock.corrected, clock.recheck, clock.lapses) == (_on(1), _on(2), 1)


def test_an_update_that_gives_no_field_no_answer_and_no_correction_is_refused():
    text = _write("", op="add", word="das Haus").text
    out = _write(text, _on(1), op="update", id="W1", is_correction=False)
    assert not out.written and out.text == text and "at least one field to change" in out.message


def test_a_correction_is_refused_on_a_measure_and_on_a_dropped_word():
    text = _write("", op="add", word="das Haus").text
    on_measure = _write(text, op="drop", id="W1", measure="not needed", is_correction=True)
    assert not on_measure.written and "is_correction belongs to the add or the update" in on_measure.message
    dropped = _write(text, op="drop", id="W1", measure="not needed").text
    refused = _write(dropped, _on(1), op="update", id="W1", is_correction=True)
    assert not refused.written and "was dropped from the rounds" in refused.message and refused.text == dropped


@pytest.mark.parametrize("field", ["corrected", "said_in_call"])
def test_the_two_days_are_codes_and_a_line_with_a_day_that_is_none_does_not_read(field):
    text = _write("", op="add", word="das Haus").text
    assert f"{field} is not a field of word" in _write(text, op="update", id="W1", **{field: "2026-03-02"}).message
    fields = {**_clock(text).fields(), field: "soon"}
    assert field in (clock_problem(fields) or "") and clock_from_fields(fields) is None
