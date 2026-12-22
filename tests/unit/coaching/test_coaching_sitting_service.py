"""The sitting interface (COACHING_PLATFORM_RFC §5.3.2): `SittingService` over the store kit with the toy type's held
session box. Sequence numbers per box and client day, a second opener feeding the open record, the refusal while not
active, the close by the box's rule with the pointer moved only to a line in force, `settle` closing the ended days and
replaying the after-write mirrors, and the late report."""
from datetime import date, timedelta

import pytest

from src.domain.coaching.names import Outcome, SittingStatus
from src.domain.coaching.records import SittingRecord
from tests.fixtures.coaching_types import toy
from tests.unit.coaching.write_world import DAY, World, item

YESTERDAY = DAY - timedelta(days=1)


@pytest.fixture
def world(kit_db):
    return World(kit_db)


async def _unit_in_force(world: World) -> None:
    outline = [{"drill": "stand"}, {"drill": "heel walk"}, {"drill": "hop"}]
    answer = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True),
                               run=world.run(turn="t-plan"))
    assert not answer.failed, answer.text


async def _drills(world: World, *reps: int, turn: str = "t-1", days: int = 0) -> None:
    for n, count in enumerate(reps):
        answer = await world.write("sitting", item("observe", kind="toy:drill", fields={"reps": count}),
                                   run=world.run(turn=f"{turn}-{n}", days=days))
        assert not answer.failed, answer.text


async def test_a_new_record_takes_the_next_sequence_of_its_box_on_its_client_day(world):
    run = world.run()
    first = await world.sittings.open(run, toy.SESSION, "chat", "u1:l1", DAY)
    fed = await world.sittings.open(run, toy.SESSION, "toy:phone", "u1:l1", DAY)
    assert isinstance(first, SittingRecord) and fed == first          # a second opener feeds the open record
    await world.sittings.close(run, toy.SESSION, "toy:close", {})
    second = await world.sittings.open(run, toy.SESSION, "chat", "u1:l2", DAY)
    assert [first.envelope.id, second.envelope.id] == ["2027-03-08:toy:session:1", "2027-03-08:toy:session:2"]
    stored = world.raw("coaching_sittings")[second.envelope.id]
    assert (stored["seq"], stored["by"], stored["actor"], stored["status"]) == (2, "sitting", "code", "open")


@pytest.mark.parametrize("box, origin, reason", [
    (toy.CHECKIN, "chat", "makes no sittings"),
    ("toy:nap", "chat", "no box toy:nap"),
    (toy.SESSION, "intake", "is not opened from intake"),
])
async def test_an_opener_the_box_does_not_take_is_refused(world, box, origin, reason):
    answer = await world.sittings.open(world.run(), box, origin, "u1:l1", DAY)
    assert isinstance(answer, str) and reason in answer and world.raw("coaching_sittings") == {}


async def test_no_sitting_opens_while_the_programme_is_paused(world):
    await world.write("pause", item("add", attribute="pauses", fields={
        "start": "2027-03-07", "break_kind": "toy:travel", "practice": "none", "contact": "unsaid"}))
    answer = await world.sittings.open(world.run(), toy.SESSION, "chat", "u1:l1", DAY)
    assert answer == "a sitting opens only while the programme is active"
    assert world.raw("coaching_sittings") == {}


async def test_a_close_runs_the_boxs_rule_over_the_evidence_since_it_opened_and_moves_the_pointer(world):
    await _unit_in_force(world)
    await _drills(world, 5, turn="t-before")                  # before the sitting: not the sitting's
    run = world.run()
    await world.sittings.open(run, toy.SESSION, "chat", "u1:l1", DAY)
    await _drills(world, 12, 10)
    shut = await world.sittings.close(run, toy.SESSION, "toy:close", {"felt": "steady"})
    assert isinstance(shut, SittingRecord)
    assert (shut.status, shut.outcome, shut.closed_by, dict(shut.record)) == (SittingStatus.CLOSED, Outcome.DONE,
                                                                             "toy:close", {"drills": 2})
    assert world.raw("coaching_current")["_pointer"] == {"line": "u1:l2"}


