"""In the intake's call the learner is told their side of a scene, and is judged by what they were told."""
import pytest

from src.domain.coaching_types.learning.call_course import INTAKE_TASKS
from src.domain.coaching_types.learning.call_measure import Measure, review_of_measure
from src.domain.coaching_types.learning.tutor_call_block import render_course_block

TOLD = "tell them all of it as yourself"
AGAIN = "tell them again: that is no help with the answer"


@pytest.mark.parametrize("task", ["Toy steps one", INTAKE_TASKS[0]])
def test_the_intakes_block_has_the_learners_side_told_before_the_data(task):
    block = render_course_block({}, "", task, measure=Measure.INTAKE)
    framing, data = block.split("tutor_project {", 1)
    assert framing.count(TOLD) == 1 and AGAIN in framing and TOLD not in data


@pytest.mark.parametrize("measure", [None, Measure.CHECK, Measure.UNIT])
def test_any_other_call_is_as_it_was(measure):
    assert TOLD not in render_course_block({}, "", "Toy task one", measure=measure)


def test_only_the_intakes_review_is_told_that_what_was_left_out_is_no_miss():
    said = "a fact of the task that he left out is no miss of theirs"
    assert [m for m in Measure if said in review_of_measure(m)] == [Measure.INTAKE]
