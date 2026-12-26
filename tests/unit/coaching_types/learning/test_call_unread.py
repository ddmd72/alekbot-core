"""A course's call nobody has read yet (COACHING_PLATFORM_RFC §5.6.2): the bot's own late tries, the learner's second send,
and what every run that speaks to the learner is told meanwhile (`call_tries.py`, `call_unread.py`, `TutorCallReviewTask`,
`TutorCallService`). The world is `test_call_review_again.py`'s, on the course's own clock. Every value is a marker."""
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.call_evidence import read_late
from src.domain.coaching_types.learning.call_tries import LAST_TRY, MAX_REVIEW_TRIES, late_tries, next_try_in, tried_until
from src.domain.coaching_types.learning.kept_call import line_from, line_words
from src.domain.notify_result import TURN_CAP_ERROR, NotifyResult
from src.domain.owner_inbox import SendOutcome
from src.domain.external_task_entry import REMINDER_RUN_ORIGIN
from src.services.coaching_types.learning.tutor_call_record import TutorCallRecord, call_mark
from src.services.coaching_types.learning.tutor_call_service import ONE_PRESS_S
from tests.support.coaching_store_kit import SLUG, USER
from tests.support.lesson_call_world import USER as INBOX_USER
from tests.support.lesson_call_world import LessonCallWorld
from tests.unit.coaching.write_world import DAY
from tests.unit.coaching_types.learning.day_course import DayCourse
from tests.unit.coaching_types.learning.test_call_counts_for_its_sheet import went
from tests.unit.coaching_types.learning.test_call_review_again import (DONE, FAILED, LINE, PATH, SAID, SAMPLE, TASK, VERDICT,
                                                                       _read_call,                                                                     _world)
from tests.unit.coaching_types.learning.test_tutor_call_service import (CALL_TEXT, KEPT, NAME, OPENING, _review_tasks,
                                                                        sending_world)

READ_LATER = ({"status": "unread"}, 200)
AT_NOON = datetime(2027, 3, 8, 12, 30, tzinfo=timezone.utc)
SAY = "say so once"
BESIDE = "its call of 2027-03-08 is not read, so not judged yet"


# ----------------------------------------------------------------------------- when


@pytest.mark.parametrize("now, zone, hours", [
    (AT_NOON, "UTC", ["08 18", "09 08", "09 13"]),
    (AT_NOON.replace(hour=23), "UTC", ["09 08", "09 13", "09 18"]),
    (AT_NOON.replace(hour=5), "America/New_York", ["08 08", "08 13", "08 18"]),
    (AT_NOON.replace(hour=22), "Asia/Tokyo", ["09 13", "09 18", "10 08"]),
], ids=["noon", "night", "early-elsewhere", "less-than-an-hour-before"])
def test_the_late_tries_fall_in_the_learners_day_an_hour_away_or_more(now, zone, hours):
    assert [t.strftime("%d %H") for t in late_tries(now, zone, 3)] == hours


def test_the_wait_is_to_the_next_of_them_and_the_last_day_counts_the_tries_left():
    assert next_try_in(1, AT_NOON, "UTC") == 120 and next_try_in(MAX_REVIEW_TRIES, AT_NOON, "UTC") == 5.5 * 3600
    assert next_try_in(MAX_REVIEW_TRIES, AT_NOON, None) == 24 * 3600
    assert tried_until(MAX_REVIEW_TRIES, AT_NOON, "UTC") == date(2027, 3, 9)
    assert tried_until(LAST_TRY - 1, AT_NOON, "UTC") == date(2027, 3, 8)


def test_the_night_the_clocks_change_moves_no_late_try():
    before = datetime(2027, 3, 27, 20, 0, tzinfo=timezone.utc)
    assert next_try_in(MAX_REVIEW_TRIES, before, "Europe/Berlin") == 10 * 3600         # 08:00 is 06:00 UTC by then


def test_a_plan_line_is_kept_in_words_and_read_back_and_other_words_are_no_line():
    line = SittingLine("plan-2", 3, "u1", 2, "u1:l4")
    assert line_from(line_words(line)) == line and line_from("") is None and line_from("toy words") is None


# ----------------------------------------------------------------------------- the bot tries again by itself


async def _unread(kit_db, *later, play=None, chat=None):
    """The course after the first three tries failed; `later`: how the later runs end."""
    w = await _world(kit_db, *([play] if play else []), results=[FAILED] * MAX_REVIEW_TRIES + list(later), chat=chat)
    w.task._clock = w.course.clock
    for _ in range(MAX_REVIEW_TRIES):
        answer = await w.deliver()
    assert answer == READ_LATER
    return w


def _marks(w):
    return [e["fields"] for e in w.course.evidence() if e["evidence_kind"] == "learning:call_unread"]


