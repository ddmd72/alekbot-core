"""A plan check's run, pure (COACHING_PLATFORM_RFC §5.3.6; `src/domain/coaching/check_run.py`): which status record the
checker's task may act on, the coach's retry, and when what it writes is dated. What it writes runs through the store in
`test_coaching_plan_check_task.py`. Records are invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.check_run import (Stamps, due, failures_of, overdue, retry_target, status_fields, status_of,
                                             superseded, unchecked_end)
from src.domain.coaching.names import PlanCheckStatus
from src.domain.coaching.plan_check import CheckLog, CheckState, failed_gate, in_force_problem
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY, at, plan, value

D = toy.descriptor()


def check(id, plan_id, status, minute, version=1, milestone="first_plan", **fields):
    return value(id, "plan_check", {"status": status, "plan": plan_id, "version": version, "milestone": milestone,
                                    **fields}, minute=minute, by="plan_check")


def saved(id, version=1, minute=0, for_="toy:first_stand", **fields):
    return replace(plan(id, version, minute=minute), for_=for_, **fields)


def log(*records, plans=(), forced=None):
    return CheckLog(D, tuple(records), {p.envelope.id: p for p in plans}, forced or {})


P1, P2 = saved("plan-1"), saved("plan-2", 2, minute=4)
OPEN = check("val-1", "plan-1", "pending", 1)


def test_a_pending_or_retried_check_is_due_by_its_latest_record_alone():
    retried = [OPEN, check("val-2", "plan-1", "failed", 2, failures=3), check("val-3", "plan-1", "retry", 3)]
    assert due(log(OPEN, plans=[P1]), "val-1") is OPEN
    after = log(*retried, plans=[P1])
    assert due(after, "val-3") is OPEN and status_of(after, OPEN).envelope.id == "val-3"
    assert due(after, "val-1") is None              # the first task's late redelivery beside the retry
    assert due(after, "val-9") is None              # a record the log does not hold


@pytest.mark.parametrize("status", ["findings_in", "answered", "failed"])
def test_a_check_with_a_result_or_a_failure_is_not_run_again(status):
    done = log(OPEN, check("val-2", "plan-1", status, 2), plans=[P1])
    assert due(done, "val-2") is None and due(done, "val-1") is None


def test_a_check_already_passed_is_not_run():
    bound = value("val-2", "programme_plan", {"plan": "plan-1", "version": 1}, minute=5, by="plan")
    assert due(log(OPEN, plans=[P1], forced={"programme_plan": (bound,)}), "val-1") is None


def test_a_status_with_no_pending_record_is_not_run():
    assert due(log(check("val-1", "plan-1", "retry", 1), plans=[P1]), "val-1") is None


def test_a_newer_check_covering_the_version_takes_its_place_and_another_frames_does_not():
    newer = check("val-2", "plan-2", "pending", 5, version=2, milestone="after_reintake")
    both = log(OPEN, newer, plans=[P1, P2])
    assert superseded(both, OPEN) and due(both, "val-1") is None and due(both, "val-2") is newer
    other = saved("plan-2", 1, minute=4, for_="toy:long_stand")
    beside = log(OPEN, check("val-2", "plan-2", "pending", 5), plans=[P1, other])
    assert not superseded(beside, OPEN) and due(beside, "val-1") is OPEN


@pytest.mark.parametrize("record, plans", [
    (check("val-1", "plan-1", "pending", 1, milestone="toy:gone"), [P1]), (OPEN, [])])
def test_a_check_of_a_milestone_or_a_plan_this_version_does_not_know_is_not_run(record, plans):
    assert superseded(log(record, plans=plans), record)


def test_a_retry_follows_the_newest_failed_check_and_a_lost_one_from_the_next_day():
    failed = check("val-2", "plan-1", "failed", 2, failures=3)
    assert retry_target(log(OPEN, failed, plans=[P1]), DAY) is failed
    assert retry_target(log(OPEN, plans=[P1]), DAY) is None                     # queued today, still under way
    assert retry_target(log(OPEN, plans=[P1]), DAY + timedelta(days=1)) is OPEN
    done = log(OPEN, check("val-2", "plan-1", "findings_in", 2), plans=[P1])
    assert retry_target(done, DAY + timedelta(days=1)) is None
    assert not overdue(None, DAY)


def test_of_two_failed_checks_the_retry_follows_the_newer_one():
    other = saved("plan-2", 1, minute=4, for_="toy:long_stand")         # another frame's: neither replaces the other
    newer = check("val-4", "plan-2", "failed", 6, failures=3)
    two = log(OPEN, check("val-2", "plan-1", "failed", 2, failures=3), check("val-3", "plan-2", "pending", 5), newer,
              plans=[P1, other])
    assert retry_target(two, DAY) is newer


def test_a_status_carries_the_check_it_is_of_with_every_milestone_that_held():
    pending = check("val-1", "plan-1", "pending", 1, held=["toy:first_block"])
    assert status_fields(PlanCheckStatus.FAILED, pending, 3) == {
        "status": "failed", "plan": "plan-1", "version": 1, "milestone": "first_plan", "held": ["toy:first_block"],
        "failures": 3}


def test_a_checks_result_ends_the_mark_of_its_own_version_or_one_derived_from_it_alone():
    plans = {p.envelope.id: p for p in (_unit("plan-3"), P1)}
    marked = value("val-7", "unit_plan", {"plan": "plan-4", "version": 2, "unchecked": True}, minute=9, by="unit_plan")
    assert unchecked_end(marked, plans, "plan-4") == unchecked_end(marked, plans, "plan-3") == {
        "plan": "plan-4", "version": 2}
    assert unchecked_end(marked, plans, "plan-1") is None          # another check's result says nothing of this plan
    assert unchecked_end(None, plans, "plan-4") is None


def test_a_retry_never_follows_a_failed_check_a_newer_one_took_the_place_of():
    failed = check("val-2", "plan-1", "failed", 2, failures=3)
    newer = check("val-3", "plan-2", "pending", 5, version=2, milestone="after_reintake")
    assert retry_target(log(OPEN, failed, newer, plans=[P1, P2]), DAY) is None


def test_records_are_never_dated_before_the_ones_they_follow_and_each_a_step_after_the_last():
    later = value("val-9", "plan_check", {}, on=DAY + timedelta(days=1), minute=30)
    behind = Stamps(DAY, at(DAY), (later, None))          # the client moved west: the day went back
    first, second = behind.next(), behind.next()
    assert first[0] == second[0] == DAY + timedelta(days=1)
    assert later.envelope.at < first[1] < second[1]
    assert Stamps(DAY, at(DAY, 5), ()).next() == (DAY, at(DAY, 5))


def test_a_status_without_a_count_has_no_failures_yet():
    assert failures_of(OPEN) == 0 and failures_of(check("val-2", "plan-1", "failed", 2, failures=3)) == 3


# ----------------------------------------------------------------------------- the gate of a failed check


def _unit(derived_from):
    return replace(plan("plan-4", minute=9), plan_kind="unit_plan", for_="u1", derived_from=derived_from)


def test_only_a_unit_plan_derived_from_the_failed_version_passes_unchecked():
    failed = CheckState(value=check("val-2", "plan-3", "failed", 2, failures=3))
    assert failed.failed and failed.failures == 3
    assert failed_gate(_unit("plan-3"), failed)
    assert not failed_gate(_unit("plan-2"), failed) and not failed_gate(replace(P2, derived_from="plan-3"), failed)
    assert not failed_gate(_unit("plan-3"), CheckState(value=check("val-1", "plan-3", "pending", 1)))
    assert "3 times" in in_force_problem("plan-4", "plan-3", (), failed)
    assert CheckState().failures == 0
