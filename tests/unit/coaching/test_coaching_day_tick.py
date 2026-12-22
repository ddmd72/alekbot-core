"""The coaching day tick (COACHING_PLATFORM_RFC §5.4.1; P13), `DayTickTask` over the store kit, the real project and
user stores and a set clock: the hourly fan-out claims each running programme's client day once its window opened and
enqueues one `coaching_day` task for it; the claim, not the tick's timing, makes the day run once. With no registered
type it reads nothing and answers at once (the platform ships dark)."""
from datetime import timedelta

import pytest

from src.domain.coaching.names import ClaimState
from src.services.coaching.day_tick_task import day_dedup_key
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.day_world import ACCOUNT, DAY, DEADLINE, EARLY, EMPTY, MORNING, DayWorld


@pytest.fixture
def world(kit_db):
    return DayWorld(kit_db)


async def test_with_no_registered_type_the_tick_reads_nothing_and_enqueues_nothing(kit_db):
    world = DayWorld(kit_db, registry=EMPTY)
    await world.programme()
    reads = world.kit.meter.take()
    answer, status = await world.tick({}, {})
    assert (answer, status) == ({"skipped": "no_coaching_type"}, 200)
    assert world.dispatch.calls == [] and world.kit.meter.take() == 0 and world.claim() is None
    assert reads > 0                                    # the meter counts: the zero above is a real zero


async def test_a_programme_past_its_window_is_claimed_and_its_day_enqueued_once(world):
    await world.programme()
    answer, status = await world.tick({}, {})
    assert status == 200 and answer["enqueued"] == 1 and answer["programmes"] == 1
    [call] = world.dispatch.calls
    assert call == {"task_type": "coaching_day", "deadline_seconds": DEADLINE,
                    "payload": {"user_id": USER, "account_id": ACCOUNT, "slug": SLUG, "day": DAY.isoformat()},
                    "dedup_key": day_dedup_key(USER, SLUG, DAY.isoformat())}
    assert call["dedup_key"] == f"coaching_day:{USER}:{SLUG}:2027-03-08"
    assert world.claim()["state"] == ClaimState.CLAIMED.value and world.claim()["attempt"] == 1
    world.clock.now = MORNING + timedelta(hours=1)        # the next hourly tick of the same client day
    again, _ = await world.tick({}, {})
    assert again["claimed_before"] == 1 and again["enqueued"] == 0 and len(world.dispatch.calls) == 1


async def test_before_the_window_nothing_is_claimed_and_a_later_tick_of_the_day_takes_it(world):
    await world.programme()
    world.clock.now = EARLY
    early, _ = await world.tick({}, {})
    assert early["not_yet"] == 1 and world.dispatch.calls == [] and world.claim() is None
    world.clock.now = MORNING
    later, _ = await world.tick({}, {})
    assert later["enqueued"] == 1


async def test_a_programme_with_no_window_has_no_day_run(world):
    await world.user()
    await world.project()
    await world.root()
    answer, _ = await world.tick({}, {})
    assert answer["no_window"] == 1 and world.dispatch.calls == [] and world.claim() is None


async def test_a_failed_enqueue_releases_the_claim_and_the_next_tick_takes_it_again(world):
    await world.programme()
    world.dispatch.fail = True
    failed, status = await world.tick({}, {})
    assert status == 200 and failed["failed"] == 1
    assert world.claim()["state"] == ClaimState.RELEASED.value
    world.dispatch.fail = False
    retried, _ = await world.tick({}, {})
    assert retried["enqueued"] == 1 and world.claim()["attempt"] == 2
    assert world.claim()["state"] == ClaimState.CLAIMED.value


async def test_a_day_before_the_last_claimed_one_is_never_claimed(world):
    await world.programme()
    world.clock.now = MORNING + timedelta(days=1)
    await world.tick({}, {})
    world.clock.now = MORNING                             # a clock that went back a day
    back, _ = await world.tick({}, {})
    assert back["claimed_before"] == 1 and world.claim(DAY) is None and len(world.dispatch.calls) == 1


async def test_only_running_programmes_of_active_users_are_ticked(world):
    await world.programme()
    await world.project("toy-closed", archived=True)
    await world.project("toy-unbound", bound=None)
    await world.project("toy-goal", template="goal")
    await world.user("u-locked", active=False)
    await world.project(user_id="u-locked")
    await world.user("u-no-account", account=None)
    await world.project(user_id="u-no-account")
    answer, _ = await world.tick({}, {})
    assert answer["programmes"] == 1 and answer["enqueued"] == 1
    assert [c["payload"]["slug"] for c in world.dispatch.calls] == [SLUG]


async def test_a_failing_programme_is_counted_and_the_others_go_on(world, monkeypatch):
    await world.programme()
    await world.programme("toy-second")
    real = world.store.read_projection

    async def read(user_id, slug, *args, **kwargs):
        if slug == SLUG:
            raise RuntimeError("toy read failed")
        return await real(user_id, slug, *args, **kwargs)

    monkeypatch.setattr(world.store, "read_projection", read)
    answer, status = await world.tick({}, {})
    assert status == 200 and answer["failed"] == 1 and answer["enqueued"] == 1
    assert [c["payload"]["slug"] for c in world.dispatch.calls] == ["toy-second"]



async def test_a_re_enqueue_whose_name_is_taken_releases_the_claim_again(world):
    """The real queue adapter over a client that refuses a used name (Cloud Tasks' ALREADY_EXISTS): a re-claim after a
    release whose task name the queue still holds enqueues nothing, so the claim goes back to `released` for a later
    tick, never left `claimed` with no task."""
    from src.services.coaching.day_tick_task import DayTickTask
    from tests.support.recording_task_queue import make_task_queue
    queue, client = make_task_queue()
    tick = DayTickTask(world.users, world.projects, world.store, world.registry, queue, DEADLINE, clock=world.clock)
    await world.programme()
    assert (await tick({}, {}))[0]["enqueued"] == 1
    assert await world.store.mark_day(USER, SLUG, DAY, ClaimState.CLAIMED, ClaimState.RELEASED)
    again, status = await tick({}, {})
    assert status == 200 and again["name_taken"] == 1 and again["enqueued"] == 0
    assert world.claim()["state"] == ClaimState.RELEASED.value and world.claim()["attempt"] == 2
    assert [t for t, _ in client.worker_tasks()] == ["coaching_day"]
