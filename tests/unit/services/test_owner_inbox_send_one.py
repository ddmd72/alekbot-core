"""The owner inbox's press-only types (`InboxInvariants.press_only`, `pending_keep`; decisions/lesson_calls_in_owner_inbox.md):
one press hands one item on (`OwnerInboxService.send_one`), nothing hands such an item on unasked (no clock, no retry,
no run, no Process now), and every open item is dropped a week after it happened. Its own file: the subject is the
press-only life, run over the lesson call's world (`tests/support/lesson_call_world.py`: the real service, store, queue
and type, the save scripted), not the scheduled runs of `test_owner_inbox_service.py`."""
from datetime import time, timedelta

import pytest

from src.domain.call_text_file import CallTextFileOutcome
from src.domain.owner_inbox import MAX_ATTEMPTS, OwnerInboxState, SendOutcome
from src.domain.owner_inbox_policy import InboxSchedule, InboxSettings
from tests.support.lesson_call_world import NOW, USER, Files, LessonCallWorld

LESSON = "lesson_call"
START = NOW - timedelta(minutes=10)          # the reported call's first turn


async def _kept(world: LessonCallWorld, *tickets: str) -> None:
    for i, ticket in enumerate(tickets):
        await world.ended(ticket, said=f"Satz {i}")


# ---------------------------------------------------------------------------------------------- never automatic

async def test_a_press_whose_hand_over_raised_records_no_failed_run_and_the_next_tick_hands_nothing():
    # Red first: on main a single send would be a run, its raised hand-over a failed run, and the next tick's retry a
    # run that hands every pending call of the week to the project unasked.
    world = LessonCallWorld()
    await _kept(world, "t1", "t2", "t3")
    for ticket in ("t1", "t2", "t3"):
        await world.service.prepare(world.item_id(ticket))
    world.files.save_raises = RuntimeError("slack down")

    assert await world.service.send_one(USER, world.item_id("t1")) is SendOutcome.FAILED
    schedule = await world.inbox.repo.schedule(USER, LESSON)
    world.files.save_raises = None
    report = await world.service.tick(NOW + timedelta(minutes=5))

    assert schedule.failed_runs == 0 and schedule.run_id is None
    assert report.runs == 0 and world.worker_tasks("owner_inbox_process") == []
    assert len(world.files.sent) == 1                                           # the one press, nothing more
    assert {(await world.item(t)).state for t in ("t1", "t2", "t3")} == {OwnerInboxState.PENDING}


async def test_the_tick_never_runs_a_press_only_type_even_when_a_level_puts_it_on_a_clock_or_a_run_failed():
    world = LessonCallWorld()
    await _kept(world, "t1")
    await world.service.prepare(world.item_id("t1"))
    world.settings.override = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(8, 30),))
    await world.inbox.repo.finish_run(USER, LESSON, "gone", NOW, ok=False)          # a failed run on record

    for minutes in (5, 60 * 24):
        report = await world.service.tick(NOW + timedelta(minutes=minutes))
        assert report.runs == 0

    assert world.worker_tasks("owner_inbox_process") == [] and world.files.sent == []
    assert (await world.inbox.repo.schedule(USER, LESSON)).due_at is None


async def test_a_run_and_process_now_refuse_a_press_only_type():
    world = LessonCallWorld()
    await _kept(world, "t1")
    await world.service.prepare(world.item_id("t1"))

    result = await world.service.run(USER, [LESSON])
    queued = await world.service.process_now(USER, LESSON)

    assert result.errors == (LESSON,) and result.handed == () and queued is False
    assert world.files.sent == [] and world.worker_tasks("owner_inbox_process") == []


# ---------------------------------------------------------------------------------------------- one press, one item

async def test_a_press_sends_that_item_alone_and_records_the_run_as_done():
    world = LessonCallWorld()
    await _kept(world, "t1", "t2")
    for ticket in ("t1", "t2"):
        await world.service.prepare(world.item_id(ticket))

    assert await world.service.send_one(USER, world.item_id("t2")) is SendOutcome.SENT

    assert world.sent_said() == ["Satz 1"]
    sent, waiting = await world.item("t2"), await world.item("t1")
    assert sent.state is OwnerInboxState.DONE and sent.purge_after == NOW + timedelta(days=1)
    assert waiting.state is OwnerInboxState.PENDING
    schedule = await world.inbox.repo.schedule(USER, LESSON)
    assert schedule.run_id is None and schedule.last_run_at == NOW and schedule.failed_runs == 0
    assert (schedule.last_result.handed, schedule.last_result.left) == (1, 0)


async def test_a_press_sends_a_call_still_being_prepared_without_waiting_for_its_title_and_the_prepare_then_does_nothing():
    world = LessonCallWorld()
    await _kept(world, "t1")
    assert (await world.item("t1")).state is OwnerInboxState.RECEIVED

    assert await world.service.send_one(USER, world.item_id("t1")) is SendOutcome.SENT
    after = await world.service.prepare(world.item_id("t1"))

    assert after.state is OwnerInboxState.DONE and world.files.titled == [] and len(world.files.sent) == 1


