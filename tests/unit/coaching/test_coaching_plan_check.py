"""The plan check's rules, pure (COACHING_PLATFORM_RFC §5.3.6, §5.3.7 item 2; `src/domain/coaching/plan_check.py`):
which kind a milestone gates, and plan_check's exit once a version closed the cycle. The write path's cases (the
pending check at each milestone, I7, `under_check`) run through the write tool in `test_coaching_write_service.py`;
these are the rules no write reaches on its own. Records are invented."""
from dataclasses import replace

from src.domain.coaching.plan_check import CheckLog, CheckState, answered_exit, gate_of, milestone_kind
from src.domain.coaching.names import RecordKind
from src.domain.coaching.records import PlanRecord
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import env, plan, value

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


def _derived(id: str, source: str, minute: int, kind: str = "programme_plan"):
    """A version of another frame than `plan`'s: the source's first check is not its scope, only its parent's."""
    return replace(plan(id, minute=minute), derived_from=source, plan_kind=kind, for_="toy:other_frame")


def _pending(id: str, checked: str, minute: int):
    return value(id, "plan_check", {"status": "pending", "plan": checked, "version": 1, "milestone": "first_plan"},
                 minute=minute, by="plan")


def test_the_parent_rule_walks_to_the_nearest_checked_version_of_the_kind_and_a_loop_ends_the_walk():
    """No stored version derives from a later one, but a walk over what was read must still end."""
    looped = {"plan-1": _derived("plan-1", "plan-2", 1), "plan-2": _derived("plan-2", "plan-1", 2)}
    assert gate_of(CheckLog(D, (), looped, {}), looped["plan-1"]) is None
    chain = {"plan-1": plan("plan-1", minute=1), "plan-2": _derived("plan-2", "plan-1", 3),
             "plan-3": _derived("plan-3", "plan-2", 5)}
    held = CheckLog(D, (_pending("val-1", "plan-1", 2),), chain, {})
    assert gate_of(held, chain["plan-3"]) == "plan-1"                       # two steps up, not passed
    passed = replace(held, forced={"programme_plan": (value("val-2", "programme_plan", {"plan": "plan-2"},
                                                            minute=4, by="plan"),)})
    assert gate_of(passed, chain["plan-3"]) is None                          # plan-2, derived from plan-1, passed it
    other_kind = {**chain, "plan-2": _derived("plan-2", "plan-1", 3, kind="unit_plan")}
    assert gate_of(replace(held, plans=other_kind), other_kind["plan-3"]) is None   # the walk stays in its kind


def test_the_nearest_checked_ancestor_alone_gates_once_it_passed():
    """One check per version (the table's derived-version row): plan-4 comes from plan-3, which passed its own check;
    plan-1, open further up the line, asks nothing more of it."""
    line = {"plan-1": plan("plan-1", minute=1), "plan-2": _derived("plan-2", "plan-1", 3),
            "plan-3": _derived("plan-3", "plan-2", 4), "plan-4": _derived("plan-4", "plan-3", 7)}
    checks = (_pending("val-1", "plan-1", 2), _pending("val-2", "plan-3", 5))
    passed = CheckLog(D, checks, line, {"programme_plan": (value("val-3", "programme_plan", {"plan": "plan-3"},
                                                                 minute=6, by="plan"),)})
    assert passed.is_open(checks[0])
    assert gate_of(passed, line["plan-4"]) is None


def test_the_programme_plan_a_unit_stands_in_is_the_one_in_force_for_its_frame_else_that_frames_newest():
    from src.domain.coaching.plan_check import programme_of

    def plan(pid, frame, version):
        return PlanRecord(envelope=env(pid, RecordKind.PLAN, by="plan"), plan_kind="programme_plan", for_=frame,
                          version=version, outline=({"drill": "toy block"},))
    plans = {p.envelope.id: p for p in (plan("plan-1", "a", 1), plan("plan-2", "a", 2), plan("plan-3", "b", 1))}
    forced = value("val-1", "programme_plan", {"plan": "plan-1", "version": 1})
    assert programme_of("a", forced, plans).envelope.id == "plan-1"
    assert programme_of("a", None, plans).envelope.id == "plan-2"
    assert programme_of("b", forced, plans).envelope.id == "plan-3"
    assert programme_of("c", forced, plans) is None and programme_of(None, None, plans) is None
