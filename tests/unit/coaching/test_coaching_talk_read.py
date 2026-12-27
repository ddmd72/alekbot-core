"""A folded talk read once more after the cut (hook 10, `coaching_talk_read`; `domain/coaching/talk_read.py`,
`services/coaching/talk_*.py`), over `talk_world.py`. What must hold whatever fails: a turn is read once, none stays for ever,
the fold gets its answer, and a process that dies in the middle loses nothing. Every value is invented."""
import asyncio
import logging
from dataclasses import fields
from datetime import timedelta

import pytest

from src.domain.coaching.names import TALK_READ_FIELDS
from src.domain.coaching.talk_read import KEPT_FOR, RUNNING_FOR, TalkReadMark
from src.domain.project import ProjectArchive
from src.infrastructure.project_flags import talk_read_enabled
from src.services.coaching.talk_read_task import ANSWER_WAIT_S, CUT_LOOKS, CUT_WAIT_S, MAX_TRIES
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.talk_world import DAY, TalkWorld

BOTH = {"1 of 2": {"drills": [(2, "left")]}, "2 of 2": {"drills": [(3, "right")]}}


@pytest.fixture
async def world(kit_db):
    """Four messages; the practice is held from the second to the third."""
    made = TalkWorld(kit_db)
    await made.programme()
    await made.say("Toy one.", "Toy two.", "Toy three.", "Toy four.")
    await made.practice(2, 3)
    made.model.script = dict(BOTH)
    return made


async def test_the_talk_is_kept_past_the_cut_read_written_labelled_and_deleted(world):
    assert await world.fold() is True
    assert world.turns() == [1, 2, 3, 4] and world.model.calls == []
    answer, status = await world.deliver()
    assert status == 200 and (answer["read"], answer["written"]) == (4, 3)
    assert world.drills() == [(2, "left"), (3, "right")] and world.half.labelled == [2]     # labels see what was just stored
    [(talk, reading)] = world.half.asked
    assert [t.number for t in talk.turns] == [1, 2, 3, 4] and reading.numbers == {2, 3}
    assert [s.box for s in reading.sittings] == [toy.SESSION]
    assert world.turns() == [] and world.queue.waiting == []
    mark = await world.mark()
    assert (mark.state, mark.waiting, mark.read, mark.since) == ("done", (), (), None)


async def test_a_talk_with_no_sitting_of_the_types_is_not_kept_and_leaves_no_trace(kit_db):
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy one.", "Toy two.")
    await world.practice(1, 2, box=toy.CHECKIN)
    assert await world.fold() is False
    assert world.turns() == [] and world.queue.waiting == [] and await world.mark() is None


async def test_switched_off_nothing_is_kept_marked_or_queued(world):
    world.on = False
    assert await world.fold() is False
    assert world.turns() == [] and world.queue.waiting == [] and await world.mark() is None


async def test_switched_off_between_the_fold_and_the_reading_the_turns_go_unread(world):
    await world.fold()
    world.on = False
    assert await world.deliver() == ({"failed": 0}, 200)
    assert world.turns() == [] and world.model.calls == [] and (await world.mark()).waiting == ()


@pytest.mark.parametrize("value, on", [(None, True), ("", True), ("assessments", True), ("off", False), ("OFF", False), ("0", False)])
def test_the_switch(monkeypatch, value, on):
    monkeypatch.delenv("COACHING_TALK_READ", raising=False)
    if value is not None:
        monkeypatch.setenv("COACHING_TALK_READ", value)
    assert talk_read_enabled() is on


async def test_an_item_on_a_turn_outside_the_sitting_is_dropped(world, caplog):
    caplog.set_level(logging.INFO)
    world.model.script = {"1 of 2": {"drills": [(1, "left"), (2, "left"), (4, "right")]}}
    await world.fold()
    await world.deliver()
    assert world.drills() == [(2, "left")] and "2 item(s) rest on no turn read now" in caplog.text


# ----------------------------------------------------------------------------- the hook


async def test_a_queue_that_refuses_keeps_nothing_and_takes_its_numbers_back(world):
    world.queue.fail = True
    assert await world.fold() is False
    assert world.turns() == [] and (await world.mark()).waiting == ()


