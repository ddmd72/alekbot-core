"""A course's call review that fails (COACHING_PLATFORM_RFC §5.6.2): tried a bounded number of times, no judgement written
twice, what went on in the chat meanwhile left as it is, and the coach's one line when it fails for good. The review task, the course's record, the run's tools, the kernel
and the store are the real ones; the run itself is a script played at the notification service's boundary, which then
answers as told. Every value is a marker."""
from datetime import timedelta
from functools import partial
from types import SimpleNamespace

import pytest

from src.domain.agent import AgentStatus
from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.call_evidence import HeldPiece, already_held, held_pieces
from src.domain.coaching_types.learning.kept_call import CallTask, with_sheet, with_task
from src.domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_RUN_ORIGIN, with_must_say
from src.domain.notify_result import TURN_CAP_ERROR, NotifyResult
from src.domain.project import ProjectExecutionSetting
from src.domain.project_turn_keys import RECORD_DAY_KEY, RUN_FILE_KEY
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from src.domain.user import PerformanceTier
from src.services.coaching_types.learning.tutor_call_record import TutorCallRecord
from src.services.coaching_types.learning.tutor_call_review_task import (MAX_REVIEW_TRIES, MAX_TRY_DELIVERIES, RETRY_DELAYS_S,
                                                                          TutorCallReviewTask)
from src.services.coaching_types.learning.tutor_call_service import queue_review_again
from src.services.task_dispatch_service import TaskDispatchService
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching_types.learning.lesson_world import EVENING, LessonWorld, verdict
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import evening, went
from tests.unit.domain.test_project_policy import SHIPPED
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

NAME = "call-2027-03-08-1800-0a1b2c3d.md"
PATH = f"projects/{SLUG}/calls/{NAME}"
SAID = ("Line marker one", "Line marker number two", "Line marker three is the longest one")
TASK = CallTask("Toy task one", SittingLine("plan-1", 1, "u1", 1, "u1:l1"))
FAILED = NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error="agent_failed", turn_started=True)
DONE = NotifyResult(delivered=True, agent_status=AgentStatus.SUCCESS, sent=True, turn_started=True)
OWN = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")
FIRST = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.PERFORMANCE, thinking_effort="high")
LINE = "The call of 2027-03-08 was not read to its end"


def piece(kind, quote="marker number two", **fields):
    return {"kind": kind, "quote": quote, "fields": {"skill": "speaking", **fields}}


VERDICT = piece("verdict", item="G01", verdict="right")
SAMPLE = piece("sample", help="alone")


class Runs:
    """The notification service: each run plays `play(turn)` with the tools a review gets, then answers `results` in turn."""

    def __init__(self, world, play, results):
        self.world, self.play, self.results, self.given = world, play, list(results), []

    async def notify(self, **given):
        self.given.append(given)
        file = given.get("run_file")
        context = {TURN_ID_CONTEXT_KEY: given["turn_id"], RECORD_DAY_KEY: given["record_day"]}
        turn = await self.world.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
            **context, **({RUN_FILE_KEY: file.to_context()} if file is not None else {})})
        await self.play(turn, len(self.given))
        return self.results.pop(0)


class Queue:
    """The task queue: what was enqueued, or down."""

    def __init__(self):
        self.tasks, self.down = [], False

    async def enqueue_worker_task(self, task_type, payload, delay_seconds=0, deadline_seconds=None, dedup_key=None):
        if self.down:
            raise RuntimeError("queue down")
        self.tasks.append((task_type, payload, delay_seconds, dedup_key))
        return dedup_key


async def _nothing(turn, run):
    return None