async def test_a_late_try_that_comes_through_answers_as_late_and_the_records_are_of_the_calls_day(kit_db):
    async def play(turn, run):
        if run > MAX_REVIEW_TRIES:
            await turn.lesson("close", evidence=[VERDICT, SAMPLE], line_ran="yes")

    w = await _unread(kit_db, DONE, play=play, chat=("G02", "G03"))
    assert [task[1]["attempt"] for task in w.queue.tasks] == [2, 3, 4]
    [mark] = _marks(w)
    assert str(mark["until"]) == "2027-03-09" and "outcome" not in mark and "u1:l1" in mark["line"]
    note = (await w.course.turn()).note
    assert LINE in note and SAY in note and "tried again by itself, until 2027-03-09" in note
    w.course.night()
    assert await w.deliver() == ({"status": "reviewed"}, 200)
    header = w.runs.given[-1]["turn_event"].header
    assert "comes late" in header and "2027-03-08" in header and "in a few words that it is late" in header
    assert {e["on"] for e in w.course.evidence()} == {"2027-03-08"}
    [lesson] = w.course.lessons()
    assert str(lesson["performed_on"]) == "2027-03-08" and went(w.course) == [("done", "in")]
    assert _marks(w)[-1] == {"outcome": "read"} and len(w.queue.tasks) == 3
    note = (await w.course.turn()).note
    assert LINE not in note and "Not read" not in note and BESIDE not in note
    assert await w.deliver() == ({"status": "read_already"}, 200) and len(w.runs.given) == 4      # a delivery too many


async def test_the_late_tries_end_and_the_call_is_then_said_to_be_tried_no_more(kit_db):
    w = await _unread(kit_db, *[FAILED] * 3)
    for hour in (8, 13, 18):
        w.course.clock.now = datetime(2027, 3, 9, hour, tzinfo=timezone.utc)
        assert await w.deliver() == READ_LATER
    assert [task[1]["attempt"] for task in w.queue.tasks] == [2, 3, 4, 5, 6] and len(w.runs.given) == LAST_TRY
    assert _marks(w)[-1]["outcome"] == "given_up"
    note = (await w.course.turn()).note
    assert LINE in note and "not tried again by itself" in note and "in part" in note and "broke off half" not in note


async def test_a_turn_that_costs_too_much_goes_straight_to_the_late_tries(kit_db):
    w = await _world(kit_db, results=[NotifyResult(delivered=False, agent_status=FAILED.agent_status, error=TURN_CAP_ERROR,
                                                   turn_started=True)])
    w.task._clock = w.course.clock
    assert await w.deliver() == READ_LATER
    assert [task[1]["attempt"] for task in w.queue.tasks] == [4]


async def test_with_no_queue_the_call_is_given_up_and_nothing_is_promised(kit_db):
    w = await _unread(kit_db, FAILED)
    w.queue.down = True
    assert await w.deliver() == READ_LATER
    assert _marks(w)[-1]["outcome"] == "given_up"


async def test_the_run_that_reads_a_call_cannot_write_its_mark_itself(kit_db):
    """A model that called its call read and then failed would end the tries."""
    said = []

    async def play(turn, run):
        said.append(await turn.coaching("sitting", {"op": "observe", "kind": "learning:call_unread", "quote": "Line marker one",
                                                    "fields": {"outcome": "read"}, "why": "toy"}))

    w = await _world(kit_db, play, [FAILED])
    await w.deliver()
    assert said[0].failed and "learning:call_unread is written by code" in said[0].result_str and _marks(w) == []


# ----------------------------------------------------------------------------- the learner sends it again


async def test_a_try_of_a_second_send_that_fails_starts_no_second_row_of_late_tries(kit_db):
    w = await _unread(kit_db, FAILED, DONE)
    again = {"user_id": USER, "slug": SLUG, "path": PATH, "attempt": MAX_REVIEW_TRIES}
    before = len(w.queue.tasks)
    assert await w.task(dict(again), {}) == READ_LATER
    assert len(w.queue.tasks) == before and len(_marks(w)) == 1
    w.course.night()
    assert await w.deliver() == ({"status": "reviewed"}, 200)
    assert await w.task(dict(again), {}) == ({"status": "read_already"}, 200)


async def test_a_second_send_of_a_call_given_up_gets_its_late_tries_anew(kit_db):
    w = await _unread(kit_db, *[FAILED] * 4)
    for hour in (8, 13, 18):
        w.course.clock.now = datetime(2027, 3, 9, hour, tzinfo=timezone.utc)
        await w.deliver()
    w.course.clock.now += timedelta(minutes=5)
    await w.task({"user_id": USER, "slug": SLUG, "path": PATH, "attempt": MAX_REVIEW_TRIES}, {})
    assert w.queue.tasks[-1][1]["attempt"] == MAX_REVIEW_TRIES + 1 and str(_marks(w)[-1]["until"]) == "2027-03-10"


