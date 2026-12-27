"""What the record tool does with a word's answer in a call on a day the word was answered already (`learner_record_write`,
`item_clock`): a pass is kept as the day it was said there, a miss takes the pass's place, and the answer says which. Every
value is invented."""
from datetime import timedelta

import pytest

from src.domain.coaching_types.learning import learner_record_texts as texts
from src.domain.coaching_types.learning.learner_record_write import write_learner_record
from src.domain.coaching_types.learning.word_schedule import clock_from_fields
from src.domain.project_registry import read_registry
from tests.unit.coaching_types.learning.test_learner_record_write import DAY, TEMPLATE, WORDS, _write

LATER = DAY + timedelta(days=1)


def _added() -> str:
    return _write(WORDS, "", op="add", word="Toy phrase one").text


def _said(text, how, *, call):
    return write_learner_record(TEMPLATE, WORDS, text, "", {"op": "update", "id": "W1", "result": how}, today=DAY,
                                origin="call" if call else "lesson")


def _clock(text):
    return clock_from_fields(read_registry(text, WORDS)[0].fields)


def test_a_miss_in_a_call_takes_the_place_of_the_days_pass_and_says_so():
    passed = _said(_added(), "pass", call=False)
    missed = _said(passed.text, "fail", call=True)
    assert missed.written and missed.message.endswith(missed.line + texts.MISS_TAKES_PLACE)
    clock = _clock(missed.text)
    assert [(e.day, e.result.value) for e in clock.history] == [(DAY, "fail")] and clock.due == LATER
    again = _said(missed.text, "fail", call=True)                       # the same call reviewed again
    assert not again.written and again.text == missed.text and "today's result, fail" in again.message


def test_a_pass_in_a_call_beside_the_days_pass_keeps_the_day_it_was_said_and_moves_nothing():
    passed = _said(_added(), "pass", call=False)
    said = _said(passed.text, "pass", call=True)
    assert said.written and said.message.endswith(said.line + texts.PASS_SAID_IN_CALL)
    before, after = _clock(passed.text), _clock(said.text)
    assert (after.step, after.due, after.history) == (before.step, before.due, before.history) and after.said_in_call == DAY


@pytest.mark.parametrize("how", ["pass", "fail"])
def test_the_first_answer_of_the_day_is_written_and_nothing_more_is_said(how):
    first = _said(_added(), how, call=True)
    assert first.written and first.message.endswith(first.line)


@pytest.mark.parametrize("first, second, call", [
    ("fail", "pass", True), ("fail", "fail", True), ("pass", "fail", False), ("pass", "pass", False)])
def test_a_miss_stands_and_outside_a_call_the_first_answer_of_the_day_does(first, second, call):
    held = _said(_added(), first, call=False)
    refused = _said(held.text, second, call=call)
    assert not refused.written and refused.text == held.text and f"today's result, {first}" in refused.message


def test_a_dropped_word_takes_no_miss_of_a_call():
    passed = _said(_added(), "pass", call=False)
    dropped = _write(WORDS, passed.text, op="drop", id="W1", measure="toy signal")
    refused = _said(dropped.text, "fail", call=True)
    assert not refused.written and "was dropped" in refused.message