async def _world(kit_db, play=_nothing, results=(), said=SAID, queued=True, chat=None):
    """`chat`: the call is of a lesson held in the chat before it, with these answers, and opened with its sheet; without it
    the kept file is one from before there were sheets, with the task of a line."""
    world = await LessonWorld(kit_db).begin()
    text = render_call_text_file("Toy call", EVENING, 60, "", [CallTextEntry(line, "Partner marker") for line in said])
    kept = with_must_say(with_task(text, TASK), ()) if chat is None else with_sheet(text, await evening(world, *chat))
    store = InMemoryWorkspaceStore()
    store.seed(USER, PATH, kept, origin="tutor_call")
    profile = SimpleNamespace(user_id=USER, is_active=True, account_id="acc-9", config=SimpleNamespace(timezone="UTC"))

    async def get_user(user_id):
        return profile

    async def get_project(user_id, slug):
        return SimpleNamespace(slug=slug, archived=None, template="learning", execution=OWN)

    async def ready(user_id):
        return None

    async def cutoff(user_id, slug):
        return 4

    runs = Runs(world, play, results)
    record = TutorCallRecord(world.store.evidence_since, world.kernel.write, clock=world.clock)
    queue = Queue()
    task = TutorCallReviewTask(users=SimpleNamespace(get_user=get_user), projects=SimpleNamespace(get_project=get_project),
                               workspace=store, notification_service=runs, ensure_agents=ready, course_cutoff=cutoff,
                               call_record=record, policy_of=SHIPPED.policy,
                               again=partial(queue_review_again, TaskDispatchService(queue), 1800) if queued else None)

    async def deliver(retry=0):
        """The newest task of the call: the one its send queued, or the last try queued since."""
        payload = queue.tasks[-1][1] if queue.tasks else {"user_id": USER, "slug": SLUG, "path": PATH}
        return await task(dict(payload), {"X-Cloudtasks-Taskname": "toy-task", "X-Cloudtasks-Taskretrycount": str(retry)})

    return SimpleNamespace(course=world, runs=runs, deliver=deliver, task=task, record=record, queue=queue)


LATER = ({"status": "again_later"}, 200)


def kinds(w):
    return [e["evidence_kind"].split(":")[1] for e in w.course.evidence()]


async def test_a_failed_review_is_tried_again_minutes_later_and_the_one_that_ends_leaves_no_mark(kit_db):
    w = await _world(kit_db, results=[FAILED, DONE])
    assert await w.deliver() == LATER and kinds(w) == []
    assert w.queue.tasks == [("tutor_call_review", {"user_id": USER, "slug": SLUG, "path": PATH, "attempt": 2}, 120,
                              f"{USER}:{PATH}:2")]
    assert await w.deliver() == ({"status": "reviewed"}, 200) and len(w.queue.tasks) == 1
    assert len(w.runs.given) == 2 and kinds(w) == [] and LINE not in (await w.course.turn()).note


async def test_the_next_reading_writes_what_is_missing_and_no_judgement_a_second_time(kit_db):
    """The second model run words and judges the same moments otherwise; one thing it says is new."""
    first = [VERDICT, SAMPLE, piece("can_do_attempt", can_do="CD001", prompt="p1", help="alone"),
             piece("check_task", task="toy-check", score=2, max=3)]
    second = [piece("verdict", "Line marker number two", item="G01", verdict="wrong"),
              piece("sample", "number two", help="with_help"),
              piece("can_do_attempt", "Line marker three", can_do="CD001", prompt="p1", help="with_help"),
              piece("check_task", "Line marker three", task="toy-check", score=1, max=3),
              piece("verdict", "Line marker one", item="G01", verdict="right")]     # the form used again elsewhere
    answers = []

    async def play(turn, run):
        answers.append(await turn.lesson("record", evidence=first if run == 1 else second))

    w = await _world(kit_db, play, [FAILED, DONE])
    await w.deliver()
    before = w.course.evidence()
    assert len(before) == 5                                             # the four and the call's own result
    await w.deliver()
    after = w.course.evidence()
    assert after[:5] == before and [(e["evidence_kind"], e["answer_text"]) for e in after[5:]] == [
        ("learning:verdict", "Line marker one")]
    assert not answers[1].failed and "4 pieces of it are on record already" in answers[1].result_str
    first_header, header = (given["turn_event"].header for given in w.runs.given)
    assert "was started before" in header and "5 pieces of evidence" in header and "started before" not in first_header


async def test_a_reading_with_nothing_new_still_brings_in_the_call_the_first_one_did_not(kit_db):
    async def play(turn, run):
        done = await turn.lesson("record" if run == 1 else "close", evidence=[VERDICT, SAMPLE],
                                 **({"line_ran": "yes"} if run == 2 else {}))
        assert not done.failed, done.result_str

    w = await _world(kit_db, play, [FAILED, DONE], chat=("G02", "G03"))
    await w.deliver()
    assert went(w.course) == [("partial", "owed")] and w.course.next_line() == "u1:l1"
    await w.deliver()
    [lesson] = w.course.lessons()
    assert lesson["record"]["items"] == ["G01", "G02", "G03"] and went(w.course) == [("done", "in")]
    assert kinds(w)[2:] == ["verdict", "sample", "call_result", "call_task"] and w.course.next_line() == "u1:l2"


