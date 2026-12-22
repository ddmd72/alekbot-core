"""Anchors (`src/domain/coaching/anchors.py`, COACHING_PLATFORM_RFC §5.2.5): per step and per anchor value; a
superseded record is never an anchor; same-day order is `at`."""
from datetime import timedelta

from src.domain.coaching.anchors import Anchor, Anchors, every_entry_path, exit_anchor, not_before, with_record

from .kit import DAY, value

FLAT = (("result", "flat"),)


def _fold(*records):
    anchors = Anchors()
    for record in records:
        anchors = with_record(anchors, record, FLAT)
    return anchors


def test_each_step_keeps_its_latest_write_and_each_anchor_value_its_latest_holder():
    a = _fold(value("val-1", "toy:check_result", {"result": "flat"}, by="toy:retest_check"),
              value("val-2", "toy:check_result", {"result": "better"}, by="toy:retest_check", minute=5),
              value("val-3", "toy:check_result", {"result": "better"}, by="review", minute=9))
    assert a.by_step["toy:retest_check"].id == "val-2" and a.by_step["review"].id == "val-3"
    assert a.by_value[("result", "flat")].id == "val-1"


def test_same_day_order_is_the_instant_and_an_older_day_never_wins():
    a = _fold(value("val-2", "toy:check_result", {"result": "flat"}, minute=9),
              value("val-1", "toy:check_result", {"result": "flat"}, minute=1),
              value("val-0", "toy:check_result", {"result": "flat"}, on=DAY - timedelta(days=1), minute=30))
    assert a.by_step["intake"].id == "val-2" and a.by_value[("result", "flat")].id == "val-2"


def test_a_superseded_record_is_never_an_anchor():
    a = _fold(value("val-1", "toy:check_result", {"result": "flat"}, by="toy:retest_check"),
              value("val-2", "toy:check_result", {"result": "better"}, by="intake", minute=1, supersedes="val-1"))
    assert "toy:retest_check" not in a.by_step and ("result", "flat") not in a.by_value
    assert a.by_step["intake"].id == "val-2"


def test_every_anchor_is_read_no_earlier_than_the_last_intake():
    old = Anchor("val-1", DAY - timedelta(days=3), value("val-1", "x", {}).envelope.at)
    intake = Anchor("val-9", DAY, value("val-9", "x", {}).envelope.at)
    assert not_before(old, intake) == intake and not_before(intake, old) == intake
    assert not_before(None, intake) == intake and not_before(old, None) == old



def test_an_interim_bound_for_does_not_end_the_plan_due():
    interim = value("val-5", "bound_for", {"value": "plan_check"}, by="plan")
    anchors = {"bound_for": with_record(Anchors(), interim)}
    assert anchors["bound_for"].by_step["plan"].id == "val-5"     # the plan step wrote it on the way
    assert exit_anchor(anchors, "plan") is None                   # its exit is the plan record, anchored by P10
    # Review: the case above holds for any write (a record-kind exit is always None here); a step whose exit is an
    # attribute shows the rule: its interim bound_for does not end its due, its exit write does.
    anchors["bound_for"] = with_record(anchors["bound_for"], value("val-6", "bound_for", {"value": "plan"}, by="check",
                                                                   minute=1))
    assert exit_anchor(anchors, "check") is None
    anchors["check_progress"] = with_record(Anchors(), value("val-7", "check_progress", {"value": "gained"},
                                                              by="check", minute=2))
    assert exit_anchor(anchors, "check").id == "val-7"


def test_a_due_reads_only_the_exiting_steps_anchor_on_its_exit_write():
    by_review = value("val-6", "unit", {"id": "u2"}, by="review")
    anchors = {"unit": with_record(Anchors(), by_review), "bound_for": with_record(
        Anchors(), value("val-7", "bound_for", {"value": "sitting"}, by="unit_plan"))}
    assert exit_anchor(anchors, "unit_plan") is None              # another step's unit, the step's own bound_for
    anchors["unit"] = with_record(anchors["unit"], value("val-8", "unit", {"id": "u2"}, by="unit_plan", minute=2))
    assert exit_anchor(anchors, "unit_plan").id == "val-8"
    assert exit_anchor(anchors, "sitting") is None and exit_anchor(anchors, "review") is None
    toy = {"toy:check_result": with_record(Anchors(), value("val-9", "toy:check_result", {"result": "flat"},
                                                             by="toy:retest_check"))}
    assert exit_anchor(toy, "toy:retest_check", target="toy:check_result").id == "val-9"


def test_an_exit_on_every_entry_answered_is_not_ended_by_one_answer():
    # plan_check exits when every finding is answered (§5.3.7 item 2, R4): one answered finding of two is no exit,
    # and "every finding answered" is computed over the findings (P14), never read from one anchor.
    one_answered = with_record(Anchors(), value("val-11", "finding", {"status": "accepted"}, by="plan_check",
                                                key="find-1"))
    assert exit_anchor({"finding": one_answered}, "plan_check") is None
    toy = {"toy:check_result": with_record(Anchors(), value("val-12", "toy:check_result", {"result": "better"},
                                                             by="toy:retest_check"))}
    assert exit_anchor(toy, "toy:retest_check", target="toy:check_result", every_entry=True) is None
    assert exit_anchor(toy, "toy:retest_check", target="toy:check_result").id == "val-12"


def test_an_every_entry_exit_is_read_only_where_a_reader_handed_in_the_anchor_it_computed():
    one_answered = with_record(Anchors(), value("val-11", "finding", {"status": "accepted"}, by="plan_check",
                                                key="find-1"))
    computed = Anchors(by_step={"plan_check": Anchor("val-11", DAY, one_answered.by_step["plan_check"].at)})
    anchors = {"finding/find-1": one_answered, every_entry_path("finding"): computed}
    assert every_entry_path("finding") == "finding/"          # no stored keyed document has an empty key
    assert exit_anchor(anchors, "plan_check").id == "val-11"
    assert exit_anchor(anchors, "other_step") is None


def test_a_record_kind_exit_reads_the_stores_anchor_under_the_record_kind():
    """The plan record and a sitting's close are anchored by the store beside the record (P10), keyed by the record
    kind's value: the step's own anchor there ends its due; another step's does not."""
    plan_exit = Anchor("plan-2", DAY, value("x", "unit", {}, minute=3).envelope.at)
    close = Anchor("2027-03-08:toy:session:1", DAY, value("x", "unit", {}, minute=40).envelope.at)
    anchors = {"plan": Anchors(by_step={"plan": plan_exit}), "sitting": Anchors(by_step={"sitting": close}),
               "unit": Anchors(by_step={"plan": Anchor("val-1", DAY, plan_exit.at)})}
    assert exit_anchor(anchors, "plan") == plan_exit and exit_anchor(anchors, "sitting") == close
    assert exit_anchor({"plan": Anchors(by_step={"review": plan_exit})}, "plan") is None
