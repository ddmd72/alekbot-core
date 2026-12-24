"""What is to be planned now (`plan_due.py`) and the plan run's mark (`plan_run.py`, stored by the coaching store;
COACHING_PLATFORM_RFC §5.4.8), over values as the store holds them. Every value is invented."""
from __future__ import annotations

import asyncio
from dataclasses import fields, replace
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.coaching.breaks import registered_break_kinds, spans_of
from src.domain.coaching.facts import Facts
from src.domain.coaching.names import PAUSES, PLAN_RUN_FIELDS
from src.domain.coaching.plan_due import PlanDue, PlanNeed, plan_due, plan_work
from src.domain.coaching.plan_run import (RUNNING_FOR, WAITING_FOR, PlanRunMark, RunState, left, queued, taken, under_way)
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, CoachingStoreKit, value
from tests.unit.coaching.day_world import DAY

NOW = datetime(2027, 3, 8, 8, 0, tzinfo=timezone.utc)
D = toy.descriptor()


def _facts(*values) -> Facts:
    by_attribute = {}
    for v in values:
        by_attribute[v.attribute] = (v,)
    pauses = by_attribute.get(PAUSES, ())
    return Facts(day=DAY, values=by_attribute, spans=spans_of(pauses, registered_break_kinds(D.vocabulary)))


def _bound(step: str, minute: int = 10):
    return value("val-b", "bound_for", {"value": step}, DAY, minute)


def _plan(attribute: str, minute: int):
    return value(f"val-{attribute}", attribute, {"plan": "plan-1", "version": 1}, DAY, minute)


def _unit(minute: int):
    return value("val-u", "unit", {"id": "u1", "attempt": 1}, DAY, minute)


def _check(status: str, minute: int, milestone: str = "first_plan"):
    return value("val-c", "plan_check", {"status": status, "plan": "plan-1", "version": 1, "milestone": milestone}, DAY,
                 minute)


MAP, UNIT = PlanDue(PlanNeed.MAP, "val-b"), PlanDue(PlanNeed.UNIT, "val-b")
FINDINGS = PlanDue(PlanNeed.FINDINGS, "val-c")


@pytest.mark.parametrize("values, due", [
    ((), None),
    ((_bound("session"),), None),
    ((_bound("plan"),), MAP),
    ((_bound("plan"), _plan("programme_plan", 5)), MAP),                      # the plan before the binding is the old one
    ((_bound("plan"), _plan("programme_plan", 15)), None),
    ((_bound("plan"), _check("pending", 15)), None),                          # it waits for its check
    ((_bound("plan"), _check("pending", 5)), MAP),
    ((_bound("unit_plan"),), UNIT),
    ((_bound("unit_plan"), _plan("unit_plan", 5), _unit(5)), UNIT),
    ((_bound("unit_plan"), _plan("unit_plan", 15), _unit(15)), None),
    ((_bound("plan_check"), _check("pending", 9)), UNIT),                     # the first unit runs under the check
    ((_bound("plan_check"), _check("pending", 9), _plan("unit_plan", 15), _unit(15)), None),
    ((_bound("plan_check"), _check("pending", 9, "setting_change"),), None),  # no later map's check starts a unit
    ((_bound("plan_check"), _check("findings_in", 20)), FINDINGS),
    ((_bound("plan_check"), _check("findings_in", 20), _plan("programme_plan", 15), _unit(15)), FINDINGS),
    ((_bound("session"), _check("findings_in", 20), _plan("programme_plan", 25)), None),
])
def test_what_is_due_is_told_from_the_values_in_force(values, due):
    assert plan_due(_facts(*values), D) == due


def test_nothing_is_due_in_a_pause():
    pause = value("val-p", PAUSES, {"start": DAY, "practice": "none", "contact": "unsaid", "break_kind": "toy:travel",
                                    "span_kind": "pause"}, DAY, 5, key="brk-1", status="open")
    assert plan_due(_facts(_bound("plan"), pause), D) is None


# ----------------------------------------------------------------------------- the mark


def test_a_mark_counts_as_under_way_for_its_states_time_alone():
    waits, runs = (PlanRunMark(s.value, NOW, "t") for s in (RunState.WAITING, RunState.RUNNING))
    second = timedelta(seconds=1)
    assert under_way(waits, NOW + WAITING_FOR - second) and not under_way(waits, NOW + WAITING_FOR)
    assert under_way(runs, NOW + RUNNING_FOR - second) and not under_way(runs, NOW + RUNNING_FOR)
    assert not any(under_way(replace(waits, state=s), NOW) for s in ("done", "failed", "a later state"))
    assert not under_way(None, NOW)


def test_a_failed_need_is_not_queued_again_and_another_is():
    failed = PlanRunMark("failed", NOW, "t", "val-b")
    assert queued(failed, NOW, "t2", "val-b") is None
    assert queued(failed, NOW, "t2", "val-c") == PlanRunMark("waiting", NOW, "t2", "val-c")
    assert queued(failed, NOW, "t2") is not None and queued(PlanRunMark("running", NOW, "t"), NOW, "t2") is None