async def test_the_last_failure_marks_the_call_and_the_coach_reads_one_line_of_it(kit_db):
    async def play(turn, run):
        await turn.lesson("record", evidence=[VERDICT])

    w = await _world(kit_db, play, [FAILED] * MAX_REVIEW_TRIES)
    assert [await w.deliver() for _ in range(MAX_REVIEW_TRIES)] == [LATER, LATER, ({"status": "unread"}, 200)]
    *first, (_, late, wait, _) = w.queue.tasks
    assert [task[2] for task in first] == list(RETRY_DELAYS_S) and 14 * 60 <= sum(RETRY_DELAYS_S) <= 16 * 60
    assert late["attempt"] == MAX_REVIEW_TRIES + 1 and 3600 <= wait <= 15 * 3600        # by itself, at a waking hour
    assert kinds(w) == ["verdict", "call_unread"]
    mark = w.course.evidence()[-1]
    assert (mark["source"]["file"], mark["answer_text"], mark["on"], mark["actor"]) == (PATH, SAID[2], "2027-03-08", "code")
    note = (await w.course.turn()).note
    assert note.count(LINE) == 1 and f"workspace:{PATH}" in note
    assert "Unless you have told them already, say so once" in note and "when they want, you read it" in note and "the next call they send" in note
    w.course.night(14)
    assert LINE in (await w.course.turn()).note
    w.course.night()
    assert LINE not in (await w.course.turn()).note


async def _read_call(w, name="call-b"):
    """A call of the day the clock stands on, sent and read to its end."""
    day = w.course.today().isoformat()
    file = {"id": f"projects/toy/calls/{name}.md", "text": "Line marker b", "day": day}
    turn = await w.course.turn(learner=False, origin=TUTOR_CALL_RUN_ORIGIN, context={
        TURN_ID_CONTEXT_KEY: f"call:{name}", RECORD_DAY_KEY: day, RUN_FILE_KEY: file})
    await w.course.wrote(turn.lesson("record", evidence=[piece("sample", "marker b", help="alone")]))


async def test_a_later_days_call_read_before_the_older_one_failed_does_not_hide_its_line(kit_db):
    """A call waits in the learner's inbox and is sent after a later one."""
    w = await _world(kit_db, results=[FAILED] * MAX_REVIEW_TRIES)
    w.course.night()
    await _read_call(w)
    w.course.night()
    for _ in range(MAX_REVIEW_TRIES):
        await w.deliver()
    assert LINE in (await w.course.turn()).note
    await _read_call(w, "call-c")
    assert LINE not in (await w.course.turn()).note


async def test_the_line_goes_once_a_call_of_a_later_day_was_read(kit_db):
    w = await _world(kit_db, results=[NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error=TURN_CAP_ERROR,
                                                   turn_started=True)])
    assert await w.deliver() == ({"status": "unread"}, 200)            # a stalled turn is not tried again
    assert LINE in (await w.course.turn()).note
    w.course.night()
    await _read_call(w)
    assert LINE not in (await w.course.turn()).note


async def test_a_mark_that_could_not_be_written_is_written_by_a_later_delivery_of_the_last_try(kit_db):
    w = await _world(kit_db, results=[FAILED] * (MAX_REVIEW_TRIES - 1 + MAX_TRY_DELIVERIES))
    for _ in range(MAX_REVIEW_TRIES - 1):
        await w.deliver()
    write = w.record._write

    async def down(run, args):
        raise RuntimeError("down")

    w.record._write = down
    for retry in range(MAX_TRY_DELIVERIES):
        with pytest.raises(RuntimeError):
            await w.deliver(retry)
    w.record._write, runs = write, len(w.runs.given)
    for retry in (MAX_TRY_DELIVERIES, MAX_TRY_DELIVERIES + 1):          # the same mark once more writes nothing
        assert await w.deliver(retry) == ({"status": "unread"}, 200)
    assert len(w.runs.given) == runs and kinds(w) == ["call_unread"]


