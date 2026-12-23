"""The lists code computes from a course's words (`domain/coaching_types/learning/word_lists.py`): the learner's three
lists, kept apart, and today's words."""
from datetime import timedelta

import pytest

from src.domain.coaching_types.learning.topic_map import read_phrases
from src.domain.coaching_types.learning.word_leech import LeechFinding, LeechReason
from src.domain.coaching_types.learning.word_lists import (DIRECTION_DAYS, NEW_DAYS, NextUp, WordsToday, learnt, next_up,
                                                              under_review, words_going, words_today)
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from src.domain.project_registry import read_registry
from tests.support.learning_kit import DAY, WORDS, word, words_file

FAIL, PASS = WordResult.FAIL, WordResult.PASS


def _ago(days):
    return DAY - timedelta(days=days)


def _phrases(*lines):
    return read_phrases(WORDS, words_file(*lines))


def _ids(phrases):
    return [p.record_id for p in phrases]


def _today(*lines):
    return words_today(read_registry(words_file(*lines), WORDS), DAY)


def test_a_phrase_is_learnt_once_it_holds_and_every_other_kept_phrase_is_under_review():
    phrases = _phrases(word("W1", 3), word("W2", 2), word("W3", 6), word("W4", 0),
                       word("W5", 4, recheck=DAY),                                      # held once, failed since
                       word("W6", 1, _ago(-9), parked_until=_ago(-9)),
                       word("W7", 5, dropped=_ago(1)), word("W8", 1, dropped=_ago(1)))
    assert _ids(learnt(phrases)) == ["W1", "W3"]
    assert _ids(under_review(phrases)) == ["W2", "W4", "W5", "W6"]


@pytest.mark.parametrize("items, up", [
    (("F02", "G01", "F01"), NextUp(phrases=("toy two", "toy one"))),                      # the line's order, phrases only
    (("G01",), NextUp(about="toy subject")),
    ((), NextUp(about="toy subject")),
    (("F03",), NextUp(about="toy subject")),                                             # a record with no words
])
def test_next_is_the_next_lines_phrases_or_in_words_what_it_is_about(items, up):
    records = [{"id": "F01", "text": 'a toy thing: "toy one"'}, {"id": "F02", "text": 'another: "toy two"'}, {"id": "F03"}]
    assert next_up(items, " toy\n subject ", records) == up


@pytest.mark.parametrize("items, up", [
    (("F02", "G01", "F01"), NextUp(phrases=("toy three", "toy one", "toy two"))),       # the line's order, each once
    (("F03", "F01"), NextUp(phrases=("toy one", "toy two"))),
    (("F03",), NextUp(about="toy subject")),                    # a description alone: nothing in it can be said
    (("F04",), NextUp(about="toy subject")),
], ids=["in-quotes", "beside-a-description", "a-description", "empty-quotes"])
def test_next_takes_from_a_phrase_item_what_stands_in_quotes_and_never_its_description(items, up):
    records = [{"id": "F01", "text": 'doing a toy thing (F02), to say: "toy one", "toy  two"'},
               {"id": "F02", "text": 'doing another: "toy three", "toy one"'},
               {"id": "F03", "text": "a toy place"}, {"id": "F04", "text": 'an unfinished toy " "'}]
    assert next_up(items, "toy subject", records) == up


def test_todays_words_are_the_due_ones_the_most_overdue_first():
    got = _today(word("W1", due=DAY), word("W2", due=_ago(5)), word("W3", due=_ago(-1)), word("W4", due=_ago(2)),
                 word("W5", due=_ago(9), dropped=_ago(3)), word("W6", due=_ago(9), parked_until=_ago(-3)),
                 word("W7", due=DAY, history=(HistoryEntry(DAY, PASS),)), "W8 · toy unreadable")
    assert got == WordsToday(due=3, round_ids=("W2", "W4", "W1"), smaller_ids=("W2", "W4", "W1"))


def test_the_round_holds_twenty_the_lighter_one_fifteen_and_the_count_says_all():
    got = _today(*(word(f"W{n}", due=_ago(n)) for n in range(1, 31)))
    assert got.due == 30 and got.round_ids == tuple(f"W{n}" for n in range(30, 10, -1))
    assert got.smaller_ids == got.round_ids[:15]


def test_a_word_that_keeps_failing_is_stuck_until_it_is_handled_or_leaves_the_rounds():
    failing = tuple(HistoryEntry(_ago(d), r) for d, r in ((40, PASS), (30, FAIL), (20, FAIL), (10, FAIL)))
    got = _today(word("W1", due=_ago(-5), history=failing),
                 word("W2", history=failing, measure=f"{_ago(5).isoformat()} toy measure"),
                 word("W3", history=failing, dropped=_ago(1)), word("W4"))
    assert got.stuck_ids == ("W1",)


# ----------------------------------------------------------------------------- how the words go


def _going(*lines):
    return words_going(read_registry(words_file(*lines), WORDS), DAY)


def _named(words):
    return [w.record_id for w in words]


def test_how_the_words_go_names_the_due_the_new_and_what_was_answered_today():
    going = _going(word("W1", due=_ago(1)), word("W2", due=_ago(6)), word("W3", due=_ago(-2)),
                   word("W4", due=_ago(-5), history=(HistoryEntry(DAY, PASS),)),
                   word("W5", due=_ago(-1), history=(HistoryEntry(DAY, FAIL),)),
                   word("W6", due=_ago(-2), added=_ago(NEW_DAYS - 1)), word("W7", due=_ago(-2), added=_ago(NEW_DAYS)),
                   word("W8", due=_ago(9), dropped=_ago(8)), "W9 · toy unreadable")
    assert _named(going.due) == ["W2", "W1"] and _named(going.new) == ["W6"]
    assert (_named(going.passed), _named(going.missed)) == (["W4"], ["W5"])


@pytest.mark.parametrize("line, stood", [
    (word("W1", due=_ago(DIRECTION_DAYS)), 1),                                      # due that very day
    (word("W1", due=_ago(DIRECTION_DAYS - 1)), 0),
    (word("W1", due=_ago(-9), history=(HistoryEntry(_ago(2), PASS),)), 1),          # answered since: it was new then
    (word("W1", due=_ago(-9), history=tuple(HistoryEntry(_ago(n), PASS) for n in (6, 5, 1))), 0),   # its pause ran then
    (word("W1", due=_ago(9), dropped=_ago(2)), 1),                                  # dropped since
    (word("W1", due=_ago(9), dropped=_ago(6)), None),
    (word("W1", due=DAY, added=_ago(2)), None),                                     # no word was kept yet
])
def test_how_many_stood_due_some_days_ago_is_worked_out_from_each_words_own_history(line, stood):
    going = _going(line)
    assert (going.before, going.before_on) == (stood, None if stood is None else _ago(DIRECTION_DAYS))


def test_a_word_that_keeps_failing_is_named_with_the_misses_its_rule_counted():
    days = [HistoryEntry(_ago(20 - 2 * n), result) for n, result in enumerate((PASS, FAIL, PASS, FAIL, FAIL))]
    [failing] = _going(word("W1", due=DAY, history=tuple(days)), word("W2", history=tuple(days[:2]))).failing
    assert failing.word.record_id == "W1"
    assert failing.finding == LeechFinding(LeechReason.FAILS_AFTER_PASS, 3)
