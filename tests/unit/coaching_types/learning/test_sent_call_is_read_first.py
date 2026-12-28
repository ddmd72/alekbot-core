"""The send of a course's call queues its reading in place of the review, and the review itself wherever that cannot be
(`TutorCallService`, `read_first`; COACHING_PLATFORM_RFC §5.6.2). The world is `test_tutor_call_service.py`'s."""
import pytest

from tests.unit.coaching_types.learning.test_tutor_call_service import CALL_TEXT, KEPT, NAME, OPENING, _review_tasks, sending_world


async def _sent(read_first):
    world = sending_world()
    asked = []

    async def first(user_id, slug, path):
        asked.append((user_id, slug, path))
        if isinstance(read_first, Exception):
            raise read_first
        return read_first
    world.service._read_first = first
    outcome = await world.service.send_call("u1", "acc-1", CALL_TEXT, NAME, "Toy title", OPENING)
    return world, asked, outcome


async def test_a_call_whose_reading_is_queued_gets_its_review_from_it():
    world, asked, outcome = await _sent(True)
    assert outcome.saved and asked == [("u1", "vokabeln", KEPT)] and _review_tasks(world) == []


@pytest.mark.parametrize("read_first", [False, RuntimeError("toy queue down")])
async def test_a_call_nothing_reads_is_reviewed_as_ever(read_first):
    world, asked, outcome = await _sent(read_first)
    [task] = _review_tasks(world)
    assert outcome.saved and len(asked) == 1 and "marks" not in str(task)
