"""The plan check's rules, pure (COACHING_PLATFORM_RFC §5.3.6, §5.3.7 item 2; `src/domain/coaching/plan_check.py`):
which kind a milestone gates, and plan_check's exit once a version closed the cycle. The write path's cases (the
pending check at each milestone, I7, `under_check`) run through the write tool in `test_coaching_write_service.py`;
these are the rules no write reaches on its own. Records are invented."""
from src.domain.coaching.plan_check import CheckState, answered_exit, milestone_kind
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import value

D = toy.descriptor()


def test_a_kernel_milestone_gates_the_programme_plan_a_types_what_it_checks_and_an_unknown_one_none():
    assert milestone_kind(D, "first_plan") == "programme_plan"
    assert milestone_kind(D, "toy:after_shift") == "programme_plan"     # the toy's milestone checks the programme
    assert milestone_kind(D, "toy:no_such_milestone") is None


def test_plan_checks_exit_is_the_version_that_came_into_force_after_the_pending_check():
    pending = value("val-1", "plan_check", {"status": "pending", "plan": "plan-1", "version": 1,
                                            "milestone": "first_plan"}, minute=1, by="plan")
    check = CheckState(value=pending)
    later = value("val-2", "programme_plan", {"plan": "plan-2", "version": 2}, minute=5, by="plan")
    earlier = value("val-0", "programme_plan", {"plan": "plan-0", "version": 1}, minute=0, by="plan")
    assert answered_exit(check, D, later).id == "val-2"                  # the cycle closed: that version is the exit
    assert answered_exit(check, D, earlier) is None                      # still open, no finding in
    assert answered_exit(CheckState(), D, None) is None
    unknown = CheckState(value=value("val-3", "plan_check", {"status": "pending", "milestone": "toy:gone"}))
    assert answered_exit(unknown, D, later) is None
