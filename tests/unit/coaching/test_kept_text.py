"""A text a closed sitting keeps until code gives it (COACHING_PLATFORM_RFC §5.4.9): the rules of the text, its writer
(`KeptTexts`) and the task that gives it (`KeptTextTask`), over the store kit, the real project and user stores and the toy
type. The kept text fills the toy's `felt`; every value is invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.kept_text import KeptState, KeptText, in_hours, kept_problem, kept_text_frame, quiet_from
from src.domain.coaching.names import FALLBACK, Actor, Outcome
from src.domain.coaching.pages import record_lines
from src.domain.coaching.records import Amendment
from src.domain.coaching.sittings import Act, amended
from src.domain.coaching.store_calls import SittingChange, sitting_change_problem
from src.domain.project_post import ProjectPost
from src.services.coaching.day_tick_task import DayTickTask
from src.services.coaching.kept_text_task import TURN_WAIT, KeptTextTask
from src.services.coaching.kept_texts import KEPT_TEXT_TASK, KeptTexts
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, at, closed, sitting
from tests.unit.coaching.day_world import DAY, EMPTY, WINDOW, ZONE, DayWorld

KEPT = KeptText("felt", "steady", KeptState.WAITING, at(DAY, 60))
SHUT = replace(closed(sitting(1)), record={"drills": 3})
BOX = next(b for b in toy.descriptor().boxes if b.id == toy.SESSION)
HOURS = (ZONE, WINDOW, 22, 4)


# ----------------------------------------------------------------------------- the rules


def test_a_closed_sitting_takes_a_text_and_nothing_else_changes_with_it():
    assert sitting_change_problem(SHUT, replace(SHUT, kept_text=KEPT)) is None
    assert "added amendment" in sitting_change_problem(SHUT, replace(SHUT, kept_text=KEPT, outcome=Outcome.PARTIAL))
    assert "only a closed sitting" in sitting_change_problem(sitting(1), replace(sitting(1), kept_text=KEPT))
    assert "only a closed sitting" in sitting_change_problem(None, replace(sitting(1), kept_text=KEPT))


@pytest.mark.parametrize("old, new, record, said", [
    (None, None, {}, None), (KEPT, None, {}, None), (KEPT, KEPT, {"felt": "steady"}, None),
    (None, KEPT, {}, None), (KEPT, replace(KEPT, text="shaky"), {}, None),
    (KEPT, replace(KEPT, state=KeptState.POSTING, at=at(DAY, 66)), {}, None),
    (replace(KEPT, state=KeptState.POSTING), replace(KEPT, state=KeptState.LEFT), {}, None),
    (None, replace(KEPT, text=" "), {}, "says something"), (None, replace(KEPT, field=""), {}, "names its field"),
    (None, KEPT, {"felt": "steady"}, "on the sitting's record already"),
    (None, replace(KEPT, state=KeptState.POSTING), {}, "as it waits"),
    (KEPT, replace(KEPT, state=KeptState.POSTING, text="shaky"), {}, "as it waits"),
    (replace(KEPT, state=KeptState.LEFT), replace(KEPT, state=KeptState.POSTING), {}, "as it waits"),
    (replace(KEPT, state=KeptState.POSTING), replace(KEPT, text="shaky"), {}, "not replaced"),
])
def test_what_may_follow_a_kept_text(old, new, record, said):
    problem = kept_problem(old, new, True, record)
    assert problem is None if said is None else said in problem


@pytest.mark.parametrize("fields, left", [({"felt": "shaky"}, None), ({"drills": 4}, KEPT)])
def test_filling_its_field_ends_the_text_and_no_other_addition_does(fields, left):
    record = replace(SHUT, kept_text=KEPT)
    judged = amended(record, BOX, Amendment(DAY, at(DAY, 70), Actor.CODE, fields, "toy"), Act(None, at(DAY, 70)))
    assert judged.record.kept_text == left and judged.record.outcome is record.outcome


def test_it_waits_for_quiet_after_the_later_of_the_text_and_their_last_word():
    five = timedelta(minutes=5)
    assert quiet_from(KEPT, None) == quiet_from(KEPT, at(DAY, 10)) == KEPT.at + five
    assert quiet_from(KEPT, at(DAY, 90)) == at(DAY, 95)


def test_the_hours_of_the_day_run_from_the_window_to_the_latest_hour():
    opens = at(DAY) - timedelta(hours=2, minutes=30)                          # 07:30 in Berlin; `at` is 09:00 UTC
    night = at(DAY) + timedelta(hours=16)                                     # 02:00 the next night, still of DAY
    assert in_hours(opens - timedelta(hours=1), *HOURS) == opens and in_hours(at(DAY), *HOURS) == at(DAY)
    assert in_hours(at(DAY) + timedelta(hours=12), *HOURS) == in_hours(night, *HOURS) == opens + timedelta(days=1)


def test_the_turn_that_gave_it_says_that_the_client_wrote_nothing():
    frame = kept_text_frame("session", DAY)
    assert frame.startswith("[System: ") and "session of 2027-03-08" in frame and "wrote nothing" in frame


# ----------------------------------------------------------------------------- the writer and the task


class Queue:
    """The task queue: each name once while it stands, as Cloud Tasks takes it."""

    def __init__(self):
        self.calls, self.names, self.fail = [], set(), False

    async def enqueue_worker_task(self, task_type, payload, delay_seconds=0, deadline_seconds=None, dedup_key=None):
        if self.fail:
            raise RuntimeError("toy queue down")
        if dedup_key in self.names:
            return None
        self.names.add(dedup_key)
        self.calls.append({"type": task_type, "payload": payload, "delay": delay_seconds, "deadline": deadline_seconds})
        return dedup_key


class Room:
    """The project's channel: what was posted, and what comes of the next post."""

    def __init__(self):
        self.posted, self.comes, self.meanwhile = [], ProjectPost.SENT, None

    async def __call__(self, user_id, slug, text, *, turn_id, frame):
        if self.meanwhile is not None:
            await self.meanwhile()
        if isinstance(self.comes, Exception):
            raise self.comes
        if self.comes is ProjectPost.SENT:
            self.posted.append((text, turn_id, frame))
        return self.comes


