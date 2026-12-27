"""A call that plays a talk or the last situation once more is remembered by its task as any other, and the file kept of it
names that task with no list of words after it (COACHING_PLATFORM_RFC §5.6.2). Every value is invented."""
import pytest

from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.kept_call import CallTask, task_of
from src.domain.coaching_types.learning.tutor_call_review_texts import MUST_SAY_HEADING, TASK_HEADING
from src.domain.coaching_types.learning.tutor_lesson_opening import LessonOpening
from src.services.coaching_types.learning.tutor_call_service import TutorCallContext
from tests.unit.coaching_types.learning.test_call_plays_its_sheet import CALL_TEXT, KEPT, NAME, sending_world


@pytest.mark.parametrize("task", [CallTask("Toy situation", None), CallTask("Toy sample", None, Measure.INTAKE)])
async def test_the_task_goes_from_the_calls_start_to_its_kept_file_and_not_into_the_channels_copy(task):
    opening = LessonOpening.from_record(TutorCallContext("vokabeln", "toy block", task=task).opening.to_record())
    assert opening is not None and opening.task == task
    w = sending_world()
    assert (await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Lesson call", opening=opening)).saved
    kept, posted = w.store.live_text("u1", KEPT), w.notes.files[0]["data"].decode()
    assert task_of(kept) == task and MUST_SAY_HEADING not in kept
    assert posted == CALL_TEXT and TASK_HEADING not in posted
