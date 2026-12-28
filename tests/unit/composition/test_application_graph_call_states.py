"""What becomes of a lesson's call, over the graph `main()` builds with Learning registered (COACHING_PLATFORM_RFC §5.6.2): the
coach's note tells how each call truly stands, a call not made is still played after a later lesson's, and a call gone on with is
of the lesson its first half was of. The scenes that go by the book: `test_application_graph_lesson_and_its_call.py`. Every value
is a marker."""
import pytest

from src.domain.cloud_task_delivery import CloudTaskDelivery
from src.services.coaching_types.learning.call_read_task import CALL_READ_TASK
from src.services.coaching_types.learning.tutor_call_review_task import MAX_TRY_DELIVERIES
from tests.unit.composition.test_application_graph_learning_calls import REVIEW, _block, _planned, _rung
from tests.unit.composition.test_application_graph_learning_course import (  # noqa: F401  (open_chats is a fixture)
    _reply, _said, open_chats)
from tests.unit.composition.test_application_graph_learning_runs import _bodies, _reviews
from tests.unit.composition.test_application_graph_lesson_and_its_call import (  # noqa: F401  (two are fixtures)
    HEARD, LINES, PLAN, SCENE, SECOND, _ended, _ends, _files_go_nowhere, _lesson, _opens, _reviewed, _sheet, _went,
    the_day_before)

pytestmark = pytest.mark.slow       # builds and starts the production graph

NOT_RUNG = "nobody has rung for it yet"


async def _note(chats):
    [request] = await chats.say("Hello again")
    return _said(request)


async def _sent(chats, **more):
    """An evening with its call, rung for and sent; what the call opened with."""
    await _planned(chats, *LINES)
    await _opens(chats)
    await _ends(chats)
    _, opening = await _rung(chats)
    await _ended(chats, opening, "t1", HEARD, send=True, **more)
    return opening


async def test_a_call_that_was_read_and_did_not_show_it_is_never_said_not_to_have_been_made(open_chats):  # noqa: F811
    chats = await open_chats()
    await _sent(chats)
    await _reviewed(chats, "cut_short")
    note = await _note(chats)
    assert _went(chats) == [("partial", "owed")]
    assert "sent and read, but what it was for did not come up in it" in note and NOT_RUNG not in note


async def test_a_review_that_never_said_how_the_call_went_is_told_as_that(open_chats):  # noqa: F811
    chats = await open_chats()
    await _sent(chats)
    [body] = await _reviews(chats)
    chats.script.append(_reply("I read it."))
    await chats.work(body)
    note = await _note(chats)
    assert _went(chats) == [("partial", "owed")]
    assert "sent and read, but the lesson was not judged by it" in note and NOT_RUNG not in note


@pytest.mark.parametrize("refused", [(REVIEW, CALL_READ_TASK), (REVIEW,)])         # at the send, and after the call was read
async def test_a_sent_call_whose_review_was_never_queued_is_not_said_to_be_being_read(
        open_chats, monkeypatch, refused):  # noqa: F811
    chats = await open_chats()
    queue = chats.app.tutor_calls._delivery.queue
    enqueue = queue.enqueue_worker_task

    async def down(task_type, *args, **kwargs):
        if task_type in refused:
            raise RuntimeError("toy queue down")
        return await enqueue(task_type, *args, **kwargs)
    monkeypatch.setattr(queue, "enqueue_worker_task", down)
    await _sent(chats)
    reads = _bodies(CALL_READ_TASK)
    assert len(reads) == (CALL_READ_TASK not in refused)
    for body in reads:
        headers = [{"X-CloudTasks-TaskName": "toy", "X-CloudTasks-TaskRetryCount": str(n)} for n in range(MAX_TRY_DELIVERIES + 1)]
        answers = [await chats.app.worker_handler.handle(dict(body), CloudTaskDelivery.from_headers(h), h) for h in headers]
        assert [status for _, status in answers] == [503] * MAX_TRY_DELIVERIES + [200]
    note = await _note(chats)
    assert _bodies(REVIEW) == [] and "when they send it once more, new tries begin" in note
    assert "being read now" not in note and NOT_RUNG not in note


async def test_a_call_gone_on_with_after_its_first_half_was_sent_is_of_the_same_lesson(open_chats):  # noqa: F811
    chats = await open_chats()
    await _planned(chats, *LINES)
    await _opens(chats)
    await _ends(chats)
    _, opening = await _rung(chats)
    await _ended(chats, opening, "t1", "Marker before the break", ago=9, send=True)
    given, again = await _rung(chats)
    assert any(SCENE in line for line in _block(given)) and again["tutor_opening"]["sheet"] == opening["tutor_opening"]["sheet"]
    await _ended(chats, again, "t2", HEARD, ago=5, send=True)
    halves = await _reviews(chats)
    assert len(halves) == 2
    for body, ran, quote, stands in zip(halves, ("cut_short", "yes"), ("Marker before the break", HEARD), ("owed", "in")):
        chats.script.extend([_lesson("close", line_ran=ran, evidence=[
            {"kind": "verdict", "quote": quote, "fields": {"item": "G01", "skill": "speaking", "verdict": "right"}}]),
            _reply("I read it.")])
        assert await chats.work(body) == {"status": "reviewed"}
        assert _went(chats)[0][1] == stands
    assert _went(chats) == [("done", "in")]


async def test_a_call_not_made_is_played_once_the_later_lessons_is_in(open_chats, the_day_before):  # noqa: F811
    chats = await open_chats()
    with the_day_before():
        await _planned(chats, *LINES)
        await _opens(chats)
        await _ends(chats)
    await chats.say("Go on with the second", _lesson("open", line="u1:l2", lesson_plan=PLAN, call_sheet=_sheet(SECOND)))
    await _ends(chats, SECOND)
    given, opening = await _rung(chats)
    assert SECOND in given and SCENE not in given
    await _ended(chats, opening, "t1", HEARD, ago=60, send=True)          # too long ago to go on with
    await _reviewed(chats)
    assert _went(chats) == [("partial", "owed"), ("done", "in")]

    given, opening = await _rung(chats)
    assert any(SCENE in line for line in _block(given)) and "sheet" in opening["tutor_opening"]
    await _ended(chats, opening, "t2", "Marker of the debt", ago=30, send=True)
    [_, body] = await _reviews(chats)
    chats.script.extend([_lesson("close", line_ran="yes", evidence=[
        {"kind": "verdict", "quote": "Marker of the debt", "fields": {"item": "G01", "skill": "speaking", "verdict": "right"}}]),
        _reply("I read it.")])
    assert await chats.work(body) == {"status": "reviewed"}
    assert _went(chats) == [("done", "in")] * 2
    given, opening = await _rung(chats)                      # nothing is owed: the last situation once more, of no lesson
    assert 'repeat: "yes"' in _block(given) and "sheet" not in opening["tutor_opening"]