@pytest.mark.parametrize("queued", [False, True])
async def test_a_hook_cut_off_by_the_host_takes_its_numbers_back_and_stays_cancelled(world, monkeypatch, queued):
    enqueue, entered = world.queue.enqueue_worker_task, asyncio.Event()

    async def slow(*args, **kwargs):
        if queued:
            await enqueue(*args, **kwargs)
        entered.set()
        await asyncio.Event().wait()
    monkeypatch.setattr(world.queue, "enqueue_worker_task", slow)
    hook = asyncio.create_task(world.offer())
    await entered.wait()
    assert (await world.mark()).waiting == (1, 2, 3, 4)
    hook.cancel()
    with pytest.raises(asyncio.CancelledError):
        await hook
    assert (await world.mark()).waiting == ()
    await world.cut()
    await world.run_out()
    assert world.model.calls == []


async def test_a_hook_cut_off_while_its_mark_is_written_takes_back_what_was_written(world, monkeypatch):
    move, entered = world.store.move_talk_read, asyncio.Event()

    async def slow(*args):
        done = await move(*args)
        if not entered.is_set():
            entered.set()
            await asyncio.Event().wait()
        return done
    monkeypatch.setattr(world.store, "move_talk_read", slow)
    hook = asyncio.create_task(world.offer())
    await entered.wait()
    hook.cancel()
    with pytest.raises(asyncio.CancelledError):
        await hook
    assert (await world.mark()).waiting == () and world.queue.waiting == []


async def test_a_store_that_hangs_at_the_taking_back_does_not_hold_the_cancelled_hook(world, monkeypatch):
    monkeypatch.setattr("src.services.coaching.talk_read_queue._TAKE_BACK_S", 0.01)
    entered = asyncio.Event()

    async def hangs(*args, **kwargs):
        entered.set()
        await asyncio.Event().wait()
    monkeypatch.setattr(world.queue, "enqueue_worker_task", hangs)
    hook = asyncio.create_task(world.offer())
    await entered.wait()
    monkeypatch.setattr(world.store, "move_talk_read", hangs)
    hook.cancel()
    done, _ = await asyncio.wait({hook}, timeout=2)
    assert done == {hook} and hook.cancelled()


async def test_a_mark_that_cannot_be_written_keeps_nothing(world, monkeypatch):
    async def down(*args):
        raise RuntimeError("toy store down")
    monkeypatch.setattr(world.store, "move_talk_read", down)
    assert await world.fold() is False
    assert world.turns() == [] and world.queue.waiting == []


async def test_a_fold_that_died_before_its_cut_asks_again_and_there_is_one_task_and_one_reading(world):
    assert (await world.offer())[0] is True
    assert await world.fold() is True
    assert len(world.queue.waiting) == 1 and (await world.mark()).waiting == (1, 2, 3, 4)
    await world.run_out()
    assert len(world.model.calls) == 2 and world.turns() == []


# ----------------------------------------------------------------------------- the cut


async def test_a_task_that_comes_before_the_cut_looks_again_and_then_reads(world):
    await world.offer()
    assert (await world.deliver())[0] == {"waits": "the fold is not cut"}
    assert [t["delay"] for t in world.queue.waiting] == [CUT_WAIT_S] and world.model.calls == []
    await world.cut()
    await world.deliver()
    assert len(world.model.calls) == 2 and world.turns() == []


async def test_a_cut_that_never_comes_ends_the_looks_and_the_next_delivery_of_the_fold_is_read(world):
    await world.offer()
    assert await world.run_out() == CUT_LOOKS
    assert world.turns() == [1, 2, 3, 4] and world.model.calls == []
    assert await world.fold() is True               # the queue still holds the first task's name: this is another
    await world.run_out()
    assert len(world.model.calls) == 2 and world.turns() == []


# ----------------------------------------------------------------------------- a turn is read once


async def test_a_turn_the_session_keeps_is_read_at_the_first_fold_and_never_again(world):
    await world.fold(keep=[3, 4])
    await world.run_out()
    assert world.turns() == [3, 4] and (await world.mark()).read == (3, 4)
    [(_, first)] = world.half.asked
    assert first.numbers == {2, 3}
    assert await world.fold() is False              # nothing in it is unread: the host deletes them
    assert world.turns() == [] and len(world.model.calls) == 2
    await world.keeper.sweep(USER, await world.projects.get_project(USER, SLUG))
    assert (await world.mark()).read == ()


