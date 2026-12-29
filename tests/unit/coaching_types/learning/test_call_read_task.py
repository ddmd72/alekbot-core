"""A sent call of a course read whole before its review (COACHING_PLATFORM_RFC §5.6.2; `call_read_task.py`): its marks become
records and go with the review, and whatever goes wrong the review is queued. The task, the review's task, the course's
record, the run's tools, the kernel and the store are the real ones; the model's answer and the review's run are scripts. The
talk is invented."""
from functools import partial
from types import SimpleNamespace

import pytest

from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching_types.learning.call_marks import READ_WAITS_S, TRIES, Mark, marks_sent
from src.domain.coaching_types.learning.course_cards import _answered
from src.domain.coaching_types.learning.fold_end import _held
from src.domain.coaching_types.learning.kept_call import with_sheet
from src.services.coaching_types.learning.call_read_task import CALL_READ_TASK, CallReads, CallReadTask, queue_call_read
from src.services.coaching_types.learning.tutor_call_record import TutorCallRecord
from src.services.coaching_types.learning.tutor_call_review_task import (MAX_REVIEW_TRIES, MAX_TRY_DELIVERIES,
                                                                          TutorCallReviewTask)
from src.services.coaching_types.learning.tutor_call_service import queue_review, queue_review_again
from src.services.task_dispatch_service import TaskDispatchService
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching_types.learning.lesson_world import EVENING, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import evening
from tests.unit.coaching_types.learning.test_call_review_again import DONE, FAILED, NAME, OWN, PATH, Queue, Runs
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

FIRST = {"user_id": USER, "slug": SLUG, "path": PATH}
REVIEW = "tutor_call_review"
TALK = (("", "Buenas tardes, ¿qué le pasa a la llave?"), ("No entiendo", "¿La llave no gira?"), ("Sí, no gira", "¿Quiere otra?"),
        ("No entiendo", "Una llave nueva."), ("¿Me la cambia?", "Claro que sí."))
MARKS = (Mark(1, "no", "nothing", (), "simpler"), Mark(2, "after_help", "with_help"), Mark(3, "no", "nothing", (), "nothing"),
         Mark(4, "cannot_tell", "alone"))
TITLE = "NOT FOLLOWED IN THE LAST CALL"
NOBODY = "of the other answers it is not said that all were followed"


async def _world(kit_db, *answers, results=(), play=None, on=True, course=True, reader=True, active=True, archived=None):
    """A course with a lesson held in the chat and its call sent. `answers`: of the reader in turn, marks or an error."""
    world = await LessonWorld(kit_db).begin()
    text = with_sheet(render_call_text_file("Toy call", EVENING, 60, "", [CallTextEntry(*said) for said in TALK]),
                      await evening(world, "G02", "G03"))
    store, queue, asked, left = InMemoryWorkspaceStore(), Queue(), [], list(answers)
    store.seed(USER, PATH, text, origin="tutor_call")
    profile = SimpleNamespace(user_id=USER, is_active=active, account_id="acc-9", config=SimpleNamespace(timezone="UTC"))

    async def get_user(user_id):
        return profile

    async def get_project(user_id, slug):
        return SimpleNamespace(slug=slug, user_id=user_id, archived=archived, template="learning", execution=OWN)

    async def cutoff(user_id, slug):
        return 4 if course else None

    async def ready(user_id):
        return None

    async def language(user_id, slug):
        return "Spanish"

    async def ask(*given):
        asked.append(given)
        answer = left.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def nothing(turn, run):
        return None

    record = TutorCallRecord(world.store.evidence_since, world.kernel.write, clock=world.clock)
    dispatch, runs = TaskDispatchService(queue), Runs(world, play or nothing, results)
    parts = dict(users=SimpleNamespace(get_user=get_user), projects=SimpleNamespace(get_project=get_project), workspace=store,
                 course_cutoff=cutoff, call_record=record, clock=world.clock)
    task = CallReadTask(**parts, reads=CallReads(ask if reader else None, language, lambda: on),
                        queue_review=partial(queue_review, dispatch, 1800), queue_read=partial(queue_call_read, dispatch))
    review = TutorCallReviewTask(**parts, notification_service=runs, ensure_agents=ready,
                                 again=partial(queue_review_again, dispatch, 1800))

    async def read(attempt=1, retry=0, path=PATH):
        return await task({**FIRST, "path": path, "attempt": attempt}, {"X-Cloudtasks-Taskname": "toy", "X-Cloudtasks-Taskretrycount": str(retry)})

    async def reviewed():
        return await review(dict(queue.tasks[-1][1]), {"X-Cloudtasks-Taskname": "toy", "X-Cloudtasks-Taskretrycount": "0"})

    return SimpleNamespace(course=world, queue=queue, runs=runs, read=read, reviewed=reviewed, asked=asked, record=record,
                           store=store, text=text)


