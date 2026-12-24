"""The phrases of a lesson that the learner only has to understand, in a call's block (`tutor_call_block.py`): none takes a
place among those to say, and the voice partner is given up to two to say himself. Every value is invented."""
from datetime import date

import pytest

from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.tutor_call_block import (TO_HEAR_CAP, LessonLists, MustSayWord, lesson_lists,
                                                                 new_phrases, render_course_block)
from tests.unit.coaching_types.learning.test_tutor_call_block import BLOCKS, WORDS, _record, _topics

DAY = date(2026, 3, 2)
TOPICS = _topics(("Toy market", "Toy stall"))


def _words(*uses):
    text = ""
    for n, use in enumerate(uses, 1):
        text = _record(WORDS, text, blocks_text=TOPICS, op="add", word=f"toy {n}", meaning=f"m {n}", use=use, block="B1",
                       asked_for_more="yes")
    return text


def test_a_phrase_to_understand_takes_no_place_of_one_to_say():
    text = _words("recognise", "recognise", "recognise", "say", "say")
    assert [w.word for w in new_phrases(WORDS, text)] == ["toy 4", "toy 5"]
    lists = lesson_lists(WORDS, text, DAY, BLOCKS, TOPICS, must_say=())
    assert [w.word for w in lists.new] == ["toy 4", "toy 5"]
    assert lists.to_hear == (MustSayWord("W1", "toy 1", "m 1"), MustSayWord("W2", "toy 2", "m 2")) and TO_HEAR_CAP == 2


def test_the_phrases_to_understand_stand_beside_a_full_three():
    lists = lesson_lists(WORDS, _words("say", "say", "say", "say", "recognise"), DAY, BLOCKS, TOPICS, must_say=())
    assert len(lists.new) == 3 and [w.word for w in lists.to_hear] == ["toy 5"]


def test_a_phrase_that_must_be_said_is_not_also_one_to_hear():
    held = (MustSayWord("W1", "toy 1", "m 1"),)
    assert lesson_lists(WORDS, _words("recognise"), DAY, BLOCKS, TOPICS, must_say=held).to_hear == ()


@pytest.mark.parametrize("measure, told", [(None, True), (Measure.CHECK, False)])
def test_the_block_names_them_as_the_partners_to_say_and_a_measure_leaves_them_out(measure, told):
    lists = LessonLists(to_hear=(MustSayWord("W1", "toy 1", "m 1"),))
    block = render_course_block({}, "", lists, "Toy task", measure)
    assert ('    to_hear: [\n        {word: "toy 1", meaning: "m 1"}\n    ]\n' in block) is told
    assert ("say them yourself" in block) is told


def test_a_block_with_none_says_nothing_of_them():
    assert "to_hear" not in render_course_block({}, "", LessonLists(), "Toy task")
