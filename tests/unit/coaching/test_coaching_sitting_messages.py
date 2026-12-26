"""How many messages of the client's a sitting holds (`SittingRecord.messages`, COACHING_PLATFORM_RFC §5.3.2): the one that
opens it, then each that a chat run answers while it is open, whoever closes it. Over the store kit and the toy type."""
import asyncio
from dataclasses import replace

import pytest

from src.composition.coaching_setup import coaching_kernel
from src.domain.coaching.names import SittingStatus
from src.domain.coaching.sittings import heard
from src.domain.coaching_hooks import ProjectRun, ProjectView
from src.domain.project_turn_keys import RECORD_DAY_KEY
from src.domain.turn_identity import TURN_ID_CONTEXT_KEY
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, sitting
from tests.unit.coaching.write_world import DAY, REGISTRY, ROOT, Clock, World

VIEW = ProjectView(slug=SLUG, project_type=toy.PACKAGE)


@pytest.fixture
def world(kit_db):
    return World(kit_db)


def _stored(world: World) -> list:
    return [(doc["status"], doc["messages"]) for _, doc in sorted(world.raw("coaching_sittings").items())]


async def _open(world: World, turn: str = "t-1", **run) -> None:
    answer = await world.sittings.open(world.run(turn=turn, **run), toy.SESSION, "chat", "trial", DAY)
    assert not isinstance(answer, str), answer


async def test_the_message_that_opens_a_sitting_is_its_first_and_each_later_one_is_counted_once(world):
    await _open(world)
    for turn in ("t-1", "t-2", "t-2", "t-3"):           # the opening's own turn, and one that ran a second time
        await world.sittings.heard(world.run(turn=turn))
    assert _stored(world) == [("open", 3)]


async def test_the_count_stands_whoever_closes_the_sitting(world):
    await _open(world)
    await world.sittings.heard(world.run(turn="t-2"))
    await world.sittings.settle(world.run(turn="t-3", days=1))
    await world.sittings.heard(world.run(turn="t-3", days=1))
    assert _stored(world) == [("closed", 2)]


async def test_an_evening_told_of_later_has_no_count(world):
    answer = await world.sittings.report(world.run(turn="t-1"), toy.SESSION, "toy:close", DAY, {}, "told of", "chat", "trial")
    assert not isinstance(answer, str), answer
    assert _stored(world) == [("closed", None)]


async def test_a_sitting_with_no_count_gets_none_and_one_of_an_earlier_day_is_left(world):
    await world.kit.open(sitting(1, on=DAY))            # as one opened before there was a count
    await world.sittings.heard(world.run(turn="t-2"))
    assert _stored(world) == [("open", None)]
    await world.sittings.heard(world.run(turn="t-3", days=1))
    assert _stored(world) == [("open", None)]


async def test_a_run_with_no_turn_counts_nothing_and_reads_nothing(world):
    run = replace(world.run(), turn=None)
    await world.sittings.open(run, toy.SESSION, "chat", "trial", DAY)
    await world.sittings.heard(run)
    assert _stored(world) == [("open", None)]


def test_a_closed_sitting_takes_no_message():
    record = replace(sitting(1, on=DAY), messages=4, status=SittingStatus.CLOSED)
    assert heard(record, "t-9") is record
    assert heard(replace(record, status=SittingStatus.OPEN), "").messages == 4


# ------------------------------------------------------------------------------------------------- the runs that count


def _run(turn: str, owner: bool = True, origin: str = "chat", **context) -> ProjectRun:
    return ProjectRun(user_id=USER, owner_present=owner, context={TURN_ID_CONTEXT_KEY: turn, **context},
                      zone="Europe/Berlin", run_origin=origin, generation=3)


async def _hooks(world: World):
    await world.kit.store.create_root(USER, SLUG, ROOT) if world.kit.raw("coaching_programme") == {} else None
    return coaching_kernel(REGISTRY, world.kit.store, {toy.PACKAGE: toy.ToyServices()}, clock=Clock()).hooks


async def test_a_chat_run_counts_its_message_and_the_runs_code_starts_do_not(world):
    hooks = await _hooks(world)
    await _open(world)
    await hooks.run_start(VIEW, _run("t-2"))
    await hooks.run_start(VIEW, _run("day-1", owner=False, origin="background:coaching_day"))
    await hooks.run_start(VIEW, _run("call-1", owner=False, origin="background:toy_review",
                                     **{RECORD_DAY_KEY: DAY.isoformat()}))
    assert _stored(world) == [("open", 2)]


async def test_a_count_that_fails_costs_the_run_nothing(world, monkeypatch, caplog):
    hooks = await _hooks(world)
    await _open(world)

    async def down(*args, **kwargs):
        raise RuntimeError("toy failure")
    monkeypatch.setattr(world.kit.store, "sitting_conditional", down)
    start = await hooks.run_start(VIEW, _run("t-2"))
    assert start.handlers and _stored(world) == [("open", 1)]
    assert "the message is not counted" in caplog.text


async def test_two_messages_at_once_are_both_counted(world):
    await _open(world)
    await asyncio.gather(*(world.sittings.heard(world.run(turn=f"t-{n}")) for n in (2, 3)))
    assert _stored(world) == [("open", 3)]
