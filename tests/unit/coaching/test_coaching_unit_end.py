"""The end of a unit, pure (COACHING_PLATFORM_RFC §13 P15; kernel concept §3.8, PP-28; `src/domain/coaching/unit_end.py`):
what a result keeps, the part it must name, and how many attempts in a row missed the gate. Its way through the write
tool is in `test_coaching_write_service.py`. Records are invented."""
import pytest

from src.domain.coaching.unit_end import misses, part_problem, result_fields
from tests.support.coaching_store_kit import value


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