async def test_a_kept_turn_stands_beside_the_next_reading_and_leaves_with_it(world):
    await world.fold(keep=[3, 4])
    await world.run_out()
    [five] = await world.say("Toy five.", minute=20)
    await world.practice(five, five, seq=2)
    world.model.script = {"1 of 2": {"drills": [(3, "left"), (five, "left")]}}
    assert await world.fold() is True
    await world.run_out()
    talk, reading = world.half.asked[-1]
    assert reading.numbers == {five} and {3, 4} <= {t.number for t in talk.turns}
    assert world.drills() == [(2, "left"), (3, "right"), (five, "left")] and world.turns() == []


async def test_a_kept_turn_whose_reading_is_late_is_not_deleted_by_the_fold_it_leaves_by(world):
    await world.fold(keep=[3, 4])
    assert await world.fold() is True               # no new sitting, but 3 waits still
    assert world.turns() == [1, 2, 3, 4]
    await world.run_out()
    assert world.drills() == [(2, "left"), (3, "right")] and len(world.model.calls) == 2 and world.turns() == []


async def test_a_kept_turn_around_the_sitting_is_there_when_its_late_reading_comes(world):
    await world.fold(keep=[4])
    assert await world.fold() is True               # 4 is of no sitting, and the reading that took it has not come
    await world.run_out()
    [(talk, _)] = world.half.asked
    assert [t.number for t in talk.turns if t.id] == [1, 2, 3, 4] and world.turns() == []


async def test_a_sitting_cut_in_two_by_a_fold_is_read_in_both_parts(kit_db):
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy one.", "Toy two.")
    await world.practice(1, None)
    assert await world.fold() is True
    await world.say("Toy three.", "Toy four.", minute=30)
    await world.practice(1, 3)
    assert await world.fold() is True
    world.model.script = {"1 of 2": {"drills": [(1, "left"), (3, "left"), (4, "left")]}}
    await world.run_out()
    assert set().union(*(reading.numbers for _, reading in world.half.asked)) == {1, 2, 3}
    assert world.drills() == [(1, "left"), (3, "left")] and world.turns() == []


async def test_the_middle_of_a_meeting_two_folds_cut_is_read_though_the_meeting_is_over_by_then(kit_db):
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy one.", "Toy two.")
    await world.practice(1, None)
    await world.fold()
    await world.run_out()
    await world.say("Toy three.", "Toy four.", minute=30)
    await world.fold()                              # the middle; its task comes late
    middle = world.queue.waiting.pop(0)["payload"]
    await world.say("Toy five.", minute=60)
    await world.practice(1, 5, messages=5)
    await world.deliver(middle)
    assert [r.numbers for _, r in world.half.asked] == [{1, 2}, {3, 4}]


@pytest.mark.parametrize("messages", [None, 2])
async def test_the_chat_after_a_meeting_is_not_the_meetings(kit_db, messages):
    """A meeting at noon, folded and read; then chat, then a meeting in the evening: the archive brings the noon back without ids."""
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy one.", "Toy two.")
    await world.practice(1, 2, messages=messages)
    await world.fold()
    await world.run_out()
    await world.say("Toy chat.", "Toy evening.", minute=60)
    await world.practice(4, 4, seq=2)
    await world.fold()
    await world.run_out()
    talk, reading = world.half.asked[-1]
    assert reading.numbers == {4} and [s.seq for s in reading.sittings] == [2] and [t.number for t in talk.turns] == [1, 2, 3, 4]


async def test_a_talk_folded_while_another_is_read_waits_for_its_own_task(world):
    await world.fold()

    async def another():
        world.model.during = None
        [five] = await world.say("Toy five.", minute=40)
        await world.practice(five, five, seq=2)
        await world.fold()
        assert (await world.deliver())[0] == {"waits": "a reading is under way"}
    world.model.during = another
    await world.deliver()
    assert (await world.mark()).waiting == (5,) and world.turns() == [5]
    world.model.script = {"1 of 2": {"drills": [(5, "left")]}}
    await world.run_out()
    assert [r.numbers for _, r in world.half.asked] == [{2, 3}, {5}] and world.turns() == []


# ----------------------------------------------------------------------------- what fails


async def test_one_call_without_an_answer_writes_nothing_of_the_other_and_all_of_it_is_read_again(world):
    world.model.script = {**BOTH, "2 of 2": RuntimeError("toy model down")}
    await world.fold()
    assert (await world.deliver())[0] == {"waits": "no answer"}
    assert world.drills() == [] and world.turns() == [1, 2, 3, 4] and len(world.model.calls) == 2
    assert [t["delay"] for t in world.queue.waiting] == [ANSWER_WAIT_S] and (await world.mark()).state == "queued"
    world.model.script = dict(BOTH)
    await world.run_out()
    assert world.drills() == [(2, "left"), (3, "right")] and world.turns() == []