async def test_a_second_press_is_already_sent_and_sends_nothing_again():
    world = LessonCallWorld()
    await _kept(world, "t1")
    await world.service.send_one(USER, world.item_id("t1"))

    assert await world.service.send_one(USER, world.item_id("t1")) is SendOutcome.ALREADY_SENT
    assert len(world.files.sent) == 1


async def test_a_press_while_the_lock_is_held_is_busy_and_sends_nothing():
    world = LessonCallWorld()
    await _kept(world, "t1")
    assert await world.inbox.repo.take_run_lock(USER, LESSON, "other", NOW, NOW + timedelta(minutes=5))

    assert await world.service.send_one(USER, world.item_id("t1")) is SendOutcome.BUSY
    assert world.files.sent == [] and (await world.item("t1")).state is OwnerInboxState.RECEIVED


async def test_a_dead_sends_lock_frees_the_next_press_after_five_minutes():
    world = LessonCallWorld()
    await _kept(world, "t1")
    assert await world.inbox.repo.take_run_lock(USER, LESSON, "dead", NOW, NOW + timedelta(minutes=5))
    world.now = NOW + timedelta(minutes=5, seconds=1)

    assert await world.service.send_one(USER, world.item_id("t1")) is SendOutcome.SENT


@pytest.mark.parametrize("outcome, answer", [
    (CallTextFileOutcome(saved=False, reason="no_project"), SendOutcome.NO_PROJECT),
    (CallTextFileOutcome(saved=False, reason="failed"), SendOutcome.FAILED),
], ids=["no-project", "failed"])
async def test_a_press_that_did_not_get_through_answers_why_and_the_item_stays_new(outcome, answer):
    world = LessonCallWorld(files=Files(outcome))
    await _kept(world, "t1")

    assert await world.service.send_one(USER, world.item_id("t1")) is answer
    item = await world.item("t1")
    assert item.state is OwnerInboxState.PENDING and item.purge_after is None
    assert (await world.inbox.repo.schedule(USER, LESSON)).failed_runs == 0


async def test_a_press_by_a_locked_account_is_refused_and_sends_nothing():
    world = LessonCallWorld()
    await _kept(world, "t1")
    world.users.active = False

    assert await world.service.send_one(USER, world.item_id("t1")) is SendOutcome.LOCKED
    assert world.files.sent == []


async def test_a_press_on_an_unknown_item_another_users_or_another_types_is_not_found():
    world = LessonCallWorld()
    await _kept(world, "t1")

    assert await world.service.send_one(USER, "0" * 32) is SendOutcome.NOT_FOUND
    assert await world.service.send_one("u2", world.item_id("t1")) is SendOutcome.NOT_FOUND
    assert world.files.sent == []


async def test_a_press_on_an_expired_or_failed_item_is_not_found():
    world = LessonCallWorld()
    world.files.title_fails = True
    await _kept(world, "t-failed", "t-old")
    for _ in range(MAX_ATTEMPTS):
        await world.service.prepare(world.item_id("t-failed"))
    assert (await world.item("t-failed")).state is OwnerInboxState.FAILED
    await world.service.tick(START + timedelta(days=7))

    assert await world.service.send_one(USER, world.item_id("t-failed")) is SendOutcome.NOT_FOUND
    assert await world.service.send_one(USER, world.item_id("t-old")) is SendOutcome.NOT_FOUND
    assert world.files.sent == []


# ---------------------------------------------------------------------------------------------- kept a week

async def test_every_open_call_is_dropped_a_week_after_it_happened_and_a_sent_one_a_day_after_its_send():
    world = LessonCallWorld()
    world.files.title_fails = True
    await _kept(world, "t-received", "t-pending", "t-failed", "t-sent")
    world.files.title_fails = False
    await world.service.prepare(world.item_id("t-pending"))
    world.files.title_fails = True
    for _ in range(MAX_ATTEMPTS):
        await world.service.prepare(world.item_id("t-failed"))
    await world.service.send_one(USER, world.item_id("t-sent"))
    states = {t: (await world.item(t)).state for t in ("t-received", "t-pending", "t-failed", "t-sent")}
    assert states == {"t-received": OwnerInboxState.RECEIVED, "t-pending": OwnerInboxState.PENDING,
                      "t-failed": OwnerInboxState.FAILED, "t-sent": OwnerInboxState.DONE}

    early = await world.service.tick(START + timedelta(days=7) - timedelta(minutes=1))
    assert early.expired == 0 and early.purged == 1                              # the sent call, a day after its send
    week = START + timedelta(days=7)
    report = await world.service.tick(week)

    assert report.expired == 3
    for ticket in ("t-received", "t-pending", "t-failed"):
        gone = await world.item(ticket)
        assert gone.state is OwnerInboxState.EXPIRED and gone.purge_after == week + timedelta(days=1)
    assert await world.item("t-sent") is None


async def test_the_week_counts_from_the_call_not_from_when_it_was_received():
    world = LessonCallWorld()
    world.now = NOW + timedelta(days=2)                                         # the report landed two days late
    await world.ended("t1", start=START)

    await world.service.tick(START + timedelta(days=7))

    assert (await world.item("t1")).state is OwnerInboxState.EXPIRED