class World(DayWorld):
    def __init__(self, kit_db):
        super().__init__(kit_db)
        self.queue, self.room = Queue(), Room()
        self.texts = KeptTexts(self.queue, self.store, clock=self.clock)
        self.task = KeptTextTask(self.users, self.projects, self.store, self.registry, self.texts, self.room,
                                 clock=self.clock)
        self.clock.now = at(DAY, 60)
        self.key = SHUT.envelope.id

    async def put(self, record, expected=None):
        await self.store.sitting_conditional(USER, SLUG, record.envelope.id, expected, lambda *_: SittingChange(record))

    async def held(self, record=SHUT):
        opened = replace(record, status=sitting(1).status, closed_at=None, closed_by=None, outcome=None, record={})
        await self.put(opened)
        await self.put(record, opened.status)

    async def keep(self, **more):
        return await self.texts.keep(USER, SLUG, self.key, "felt", "steady", **more)

    async def look(self, minutes=0, key=None):
        self.clock.now += timedelta(minutes=minutes)
        return await self.task({"user_id": USER, "slug": SLUG, "sitting": key or self.key}, {})

    async def stored(self):
        found = (await self.store.sittings_since(USER, SLUG, DAY)).records
        return next(s for s in found if s.envelope.id == self.key)


@pytest.fixture
async def world(kit_db):
    world = World(kit_db)
    await world.programme()
    await world.held()
    return world


