"""What the block of a course's call tells of the call itself (`domain/coaching_types/learning/tutor_call_block.py`,
`KNOWN_OF_THE_CALL`; COACHING_PLATFORM_RFC §5.6.2), and how long that block is. Every value is a marker."""
import pytest

from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.tutor_call_block import (AGREED, COURSE_BLOCK_FRAMING, COURSE_MEASURE_FRAMING,
                                                                 FIRST_CALL, KNOWN_OF_THE_CALL, REAL_TALK,
                                                                 TUTOR_BLOCK_NAME, LessonLists, render_course_block)

KNOWN = {FIRST_CALL: "yes", AGREED: "Toy twelve minutes", REAL_TALK: "Mon 2027-03-15, in 4 days: toy talk"}


def _block(**known):
    return render_course_block({}, "learning-words", LessonLists(), "Toy task", known=known)


@pytest.mark.parametrize("name", sorted(KNOWN))
def test_a_value_known_of_the_call_stands_with_what_it_means_and_an_unknown_one_leaves_no_trace(name):
    framing, _, lines = _block(**{name: KNOWN[name]}).partition(f"\n{TUTOR_BLOCK_NAME} {{")
    assert framing.startswith(COURSE_BLOCK_FRAMING) and KNOWN_OF_THE_CALL[name] in framing
    assert framing.endswith("do not read it out.") and f'    {name}: "{KNOWN[name]}"' in lines
    for other in set(KNOWN) - {name}:
        assert KNOWN_OF_THE_CALL[other] not in framing and f"{other}:" not in lines


def test_a_call_of_which_nothing_is_known_has_the_framing_alone():
    assert _block().startswith(f"{COURSE_BLOCK_FRAMING}\n") and _block() == _block(**{AGREED: ""})


def test_an_agreed_length_goes_before_the_usual_one_and_the_lists_are_told_only_when_asked():
    assert "a length it names goes before your usual one" in KNOWN_OF_THE_CALL[AGREED]
    for framing in (COURSE_BLOCK_FRAMING, COURSE_MEASURE_FRAMING):
        assert framing.endswith("name them only when the learner asks.") and "the wishes are about you" in framing


def test_a_value_is_one_line_whatever_the_records_hold():
    assert '    agreed: "Toy \\"one\\" two"\n' in _block(agreed='Toy "one"\n two')


def test_what_is_known_goes_with_a_measure_too():
    block = render_course_block({}, "", LessonLists(), "Toy", Measure.CHECK, known=KNOWN)
    assert block.startswith(COURSE_MEASURE_FRAMING) and all(f"    {name}: " in block for name in KNOWN)


def test_the_block_with_everything_known_is_no_longer_than_the_one_before_it_was():
    """7170 characters: the framing the block had before it told of the call, with a scene of 700 and three phrases."""
    assert len(COURSE_BLOCK_FRAMING) <= 4700
    # The first call of a course has no scene played before: the two are never told together.
    together = [said for name, said in KNOWN_OF_THE_CALL.items() if name != "first_call"]
    assert len(COURSE_BLOCK_FRAMING) + sum(map(len, together)) <= 5100