def test_only_the_marks_own_task_leaves_it_and_a_try_that_died_is_taken_up_by_its_own_task():
    mark = PlanRunMark("running", NOW, "t", "val-b")
    assert taken(mark, NOW, "other", "val-b") is None and taken(mark, NOW, "t", "val-b") is not None
    assert left(mark, NOW, "other", RunState.DONE) is None and left(None, NOW, "t", RunState.DONE) is None
    assert left(mark, NOW, "t", RunState.DONE) == PlanRunMark("done", NOW, "t")


async def test_the_mark_is_stored_beside_the_programmes_records_and_moves_in_a_transaction(kit_db):
    kit = CoachingStoreKit(kit_db)
    assert await kit.store.plan_run(USER, SLUG) is None
    moves = [kit.store.move_plan_run(USER, SLUG, lambda m, n=n: queued(m, NOW, f"t{n}", "val-b")) for n in range(4)]
    won = [m for m in await asyncio.gather(*moves) if m is not None]
    assert len(won) == 1 and await kit.store.plan_run(USER, SLUG) == won[0]
    assert await kit.store.move_plan_run(USER, SLUG, lambda m: None) is None
    assert await kit.store.plan_run(USER, SLUG) == won[0]
    stored = kit.raw("coaching_current")
    assert set(stored) == {"_plan_run"} and set(stored["_plan_run"]) == set(PLAN_RUN_FIELDS)
    assert {f.name for f in fields(PlanRunMark)} == set(PLAN_RUN_FIELDS)


async def test_a_mark_this_version_cannot_read_holds_nothing(kit_db):
    kit = CoachingStoreKit(kit_db)
    await kit.store.move_plan_run(USER, SLUG, lambda m: queued(m, NOW, "t"))
    kit.raw("coaching_current")["_plan_run"]["at"] = "toy"
    assert await kit.store.plan_run(USER, SLUG) is None


# ----------------------------------------------------------------------------- a changed goal


def _trigger(minute: int, status: str = "open", key: str = "trig-1"):
    return value(f"val-{key}", "replan_trigger", {"text": "toy"}, DAY, minute, key=key, status=status)


@pytest.mark.parametrize("values, due", [
    ((_bound("review"),), None),                                              # the regular review is the chat's
    ((_bound("review"), _trigger(5, "taken")), None),
    ((_bound("session"), _trigger(5)), None),                                 # it waits for the next review
    ((_bound("review"), _trigger(5)), PlanDue(PlanNeed.REVIEW, "val-b")),
    ((_bound("review"), _trigger(15)), PlanDue(PlanNeed.REVIEW, "val-trig-1")),
    ((_bound("review"), _trigger(5), _check("pending", 8)), None),            # its findings come first
    ((_bound("review"), _trigger(5), _check("failed", 8)), PlanDue(PlanNeed.REVIEW, "val-b")),
    ((_bound("review"), _trigger(5), _check("findings_in", 8)), FINDINGS),
])
def test_a_review_is_due_while_a_trigger_asks_for_it(values, due):
    assert plan_due(_facts(*values), D) == due


def test_a_check_whose_result_never_came_holds_no_review_back():
    lost = value("val-c", "plan_check", {"status": "pending", "plan": "plan-1", "version": 1, "milestone": "first_plan"},
                 DAY - timedelta(days=1), 8)
    assert plan_due(_facts(_bound("review"), _trigger(5), lost), D) == PlanDue(PlanNeed.REVIEW, "val-b")


def test_all_but_a_checks_findings_move_the_lines_still_to_run():
    assert {need for need in PlanNeed if not PlanDue(need, "val-b").lines_move} == {PlanNeed.FINDINGS}


@pytest.mark.parametrize("step, record, work", [
    ("plan_check", {}, True), ("plan", {}, True), ("unit_plan", {}, True),
    ("sitting", {"op": "plan", "kind": "unit_plan"}, True),
    ("sitting", {"op": "set", "attribute": "finding"}, True),
    ("client_message", {"op": "set", "attribute": "programme_plan"}, True),
    ("review", {"op": "set", "attribute": "last_replan"}, True),
    ("plateau", {"op": "set", "attribute": "last_replan"}, False),
    ("review", {"op": "set", "attribute": "bound_for"}, False),
    ("client_message", {"op": "add", "attribute": "replan_trigger"}, False),
])
def test_which_calls_are_work_on_the_plan(step, record, work):
    assert plan_work({"step": step, "records": [record]}) is work


@pytest.mark.parametrize("args", [{}, {"step": "sitting", "records": "toy"}, {"step": "sitting", "records": ["toy", None]}])
def test_a_call_that_does_not_parse_is_left_to_the_tool(args):
    assert plan_work(args) is False