async def test_the_calls_of_one_reading_are_under_way_together(world):
    await world.fold()
    await world.deliver()
    assert world.model.most == 2


async def test_a_model_that_stays_silent_is_asked_five_times_and_then_no_turn_is_left(world, caplog):
    world.model.script = {"1 of 2": RuntimeError("toy model down")}
    await world.fold()
    assert await world.run_out() == MAX_TRIES == 5
    mark = await world.mark()
    assert (mark.state, mark.waiting) == ("failed", ()) and world.turns() == [] and world.drills() == []
    assert any(r.levelno == logging.ERROR and "4 turn(s) are not read" in r.getMessage() for r in caplog.records)


async def test_an_outage_is_waited_out_for_twelve_hours_and_the_talk_is_read_when_it_is_over(world):
    world.model.script = {"1 of 2": RuntimeError("toy model down")}
    await world.fold()
    began, looks = world.clock.now, []
    while world.queue.waiting:
        world.clock.now += timedelta(seconds=world.queue.waiting[0]["delay"])
        looks.append(world.clock.now - began)
        if looks[-1] >= timedelta(hours=12):
            world.model.script = dict(BOTH)
        await world.tick({}, {})
        await world.deliver()
    assert looks == [timedelta(minutes=m) for m in (0, 15, 60, 4 * 60, 12 * 60)] and looks[-1] + RUNNING_FOR < KEPT_FOR
    assert world.drills() == [(2, "left"), (3, "right")] and world.turns() == [] and (await world.mark()).state == "done"


async def test_what_the_first_reading_stored_is_answered_as_on_record_by_the_second(world):
    world.half.labels_down = True
    await world.fold()
    await world.deliver()
    assert world.drills() == [(2, "left"), (3, "right")] and world.turns() == [1, 2, 3, 4]
    world.half.labels_down = False
    answer, _ = await world.deliver()
    assert (answer["written"], answer["already"]) == (1, 2) and world.drills() == [(2, "left"), (3, "right")]
    assert world.turns() == []


async def test_a_store_that_is_down_before_the_mark_is_taken_is_delivered_again_and_costs_nothing(world, monkeypatch):
    await world.fold()
    payload, move = world.queue.waiting[0]["payload"], world.store.move_talk_read

    async def down(*args):
        raise RuntimeError("toy store down")
    monkeypatch.setattr(world.store, "move_talk_read", down)
    assert (await world.deliver(payload))[1] == 500 and world.model.calls == []
    monkeypatch.setattr(world.store, "move_talk_read", move)
    await world.run_out()
    assert len(world.model.calls) == 2 and world.turns() == []


def _fails_at(monkeypatch, thing, name, call):
    """`thing.name` raises at its `call`-th call from now on, and at no other."""
    right, seen = getattr(thing, name), []

    async def falls(*args, **kwargs):
        seen.append(name)
        if len(seen) == call:
            raise RuntimeError("toy store down")
        return await right(*args, **kwargs)
    monkeypatch.setattr(thing, name, falls)


@pytest.mark.parametrize("name, call, stored", [
    ("commit", 1, [(3, "right")]), ("commit", 2, [(2, "left")]),            # one item of the two
    ("read_root", 2, []), ("read_root", 3, [(2, "left"), (3, "right")])])   # the writer's reading: of the items, of the values
async def test_an_item_a_failing_store_did_not_take_keeps_the_talk_and_is_written_at_the_next_look(world, monkeypatch, name, call, stored):
    await world.fold()
    _fails_at(monkeypatch, world.store, name, call)
    assert (await world.deliver())[0] == {"waits": "no answer"}
    assert world.drills() == stored and world.turns() == [1, 2, 3, 4] and world.half.labelled == []
    answer, _ = await world.deliver()
    assert (answer["written"], answer["already"], answer["refused"]) == (3 - len(stored), len(stored), 0)
    assert world.drills() == [(2, "left"), (3, "right")] and world.half.labelled == [2] and world.turns() == []


async def test_an_item_whose_writing_raises_keeps_the_talk_too(world, monkeypatch):
    await world.fold()
    _fails_at(monkeypatch, world.half, "write", 1)
    assert (await world.deliver())[0] == {"waits": "no answer"} and world.turns() == [1, 2, 3, 4]
    await world.run_out()
    assert world.drills() == [(2, "left"), (3, "right")] and world.turns() == []


