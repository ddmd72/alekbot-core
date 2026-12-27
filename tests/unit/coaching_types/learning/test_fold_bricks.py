"""One quote of a sitting read whole, as evidence for a brick (`fold_bricks.py`, COACHING_PLATFORM_RFC §5.7): what differs from the
fold's own verdict. Every value is a marker."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching_types.learning.fold_writes import ALREADY, KINDS, Observation, Refusal, judged
from tests.support.fold_talk_kit import THINGS, evidence, item, row, talk
from tests.support.learning_kit import DAY, word

SAID = "one two three four, five six"


def _brick(of, quote, verdict="right", number=None, rows=(), item_="T1", kind="brick"):
    return judged(item(of, number or len(of.turns), kind, quote, item=item_, verdict=verdict), rows, THINGS)


def _with(*held, words=SAID):
    return talk((words, "Good."), held={1: held})


def _on(kind, words, id_="ev-1", **fields):
    return evidence(id_, kind, words, **fields)


def test_a_quote_becomes_a_verdict_in_writing_and_the_fold_is_offered_no_such_kind():
    done = _brick(talk((SAID, "Good.")), "one two three", item_="t1")
    assert isinstance(done, Observation)
    assert (done.record["kind"], done.record["fields"], done.record["quote"]) == (
        "learning:verdict", {"item": "T1", "verdict": "right", "skill": "writing"}, "one two three")
    assert "brick" not in KINDS


def test_two_quotes_of_one_message_are_two_records_and_the_same_one_is_none():
    of = _with(_on("verdict", "one two three", item="T1", verdict="right"))
    assert _brick(of, "one two three") is ALREADY
    assert isinstance(_brick(of, "five six"), Observation) and isinstance(_brick(of, "five six", "wrong"), Observation)
    assert isinstance(_brick(of, "one two three", item_="OR1"), Observation)
    assert _brick(of, "five six", kind="verdict") is ALREADY                  # the fold's own kind stays one a message


@pytest.mark.parametrize("on_record, sent", [("right", "wrong"), ("wrong", "right")])
def test_what_the_tutor_said_of_the_same_words_stands(on_record, sent):
    assert _brick(_with(_on("verdict", "one two three", item="T1", verdict=on_record)), "one two three", sent) is Refusal.STANDS


@pytest.mark.parametrize("slip, right, wrong", [
    ({"item": "T1"}, Refusal.STANDS, ALREADY), ({"mistake": "TX1"}, Refusal.STANDS, ALREADY),      # TX1 is a mistake of T1
    ({}, Refusal.STANDS, Observation), ({"item": "OR1"}, Observation, Observation)])
def test_a_mistake_stops_a_right_quote_when_it_is_on_this_brick_or_on_none(slip, right, wrong):
    for verdict, want in (("right", right), ("wrong", wrong)):
        done = _brick(_with(_on("error", "two three", **slip)), "one two three", verdict)
        assert isinstance(done, Observation) if want is Observation else done is want
        assert isinstance(_brick(_with(_on("error", "five six", **slip)), "one two three", verdict), Observation)


def test_words_read_that_day_prove_nothing_unless_the_learner_had_written_them_first():
    shown = ("hello", "Say: one two three four.")
    assert _brick(talk(shown, (SAID, "Good.")), "one two three") is Refusal.SHOWN
    own = ("one two three", "Yes, one two three.")
    assert isinstance(_brick(talk(own, (SAID, "Good.")), "one two three"), Observation)
    assert _brick(talk(own, (SAID, "Good.")), "one two three", kind="verdict") is Refusal.SHOWN
    assert _brick(talk(shown, own, (SAID, "Good.")), "one two three") is Refusal.SHOWN         # the tutor's text came first
    evening = (*own, DAY - timedelta(days=1))
    assert _brick(talk(evening, (SAID, "Good.")), "one two three") is Refusal.SHOWN            # written on another day
    assert isinstance(_brick(talk(shown, (SAID, "Good.")), "one two three", "wrong"), Observation)


def test_what_a_phrase_sheet_may_have_held_is_nobodys_own():
    sheet = ("one two three", "Here.", DAY, True, '{"op": "send_sheet"}')
    rows = (row(word("W1", text="one two three")),)
    assert _brick(talk(sheet, (SAID, "Good.")), "one two three", rows=rows) is Refusal.SHOWN
    assert isinstance(_brick(talk(sheet, (SAID, "Good.")), "one two three"), Observation)


def test_what_cannot_be_known_or_read_is_refused():
    assert _brick(talk(("hi", "Hello."), (SAID, "Good."), since=DAY), "five six") is Refusal.DAY_NOT_SEEN
    assert isinstance(_brick(talk((SAID, "Good."), since=DAY), "five six", "wrong"), Observation)
    of = talk((SAID, "Good."))
    assert _brick(of, "five six", "doubtful") is Refusal.FIELDS and _brick(of, "five six", item_="T9") is Refusal.UNKNOWN_ID
    spoken = replace(of, turns=(replace(of.turns[0], typed=False),))
    assert _brick(spoken, "five six", "wrong") is Refusal.NOT_TYPED