def _marked(outcome="", mark=True):
    async def of(user_id, slug, path):
        assert (user_id, slug, path) == ("u1", "vokabeln", KEPT)
        return SimpleNamespace(is_read=outcome == "read") if mark else None
    return of


async def _sent_twice(marked):
    w = sending_world()
    w.service._marked = marked
    await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Toy call", opening=OPENING)
    out = await w.service.send_call("u1", "a1", CALL_TEXT, NAME, "Toy call", opening=OPENING)
    return w, out


async def test_an_unread_call_sent_again_gets_a_try_at_once_and_is_posted_no_second_time():
    w, out = await _sent_twice(_marked())
    assert out.saved and len(w.notes.files) == 1
    first, again = _review_tasks(w)
    assert "attempt" not in first[2] and again[2]["attempt"] == MAX_REVIEW_TRIES and again[2]["path"] == KEPT
    assert await w.service.send_call_again("u1", NAME, OPENING) and len(_review_tasks(w)) == 2      # the same press
    later = w.service._now() + timedelta(seconds=ONE_PRESS_S)
    w.service._now = lambda: later
    assert await w.service.send_call_again("u1", NAME, OPENING) and len(_review_tasks(w)) == 3


@pytest.mark.parametrize("marked", [_marked("read"), _marked(mark=False)], ids=["read", "still-being-read"])
async def test_a_call_that_was_read_or_is_being_read_stays_as_it_is(marked):
    w, out = await _sent_twice(marked)
    assert out.saved and len(_review_tasks(w)) == 1


async def test_a_new_try_that_cannot_be_started_is_not_answered_saved():
    async def down(*args):
        raise RuntimeError("store down")
    _, out = await _sent_twice(down)
    assert (out.saved, out.reason) == (False, "failed")


# ----------------------------------------------------------------------------- tries that meet


async def test_two_presses_while_a_try_reads_the_call_start_no_second_reading(kit_db):
    """The presses lie more than `ONE_PRESS_S` apart, so each has a task of its own."""
    again, beside = {"user_id": USER, "slug": SLUG, "path": PATH, "attempt": MAX_REVIEW_TRIES}, []

    async def play(turn, run):
        if run > MAX_REVIEW_TRIES:
            beside.append(await w.task(dict(again), {}))
            await turn.lesson("record", evidence=[VERDICT])

    w = await _unread(kit_db, DONE, play=play)
    before = len(w.queue.tasks)
    assert await w.task(dict(again), {}) == ({"status": "reviewed"}, 200)
    assert beside == [({"status": "being_read"}, 200)] and len(w.runs.given) == 4 and len(w.queue.tasks) == before
    assert await w.task(dict(again), {}) == ({"status": "read_already"}, 200)


@pytest.mark.parametrize("ends", [DONE, FAILED], ids=["comes-through", "fails"])
async def test_a_late_try_that_meets_the_second_sends_run_leaves_its_place_to_the_next_one(kit_db, ends):
    beside = []

    async def play(turn, run):
        if run == MAX_REVIEW_TRIES + 1:
            beside.append(await w.deliver())

    w = await _unread(kit_db, ends, DONE, play=play)
    await w.task({"user_id": USER, "slug": SLUG, "path": PATH, "attempt": MAX_REVIEW_TRIES}, {})
    assert beside == [({"status": "being_read"}, 200)] and len(w.runs.given) == 4
    assert [task[1]["attempt"] for task in w.queue.tasks] == [2, 3, 4, 5]
    assert await w.deliver() == ({"status": "read_already" if ends is DONE else "reviewed"}, 200)


async def test_a_late_try_that_meets_a_run_and_cannot_hand_over_is_delivered_again(kit_db):
    beside = []

    async def play(turn, run):
        if run == MAX_REVIEW_TRIES + 1:
            w.queue.down = True
            beside.append(await w.deliver())
            w.queue.down = False

    w = await _unread(kit_db, DONE, play=play)
    await w.task({"user_id": USER, "slug": SLUG, "path": PATH, "attempt": MAX_REVIEW_TRIES}, {})
    assert beside == [({"error": "next try not queued"}, 503)]


async def test_a_run_that_raised_leaves_the_call_free_for_the_next_delivery(kit_db):
    async def play(turn, run):
        if run == 1:
            raise RuntimeError("toy fault")

    w = await _world(kit_db, play, [DONE])
    with pytest.raises(RuntimeError, match="toy fault"):
        await w.deliver()
    assert await w.deliver(1) == ({"status": "reviewed"}, 200)