async def test_an_item_a_rule_refuses_is_an_end_and_nothing_is_read_again(world):
    world.model.script = {**BOTH, "2 of 2": {"drills": [(3, "no such side")]}}
    await world.fold()
    answer, _ = await world.deliver()
    assert (answer["written"], answer["refused"]) == (2, 1)
    assert world.queue.waiting == [] and world.turns() == [] and len(world.model.calls) == 2


# ----------------------------------------------------------------------------- a deploy in the middle


async def test_a_deploy_in_the_middle_of_a_reading_loses_nothing(world):
    await world.fold()
    payload = await world.killed()
    assert (await world.mark()).state == "running" and world.turns() == [1, 2, 3, 4]
    assert (await world.deliver(payload))[0] == {"waits": "a reading is under way"}     # the queue's own redelivery
    assert world.queue.waiting[0]["delay"] >= RUNNING_FOR.total_seconds()
    await world.run_out()
    assert world.drills() == [(2, "left"), (3, "right")] and world.turns() == []


async def test_a_second_deploy_in_the_middle_of_the_second_reading_loses_nothing_either(world):
    await world.fold()
    for _ in range(2):
        payload = await world.killed()
        await world.deliver(payload)
        world.clock.now += timedelta(seconds=world.queue.waiting[0]["delay"])
    await world.run_out()
    assert world.drills() == [(2, "left"), (3, "right")] and world.turns() == []


async def test_a_reading_that_dies_every_time_is_paid_for_three_times_and_given_up(world):
    await world.fold()
    for _ in range(MAX_TRIES):
        await world.deliver(await world.killed())
        world.clock.now += timedelta(seconds=world.queue.waiting[0]["delay"])
    calls = len(world.model.calls)
    assert await world.run_out() == 1 and len(world.model.calls) == calls
    assert world.turns() == [] and (await world.mark()).state == "failed"


async def test_a_task_delivered_twice_at_once_is_read_by_one(world):
    await world.fold()
    payload = world.queue.waiting[0]["payload"]
    second = []

    async def again():
        world.model.during = None
        second.append(await world.deliver(payload))
    world.model.during = again
    await world.run_out()
    assert second == [({"waits": "a reading is under way"}, 200)] and len(world.model.calls) == 2


async def test_a_process_that_died_between_the_reading_and_the_deleting_leaves_the_rest_to_the_tick(world, monkeypatch):
    delete = world.projects.delete_turns

    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")
    await world.fold()
    monkeypatch.setattr(world.projects, "delete_turns", down)
    assert (await world.deliver())[1] == 200
    assert world.turns() == [1, 2, 3, 4] and (await world.mark()).waiting == ()
    monkeypatch.setattr(world.projects, "delete_turns", delete)
    await world.tick({}, {})
    assert world.turns() == [] and len(world.model.calls) == 2 and (await world.mark()).read == ()


# ----------------------------------------------------------------------------- the two days


@pytest.mark.parametrize("state", ["open", "closed", "unbound", "locked"])
async def test_a_lost_task_leaves_no_turn_past_two_days_whatever_became_of_the_project(world, state):
    await world.fold()
    world.queue.waiting.clear()                     # lost
    if state == "closed":
        await world.projects.archive_project(USER, SLUG, ProjectArchive(outcome="done", archived_at=world.clock.now))
    elif state == "unbound":
        await world.db.collection("eval_projects").document(f"{USER}:{SLUG}").update({"bound_channel": None})
    elif state == "locked":
        await world.db.collection("users").document(USER).update({"is_active": False})
    taken = world.clock.now
    world.clock.now = taken + KEPT_FOR - timedelta(minutes=1)
    await world.tick({}, {})
    assert world.turns() == [1, 2, 3, 4]
    world.clock.now = taken + timedelta(days=2)
    await world.tick({}, {})
    assert world.turns() == [] and (await world.mark()).waiting == () and world.model.calls == []


async def test_a_later_fold_does_not_make_the_two_days_begin_anew(world):
    await world.fold()
    taken = world.clock.now
    world.clock.now = taken + timedelta(days=1)
    [five] = await world.say("Toy five.")
    await world.practice(five, five, seq=1, on=DAY + timedelta(days=1))
    assert await world.fold() is True
    assert (await world.mark()).since == taken
    world.clock.now = taken + timedelta(days=2)
    await world.tick({}, {})
    assert world.turns() == []


