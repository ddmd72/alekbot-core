"""Anchors (`src/domain/coaching/anchors.py`, COACHING_PLATFORM_RFC §5.2.5): per step and per anchor value; a
superseded record is never an anchor; same-day order is `at`."""
from datetime import timedelta

from src.domain.coaching.anchors import Anchor, Anchors, not_before, with_record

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