async def test_the_pointer_never_moves_to_a_line_the_unit_plan_in_force_does_not_have(world):
    await _unit_in_force(world)
    run = world.run()
    for line in ("u1:l1", "u1:l2", "u1:l3"):
        await world.sittings.open(run, toy.SESSION, "chat", line, DAY)
        await world.sittings.close(run, toy.SESSION, "toy:close", {})
    assert world.raw("coaching_current")["_pointer"] == {"line": "u1:l3"}    # the toy names `u1:l9` past the end


async def test_a_close_with_nothing_open_or_fields_the_box_does_not_take_is_refused(world):
    assert await world.sittings.close(world.run(), toy.SESSION, "toy:close", {}) == "no sitting of toy:session is open"
    await world.sittings.open(world.run(), toy.SESSION, "chat", "u1:l1", DAY)
    refused = await world.sittings.close(world.run(), toy.SESSION, "toy:close", {"felt": "dizzy"})
    assert "field 'felt' takes enum" in refused


async def test_settle_closes_the_sittings_of_ended_days_by_the_box_rule_and_replays_the_mirrors(world):
    yesterday = world.run(days=-1)
    await world.write("toy:retest_check", item("set", attribute="toy:level", fields={"grade": 3}, standing="tested"),
                      run=yesterday)
    opened = await world.sittings.open(yesterday, toy.SESSION, "chat", "u1:l1", YESTERDAY)
    await _drills(world, 12, days=-1)
    today = await world.sittings.open(world.run(), toy.SESSION, "toy:phone", "u1:l1", DAY)
    assert today == opened                         # one record open per box, whatever its day
    world.services.mirrored.clear()
    done = await world.sittings.settle(world.run())
    [closed] = done
    assert (closed.envelope.id, closed.closed_by, closed.outcome) == (opened.envelope.id, "day_end", Outcome.PARTIAL)
    assert world.services.mirrored == [("val-1",)]          # the subscribed attribute's value in force, replayed
    assert await world.sittings.settle(world.run()) == ()   # nothing left open from an ended day


async def test_settle_leaves_todays_open_sitting_open(world):
    opened = await world.sittings.open(world.run(), toy.SESSION, "chat", "u1:l1", DAY)
    assert await world.sittings.settle(world.run()) == ()
    assert world.raw("coaching_sittings")[opened.envelope.id]["status"] == "open"


async def test_a_late_report_amends_that_days_latest_record_and_reruns_its_outcome(world):
    run = world.run(days=-1)
    await world.sittings.open(run, toy.SESSION, "chat", "u1:l1", YESTERDAY)
    shut = await world.sittings.close(run, toy.SESSION, "toy:close", {})
    assert shut.outcome is Outcome.UNKNOWN
    await _drills(world, 9, 11, days=-1)
    amended = await world.sittings.report(world.run(), toy.SESSION, "toy:close", YESTERDAY, {"felt": "shaky"},
                                          "they told me the next morning", "chat", "u1:l1")
    assert isinstance(amended, SittingRecord) and amended.envelope.id == shut.envelope.id
    assert amended.outcome is Outcome.DONE and amended.record["felt"] == "shaky"
    [amendment] = amended.amendments
    assert (amendment.on, amendment.why) == (DAY, "they told me the next morning")


async def test_a_late_report_of_a_day_with_no_record_opens_and_closes_a_new_one(world):
    earlier = date(2027, 3, 5)
    await _drills(world, 9, days=-3)
    report = await world.sittings.report(world.run(), toy.SESSION, "toy:close", earlier, {"felt": "steady"},
                                         "a call held that evening", "chat", "u1:l1")
    assert isinstance(report, SittingRecord) and report.envelope.id == "2027-03-05:toy:session:1"
    assert (report.status, report.outcome, report.recorded_on) == (SittingStatus.CLOSED, Outcome.PARTIAL, DAY)


async def test_a_coach_amendment_without_its_reason_is_refused(world):
    run = world.run(days=-1)
    await world.sittings.open(run, toy.SESSION, "chat", "u1:l1", YESTERDAY)
    await world.sittings.close(run, toy.SESSION, "toy:close", {})
    refused = await world.sittings.report(world.run(), toy.SESSION, "toy:close", YESTERDAY, {"felt": "shaky"}, "",
                                          "chat", "u1:l1")
    assert refused == "a coach amendment needs its why"