def _places(w):
    return [e for e in w.course.evidence() if e["evidence_kind"] == "learning:not_followed"]


async def _line(w, title=TITLE):
    return next((line for line in (await w.course.turn()).note.split("\n") if line.startswith(title)), "")


async def _brought_in(turn, run):
    done = await turn.lesson("close", line_ran="yes", evidence=[
        {"kind": "sample", "quote": "Me la cambia", "fields": {"skill": "speaking", "help": "alone"}}])
    assert not done.failed, done.result_str


async def test_two_equal_lines_become_two_records_the_review_has_the_marks_and_the_next_lesson_the_places(kit_db):
    w = await _world(kit_db, MARKS, results=[DONE], play=_brought_in)
    assert await w.read() == ({"status": "read"}, 200)
    [(account, project, talk, language, count, hurry)] = w.asked
    assert (account, project.slug, language, count, hurry) == ("acc-9", SLUG, "Spanish", 4, True)
    assert talk.startswith("TUTOR: Buenas tardes") and "LEARNER 3: No entiendo" in talk and "Toy" not in talk
    one, two = _places(w)
    assert [(e["answer_text"], e["fields"], e["on"], e["actor"], e["source"]["file"]) for e in (one, two)] == [
        ("No entiendo", {"answer": 1, "asked": TALK[0][1], "helped": "simpler"}, "2027-03-08", "code", PATH),
        ("No entiendo", {"answer": 3, "asked": "¿Quiere otra?", "helped": "nothing"}, "2027-03-08", "code", PATH)]
    assert one["source"]["span"] == [0, 11] and two["source"]["span"] == [24, 35]
    assert w.queue.tasks == [(REVIEW, {**FIRST, "marks": marks_sent(MARKS)}, 0, f"{USER}:{PATH}")]

    assert await _line(w) == "" and "last call reviewed" not in (await w.course.turn()).note        # no review yet
    assert await w.reviewed() == ({"status": "reviewed"}, 200)
    header = w.runs.given[0]["turn_event"].header
    assert '1 "No entiendo": not followed, what helped after it: simpler' in header and "cannot tell" in header
    assert "started before" not in header
    line = await _line(w)
    assert "Mon 2027-03-08, 2 places → client/evidence/2027-03.md" in line and "no level of listening" in line and NOBODY in line
    assert f'Lelik "{TALK[0][1]}", they "No entiendo", simpler words helped; Lelik "¿Quiere otra?", they "No entiendo", ' in line
    w.course.night()
    await w.course.wrote((await w.course.turn()).lesson("open"))
    assert await _line(w) == ""                                     # a lesson has taken it up


async def test_a_reading_that_fails_lets_the_review_run_at_once_without_marks_and_tries_again(kit_db):
    w = await _world(kit_db, RuntimeError("toy provider down"), MARKS, results=[DONE], play=_brought_in)
    assert await w.read() == ({"status": "not_read"}, 200)
    review, later = w.queue.tasks
    assert review == (REVIEW, FIRST, 0, f"{USER}:{PATH}")
    assert later == (CALL_READ_TASK, {**FIRST, "attempt": 2, "left": []}, READ_WAITS_S[0], f"{CALL_READ_TASK}:{USER}:{PATH}:2")
    w.queue.tasks.pop()
    await w.reviewed()
    header = w.runs.given[0]["turn_event"].header
    assert "Another reader" not in header and "or no marks stand below" in header and await _line(w) == ""
    w.course.night()
    lesson = (await w.course.turn()).lesson("open", evidence=[verdict("G01")])
    await w.course.wrote(lesson)
    await w.course.wrote((await w.course.turn()).lesson("close", line_ran="cut_short"))
    w.course.night()
    assert await w.read(attempt=2) == ({"status": "read"}, 200)
    assert len(_places(w)) == 2 and len(w.queue.tasks) == 1 and w.asked[1][-1] is False       # it queues no review
    assert "2 places" in await _line(w)                             # read after the lesson: the next one is still to see it


