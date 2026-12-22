"""The end of a unit, pure (COACHING_PLATFORM_RFC §13 P15; kernel concept §3.8, PP-28; `src/domain/coaching/unit_end.py`):
what a result keeps, the part it must name, and how many attempts in a row missed the gate. Its way through the write
tool is in `test_coaching_write_service.py`. Records are invented."""
from dataclasses import replace

import pytest

from src.domain.coaching.coaching_tool_texts import unit_end_tail
from src.domain.coaching.names import RecordKind
from src.domain.coaching.records import PlanRecord
from src.domain.coaching.unit_end import (lineage_attempts, lineage_key, lineage_of, misses, opened_attempt, part_problem,
                                          result_fields, unscored)
from tests.support.coaching_store_kit import env, value


def result(minute, attempt, outcome, unit="u1", **fields):
    return value(f"val-r{minute}", "unit_result", {"unit": unit, "attempt": attempt, "result": outcome, **fields},
                 minute=minute, by="gate")


UNIT = value("val-u", "unit", {"id": "u1", "attempt": 2}, by="unit_plan")


def test_a_result_of_an_earlier_attempt_lends_the_new_one_nothing():
    first = result(1, 1, "not_met", part="toy part one")
    assert result_fields(first, UNIT, {"result": "not_met"}) == {"result": "not_met", "unit": "u1", "attempt": 2}


def test_a_result_of_the_same_attempt_is_merged_and_met_keeps_no_part():
    second = result(1, 2, "unscored", part="toy part one")
    assert result_fields(second, UNIT, {"result": "not_met"})["part"] == "toy part one"
    assert "part" not in result_fields(second, UNIT, {"result": "met"})


def test_a_result_with_no_unit_in_force_is_stored_as_given():
    assert result_fields(None, None, {"result": "met"}) == {"result": "met"}


@pytest.mark.parametrize("fields, refused", [
    ({"result": "met"}, False), ({"result": "not_met", "part": "toy part"}, False), ({"result": "not_met"}, True),
    ({"result": "unscored"}, True), ({}, False)])
def test_a_gate_not_met_or_not_scored_names_its_part(fields, refused):
    assert (part_problem(fields) is not None) is refused


@pytest.mark.parametrize("earlier, attempt, count", [
    ([], 1, 1),
    ([(1, "not_met")], 2, 2),
    ([(1, "not_met"), (2, "not_met")], 3, 3),
    ([(1, "not_met"), (2, "unscored")], 3, 2),                      # an unscored attempt is no miss and ends no row
    ([(1, "not_met"), (2, "met")], 3, 1),                           # a gate met ends the row
    ([(1, "not_met"), (2, "met"), (3, "not_met")], 4, 2),           # ... and the row after it is counted whole
    ([(1, "unscored"), (1, "not_met"), (2, "not_met")], 2, 2),      # one count per attempt, its latest result
])
def test_the_misses_in_a_row_are_counted_per_attempt(earlier, attempt, count):
    log = [result(n, a, r, part="toy part") for n, (a, r) in enumerate(earlier)]
    log.append(result(20, 1, "not_met", unit="u2"))                 # another unit's misses are its own
    assert misses(log, {"unit": "u1", "attempt": attempt, "result": "not_met"}) == count


def test_a_result_that_is_no_miss_counts_none():
    assert misses([result(1, 1, "not_met")], {"unit": "u1", "attempt": 2, "result": "met"}) == 0


@pytest.mark.parametrize("earlier, attempt, count", [
    ([], 1, 1),
    ([(1, "unscored")], 2, 2),
    ([(1, "unscored")], 1, 1),                                      # the same attempt written again is one
    ([(1, "unscored"), (2, "not_met")], 3, 2),                      # a miss between them ends nothing
    ([(1, "unscored"), (1, "not_met")], 2, 1),                      # decided since: no longer unscored
    ([(1, "unscored"), (2, "met")], 3, 1),                          # a gate met begins anew
])
def test_the_unscored_attempts_are_counted_since_the_last_met(earlier, attempt, count):
    log = [result(n, a, r, part="toy part") for n, (a, r) in enumerate(earlier)]
    log.append(result(20, 1, "unscored", unit="u2"))                # another unit's are its own
    now = {"unit": "u1", "attempt": attempt, "result": "unscored"}
    assert unscored(log, now) == count and misses(log, now) == 0
    assert unscored(log, {**now, "result": "not_met"}) == 0


def test_a_part_whose_call_was_never_sent_stays_unscored_however_often_it_is_missing():
    """A decision on it would count a miss for a call that was never made, so only another part is decided."""
    again = unit_end_tail("unscored", "toy part, no call sent", "u1", 0, 2)
    assert "because a call was never sent stays unscored: carry it into the next unit" in again
    assert again.index("stays unscored") < again.index("For any other part") < again.index("set unit_result to met")


# ----------------------------------------------------------------------------- which attempt and lineage a unit opens


