"""What counts as a sitting held and as a day missed (COACHING_PLATFORM_RFC §5.4.6), and the day task's last look before it
sends: a sitting that code alone opened, a daily message that cannot invite, a client who writes while the day is being
made ready. Every text is a neutral "toy" string."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.day_hold import HeldBy, holds
from src.domain.coaching.facts import Facts
from src.domain.coaching.names import AVAILABILITY, FALLBACK, ClaimState, KernelCloser, SittingStatus
from src.domain.coaching.sitting_day import can_invite, missed_days, sitting_day
from src.domain.coaching.sitting_plan import PlanPart, SittingPlan
from src.domain.coaching.store_calls import SittingChange
from src.services.coaching.programme_reader import ProgrammeReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, closed, sitting, value
from tests.unit.coaching.day_world import DAY, MORNING, START, WINDOW, DayWorld

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
PLAN = SittingPlan(at=MORNING, why="toy reason", parts=(PlanPart("p1", "toy part", "toy text"),))
MINUTE = timedelta(minutes=1)


def _by_code(on=DAY, seq=1, **more):
    return replace(sitting(seq, on), origin=FALLBACK, **more)


async def _world(kit_db, **parts) -> DayWorld:
    world = DayWorld(kit_db)
    await world.user()
    await world.project()
    await world.root()
    await world.availability(**{"window": WINDOW, "sittings": DAYS, **parts})
    return world


async def _wrote(world, at) -> None:
    assert await world.projects.mark_owner_turn_started(USER, SLUG, at)


# ----------------------------------------------------------------------------- a sitting code alone opened


@pytest.mark.parametrize("record, held", [
    (_by_code(), None), (_by_code(plan=PLAN), HeldBy.OPEN_SITTING), (sitting(1, DAY), HeldBy.OPEN_SITTING),
])
def test_a_sitting_code_opened_holds_nothing_until_it_is_planned(record, held):
    assert holds(DAY, MORNING, None, (record,), 30) is held
    assert holds(DAY, MORNING, MORNING - MINUTE, (_by_code(),), 30) is HeldBy.TALK


async def test_a_phrase_saved_at_noon_leaves_the_day_its_message_and_its_invitation(kit_db):
    world = await _world(kit_db)
    await world.kit.open(_by_code())
    await _wrote(world, MORNING - 5 * MINUTE)
    assert (await world.tick({}, {}))[0]["held"] == 1                          # the talk itself is still guarded
    world.clock.now = MORNING + timedelta(hours=1)
    assert (await world.tick({}, {}))[0]["enqueued"] == 1
    assert (await world.day_task(world.payload(), {}))[0] == {"row": "practice", "delivered": True}
    assert world.notify.lines[-1].startswith("sitting offer:") and world.claim()["invited"] is True


@pytest.mark.parametrize("record, closer, missed", [
    (_by_code(), KernelCloser.DAY_END.value, 1), (_by_code(), KernelCloser.PAUSE.value, 1),
    (_by_code(), "toy:close", 0),                          # the coach closed it: held, though nobody had opened it
    (_by_code(plan=PLAN), KernelCloser.DAY_END.value, 0), (sitting(1, DAY), KernelCloser.DAY_END.value, 0),
])
async def test_a_day_with_no_more_than_that_is_a_missed_one(kit_db, record, closer, missed):
    world = await _world(kit_db)
    await world.run_day()
    await world.kit.open(record)
    await world.store.sitting_conditional(USER, SLUG, record.envelope.id, SittingStatus.OPEN,
                                          lambda stored, line: SittingChange(replace(closed(stored), closed_by=closer)))
    day = DAY + timedelta(days=1)
    facts = (await world.reader.read(USER, SLUG, toy.PACKAGE, day, START)).facts
    assert missed_days(facts, START, START) == (DAY,) * missed
    assert sitting_day(facts, START).missed_in_a_row == missed


# ----------------------------------------------------------------------------- a message that cannot invite


@pytest.mark.parametrize("parts, counted", [
    ({}, False), ({"daily_message": "lighter"}, False), ({"daily_message": "off"}, True), ({"window": None}, True),
])
async def test_an_agreed_day_is_missed_without_an_invitation_only_where_none_can_come(kit_db, parts, counted):
    held = {"window": WINDOW, **parts}
    world = DayWorld(kit_db)
    await world.user()
    await world.project()
    await world.root()
    await world.availability(sittings=("monday",), **{k: v for k, v in held.items() if v is not None})
    day = DAY + timedelta(days=1)
    engine = (await world.reader.read(USER, SLUG, toy.PACKAGE, day, START)).facts
    chat = await ProgrammeReader(world.store, world.registry, {toy.PACKAGE: world.services}).read(
        USER, SLUG, toy.PACKAGE, day, START, state=True)
    assert (engine.invited_days is None) is counted and (DAY in missed_days(engine, START, START)) is counted
    assert (DAY in chat.facts.standing.missed) is counted
    assert can_invite(engine, "on") is not counted


@pytest.mark.parametrize("chosen, on, off", [(None, True, False), ("lighter", True, True), ("off", False, False)])
def test_the_types_own_default_stands_until_the_client_chose(chosen, on, off):
    parts = {"window": WINDOW, **({"daily_message": chosen} if chosen else {})}
    facts = Facts(DAY, values={AVAILABILITY: tuple(value(f"val-{n}", AVAILABILITY, {"value": said}, key=key)
                                                   for n, (key, said) in enumerate(parts.items()))})
    assert (can_invite(facts, "on"), can_invite(facts, "off")) == (on, off)


# ----------------------------------------------------------------------------- the claims read


async def test_the_claims_are_read_back_to_the_last_sitting_held_and_no_further(kit_db):
    world = await _world(kit_db)
    for back in (5, 4, 3, 2, 1):
        await world.run_day(DAY - timedelta(days=back))
    sat = DAY - timedelta(days=3)
    await world.kit.open(sitting(1, sat))
    await world.kit.close(closed(sitting(1, sat)))
    await world.kit.open(_by_code(DAY - timedelta(days=1)))                    # no sitting held: the walk goes on past it
    read = await world.reader.read(USER, SLUG, toy.PACKAGE, DAY, START)
    assert read.facts.invited_days == {DAY - timedelta(days=n) for n in (1, 2, 3)}
    assert sitting_day(read.facts, START).missed_in_a_row == 2


# ----------------------------------------------------------------------------- the last look before the message


@pytest.mark.parametrize("while_", ["settle", "agents"])
async def test_a_client_who_writes_while_the_day_is_made_ready_is_not_spoken_into(kit_db, monkeypatch, while_):
    world = await _world(kit_db)
    late = []

    async def writes(*args) -> None:
        if not late:
            late.append(True)
            await _wrote(world, MORNING)

    monkeypatch.setattr(world.day_task, "_settle" if while_ == "settle" else "_ensure_agents", writes)
    await world.claimed()
    assert await world.day_task(world.payload(), {}) == ({"skipped": "held"}, 200)
    assert late and world.notify.calls == [] and world.counted() == []
    assert world.claim()["state"] == ClaimState.RELEASED.value
    world.clock.now = MORNING + timedelta(hours=1)
    assert (await world.tick({}, {}))[0]["enqueued"] == 1
    assert (await world.day_task(world.payload(), {}))[0]["delivered"] is True


@pytest.mark.parametrize("change, answer, state", [
    ("clock", "too_late", ClaimState.SENT), ("sitting", "held", ClaimState.RELEASED),
    ("unbound", "not_a_running_programme", ClaimState.SENT),
])
async def test_the_last_look_sees_whatever_changed_meanwhile(kit_db, monkeypatch, change, answer, state):
    world = await _world(kit_db)

    async def slow(user_id) -> None:
        if change == "clock":
            world.clock.now = MORNING + timedelta(hours=13)
        elif change == "sitting":
            await world.kit.open(sitting(1, DAY))
        else:
            await world.projects.set_bound_channel(USER, SLUG, None)

    monkeypatch.setattr(world.day_task, "_ensure_agents", slow)
    await world.claimed()
    assert await world.day_task(world.payload(), {}) == ({"skipped": answer}, 200)
    assert world.notify.calls == [] and world.counted() == [] and world.claim()["state"] == state.value