async def test_a_later_reading_that_judges_otherwise_writes_nothing_twice(kit_db):
    other = (Mark(1, "no", "alone", (), "repeated"), Mark(2, "no", "nothing", (), "own_language"), *MARKS[2:])
    w = await _world(kit_db, MARKS, other)
    await w.read()
    await w.read(attempt=2)
    assert [(e["fields"]["answer"], e["fields"]["helped"]) for e in _places(w)] == [(1, "simpler"), (3, "nothing"), (2, "own_language")]


async def test_the_tries_end_and_the_last_queues_nothing(kit_db, caplog):
    w = await _world(kit_db, *[RuntimeError("toy")] * TRIES)
    for attempt in range(1, TRIES + 1):
        assert await w.read(attempt) == ({"status": "not_read"}, 200)
    waits = [(body["attempt"], wait) for kind, body, wait, _ in w.queue.tasks if kind == CALL_READ_TASK]
    assert waits == list(zip(range(2, TRIES + 1), READ_WAITS_S)) and [t[0] for t in w.queue.tasks].count(REVIEW) == 1
    assert "no reading of the call came through" in caplog.text


async def test_a_delivery_that_comes_again_reads_nothing_and_ends_with_the_review_queued(kit_db):
    w = await _world(kit_db)
    assert await w.read(retry=1) == ({"status": "not_read"}, 200)
    assert w.asked == [] and [t[0] for t in w.queue.tasks] == [REVIEW, CALL_READ_TASK] and w.queue.tasks[0][1] == FIRST


async def test_a_record_that_is_not_written_costs_neither_the_marks_nor_the_review(kit_db, monkeypatch):
    w = await _world(kit_db, MARKS, MARKS)

    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")
    with monkeypatch.context() as patch:
        patch.setattr(w.record, "_write", down)
        assert await w.read() == ({"status": "not_read"}, 200)
    review, later = w.queue.tasks
    assert review[1]["marks"] == marks_sent(MARKS) and later[1]["attempt"] == 2 and _places(w) == []
    await w.read(attempt=2)
    assert len(_places(w)) == 2


async def test_a_review_that_cannot_be_queued_is_asked_for_again_and_at_last_marked_unread(kit_db):
    w = await _world(kit_db, MARKS)
    w.queue.down = True
    assert (await w.read())[1] == 503 and (await w.read(retry=1))[1] == 503
    assert await w.read(retry=MAX_TRY_DELIVERIES) == ({"status": "unread"}, 200)
    [mark] = [e for e in w.course.evidence() if e["evidence_kind"] == "learning:call_unread"]
    assert mark["fields"]["outcome"] == "given_up"
    note = (await w.course.turn()).note
    assert "no evidence of it is on record, beside 2 places code marked where they did not follow Lelik" in note
    assert TITLE not in note                                        # what only code marked is no reviewed call


async def test_a_review_that_was_queued_after_all_takes_the_mark_away(kit_db):
    """The first delivery queued the review and not the next try, the later ones found no queue at all and marked the call."""
    w = await _world(kit_db, RuntimeError("toy provider down"), results=[DONE], play=_brought_in)
    enqueue = w.queue.enqueue_worker_task

    async def the_review_alone(task_type, *args, **kwargs):
        if task_type == CALL_READ_TASK:
            raise RuntimeError("queue down")
        return await enqueue(task_type, *args, **kwargs)
    w.queue.enqueue_worker_task = the_review_alone
    assert (await w.read())[1] == 503 and [t[0] for t in w.queue.tasks] == [REVIEW]
    w.queue.down = True
    assert await w.read(retry=MAX_TRY_DELIVERIES) == ({"status": "unread"}, 200)
    assert "was not read to its end" in (await w.course.turn()).note
    assert await w.reviewed() == ({"status": "reviewed"}, 200)
    marks = [e["fields"].get("outcome") for e in w.course.evidence() if e["evidence_kind"] == "learning:call_unread"]
    assert marks == ["given_up", "read"] and "was not read to its end" not in (await w.course.turn()).note


