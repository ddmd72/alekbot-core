"""The sitting rule, applied (`src/domain/coaching/sittings.py`, COACHING_PLATFORM_RFC §5.3.2, ruling 12), over the
toy's session box."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.names import Actor, KernelCloser, Outcome, SittingStatus
from src.domain.coaching.records import (Amendment, EvidenceRecord, EvidenceSource, PlanRecord, SittingLine)
from src.domain.coaching.sittings import (NOT_ACTIVE, Act, Amend, Feed, NewSitting, SittingRead, advance, amended,
                                          amendment_problems, close_for_pause, closed, late_report, open_decision, settle)
from src.domain.coaching.store_calls import PointerMark
from tests.fixtures.coaching_types import toy
from tests.fixtures.coaching_types.toy import LINES, RULE, SESSION

from .kit import DAY, NOON, env, sitting

BOX = toy.descriptor().box(SESSION)      # record fields: drills (integer), felt (steady · shaky)
BOXES = {SESSION: BOX}


def _drills(count, on=DAY):
    """What was read for a sitting of `on` that holds `count` drills."""
    return SittingRead(evidence=tuple(EvidenceRecord(
        replace(env(f"ev-{n + 1}", "evidence", on=on), at=NOON), "toy:drill", {}, EvidenceSource("turn"))
        for n in range(count)))


def _act(closer="toy:close"):
    return Act(closer, NOON)


def _moved(pointer, outcome):
    """The pointer's line after a sitting of that line closed by the toy with `outcome`, in the toy's plan."""
    line = SittingLine("plan-1", 1, "u1", 1, pointer or LINES[0])
    plan = PlanRecord(env("plan-1", "plan"), "unit_plan", "u1", 1, outline=({}, {}, {}))
    drills = {Outcome.DONE: 2, Outcome.PARTIAL: 1}[outcome]
    judged = closed(sitting(SESSION, 1, line=line), BOX, _act(), replace(_drills(drills), plan=plan))
    mark = PointerMark(pointer, "plan-1", 1, 1) if pointer else None
    after = advance(RULE, mark, judged, None) or mark
    return after.line if after is not None else None


def test_two_sittings_of_one_box_on_one_day_get_two_sequence_numbers():
    first = open_decision((), SESSION, DAY, active=True)
    assert first == NewSitting(f"{DAY.isoformat()}:{SESSION}:1", 1)
    done = replace(sitting(SESSION, 1), status=SittingStatus.CLOSED)
    assert open_decision((done,), SESSION, DAY, active=True) == NewSitting(f"{DAY.isoformat()}:{SESSION}:2", 2)
    assert open_decision((done,), SESSION, DAY + timedelta(days=1), active=True).seq == 1


def test_a_second_opener_feeds_the_open_record_and_a_paused_programme_opens_nothing():
    open_one = sitting(SESSION, 1)
    assert open_decision((open_one,), SESSION, DAY, active=True) == Feed(open_one.envelope.id)
    assert open_decision((), SESSION, DAY, active=False) == NOT_ACTIVE


def test_the_box_rule_decides_the_outcome_and_what_was_done():
    record = closed(sitting(SESSION, 1), BOX, _act(), _drills(2)).record
    assert (record.status, record.outcome, record.closed_by, record.record) == (
        SittingStatus.CLOSED, Outcome.DONE, "toy:close", {"drills": 2})
    assert closed(sitting(SESSION, 1), BOX, _act(), _drills(1)).record.outcome is Outcome.PARTIAL


def test_settle_closes_only_what_an_ended_day_left_open():
    yesterday = replace(sitting(SESSION, 1, on=DAY - timedelta(days=1)), opened_at=NOON - timedelta(days=1))
    today = sitting(SESSION, 1)
    reads = {yesterday.envelope.id: _drills(1, on=DAY - timedelta(days=1))}
    shut = [j.record for j in settle((yesterday, today), DAY, BOXES, NOON, reads)]
    assert [s.envelope.id for s in shut] == [yesterday.envelope.id]
    assert (shut[0].closed_by, shut[0].outcome) == (KernelCloser.DAY_END.value, Outcome.PARTIAL)
    assert settle((yesterday,), DAY, BOXES, NOON)[0].record.outcome is Outcome.UNKNOWN


def test_a_pause_starting_today_closes_the_days_open_sittings_partial():
    shut = close_for_pause((sitting(SESSION, 1), sitting(SESSION, 1, on=DAY - timedelta(days=1))), DAY, BOXES,
                           _act("pause"), {})
    assert [(s.performed_on, s.outcome, s.closed_by) for s in shut] == [(DAY, Outcome.PARTIAL, "pause")]


def test_a_late_report_amends_the_days_latest_record_or_opens_one():
    first, second = replace(sitting(SESSION, 1), status=SittingStatus.CLOSED), sitting(SESSION, 2)
    assert late_report((first, second), SESSION, DAY) == Amend(second.envelope.id)
    assert late_report((first,), SESSION, DAY - timedelta(days=2)).seq == 1


def test_the_pointer_moves_only_to_a_line_of_the_unit_plan_in_force():
    assert _moved(None, Outcome.DONE) == "u1:l1"
    assert _moved("u1:l1", Outcome.PARTIAL) == "u1:l2"   # the toy always moves
    assert _moved("u1:l3", Outcome.DONE) == "u1:l3"      # past the plan: it stays


LATER = NOON + timedelta(days=1)


def _late(record, actor=Actor.COACH_TURN, why="they said so the next day"):
    return Amendment(DAY, LATER, actor, record, why)


def _unknown():
    return closed(sitting(SESSION, 1, on=DAY - timedelta(days=1)), BOX, _act("day_end")).record


def _amended(record, amendment, drills=0):
    done = amended(record, BOX, amendment, Act(None, LATER), _drills(drills, on=DAY - timedelta(days=1)))
    return done if isinstance(done, tuple) else done.record


def test_a_coach_amendment_reruns_the_boxs_outcome_over_what_the_sitting_holds():
    late = _late({"drills": 2, "felt": "steady"})
    record = _amended(_unknown(), late, 2)
    assert (record.outcome, record.record, record.amendments) == (Outcome.DONE, {"drills": 2, "felt": "steady"},
                                                                  (late,))


def test_a_code_amendment_keeps_the_outcome_and_none_clears_a_field():
    first = _amended(_unknown(), _late({"felt": "shaky"}), 1)
    record = _amended(first, _late({"felt": None}, actor=Actor.CODE, why=""), 2)
    assert record.outcome is Outcome.PARTIAL and record.record == {"drills": 0} and len(record.amendments) == 2


@pytest.mark.parametrize("record, why, problems", [
    ({"drills": 2, "felt": "steady"}, "late report", ()),
    ({"felt": None}, "late report", ()),                                     # None clears a field
    ({}, "late report", ("an amendment adds at least one field",)),
    ({"laps": 2}, "late report", ("field 'laps' is not declared",)),
    ({"drills": 2.0}, "late report", ("field 'drills' takes integer, got 2.0",)),
    ({"felt": "dizzy"}, "late report", ("field 'felt' takes enum of steady, shaky, got 'dizzy'",)),
    ({"drills": 1}, " ", ("a coach amendment needs its why",)),
])
def test_an_amendment_is_checked_against_its_box(record, why, problems):
    assert amendment_problems(_late(record, why=why), BOX) == problems


def test_an_amendment_outside_the_boxs_fields_or_of_an_open_sitting_is_refused():
    assert _amended(_unknown(), _late({"laps": 3})) == ("field 'laps' is not declared",)
    assert _amended(sitting(SESSION, 1), _late({"drills": 1})) == ("an open sitting is fed, not amended",)
