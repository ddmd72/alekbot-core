"""The sitting rule, applied (`src/domain/coaching/sittings.py`, COACHING_PLATFORM_RFC §5.3.2, ruling 12), over the
toy's session box."""
from dataclasses import replace
from datetime import timedelta

from src.domain.coaching.extension.vocabulary import FieldKind, FieldSpec
from src.domain.coaching.names import Actor, KernelCloser, Outcome, SittingStatus
from src.domain.coaching.records import Amendment
from src.domain.coaching.sittings import (NOT_ACTIVE, Amend, Feed, NewSitting, advance, amended, close_for_pause,
                                          closed, late_report, open_decision, settle)
from tests.fixtures.coaching_types.toy import LINES, RULE, SESSION

from .kit import DAY, NOON, sitting

DRILL = {"kind": "toy:drill"}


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
    record = closed(sitting(SESSION, 1), RULE, "toy:close", (DRILL, DRILL), NOON)
    assert (record.status, record.outcome, record.closed_by, record.record) == (
        SittingStatus.CLOSED, Outcome.DONE, "toy:close", {"drills": 2})
    assert closed(sitting(SESSION, 1), RULE, "toy:close", (DRILL,), NOON).outcome is Outcome.PARTIAL


def test_settle_closes_only_what_an_ended_day_left_open():
    yesterday = sitting(SESSION, 1, on=DAY - timedelta(days=1))
    today = sitting(SESSION, 1)
    shut = settle((yesterday, today), DAY, {SESSION: RULE}, NOON, written={yesterday.envelope.id: (DRILL,)})
    assert [s.envelope.id for s in shut] == [yesterday.envelope.id]
    assert (shut[0].closed_by, shut[0].outcome) == (KernelCloser.DAY_END.value, Outcome.PARTIAL)
    assert settle((yesterday,), DAY, {SESSION: RULE}, NOON)[0].outcome is Outcome.UNKNOWN


def test_a_pause_starting_today_closes_the_days_open_sittings_partial():
    shut = close_for_pause((sitting(SESSION, 1), sitting(SESSION, 1, on=DAY - timedelta(days=1))), DAY, NOON)
    assert [(s.performed_on, s.outcome, s.closed_by) for s in shut] == [(DAY, Outcome.PARTIAL, "pause")]


def test_a_late_report_amends_the_days_latest_record_or_opens_one():
    first, second = replace(sitting(SESSION, 1), status=SittingStatus.CLOSED), sitting(SESSION, 2)
    assert late_report((first, second), SESSION, DAY) == Amend(second.envelope.id)
    assert late_report((first,), SESSION, DAY - timedelta(days=2)).seq == 1


def test_the_pointer_moves_only_to_a_line_of_the_unit_plan_in_force():
    assert advance(RULE, None, Outcome.DONE, {}, LINES) == "u1:l1"
    assert advance(RULE, "u1:l1", Outcome.PARTIAL, {}, LINES) == "u1:l2"   # the toy always moves
    assert advance(RULE, "u1:l3", Outcome.DONE, {}, LINES) == "u1:l3"      # past the plan: it stays


FIELDS = (FieldSpec("drills", FieldKind.NUMBER), FieldSpec("felt", FieldKind.ENUM, ("steady", "shaky")))


def _unknown():
    return closed(sitting(SESSION, 1, on=DAY - timedelta(days=1)), RULE, "day_end", (), NOON)


def test_a_coach_amendment_reruns_the_boxs_outcome_over_what_the_sitting_holds():
    late = Amendment(DAY, Actor.COACH_TURN, {"drills": 2, "felt": "steady"})
    record = amended(_unknown(), RULE, FIELDS, late, (DRILL, DRILL))
    assert (record.outcome, record.record, record.amendments) == (Outcome.DONE, {"drills": 2, "felt": "steady"},
                                                                  (late,))


def test_a_code_amendment_keeps_the_outcome_and_none_clears_a_field():
    first = amended(_unknown(), RULE, FIELDS, Amendment(DAY, Actor.COACH_TURN, {"felt": "shaky"}), (DRILL,))
    record = amended(first, RULE, FIELDS, Amendment(DAY, Actor.CODE, {"felt": None}), (DRILL, DRILL))
    assert record.outcome is Outcome.PARTIAL and record.record == {"drills": 0} and len(record.amendments) == 2


def test_an_amendment_outside_the_boxs_fields_or_of_an_open_sitting_is_refused():
    assert amended(_unknown(), RULE, FIELDS, Amendment(DAY, Actor.COACH_TURN, {"laps": 3}), ()) == (
        "field 'laps' is not declared",)
    assert amended(sitting(SESSION, 1), RULE, FIELDS, Amendment(DAY, Actor.COACH_TURN, {"drills": 1}), ()) == (
        "an open sitting is fed, not amended",)