def programme(pid, frame, *lineages):
    outline = tuple({"drill": f"toy block {n}", **({"lineage": name} if name else {})}
                    for n, name in enumerate(lineages))
    return PlanRecord(envelope=env(pid, RecordKind.PLAN, by="plan"), plan_kind="programme_plan", for_=frame, version=1,
                      outline=outline)


STAND, HOP = programme("plan-1", "toy:stand", "", "balance"), programme("plan-2", "toy:hop", "", "balance")
UNIT_PLAN = PlanRecord(envelope=env("plan-9", RecordKind.PLAN, by="unit_plan"), plan_kind="unit_plan", for_="u1",
                       version=1, outline=({"drill": "toy stand"},))
PLANS = {p.envelope.id: p for p in (UNIT_PLAN, STAND, HOP)}      # as the write op reads them: every kind of plan


def unit(minute, uid, attempt, lineage="", plan="plan-1"):
    opened = value(f"val-u{minute}", "unit", {"id": uid, "lineage": lineage or uid, "attempt": attempt}, minute=minute,
                   by="unit_plan")
    return replace(opened, cites=("plan-9", plan) if plan else ("plan-9",))


def test_a_units_lineage_is_what_its_outline_names_or_its_own_id():
    assert [lineage_of(STAND, u) for u in ("u1", "u2", "u3", "toy unit")] == ["u1", "balance", "u3", "toy unit"]
    assert lineage_of(None, "u2") == "u2"
    assert lineage_of(STAND, "u2:l1") == "u2:l1"            # a plan line is no unit
    spaced = programme("plan-3", "toy:stand", "  ", " balance ")
    assert [lineage_of(spaced, u) for u in ("u1", "u2")] == ["u1", "balance"]


def test_a_lineage_is_told_apart_by_the_frame_of_the_programme_plan_its_unit_cites():
    assert lineage_key(unit(1, "u1", 1), PLANS) == ("toy:stand", "u1")
    assert lineage_key(unit(1, "u1", 1, plan="plan-2"), PLANS) == ("toy:hop", "u1")
    assert lineage_key(unit(1, "u1", 1, plan=""), PLANS) == (None, "u1")


@pytest.mark.parametrize("log, ended, uid, key, attempt", [
    ((), None, "u1", ("toy:stand", "u1"), 1),
    ((unit(1, "u2", 3),), None, "u1", ("toy:stand", "u1"), 1),
    ((unit(1, "u1", 1),), None, "u1", ("toy:stand", "u1"), 1),                                # it runs: planned anew
    ((unit(1, "u1", 1),), ("u1", 1), "u1", ("toy:stand", "u1"), 2),
    ((unit(1, "u1", 1), unit(2, "u1", 2)), ("u1", 1), "u1", ("toy:stand", "u1"), 2),          # an earlier one's result
    ((unit(1, "u1", 1), unit(2, "u2", 1)), ("u2", 1), "u1", ("toy:stand", "u1"), 2),          # another came between
    ((unit(1, "u1", 1), unit(2, "u2", 1)), None, "u1", ("toy:stand", "u1"), 2),
    ((unit(1, "u1", 1),), None, "u1", ("toy:hop", "u1"), 2),                                  # another frame's u1
    ((unit(1, "u1", 1), unit(2, "u1", 1)), ("u1", 1), "u1", ("toy:stand", "u1"), 2),          # planned twice as it ran
    ((unit(1, "u2", 1, "balance"), unit(2, "u5", 1, "balance")), None, "u2", ("toy:stand", "balance"), 2),
    #                                                            its lineage runs, under another unit
])
def test_the_attempt_a_unit_opens_is_counted_over_all_it_ever_had(log, ended, uid, key, attempt):
    closed = result(30, ended[1], "met", unit=ended[0]) if ended else None
    assert opened_attempt(log, closed, uid, key, PLANS) == attempt


def test_a_lineages_attempts_are_all_its_units_and_none_of_another_frames():
    log = (unit(1, "u1", 1, plan="plan-2"), unit(2, "u2", 1, "balance"), unit(3, "u2", 2, "balance", plan="plan-2"),
           unit(4, "u5", 1, "balance"))
    assert lineage_attempts(log, PLANS) == (("u2", 1), ("u5", 1))


def test_the_misses_of_a_lineage_follow_it_through_its_units_and_leave_out_the_same_id_elsewhere():
    log = [result(1, 1, "not_met", unit="u2"), result(2, 1, "not_met"), result(3, 2, "not_met", unit="u2")]
    now = {"unit": "u5", "attempt": 1, "result": "not_met"}
    assert misses(log, now, (("u2", 1), ("u5", 1))) == 2
    assert misses(log, now, ()) == misses(log, now) == 1


def test_the_misses_are_read_in_the_order_the_attempts_ran_and_not_by_their_numbers():
    log = [result(1, 1, "not_met", unit="u5"), result(2, 1, "met", unit="u2")]
    now = {"unit": "u5", "attempt": 2, "result": "not_met"}
    assert misses(log, now, (("u5", 1), ("u2", 1), ("u5", 2))) == 1