@pytest.mark.parametrize("queued", [True, False], ids=["the-queue-is-down", "no-queue"])
async def test_a_next_try_that_could_not_be_queued_is_the_queues_own_retry_and_ends_in_the_mark(kit_db, queued):
    w = await _world(kit_db, results=[FAILED] * MAX_TRY_DELIVERIES, queued=queued)
    w.queue.down = True
    answers = [await w.deliver(retry) for retry in range(MAX_TRY_DELIVERIES + 1)]
    assert [status for _, status in answers] == [503] * MAX_TRY_DELIVERIES + [200]
    assert len(w.runs.given) == MAX_TRY_DELIVERIES and kinds(w) == ["call_unread"]


async def test_a_try_whose_deliveries_all_broke_off_hands_over_to_the_next_one_and_runs_nothing(kit_db):
    """A store that is down for seconds uses up the queue's own retries; the call is not given up for that."""
    w = await _world(kit_db, results=[DONE])
    assert await w.deliver(MAX_TRY_DELIVERIES) == LATER and w.runs.given == [] and kinds(w) == []
    assert await w.deliver() == ({"status": "reviewed"}, 200) and len(w.runs.given) == 1


async def test_a_store_that_is_down_for_longer_than_the_queues_own_retries_loses_no_call(kit_db):
    w = await _world(kit_db, results=[DONE])
    reads, up = w.task._projects, False

    async def get_project(user_id, slug):
        if not up:
            raise RuntimeError("store down")
        return await reads.get_project(user_id, slug)

    w.task._projects = SimpleNamespace(get_project=get_project)
    for retry in range(MAX_TRY_DELIVERIES):
        with pytest.raises(RuntimeError, match="store down"):
            await w.deliver(retry)
    assert w.queue.tasks == [] and await w.deliver(MAX_TRY_DELIVERIES) == LATER
    up = True
    assert await w.deliver() == ({"status": "reviewed"}, 200) and len(w.runs.given) == 1
    up, w.queue.tasks[-1][1]["attempt"] = False, MAX_REVIEW_TRIES       # the last try has no next one
    with pytest.raises(RuntimeError, match="store down"):
        await w.deliver(MAX_TRY_DELIVERIES)


async def test_a_next_try_that_landed_and_answered_an_error_runs_alone(kit_db):
    """Else the queue's own retry of the failed try would read the call beside it."""
    w = await _world(kit_db, results=[FAILED])
    enqueue, asked = w.queue.enqueue_worker_task, []

    async def landed(task_type, payload, **kwargs):
        asked.append(kwargs["dedup_key"])
        if len(asked) == 1:
            await enqueue(task_type, payload, **kwargs)
            raise RuntimeError("answer lost")
        return None                                                     # refused by its name, as the queue does

    w.queue.enqueue_worker_task = landed
    assert await w.deliver() == LATER and len(w.queue.tasks) == 1 and asked == [f"{USER}:{PATH}:2"] * 2


# ----------------------------------------------------------------------------- what went on meanwhile


async def _close(turn, run):
    if run > 1:
        await turn.lesson("close", line_ran="yes", next_line="u1:l2", evidence=[
            piece("verdict", item=item, verdict="right") for item in ("G01", "G02", "G03")])


async def _course_at(w):
    """Everything the chat left since: the lessons but the one the call is of, and the line that comes next."""
    return w.course.lessons()[1:], w.course.next_line()


async def test_a_late_review_leaves_a_lesson_taught_and_the_course_moved_on_meanwhile(kit_db):
    """The chat takes the next line while the review waits: the call's lesson gets its call, the course is not set back."""
    w = await _world(kit_db, _close, [FAILED, DONE], chat=())
    await w.deliver()
    chat = await w.course.turn()
    answers = [verdict("G04"), verdict("G05")]
    await w.course.wrote(chat.lesson("open", line="u1:l2", evidence=answers))
    await w.course.wrote(chat.lesson("close", line_ran="yes", next_line="u1:l3"))
    before = await _course_at(w)
    assert before[1] == "u1:l3" and len(before[0]) == 1
    await w.deliver()
    assert await _course_at(w) == before
    call = w.course.lessons()[0]
    assert (call["line"]["line"], call["performed_on"]) == ("u1:l1", "2027-03-08")
    assert went(w.course) == [("done", "in"), ("partial", "owed")]


