"""An agreed sitting day is reason enough for the day's message (COACHING_PLATFORM_RFC §5.4.6): the day task over the store
kit, with a toy type whose box has no practice to give. Every text is a neutral "toy" string."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.agent import AgentStatus
from src.domain.coaching.anchors import Anchors, with_record
from src.domain.coaching.day_message import day_event, day_message_of
from src.domain.coaching.day_message_texts import (INTAKE_NOT_THROUGH, NEXT_UNIT_UNPLANNED, NO_UNIT_PLAN, OFFER_BARE_LINE,
                                                    OFFER_INSTEAD_LINE, OFFER_LINE, UNIT_OVER)
from src.domain.coaching.day_plan import DayLine, DayPlan, DayRow, SittingDay
from src.domain.coaching.facts import Facts
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.sitting_day import instead_of_line, missed_days, sitting_day
from src.domain.coaching.validation import TypeAssets
from src.domain.notify_result import NotifyResult
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, sitting, value
from tests.unit.coaching.day_world import DAY, START, DayWorld
from tests.unit.coaching.write_world import World, item

_BASE = toy.descriptor()
QUIET = CoachingRegistry.build([TypeRegistration(
    replace(_BASE, boxes=tuple(replace(box, compose=lambda facts, plan: ()) for box in _BASE.boxes)),
    assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
OFFER = OFFER_LINE.format(what='"toy lean"')


async def _course(kit_db, *lines, **parts):
    """A running course of the quiet type with a unit plan of `lines`, agreed on Mondays; DAY is one."""
    world = DayWorld(kit_db, registry=QUIET)
    await world.programme(**{"sittings": ("monday",), **parts})
    writer = World(kit_db)
    writer.writes = CoachingWriteService(world.store, QUIET, writer.dispatch.dispatch, clock=writer.clock)
    if lines:
        answer = await writer.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=list(lines),
                                                      in_force=True, why="correction: toy reason"))
        assert not answer.failed, answer.text
    return world


@pytest.mark.parametrize("line, offer", [
    ({"what": "toy lean", "sides": ["left"]}, OFFER), ({"sides": ["left"]}, OFFER_BARE_LINE),
    ({"what": "  ", "sides": ["left"]}, OFFER_BARE_LINE),
])
async def test_the_invitation_goes_alone_with_its_theme_when_the_line_names_one_and_once(kit_db, line, offer):
    world = await _course(kit_db, line)
    answer, status = await world.run_day()
    assert (answer, status) == ({"row": "practice", "delivered": True}, 200)
    assert world.notify.lines == ("row: practice", offer)
    again, _ = await world.day_task(world.payload(), {})
    assert again == {"skipped": "claim_not_waiting"} and len(world.notify.calls) == 1


async def test_a_day_that_is_not_agreed_sends_nothing_for_a_type_with_nothing_to_give(kit_db):
    world = await _course(kit_db, {"what": "toy lean"}, sittings=("friday",))
    answer, _ = await world.run_day()
    assert answer == {"skipped": "row practice, no box"} and world.notify.calls == []


async def test_the_day_is_silent_once_the_sitting_was_held(kit_db):
    world = await _course(kit_db, {"what": "toy lean"})
    await world.kit.open(sitting(1, DAY))
    await world.kit.close(sitting(1, DAY))
    answer, _ = await world.run_day()
    assert answer == {"skipped": "row nothing"} and world.notify.calls == []


async def test_a_pause_keeps_the_day_silent(kit_db):
    paused = await _course(kit_db, {"what": "toy lean"})
    await paused.pause(DAY - timedelta(days=2))
    assert (await paused.run_day())[0] == {"skipped": "row nothing"} and paused.notify.calls == []


async def test_the_daily_message_turned_off_keeps_the_day_silent(kit_db):
    world = await _course(kit_db, {"what": "toy lean"}, daily_message="off")
    assert (await world.run_day())[0] == {"skipped": "row nothing"} and world.notify.calls == []


@pytest.mark.parametrize("silent, sends", [(4, True), (9, False), (10, False)])     # smaller, the comeback day, quiet
async def test_the_ladder_holds_for_the_invitation_as_for_any_message(kit_db, silent, sends):
    world = await _course(kit_db, {"what": "toy lean"})
    await world.contact(DAY - timedelta(days=silent))
    await world.run_day()
    assert len(world.notify.calls) == (1 if sends else 0)


@pytest.mark.parametrize("offer", [OFFER, OFFER_BARE_LINE])
def test_the_run_reads_either_invitation_back_from_its_event(offer):
    said = day_message_of(("row: practice", "toy practice", offer))
    assert said is not None and said.row is DayRow.PRACTICE and said.lines == (DayLine.SITTING_OFFER,)


@pytest.mark.parametrize("lines", [(), (DayLine.SITTING_OFFER,), (DayLine.SITTING_OFFER, DayLine.RE_ASK)])
def test_the_run_reads_from_its_event_that_the_message_is_a_smaller_one(lines):
    sitting_ = SittingDay(agreed_today=True, next_line="toy line")
    for smaller in (True, False):
        _, event = day_event(DayPlan(DayRow.PRACTICE, lines, smaller=smaller), ("toy practice",), sitting_)
        said = day_message_of(event)
        assert (said.lines, said.smaller, said.small) == (lines, smaller, smaller)
    assert day_message_of(("row: welcome", "toy start")).small


def test_an_agreed_day_is_missed_only_when_its_message_invited_and_no_sitting_was_held():
    agreed = value("val-1", "availability", {"value": ("monday", "tuesday")}, DAY - timedelta(days=40), key="sittings")
    today, monday, tuesday = DAY + timedelta(days=2), DAY, DAY + timedelta(days=1)
    for invited, sat, missed in (((), (), ()), ((monday, tuesday), (), (monday, tuesday)), ((tuesday,), (), (tuesday,)),
                                 ((monday, tuesday), (tuesday,), (monday,))):
        facts = Facts(day=today, values={"availability": (agreed,)}, invited_days=frozenset(invited),
                      sittings=tuple(sitting(1, on) for on in sat))
        assert missed_days(facts, DAY - timedelta(days=40), DAY - timedelta(days=5)) == missed
        in_a_row = 0 if tuesday in sat else len(missed)
        assert sitting_day(facts, DAY - timedelta(days=5)).missed_in_a_row == in_a_row


async def test_an_agreed_day_with_no_line_ahead_says_what_stands_instead(kit_db):
    world = await _course(kit_db)
    assert (await world.run_day())[0] == {"row": "practice", "delivered": True}
    assert world.notify.lines == ("row: practice", OFFER_INSTEAD_LINE.format(instead=INTAKE_NOT_THROUGH))
    said = day_message_of(world.notify.lines)
    assert said is not None and said.lines == (DayLine.SITTING_OFFER,)


@pytest.mark.parametrize("in_progress, result, intake, said", [
    (True, False, True, UNIT_OVER), (True, True, True, UNIT_OVER), (False, True, True, NEXT_UNIT_UNPLANNED),
    (False, False, True, NO_UNIT_PLAN), (False, False, False, INTAKE_NOT_THROUGH),
])
def test_what_stands_instead_of_a_line_is_told_by_the_records(in_progress, result, intake, said):
    exit_ = value("val-9", "bound_for", {"value": "plan"}, DAY, by="intake")
    values = {"unit_result": (value("val-8", "unit_result", {"unit": "u0", "result": "met"}, DAY),)} if result else {}
    anchors = {"bound_for": with_record(Anchors(), exit_)} if intake else {}
    assert instead_of_line(Facts(day=DAY, values=values, anchors=anchors), in_progress) == said


async def test_the_claim_keeps_whether_the_client_was_invited_and_only_such_a_day_counts_as_missed(kit_db):
    """Monday invited, Tuesday held by nothing but never delivered, Wednesday the day the question comes."""
    world = await _course(kit_db, {"what": "toy lean"}, sittings=("monday", "tuesday"))
    await world.run_day()
    assert world.claim()["invited"] is True
    world.notify.result = NotifyResult(delivered=False, agent_status=AgentStatus.FAILED, turn_started=True)
    await world.run_day(DAY + timedelta(days=1))
    assert not world.claim(DAY + timedelta(days=1)).get("invited")
    read = await world.reader.read(USER, SLUG, toy.PACKAGE, DAY + timedelta(days=2), START)
    assert read.facts.invited_days == {DAY}
    assert sitting_day(read.facts, START).missed_in_a_row == 1


async def test_the_comeback_day_is_passed_over_as_the_welcome_is(kit_db):
    world = await _course(kit_db, {"what": "toy lean"})
    await world.contact(DAY - timedelta(days=9))
    await world.run_day()
    read = await world.reader.read(USER, SLUG, toy.PACKAGE, DAY + timedelta(days=1), START)
    assert missed_days(read.facts, START, START) == ()
