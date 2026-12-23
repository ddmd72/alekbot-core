"""`LessonOpening` (`domain/coaching_types/learning/tutor_lesson_opening.py`): the record a tutor call's opening list is
kept as, read back
whole or not at all."""
import pytest

from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.kept_call import CallTask
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.tutor_lesson_opening import LessonOpening

OPENING = LessonOpening("vokabeln", (MustSayWord("W1", "das Haus"), MustSayWord("W3", "die Katze")))


def test_the_record_reads_back_as_the_same_opening():
    assert LessonOpening.from_record(OPENING.to_record()) == OPENING
    assert LessonOpening.from_record(LessonOpening("vokabeln", ()).to_record()) == LessonOpening("vokabeln", ())


def test_the_meaning_is_not_kept_the_review_reads_it_from_words_md():
    opening = LessonOpening("vokabeln", (MustSayWord("W1", "das Haus", "the house"),))
    assert LessonOpening.from_record(opening.to_record()) == LessonOpening("vokabeln", (MustSayWord("W1", "das Haus"),))


@pytest.mark.parametrize("value", [
    None,
    "vokabeln",
    {"words": []},                                                  # no project
    {"slug": "", "words": []},
    {"slug": "vokabeln"},                                           # no list
    {"slug": "vokabeln", "words": "W1"},
    {"slug": "vokabeln", "words": [{"id": "W1"}]},                  # a word without its text
    {"slug": "vokabeln", "words": [{"id": 1, "word": "das Haus"}]},
], ids=["none", "string", "no-slug", "empty-slug", "no-words", "words-not-list", "no-word", "id-not-str"])
def test_anything_but_the_written_shape_is_no_opening(value):
    assert LessonOpening.from_record(value) is None


def test_a_task_is_kept_with_its_line_and_an_opening_without_one_is_stored_as_before():
    task = CallTask("Toy task", SittingLine("pln-3", 2, "u1", 1, "u1:l7"))
    opening = LessonOpening("vokabeln", (MustSayWord("W1", "das Haus"),), task)
    assert LessonOpening.from_record(opening.to_record()) == opening
    assert LessonOpening.from_record({**opening.to_record(), "task": {"text": "Toy task"}}) is None
    assert OPENING.to_record() == {"slug": "vokabeln", "words": [{"id": "W1", "word": "das Haus"},
                                                                 {"id": "W3", "word": "die Katze"}]}