async def test_the_text_goes_out_after_five_quiet_minutes_and_is_then_on_the_record(world):
    assert await world.keep()
    assert world.queue.calls == [{"type": KEPT_TEXT_TASK, "payload": {"user_id": USER, "slug": SLUG, "sitting": world.key},
                                  "delay": 300, "deadline": 120}]
    assert (await world.stored()).kept_text == KEPT
    assert "felt written to be given (waiting): steady" in " ".join(record_lines(await world.stored(), toy.descriptor()))
    assert await world.look(5) == ({"posted": True, "on_record": True}, 200)
    [(text, turn_id, frame)] = world.room.posted
    assert (text, frame) == ("steady", kept_text_frame("sitting", DAY)) and world.key in turn_id
    after = await world.stored()
    assert after.kept_text is None and after.record["felt"] == "steady" and after.outcome is Outcome.DONE
    assert after.amendments[-1].actor is Actor.CODE
    assert await world.look() == ({"skipped": "nothing_kept"}, 200) and len(world.room.posted) == 1


async def test_nothing_is_kept_when_the_queue_or_the_store_refuses(world, monkeypatch):
    world.queue.fail = True
    with pytest.raises(RuntimeError):
        await world.keep()
    assert (await world.stored()).kept_text is None
    world.queue.fail = False

    async def down(*_, **__):
        raise RuntimeError("toy store down")
    with monkeypatch.context() as m:
        m.setattr(world.store, "sitting_conditional", down)
        with pytest.raises(RuntimeError):
            await world.keep()
    assert await world.look(5) == ({"skipped": "nothing_kept"}, 200)


async def test_a_sitting_takes_no_text_while_its_field_is_filled_or_one_is_being_posted_and_a_waiting_one_is_replaced(world):
    assert await world.keep() and await world.texts.keep(USER, SLUG, world.key, "felt", " shaky ")
    kept = (await world.stored()).kept_text
    assert kept.text == "shaky" and len(world.queue.calls) == 1           # both looks are due at one instant
    assert not await world.texts.move(USER, SLUG, world.key, KEPT, replace(KEPT, state=KeptState.POSTING))
    assert await world.texts.move(USER, SLUG, world.key, kept, replace(kept, state=KeptState.POSTING))
    assert not await world.keep()
    assert await world.texts.given(USER, SLUG, world.key, BOX, DAY) and not await world.keep()
    assert not await world.texts.given(USER, SLUG, world.key, BOX, DAY)
    assert not await world.texts.keep(USER, SLUG, "2027-03-08:toy:session:9", "felt", "steady")


async def test_a_text_that_does_not_fit_its_field_is_never_put_on_the_record(world):
    await world.texts.keep(USER, SLUG, world.key, "felt", "no such value")
    assert await world.look(5) == ({"posted": True, "on_record": False}, 200)
    assert (await world.stored()).kept_text.state is KeptState.POSTING


async def test_who_writes_meanwhile_is_waited_for_from_their_last_message(world):
    await world.keep()
    await world.projects.mark_owner_turn_started(USER, SLUG, at(DAY, 63))
    assert await world.look(5) == ({"waits": at(DAY, 68).isoformat()}, 200)
    assert world.queue.calls[-1]["delay"] == 180
    assert await world.look(3) == ({"waits": (at(DAY, 68) + TURN_WAIT).isoformat()}, 200)     # still being answered
    assert await world.look(30) == ({"posted": True, "on_record": True}, 200)      # a turn that died holds nothing for ever


async def test_a_queue_that_refuses_the_next_look_brings_this_one_again(world):
    await world.keep()
    world.queue.fail = True
    assert await world.look(1) == ({"error": "look_failed"}, 500)
    assert (await world.stored()).kept_text == KEPT


async def test_a_text_given_or_declined_in_the_talk_is_not_posted(world):
    await world.keep()
    said = Amendment(DAY, at(DAY, 62), Actor.CODE, {"felt": "shaky"}, "toy")
    await world.put(amended(await world.stored(), BOX, said, Act(None, at(DAY, 62))).record, SHUT.status)
    assert await world.look(5) == ({"skipped": "nothing_kept"}, 200) and not world.room.posted


