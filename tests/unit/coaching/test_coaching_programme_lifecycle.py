"""Hook 5's kernel part (`ProgrammeLifecycle`, COACHING_PLATFORM_RFC §5.7 row 5) over the engine's world: the root a
create writes and what a repeat of it keeps, the first day in the owner's zone, the refused reopen, and the projects
that are no programme."""
from datetime import date, datetime, timezone

import pytest

from src.domain.coaching_hooks import LifecycleEvent, LifecycleRefusal, joined_lifecycle
from src.services.coaching.programme_lifecycle import ProgrammeLifecycle
from tests.unit.coaching.day_world import EMPTY, MORNING, SLUG, USER, DayWorld

CREATED, CLOSED, REOPENED = LifecycleEvent.CREATED, LifecycleEvent.CLOSED, LifecycleEvent.REOPENED


@pytest.fixture
async def world(kit_db):
    w = DayWorld(kit_db)
    await w.user()
    await w.project()
    return w


def hook(world, registry=None):
    return ProgrammeLifecycle(world.registry if registry is None else registry, world.store, world.users,
                              clock=world.clock).lifecycle


async def project(world, slug=SLUG):
    return await world.projects.get_project(USER, slug)


async def test_a_create_writes_the_programmes_root(world):
    assert await hook(world)(CREATED, await project(world)) is None
    root = await world.store.read_root(USER, SLUG)
    assert (root.package, root.form_version, root.created_at, root.start_on) == ("toy", 1, MORNING, date(2027, 3, 8))


@pytest.mark.parametrize("now, first_day", [
    (datetime(2027, 3, 8, 23, 30, tzinfo=timezone.utc), date(2027, 3, 8)),    # 00:30 in Berlin: still the 8th's day
    (datetime(2027, 3, 9, 3, 30, tzinfo=timezone.utc), date(2027, 3, 9)),     # 04:30 in Berlin: past the cut
])
async def test_the_first_day_is_the_owners_client_day(world, now, first_day):
    world.clock.now = now
    await hook(world)(CREATED, await project(world))
    assert (await world.store.read_root(USER, SLUG)).start_on == first_day


async def test_a_create_repeated_on_another_day_keeps_the_first_root(world):
    await hook(world)(CREATED, await project(world))
    first = await world.store.read_root(USER, SLUG)
    world.clock.now = datetime(2027, 3, 11, 12, 0, tzinfo=timezone.utc)
    await hook(world)(CREATED, await project(world))
    assert await world.store.read_root(USER, SLUG) == first


@pytest.mark.parametrize("zone, error", [("Nowhere/Known", ValueError), (None, LookupError)])
async def test_a_first_day_that_cannot_be_known_is_never_guessed(world, monkeypatch, zone, error):
    if zone is None:
        async def nobody(_user_id):
            return None
        monkeypatch.setattr(world.users, "get_user", nobody)
    else:
        user = await world.users.get_user(USER)
        user.config.timezone = zone
        await world.users.update_user_fields(user, ("config.timezone",))
    with pytest.raises(error):
        await hook(world)(CREATED, await project(world))
    assert await world.store.read_root(USER, SLUG) is None


async def test_a_reopen_without_a_root_is_refused_with_the_reason_and_one_with_a_root_is_not(world):
    refusal = await hook(world)(REOPENED, await project(world))
    assert refusal == LifecycleRefusal("it was made before toy projects had a programme, so it has no course to go on "
                                       "with; create a new project instead")
    assert await world.store.read_root(USER, SLUG) is None
    await world.root()
    assert await hook(world)(REOPENED, await project(world)) is None


async def test_a_close_leaves_the_programme_as_it_is(world):
    await world.root()
    before = await world.store.read_root(USER, SLUG)
    assert await hook(world)(CLOSED, await project(world)) is None
    assert await world.store.read_root(USER, SLUG) == before


@pytest.mark.parametrize("event", list(LifecycleEvent))
async def test_a_project_of_no_registered_type_costs_no_read_and_no_write(world, monkeypatch, event):
    async def never(*_args, **_kwargs):
        raise AssertionError("the store was asked")
    await world.project("toy-shed", template="goal")
    ordinary, unregistered = await project(world, "toy-shed"), await project(world)
    for target, name in ((world.users, "get_user"), (world.store, "read_root"), (world.store, "create_root")):
        monkeypatch.setattr(target, name, never)
    assert await hook(world)(event, ordinary) is None
    assert await hook(world, EMPTY)(event, unregistered) is None


def _part(told, name, refuses=()):
    async def lifecycle(event, _project):
        told.append((name, event))
        return LifecycleRefusal(name) if event in refuses else None
    return lifecycle


async def test_the_two_parts_of_the_hook_are_both_told_and_a_refused_reopen_stops_at_the_first(world):
    told, target = [], await project(world)
    both = joined_lifecycle(_part(told, "kernel", refuses=(REOPENED, CLOSED)), _part(told, "type"))
    assert await both(CREATED, target) is None
    assert await both(CLOSED, target) == LifecycleRefusal("kernel")
    assert await both(REOPENED, target) == LifecycleRefusal("kernel")
    assert told == [("kernel", CREATED), ("type", CREATED), ("kernel", CLOSED), ("type", CLOSED), ("kernel", REOPENED)]
    own = joined_lifecycle(_part(told, "kernel"), _part(told, "type", refuses=(REOPENED,)))
    assert await own(REOPENED, target) == LifecycleRefusal("type")


async def test_an_open_project_without_a_root_gets_no_channel_by_the_words_of_a_refused_reopen(world):
    refusal = await hook(world)(LifecycleEvent.BOUND, await project(world))
    assert refusal is not None and refusal == await hook(world)(REOPENED, await project(world))
    await world.root()
    assert await hook(world)(LifecycleEvent.BOUND, await project(world)) is None
    told = []
    both = joined_lifecycle(_part(told, "kernel", refuses=(LifecycleEvent.BOUND,)), _part(told, "type"))
    assert await both(LifecycleEvent.BOUND, await project(world)) == LifecycleRefusal("kernel")
    assert told == [("kernel", LifecycleEvent.BOUND)]