async def test_a_late_review_leaves_a_lesson_open_in_the_chat_open(kit_db):
    w = await _world(kit_db, _close, [FAILED, DONE], chat=())
    await w.deliver()
    await w.course.wrote((await w.course.turn()).lesson("open", evidence=[verdict("G01")]))
    before = w.course.lessons()[1]
    await w.deliver()
    assert went(w.course) == [("done", "in"), (None, "owed")] and w.course.lessons()[1] == before
    assert w.course.evidence()[-1]["on"] == "2027-03-08"


async def test_a_review_after_the_days_end_belongs_to_the_day_of_the_call(kit_db):
    w = await _world(kit_db, _close, [FAILED, DONE], chat=())
    await w.deliver()
    w.course.clock.now += timedelta(hours=13)                           # the next morning, a lesson of that day open
    await w.course.wrote((await w.course.turn()).lesson("open", line="u1:l2", evidence=[verdict("G04")]))
    await w.deliver()
    found = {lesson["line"]["line"]: (lesson["performed_on"], lesson["outcome"] is None) for lesson in w.course.lessons()}
    assert found == {"u1:l1": ("2027-03-08", False), "u1:l2": ("2027-03-09", True)}
    assert went(w.course) == [("done", "in"), (None, "owed")] and {e["on"] for e in w.course.evidence()[-4:]} == {"2027-03-08"}


async def test_a_unit_planned_anew_meanwhile_keeps_its_place(kit_db):
    w = await _world(kit_db, _close, [FAILED, DONE], chat=())
    await w.deliver()
    await w.course.plan(({"items": ["G04"]}, {"items": ["G05"]}))
    await w.deliver()
    [call] = w.course.lessons()
    assert call["line"]["version"] == 1 and w.course.next_line() == "u1:l1" and went(w.course) == [("done", "in")]


@pytest.mark.parametrize("result", [
    NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, error="cut", sent=True, turn_started=True),
    NotifyResult(delivered=False, agent_status=AgentStatus.SUCCESS, error="channel", turn_started=True)],
    ids=["reached-the-channel", "answer-not-posted"])
async def test_a_review_that_came_to_its_end_is_not_run_again_over_its_post(kit_db, result):
    w = await _world(kit_db, results=[result])
    assert await w.deliver() == ({"status": "reviewed"}, 200) and kinds(w) == []


async def test_a_call_in_which_the_learner_said_nothing_is_not_marked(kit_db):
    w = await _world(kit_db, results=[FAILED] * MAX_REVIEW_TRIES, said=("", ""))
    assert [await w.deliver() for _ in range(MAX_REVIEW_TRIES)][-1] == ({"status": "unread"}, 200) and kinds(w) == []


HELD = HeldPiece("learning:verdict", {"item": "G01", "skill": "speaking", "verdict": "right"}, "marker number two")


@pytest.mark.parametrize("item, held", [
    (piece("learning:verdict", "Number, TWO", item="g01"), True),
    (piece("learning:verdict", item="G02"), False),
    (piece("learning:verdict", item="G01", skill="writing"), False),
    (piece("learning:verdict", "marker one", item="G01"), False),
    (piece("learning:call_result"), False),
    ("no object", False), ({"kind": "learning:verdict"}, False)])
def test_what_counts_as_the_same_piece(item, held):
    assert already_held(item, (HELD,), "\n".join(SAID)) is held


def test_what_a_run_was_given_is_read_back_and_a_broken_piece_is_left_out():
    assert held_pieces([HELD.to_record(), {"kind": 1}, "x"]) == (HELD,) and held_pieces(None) == ()


async def test_the_first_try_alone_runs_on_the_setting_the_shipped_type_names(kit_db):
    w = await _world(kit_db, results=[FAILED] * MAX_REVIEW_TRIES + [DONE])
    for _ in range(MAX_REVIEW_TRIES + 1):                           # the first tries, then a late one
        await w.deliver()
    assert [given.get("run_execution") for given in w.runs.given] == [FIRST] + [None] * MAX_REVIEW_TRIES
    assert all(given["turn_event"].outside for given in w.runs.given)       # the call's own words, on every try


async def test_a_redelivery_of_the_first_try_runs_on_the_projects_setting(kit_db):
    w = await _world(kit_db, results=[DONE])
    await w.deliver(retry=1)
    [given] = w.runs.given
    assert "run_execution" not in given
