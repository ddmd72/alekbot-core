"""The words of a call of a course (`domain/coaching_types/learning/call_word_lists.py`):
the three lists the learner can ask for, answered as the relay answers them, from the config. Every word is a marker."""
import json
from datetime import timedelta

import pytest

from src.domain.call_local_tool import serve, tool_from_config
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning import call_word_lists as lists
from src.domain.coaching_types.learning.call_course import CallCourse
from src.domain.coaching_types.learning.call_word_lists import LEARNT_PHRASES
from src.domain.coaching_types.learning.lesson_sheet import LookFor, OpenedSheet, Sheet
from src.domain.coaching_types.learning.word_lists import NextUp
from src.domain.coaching_types.learning.word_schedule import HistoryEntry, WordResult
from tests.support.learning_kit import DAY, WORDS, word, words_file

FAIL = WordResult.FAIL


def _ago(days):
    return DAY - timedelta(days=days)


# ----------------------------------------------------------------------------- the three lists


def _judged_on(*ids):
    """The lesson's sheet of a call that is judged on these."""
    return OpenedSheet("2027-03-08:learning:lesson:1", SittingLine("plan-1", 1, "u1", 1, "u1:l1"),
                       Sheet("Toy aim", "Toy scene", "Toy end", tuple(LookFor(i, "Toy moment") for i in ids)))


def _tools(*lines, course=CallCourse()):
    made = lists.course_tools(WORDS, words_file(*lines), None, "", DAY, course)
    assert [t.name for t in made] == [LEARNT_PHRASES, lists.UNDER_REVIEW_PHRASES, lists.NEXT_PHRASES]
    read = [tool_from_config(t.to_config()) for t in made]           # as the relay reads the call's config
    assert read == list(made)
    return dict(zip(("learnt", "review", "next"), read))


def _asked(tool, **arguments):
    return serve(tool, arguments, set())


def test_each_phrase_is_told_in_its_own_list_the_weakest_first_and_never_one_the_call_is_judged_on():
    failed = (HistoryEntry(_ago(1), FAIL),)
    tools = _tools(word("W1", 5), word("W2", 3), word("W3", 1), word("W4", 2, history=failed), word("W5", 0),
                   word("W6", 0, dropped=_ago(1)),
                   course=CallCourse(sheet=_judged_on("W5", "G01"), next_up=NextUp(phrases=("toy new", "TOY  w5"))))
    assert [list(_asked(tools[name])[1]) for name in ("learnt", "review", "next")] == [
        ["toy w2", "toy w1"], ["toy w4", "toy w3"], ["toy new"]]


def test_a_phrase_on_hold_at_a_high_step_is_learnt_all_the_same():
    tools = _tools(word("W1", 4, corrected=_ago(3)))
    assert _asked(tools["learnt"])[1] and not _asked(tools["review"])[1]


@pytest.mark.parametrize("course, answer", [
    (CallCourse(next_up=NextUp(about='toy "subject"')), lists.next_about('toy "subject"')),
    (CallCourse(), lists.NO_NEXT),
    (CallCourse(read=False), lists.NEXT_UNREAD),
    (CallCourse(sheet=_judged_on("W1"), next_up=NextUp(phrases=("toy W1",))), lists.NEXT_NOT_NEW)],
    ids=["a-subject", "nothing", "unread", "judged-already"])
def test_what_comes_next_is_said_when_it_names_no_phrase_to_tell(course, answer):
    tools = _tools(word("W1"), course=course)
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