async def _locked(world):
    await world.db.collection("users").document(USER).update({"is_active": False})


async def _pause(world):
    await world.pause(DAY)


async def _open_now(world):
    await world.put(sitting(2))


async def _held_later(world):
    await world.held(replace(closed(sitting(2)), closed_at=at(DAY, 58)))


async def _unbound(world):
    await world.projects.set_bound_channel(USER, SLUG, None)


@pytest.mark.parametrize("comes, why", [
    (_locked, "user_inactive"), (_pause, "not_active"), (_open_now, "a_later_sitting"), (_held_later, "a_later_sitting"),
    (_unbound, "not_a_running_programme")])
async def test_what_makes_it_the_coachs_again(world, comes, why):
    await world.keep()
    await comes(world)
    assert await world.look(5) == ({"left": why}, 200) and not world.room.posted
    assert (await world.stored()).kept_text.state is KeptState.LEFT
    assert await world.look() == ({"skipped": "left"}, 200)


async def test_a_later_sitting_that_code_alone_opened_leaves_the_text_to_go_out(world):
    alone = replace(closed(sitting(2)), origin=FALLBACK, plan=None, closed_by="day_end")
    await world.held(alone)
    await world.keep()
    assert (await world.look(5))[0]["posted"]


async def test_a_text_kept_by_day_waits_for_the_window_and_one_of_a_lesson_does_not(world):
    world.clock.now = at(DAY, 12 * 60)                                        # 22:00 in Berlin
    await world.keep(by_day=True)
    opens = at(DAY + timedelta(days=1)) - timedelta(hours=2, minutes=30)
    assert await world.look(5) == ({"waits": opens.isoformat()}, 200)
    world.clock.now = opens
    assert (await world.look())[0]["posted"]


async def test_after_a_close_there_is_no_hour_that_is_too_late(world):
    world.clock.now = at(DAY, 13 * 60)
    await world.keep()
    assert (await world.look(5))[0]["posted"]


async def test_a_text_by_day_is_the_coachs_in_a_programme_with_no_window(kit_db):
    world = World(kit_db)
    await world.user()
    await world.project()
    await world.root()
    await world.held()
    await world.keep(by_day=True)
    assert await world.look(5) == ({"left": "no_day_window"}, 200)


@pytest.mark.parametrize("comes, answer, state", [
    (ProjectPost.NO_ROOM, ({"left": "no_room"}, 200), KeptState.LEFT),
    (ProjectPost.NOT_STARTED, ({"error": "not_posted"}, 500), KeptState.WAITING),
    (ProjectPost.UNSURE, ({"unsure": True}, 200), KeptState.POSTING),
    (RuntimeError("toy"), ({"unsure": True}, 200), KeptState.POSTING)])
async def test_what_became_of_the_post_is_what_the_text_says(world, comes, answer, state):
    await world.keep()
    world.room.comes = comes
    assert await world.look(5) == answer and (await world.stored()).kept_text.state is state
    world.room.comes = ProjectPost.SENT
    again = await world.look()
    assert (len(world.room.posted) == 1) is (state is KeptState.WAITING)
    assert again[0] == ({"posted": True, "on_record": True} if state is KeptState.WAITING else {"skipped": state.value})


async def test_of_two_looks_at_once_one_posts(world):
    await world.keep()

    async def second():
        world.room.meanwhile = None
        assert await world.look() == ({"skipped": "posting"}, 200)
    world.room.meanwhile = second
    assert (await world.look(5))[0]["posted"] and len(world.room.posted) == 1


async def test_a_look_that_lost_the_text_between_reading_and_taking_it_posts_nothing(world, monkeypatch):
    await world.keep()

    async def lost(*_):
        return False
    monkeypatch.setattr(world.texts, "move", lost)
    assert await world.look(5) == ({"skipped": "changed_meanwhile"}, 200) and not world.room.posted


