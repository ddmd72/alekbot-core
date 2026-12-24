"""The words of a call of a course (`domain/coaching_types/learning/call_word_lists.py`): what the call is judged on, and
the three lists the learner can ask for, answered as the relay answers them, from the config. Every word is a marker."""
import json
from datetime import timedelta

import pytest

from src.domain.call_local_tool import serve, tool_from_config
from src.domain.coaching_types.learning import call_word_lists as lists
from src.domain.coaching_types.learning.call_course import CallCourse
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.voice_learnt_phrases import LEARNT_PHRASES
from src.domain.coaching_types.learning.word_lists import NextUp
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from tests.support.learning_kit import DAY, WORDS, word, words_file

FAIL, PASS = WordResult.FAIL, WordResult.PASS


def _ago(days):
    return DAY - timedelta(days=days)


def _say(line):
    """The same line of a word the learner must say."""
    cells = line.split(" · ")
    return " · ".join([*cells[:3], "say", *cells[4:]])


def _must(*lines, today=DAY):
    return [w.record_id for w in lists.course_must_say(WORDS, words_file(*lines), today)]


def test_due_words_and_held_phrases_stand_in_one_order_the_longest_waiting_first():
    got = _must(_say(word("W1", due=_ago(2))),
                word("W2", 2, due=_ago(-9), corrected=_ago(6)),                                     # held, never answered
                word("W3", 2, due=_ago(-9), corrected=_ago(9), history=(HistoryEntry(_ago(4), PASS),)),
                _say(word("W4", due=_ago(1))), word("W5", due=_ago(20)))                              # a word to recognise
    assert got == ["W2", "W3", "W1"]                                                                 # three at most


def test_a_due_word_goes_before_a_held_one_that_waited_as_long():
    assert _must(word("W1", 2, due=_ago(-9), corrected=_ago(3)), _say(word("W2", due=_ago(3)))) == ["W2", "W1"]


@pytest.mark.parametrize("clock, waits", [
    ({"corrected": _ago(3), "history": (HistoryEntry(DAY, PASS),)}, True),           # a round came first: still held
    ({"corrected": _ago(3), "history": (HistoryEntry(DAY, FAIL),)}, False),          # missed today: that answer stands
    ({"corrected": DAY}, False),                                                     # given today: repeated, not recalled
    ({"corrected": _ago(3), "said_in_call": _ago(1)}, False),                        # said right in a later call
    ({"corrected": _ago(3), "said_in_call": _ago(3)}, True),                         # on the correction's own day: held
    ({"corrected": _ago(3), "dropped": _ago(1)}, False),
    ({"corrected": _ago(3), "parked_until": _ago(-4)}, False),
    ({}, False)],
    ids=["passed-today", "missed-today", "corrected-today", "said", "said-that-day", "dropped", "parked", "no-hold"])
def test_a_phrase_on_hold_waits_for_a_call_until_it_is_said_there(clock, waits):
    assert _must(word("W1", 2, due=_ago(-9), **clock)) == (["W1"] if waits else [])


def test_a_word_to_say_answered_today_waits_no_more():
    assert _must(_say(word("W1", due=DAY, history=(HistoryEntry(DAY, PASS),)))) == []


# ----------------------------------------------------------------------------- the three lists


def _tools(*lines, must_say=(), course=CallCourse()):
    made = lists.course_tools(WORDS, words_file(*lines), None, "", DAY, must_say, course)
    assert [t.name for t in made] == [LEARNT_PHRASES, lists.UNDER_REVIEW_PHRASES, lists.NEXT_PHRASES]
    read = [tool_from_config(t.to_config()) for t in made]           # as the relay reads the call's config
    assert read == list(made)
    return dict(zip(("learnt", "review", "next"), read))


def _asked(tool, **arguments):
    return serve(tool, arguments, set())


def test_each_phrase_is_told_in_its_own_list_the_weakest_first_and_never_one_the_call_is_judged_on():
    failed = (HistoryEntry(_ago(1), FAIL),)
    tools = _tools(word("W1", 5), word("W2", 3), word("W3", 1), word("W4", 2, history=failed), word("W5", 0),
                   word("W6", 0, dropped=_ago(1)), must_say=(MustSayWord("W5", "toy W5"),),
                   course=CallCourse(next_up=NextUp(phrases=("toy new", "TOY  w5"))))
    assert [list(_asked(tools[name])[1]) for name in ("learnt", "review", "next")] == [
        ["toy w2", "toy w1"], ["toy w4", "toy w3"], ["toy new"]]


def test_a_phrase_on_hold_at_a_high_step_is_learnt_all_the_same():
    tools = _tools(word("W1", 4, corrected=_ago(3)))
    assert _asked(tools["learnt"])[1] and not _asked(tools["review"])[1]


@pytest.mark.parametrize("course, answer", [
    (CallCourse(next_up=NextUp(about='toy "subject"')), lists.next_about('toy "subject"')),
    (CallCourse(), lists.NO_NEXT),
    (CallCourse(read=False), lists.NEXT_UNREAD),
    (CallCourse(next_up=NextUp(phrases=("toy W1",))), lists.NEXT_IN_MUST_SAY)],
    ids=["a-subject", "nothing", "unread", "judged-already"])
def test_what_comes_next_is_said_when_it_names_no_phrase_to_tell(course, answer):
    tools = _tools(word("W1"), must_say=(MustSayWord("W1", "toy W1"),), course=course)
    assert _asked(tools["next"])[0] == answer


def test_no_value_of_the_lists_is_cut_inside_a_word():
    long = " ".join(f"toyword{n:03}" for n in range(20))                          # 80 characters end inside toyword007
    whole = " ".join(f"toyword{n:03}" for n in range(7))
    new, new_whole = long.replace("toyword", "newword"), whole.replace("toyword", "newword")   # one given before is not next
    tools = _tools(word("W1", 5, text=long), course=CallCourse(next_up=NextUp(phrases=(new,))))
    assert [json.loads(_asked(tools[name])[0].split("word: ", 1)[1].split("}")[0].split(",")[0])
            for name in ("learnt", "next")] == [whole, new_whole]
    assert _asked(_tools(course=CallCourse(next_up=NextUp(about=long)))["next"])[0] == lists.next_about(whole)


def test_an_empty_list_says_where_the_other_phrases_are():
    tools = _tools()
    assert (_asked(tools["learnt"])[0], _asked(tools["review"])[0]) == (lists.NONE_LEARNT, lists.NONE_UNDER_REVIEW)
