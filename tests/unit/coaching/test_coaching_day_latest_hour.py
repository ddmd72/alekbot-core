"""No day's message late in the evening (COACHING_PLATFORM_RFC §5.4.1; `client_day.message_until`, `day.latest_hour`): the
instant in the client's own zone, over a change of clocks, and the tick and the day task at its edge. The world's zone is
Europe/Berlin."""
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone

import pytest

from src.domain.coaching.client_day import message_until
from src.domain.coaching.names import ClaimState
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.validation import TypeAssets
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.day_world import DAY, START, WINDOW, ZONE, DayWorld

SECOND = timedelta(seconds=1)


def _utc(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=timezone.utc)


LATEST = _utc(DAY, 21)                          # 22:00 in Berlin, winter time


@pytest.mark.parametrize("day, window, zone, until", [
    (DAY, WINDOW, ZONE, LATEST), (DAY, None, ZONE, LATEST),
    (DAY, WINDOW, "America/New_York", _utc(DAY + timedelta(days=1), 3)),         # the client's evening, the next day in UTC
    (date(2027, 3, 13), WINDOW, "America/New_York", _utc(date(2027, 3, 14), 3)),
    (date(2027, 3, 14), WINDOW, "America/New_York", _utc(date(2027, 3, 15), 2)),  # the clocks went forward that day
    (date(2027, 3, 27), WINDOW, ZONE, _utc(date(2027, 3, 27), 21)),
    (date(2027, 3, 28), WINDOW, ZONE, _utc(date(2027, 3, 28), 20)),               # forward
    (date(2027, 10, 31), WINDOW, ZONE, _utc(date(2027, 10, 31), 21)),             # back
    (DAY, time(21), ZONE, LATEST), (DAY, time(21, 30), ZONE, _utc(DAY, 21, 30)),   # one hour from the window at least
    (DAY, time(22), ZONE, _utc(DAY, 22)), (DAY, time(23, 15), ZONE, _utc(DAY, 23, 15)),
    (DAY, time(1), ZONE, _utc(DAY + timedelta(days=1), 1)),                        # after midnight, the same client day
    (date(2027, 10, 30), time(2, 30), ZONE, _utc(date(2027, 10, 31), 1, 30)),      # the hour the clocks repeat: its first
])
def test_the_latest_instant_is_the_clients_own_and_leaves_a_later_window_its_first_hour(day, window, zone, until):
    assert message_until(day, window, zone, 22, 4) == until


async def _world(kit_db, window=WINDOW, **more) -> DayWorld:
    world = DayWorld(kit_db, **more)
    await world.user()
    await world.project()
    await world.root()
    await world.availability(window=window, sittings=("monday",))
    return world


@pytest.mark.parametrize("window, now, outcome", [
    (WINDOW, LATEST - SECOND, "enqueued"), (WINDOW, LATEST, "too_late"), (WINDOW, LATEST + 5 * timedelta(hours=1), "too_late"),
    (time(23), _utc(DAY, 21, 22), "not_yet"), (time(23), _utc(DAY, 22, 22), "enqueued"),
    (time(23), _utc(DAY, 23, 22), "too_late"), (time(21, 30), _utc(DAY, 21, 22), "enqueued"),
])
async def test_the_tick_claims_nothing_from_the_latest_hour_on(kit_db, window, now, outcome):
    world = await _world(kit_db, window)
    world.clock.now = now
    assert (await world.tick({}, {}))[0][outcome] == 1
    assert (world.claim() is not None) is (outcome == "enqueued") and len(world.dispatch.calls) == (outcome == "enqueued")


@pytest.mark.parametrize("now, sends", [(LATEST - SECOND, True), (LATEST, False), (LATEST + timedelta(hours=10), False)])
async def test_a_task_that_runs_late_posts_nothing_and_the_day_is_no_missed_one(kit_db, now, sends):
    """Claimed in time, run after a retry of the queue: the latest hour holds for the sending too."""
    world = await _world(kit_db)
    world.clock.now = LATEST - timedelta(minutes=38)
    await world.claimed()
    world.clock.now = now
    answer, status = await world.day_task(world.payload(), {})
    assert status == 200 and len(world.notify.calls) == sends and (answer == {"skipped": "too_late"}) is not sends
    assert world.claim()["state"] == ClaimState.SENT.value and bool(world.claim().get("invited")) is sends
    read = await world.reader.read(USER, SLUG, "toy", DAY + timedelta(days=1), START)
    assert read.facts.invited_days == ({DAY} if sends else frozenset()) and world.counted() == ([SLUG] if sends else [])


async def test_a_talk_that_lasts_past_the_latest_hour_leaves_the_day_without_a_message(kit_db):
    world = await _world(kit_db)
    for now, outcome in ((LATEST - timedelta(minutes=38), "held"), (LATEST + timedelta(minutes=22), "too_late")):
        world.clock.now = now
        assert await world.projects.mark_owner_turn_started(USER, SLUG, now - timedelta(minutes=5))
        assert (await world.tick({}, {}))[0][outcome] == 1
    assert world.claim() is None and world.dispatch.calls == []


async def test_the_tick_and_the_task_stop_at_the_types_own_hour(kit_db):
    d = replace(toy.descriptor(), policies={**toy.POLICY_OVERRIDES, "day_latest_hour": 20})
    world = await _world(kit_db, registry=CoachingRegistry.build([TypeRegistration(
        d, assets=TypeAssets(toy.SKILLS, toy.TEXTS))]))
    world.clock.now = LATEST - timedelta(hours=1)                                  # 21:00, before the kernel's own 22
    assert (await world.tick({}, {}))[0]["too_late"] == 1
    await world.claimed()
    assert await world.day_task(world.payload(), {}) == ({"skipped": "too_late"}, 200)