async def test_a_post_that_could_not_be_marked_stands_as_unsure_and_is_not_sent_again(world, monkeypatch):
    await world.keep()

    async def down(*_):
        raise RuntimeError("toy store down")
    monkeypatch.setattr(world.texts, "given", down)
    assert await world.look(5) == ({"posted": True, "on_record": False}, 200)
    assert await world.look() == ({"skipped": "posting"}, 200) and len(world.room.posted) == 1


async def test_a_payload_that_does_not_read_and_a_process_without_a_type(world):
    assert (await world.task({"user_id": USER, "slug": SLUG}, {}))[1] == 400
    assert (await world.look(key="toy"))[1] == 400
    none = KeptTextTask(world.users, world.projects, world.store, EMPTY, world.texts, world.room, clock=world.clock)
    payload = {"user_id": USER, "slug": SLUG, "sitting": world.key}
    assert await none(payload, {}) == ({"skipped": "no_coaching_type"}, 200)
    assert await world.look(key="2027-03-08:toy:session:9") == ({"skipped": "nothing_kept"}, 200)


# ----------------------------------------------------------------------------- after a revision that knows no kept text


async def _filled(world):
    """What a revision from before kept texts writes: the field, with the text left beside it."""
    stored = await world.stored()
    await world.store._base(USER, SLUG).collection("coaching_sittings").document(world.key).update(
        {"record": {**stored.record, "felt": "shaky"}})


async def test_a_text_whose_field_is_filled_beside_it_is_not_kept_any_more(world):
    await world.keep()
    await _filled(world)
    stored = await world.stored()
    assert stored.kept_text == KEPT and stored.to_be_given is None
    assert "written to be given" not in " ".join(record_lines(stored, toy.descriptor()))
    assert await world.look(5) == ({"skipped": "nothing_kept"}, 200) and not world.room.posted


async def test_a_look_that_comes_a_moment_early_queues_the_next_under_another_name(world):
    await world.keep()
    world.clock.now -= timedelta(milliseconds=40)
    due = at(DAY, 65).isoformat()
    assert await world.look(5) == ({"waits": due}, 200)                      # the queue still holds the name of the first
    assert [call["delay"] for call in world.queue.calls] == [300, 6]
    world.clock.now += timedelta(seconds=6)
    assert (await world.look())[0]["posted"]


def _tick(world):
    return DayTickTask(world.users, world.projects, world.store, world.registry, world.dispatch, 60, clock=world.clock,
                       kept_texts=world.texts)


async def test_the_day_tick_asks_for_another_look_at_a_text_whose_look_was_lost(world):
    await world.keep()
    world.clock.now = at(DAY, 70)
    await _tick(world)({}, {})
    assert len(world.queue.calls) == 1                                       # its first look may still be running
    world.clock.now = at(DAY, 71)
    assert (await _tick(world)({}, {}))[0]["claimed_before"] == 1              # whatever became of the day itself
    assert world.queue.calls[-1]["payload"]["sitting"] == world.key and len(world.queue.calls) == 2
    assert (await world.look(1))[0]["posted"]
    await _tick(world)({}, {})
    assert len(world.queue.calls) == 2


async def test_a_text_the_coach_was_told_of_gets_no_other_look(world):
    await world.keep()
    world.clock.now = at(DAY + timedelta(days=2))
    await _tick(world)({}, {})
    assert len(world.queue.calls) == 1
    kept = (await world.stored()).kept_text
    by_day = replace(kept, by_day=True)
    assert not kept.looked_after(DAY + timedelta(days=2)) and by_day.looked_after(DAY + timedelta(days=2))
    assert not by_day.looked_after(DAY + timedelta(days=3)) and not replace(kept, state=KeptState.LEFT).looked_after(DAY)


async def test_a_queue_that_refuses_the_look_does_not_cost_the_day(world):
    await world.keep()
    world.clock.now, world.queue.fail = at(DAY, 71), True
    assert (await _tick(world)({}, {}))[0]["enqueued"] == 1