@pytest.mark.parametrize("missing", [{"on": False}, {"course": False}, {"reader": False}])
async def test_where_nothing_reads_calls_the_review_alone_is_queued_as_before(kit_db, missing):
    w = await _world(kit_db, **missing)
    assert await w.read() == ({"status": "not_read"}, 200)
    assert w.queue.tasks == [(REVIEW, FIRST, 0, f"{USER}:{PATH}")] and w.asked == [] and _places(w) == []


@pytest.mark.parametrize("refused", [{"active": False}, {"archived": "2027-03-08"}])
async def test_an_inactive_user_and_a_closed_project_run_nothing(kit_db, refused):
    w = await _world(kit_db, **refused)
    assert await w.read() == ({"status": "skipped"}, 200) and w.queue.tasks == [] and w.asked == []


async def test_a_kept_file_that_is_gone_runs_nothing(kit_db):
    w = await _world(kit_db)
    assert await w.read(path=PATH.replace("0a1b2c3d", "00000000")) == ({"status": "gone"}, 200) and w.queue.tasks == []


async def test_a_body_that_names_no_call_is_refused(kit_db):
    w = await _world(kit_db)
    dispatch = CallReadTask(users=None, projects=None, workspace=None, reads=None, queue_review=None, queue_read=None)
    for body in ({}, {**FIRST, "path": "projects/other/calls/toy.md"}, {**FIRST, "user_id": 7}):
        assert (await dispatch(body, {}))[1] == 400
    assert w.queue.tasks == []


async def test_a_call_in_which_nobody_answered_is_not_read(kit_db):
    w = await _world(kit_db)
    w.store.seed(USER, PATH, render_call_text_file("Toy call", EVENING, 60, "", [CallTextEntry("", "Hola.")]), origin="tutor_call")
    assert await w.read() == ({"status": "not_read"}, 200) and [t[0] for t in w.queue.tasks] == [REVIEW]


async def test_every_later_try_of_the_review_takes_the_marks_along(kit_db):
    w = await _world(kit_db, MARKS, results=[FAILED] * (MAX_REVIEW_TRIES + 1))
    await w.read()
    for _ in range(MAX_REVIEW_TRIES + 1):
        await w.reviewed()
    assert [t[1]["marks"] for t in w.queue.tasks] == [marks_sent(MARKS)] * (MAX_REVIEW_TRIES + 2)
    assert all("not followed, what helped" in given["turn_event"].header for given in w.runs.given)
    header = w.runs.given[1]["turn_event"].header
    assert "left no pieces of evidence on record" in header             # the records of code are not the earlier reading's


async def test_what_code_marked_of_a_call_is_no_answer_given_in_a_lesson_and_holds_none(kit_db):
    """The day's evidence tells that a lesson was held and is under way; the marks of a call of that day do not."""
    w = await _world(kit_db, MARKS)
    await w.read()
    marked, answered = [(e["evidence_kind"], e["fields"]) for e in w.course.evidence()][-1], ("learning:verdict", {})

    def piece(kind, fields):
        return SimpleNamespace(evidence_kind=kind, fields=fields, envelope=SimpleNamespace(on=EVENING.date(), at=EVENING))
    lesson = SimpleNamespace(by_code_alone=False, record={}, performed_on=EVENING.date(), opened_at=EVENING, closed_at=None)
    for said, counts in ((marked, False), (answered, True)):
        talk = SimpleNamespace(evidence=(piece(*said),), turns=())
        extra = SimpleNamespace(evidence={said[0]: (piece(*said),)}, unread=())
        facts = SimpleNamespace(standing=SimpleNamespace(extra=extra))
        assert _held(talk, lesson) is counts and _answered(facts, lesson) is counts


async def test_marks_that_do_not_read_leave_the_review_as_without_them(kit_db):
    w = await _world(kit_db, results=[DONE])
    w.queue.tasks.append((REVIEW, {**FIRST, "marks": [[1, "toy"]]}, 0, NAME))
    assert await w.reviewed() == ({"status": "reviewed"}, 200)
    assert "Another reader" not in w.runs.given[0]["turn_event"].header