async def test_a_call_read_by_the_delivery_after_a_mark_that_failed_is_not_read_again_by_the_late_try(kit_db):
    """The late try is queued before the mark is written, so the delivery that failed at the mark has left one."""
    w = await _world(kit_db, results=[FAILED] * MAX_REVIEW_TRIES + [DONE])
    w.task._clock = w.course.clock
    for _ in range(MAX_REVIEW_TRIES - 1):
        await w.deliver()
    payload, write = dict(w.queue.tasks[-1][1]), w.record._write

    async def down(run, args):
        raise RuntimeError("down")

    w.record._write = down
    with pytest.raises(RuntimeError):
        await w.task(dict(payload), {})
    w.record._write = write
    again = {"X-Cloudtasks-Taskname": "toy-task", "X-Cloudtasks-Taskretrycount": "1"}
    assert await w.task(dict(payload), again) == ({"status": "reviewed"}, 200)
    assert w.queue.tasks[-1][1]["attempt"] == MAX_REVIEW_TRIES + 1
    assert await w.deliver() == ({"status": "read_already"}, 200) and len(w.runs.given) == 4


# ----------------------------------------------------------------------------- what the coach is told meanwhile


async def _marked_course(kit_db, **mark):
    world = await DayCourse(kit_db).begin()
    record = TutorCallRecord(world.store.evidence_since, world.kernel.write, clock=world.clock)
    await record.mark(USER, SLUG, "UTC", PATH, "\n".join(SAID), DAY, TASK.line, **mark)
    return world


async def test_every_run_that_speaks_to_the_learner_knows_of_it_and_only_the_chat_tells_them(kit_db):
    world = await _marked_course(kit_db, until=DAY + timedelta(days=1))
    await world.agree("tuesday")
    chat = (await world.turn()).note
    reminder = (await world.turn(text="", learner=False, origin=REMINDER_RUN_ORIGIN)).note
    day = await world.day(DAY + timedelta(days=1))
    assert day.event is not None
    for note in (chat, reminder, day.note):
        assert LINE in note and "do not say, or plan, as if something was not said" in note
    assert SAY in chat and SAY not in reminder and SAY not in day.note
    assert BESIDE in chat


async def test_a_small_days_message_knows_of_it_too(kit_db):
    world = await _marked_course(kit_db)
    small = [run for run in [await world.day(DAY + timedelta(days=n)) for n in range(1, 9)]
             if run.event is not None and run.lines[0] != "row: practice"]
    assert small and all(LINE in run.note for run in small)


async def test_its_line_says_that_the_call_is_not_judged_yet_also_once_a_lesson_finished_that_line(kit_db):
    world = await _marked_course(kit_db)
    turn = await world.turn()
    await world.wrote(turn.lesson("open"))
    assert BESIDE in (await world.turn()).note
    await world.wrote(turn.lesson("close", line_ran="yes", next_line="u1:l2"))
    world.night()
    note = (await world.turn()).note
    assert BESIDE in note and "however that line stands in the plan" in note


async def test_an_older_mark_with_no_fields_reads_as_a_call_not_tried_again(kit_db):
    world = await DayCourse(kit_db).begin()
    record = TutorCallRecord(world.store.evidence_since, world.kernel.write, clock=world.clock)
    await record.mark(USER, SLUG, "UTC", PATH, "\n".join(SAID), DAY)
    note = (await world.turn()).note
    assert LINE in note and "not tried again by itself" in note and "held for" not in note and "None" not in note
    mark = await call_mark(world.store.evidence_since, USER, SLUG, PATH)
    assert (mark.file, mark.until, mark.is_read, mark.tried_on(DAY)) == (PATH, None, False, False)


async def test_once_a_later_call_was_read_the_learner_is_told_no_more_and_the_coach_still_knows(kit_db):
    w = await _unread(kit_db)
    w.course.night()
    await _read_call(w)
    note = (await w.course.turn()).note
    assert "Not read either, though a later call was: that of 2027-03-08 (held for u1:l1)" in note and SAY not in note


def test_the_late_reading_tells_the_learner_no_untruth():
    said = read_late((), DAY)
    assert "in a few words that it is late" in said and "Do not tell them that the call was read in part" in said


# ----------------------------------------------------------------------------- a press on an inbox item that was sent


@pytest.mark.parametrize("started, answer", [(True, SendOutcome.ALREADY_SENT), (False, SendOutcome.FAILED)],
                         ids=["started-or-not-due", "not-started"])
async def test_a_press_on_a_sent_item_asks_for_a_new_try_and_sends_nothing(started, answer):
    world, asked = LessonCallWorld(), []

    async def again(user_id, request):
        asked.append((user_id, request))
        return started

    world.type._again = again
    await world.ended("t1")
    assert await world.service.send_one(INBOX_USER, world.item_id("t1")) is SendOutcome.SENT and asked == []
    assert await world.service.send_one(INBOX_USER, world.item_id("t1")) is answer
    assert asked == [(INBOX_USER, world.files.sent[0])] and len(world.files.sent) == 1