async def test_a_tick_that_cannot_look_after_the_turns_still_makes_the_day(world, monkeypatch):
    async def down(*args):
        raise RuntimeError("toy store down")
    monkeypatch.setattr(world.store, "talk_read", down)
    assert (await world.tick({}, {}))[0]["enqueued"] == 1


# ----------------------------------------------------------------------------- the earlier words of the day


async def _noon_then_evening(kit_db, days=0):
    """A talk of three messages folded and gone, then a practice of one message, the same day or `days` later."""
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy noon one.", "Toy noon two.", "Toy noon three.", answer="Toy told.")
    assert await world.fold() is False and world.turns() == []
    world.clock.now += timedelta(days=days, hours=6)
    [four] = await world.say("Toy evening.")
    await world.practice(four, four, on=DAY + timedelta(days=days))
    assert await world.fold() is True
    return world


async def test_the_days_earlier_words_come_back_from_the_archive_and_can_carry_no_quote(kit_db):
    world = await _noon_then_evening(kit_db)
    world.model.script = {"1 of 2": {"drills": [(2, "left"), (4, "left")]}}
    await world.run_out()
    [(talk, reading)] = world.half.asked
    evening = talk.turns[-1]
    assert [(t.number, t.id, t.typed, t.words, t.answer) for t in talk.before(evening)] == [
        (1, "", False, "Toy noon one.", "Toy told."), (2, "", False, "Toy noon two.", "Toy told."),
        (3, "", False, "Toy noon three.", "Toy told.")]
    assert talk.sees_day_before(evening) and reading.numbers == {4} and world.drills() == [(4, "left")]


async def test_an_archive_that_is_not_there_leaves_the_day_as_one_whose_beginning_nobody_saw(kit_db):
    world = await _noon_then_evening(kit_db)
    world.files.clear()
    await world.run_out()
    [(talk, _)] = world.half.asked
    assert [t.number for t in talk.turns] == [4] and not talk.sees_day_before(talk.turns[-1])


async def test_words_of_a_day_before_are_not_brought_and_tell_that_the_day_is_whole(kit_db):
    world = await _noon_then_evening(kit_db, days=1)
    await world.run_out()
    [(talk, _)] = world.half.asked
    assert [t.number for t in talk.turns] == [4] and talk.sees_day_before(talk.turns[-1])
    assert talk.since_day == DAY


async def test_a_fold_of_a_month_before_that_kept_no_turn_tells_that_the_day_is_whole(kit_db):
    world = await _noon_then_evening(kit_db, days=70)
    await world.run_out()
    [(talk, _)] = world.half.asked
    assert [t.number for t in talk.turns] == [4] and talk.sees_day_before(talk.turns[-1])


async def test_on_a_day_of_two_folds_the_one_before_them_is_found_in_the_month_before(kit_db):
    world = TalkWorld(kit_db)
    await world.programme()
    await world.say("Toy long ago.")
    await world.fold()
    world.clock.now += timedelta(days=20)
    while world.clock.now.day != 9:                 # well into another month
        world.clock.now += timedelta(days=1)
    await world.say("Toy noon.")
    await world.fold()
    world.clock.now += timedelta(hours=3)
    [three] = await world.say("Toy evening.")
    await world.practice(three, three, on=world.clock.now.date())
    assert await world.fold() is True
    await world.run_out()
    [(talk, _)] = world.half.asked
    assert [t.number for t in talk.turns] == [2, 3] and talk.sees_day_before(talk.turns[-1])


# ----------------------------------------------------------------------------- the mark


async def test_the_mark_is_stored_with_every_field_and_reads_back(world):
    mark = TalkReadMark("running", world.clock.now, "3", (4, 5), (2,), world.clock.now)
    assert await world.store.move_talk_read(USER, SLUG, lambda m: mark) == mark == await world.mark()
    assert set(world.kit.raw("coaching_current")["_talk_read"]) == {f.name for f in fields(TalkReadMark)} == set(TALK_READ_FIELDS)
    assert await world.store.move_talk_read(USER, SLUG, lambda m: None) is None and await world.mark() == mark


@pytest.mark.parametrize("payload", [{}, {"user_id": USER, "slug": SLUG, "generation": "toy", "key": "0"}])
async def test_a_payload_that_names_no_fold_is_refused(world, payload):
    assert (await world.task(payload, {}))[1] == 400
