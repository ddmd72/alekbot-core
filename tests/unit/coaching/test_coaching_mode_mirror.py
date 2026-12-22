"""The kernel's mode mirror (`services/coaching/mode_mirror.py`): the value in force of one attribute written as the
project's mode when a unit opens, once, under the mode it read. Over the real project store and coaching store; the
attribute is the toy's, its values the host's mode names of the project's own type."""
from datetime import timedelta

import pytest

from src.domain.coaching.names import UNIT
from src.domain.project import ModeChange
from src.domain.project_mode import ProjectModeEntry
from src.services.coaching.mode_mirror import ModeMirror
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.unit.coaching.day_world import DAY, MORNING, DayWorld

ATTRIBUTE = "toy:level"
FIRST, NEXT = "goal-shaping", "goal-dispatcher"


class ModeWorld(DayWorld):
    """A project in the mode `FIRST`, and the records its mirror reads."""

    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)
        self.written = 0
        self.modes = ModeMirror(self.projects, self.store, clock=lambda: MORNING)

    async def start(self, **project) -> None:
        await self.project(template="goal", **project)
        if not project.get("archived"):
            await self.projects.append_mode(USER, SLUG, ProjectModeEntry(mode=FIRST, since=MORNING, generation=0),
                                            expected_current=None)

    async def said(self, mode, on=DAY, minute=0) -> None:
        self.written += 1
        await self.kit.append(value(f"val-m{self.written}", ATTRIBUTE, {"value": mode}, on, minute))

    async def unit(self, id_="u1", attempt=1, on=DAY, minute=10) -> None:
        self.written += 1
        await self.kit.append(value(f"val-u{self.written}", UNIT, {"id": id_, "attempt": attempt}, on, minute))

    async def carry(self) -> bool:
        return await self.modes.mirror(USER, SLUG, ATTRIBUTE)

    async def mode_history(self):
        return [e.mode for e in (await self.projects.get_project(USER, SLUG)).modes]

    async def mark(self):
        return (await self.store.read_projection(USER, SLUG, (UNIT,))).mirror


@pytest.fixture
def world(kit_db):
    return ModeWorld(kit_db)


async def test_a_unit_opening_brings_the_value_into_the_projects_mode_once(world):
    await world.start()
    await world.said(NEXT)
    await world.unit()
    assert [await world.carry() for _ in range(3)] == [True, False, False]         # settle replays it every run
    assert await world.mode_history() == [FIRST, NEXT]
    entry = (await world.projects.get_project(USER, SLUG)).modes[-1]
    assert (entry.since, entry.generation, entry.proposal) == (MORNING, 0, None)
    mark = await world.mark()
    assert (mark.mode, mark.generation, mark.day) == (NEXT, 0, DAY)


async def test_a_run_start_with_nothing_to_carry_never_reads_the_units_log(world, monkeypatch):
    """The replay runs at every run's start, and the log grows with the programme."""
    async def refused(*args, **kwargs):
        raise AssertionError("the unit's log was read")

    monkeypatch.setattr(world.store, "history", refused)
    await world.start()
    await world.said(FIRST)
    await world.unit()
    assert not await world.carry()                                                  # the project is in that mode already
    await world.said(NEXT, minute=20)
    assert not await world.carry()                                                  # newer than the newest unit record


async def test_a_value_recorded_inside_a_unit_waits_for_the_next_one(world):
    await world.start()
    await world.unit()
    await world.said(NEXT, minute=20)
    assert not await world.carry()
    await world.unit(on=DAY + timedelta(days=2))                                    # the same attempt's plan revised
    assert not await world.carry() and await world.mode_history() == [FIRST]
    await world.unit("u1", 2, on=DAY + timedelta(days=9))                           # a new attempt is a new opening
    assert await world.carry() and await world.mode_history() == [FIRST, NEXT]
    assert (await world.mark()).day == DAY + timedelta(days=9)


async def test_a_value_in_the_openings_own_commit_is_in_force_with_it(world):
    await world.start()
    await world.said(NEXT, minute=10)
    await world.unit(minute=10)
    assert await world.carry()


@pytest.mark.parametrize("mode, unit", [(None, True), (NEXT, False), (FIRST, True)])
async def test_with_nothing_to_mirror_nothing_is_written(world, mode, unit):
    await world.start()
    if mode:
        await world.said(mode)
    if unit:
        await world.unit()
    assert not await world.carry()
    assert await world.mode_history() == [FIRST] and await world.mark() is None


async def test_a_project_closed_or_gone_is_left_alone(world):
    await world.said(NEXT)
    await world.unit()
    assert not await world.carry()
    await world.start(archived=True)
    assert not await world.carry() and await world.mode_history() == []


async def test_a_mode_that_moved_since_it_was_read_is_left_for_the_next_run(world, monkeypatch):
    await world.start()
    await world.said(NEXT)
    await world.unit()
    read = world.projects.get_project

    async def overtaken(user_id, slug):
        project = await read(user_id, slug)
        moved = ProjectModeEntry(mode="goal-mapping", since=MORNING, generation=0)
        assert await world.projects.append_mode(user_id, slug, moved, expected_current=FIRST) is ModeChange.SET
        return project

    monkeypatch.setattr(world.projects, "get_project", overtaken)
    assert not await world.carry()
    monkeypatch.setattr(world.projects, "get_project", read)
    assert await world.mode_history() == [FIRST, "goal-mapping"] and await world.mark() is None
    assert await world.carry() and await world.mode_history() == [FIRST, "goal-mapping", NEXT]
