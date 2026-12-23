"""Learning's milestones, exit writes and checker input over records (COACHING_PLATFORM_RFC §5.3.6, §5.3.7, §5.6.1;
`src/domain/coaching_types/learning/steps.py`), through the kernel's own readers. Every value is invented."""
from collections import defaultdict
from datetime import date, timedelta

import pytest

from src.domain.coaching.anchors import Anchors, with_record
from src.domain.coaching.api import Facts
from src.domain.coaching.checker_input import CheckerFacts, input_attributes, render_checker_input
from src.domain.coaching.kernel_vocabulary import KERNEL_VOCABULARY
from src.domain.coaching.names import KERNEL_MILESTONES
from src.domain.coaching.step_at_work import step_exit, steps_at_work
from src.domain.coaching_types.learning.steps import NEXT_LEVEL, RE_AIM, half_level_moved, level_certified_moved
from tests.support.coaching_store_kit import DAY, plan, value
from tests.support.shipped_coaching_types import shipped_descriptors

LEARNING = next(d for d in shipped_descriptors() if d.package == "learning")
DECLARED = {a.key: a for a in KERNEL_VOCABULARY.attributes + LEARNING.vocabulary.attributes}
WEEK = timedelta(days=7)
CHANGE = "learning:level_change"


def facts(*records) -> Facts:
    """The projection of `records`, in the order written: the newest value per key in force, and the anchors."""
    values, anchors = {}, defaultdict(Anchors)
    for n, (attribute, fields, by, on, key) in enumerate(records):
        record = value(f"val-{n}", attribute, fields, on=on, minute=n, by=by, key=key)
        values[(attribute, key)] = record
        anchors[attribute] = with_record(anchors[attribute], record, DECLARED[attribute].anchor_values)
    in_force = defaultdict(tuple)
    for (attribute, _), record in values.items():
        in_force[attribute] += (record,)
    return Facts(day=DAY, values=dict(in_force), anchors=dict(anchors))


def put(attribute, fields, by, on=DAY, key=None):
    return attribute, fields, by, on, key


def certified(status, on=DAY, level="A2", by=CHANGE):
    return put("learning:level_certified", {"level": level, "status": status}, by, on)


def level(skill, half, on=DAY, by=CHANGE):
    return put("learning:level", {"value": half}, by, on, skill)


MAP = put("programme_plan", {"plan": "plan-1", "version": 1}, "plan", DAY - WEEK)
UNIT = put("unit_plan", {"plan": "plan-2", "version": 1}, "unit_plan", DAY - WEEK)
NEW_MAP = put("programme_plan", {"plan": "plan-3", "version": 1}, "plan")
NEW_UNIT = put("unit_plan", {"plan": "plan-4", "version": 1}, "unit_plan")


@pytest.mark.parametrize("records, holds", [
    ((), False),
    ((certified("done"),), False),                                                 # no map in force to revise
    ((MAP,), False),
    ((MAP, certified("not_done")), False),                                         # a level aimed at, not reached
    ((MAP, certified("done")), True),
    ((MAP, certified("done"), certified("not_done", level="B1", by="goals")), True),   # the next level is aimed at
    ((MAP, certified("done"), NEW_MAP), False),                                    # the revised map is in force
    ((certified("done", DAY - 2 * WEEK), MAP), False),
    ((MAP, certified("done", DAY - 2 * WEEK)), False),                             # about a day before the map
])
def test_a_certified_level_asks_for_a_checked_map_until_the_new_one_is_in_force(records, holds):
    assert level_certified_moved(facts(*records)) is holds


FRAME = put("frame", {"value": "A2"}, "plan", DAY - 2 * WEEK)


@pytest.mark.parametrize("records, holds", [
    ((), False),
    ((level("reading", "A2+"),), False),                                           # no unit planned yet
    ((UNIT,), False),
    ((FRAME, UNIT, level("reading", "A2+")), True),
    ((UNIT, level("reading", "A2+")), True),
    ((UNIT, level("reading", "A2+", by="learning:skill_check")), False),           # a check measures, it moves nothing
    ((UNIT, level("reading", "A2+", by=CHANGE), level("writing", "A2", by="learning:skill_check")), True),
    ((UNIT, level("reading", "A2+"), NEW_UNIT), False),                            # the re-aimed unit is in force
    ((FRAME, UNIT, level("reading", "B1"), certified("done")), False),             # a full level: the map's milestone
    ((FRAME, UNIT, level("reading", "B1"), put("frame", {"value": "B1"}, CHANGE)), False),     # the map moves on
    ((certified("done", DAY - 2 * WEEK), UNIT, level("reading", "A2+")), True),    # certified before this unit
])
def test_a_half_level_change_of_one_skill_asks_for_a_checked_unit_and_no_new_map(records, holds):
    assert half_level_moved(facts(*records)) is holds


EXITS = [
    ("learning:early_check", "check_progress", {"value": "not_counted"}, None),
    ("learning:skill_check", "check_progress", {"value": "gained"}, None),
    ("learning:level_check", "check_progress", {"value": "not_counted"}, None),
    ("learning:level_change", "bound_for", {"value": "unit_plan"}, None),
    ("learning:homework_load", "learning:homework", {"text": "one page a week"}, "load"),
]


def test_every_step_of_learnings_own_has_an_exit_write():
    assert {step for step, _, _, _ in EXITS} == {t.id for t in LEARNING.steps.type_steps}


@pytest.mark.parametrize("step, attribute, fields, key", EXITS)
def test_a_step_is_at_work_until_its_own_exit_write(step, attribute, fields, key):
    interim = put("learning:item_label", {"value": "shaky"}, step, key="G06:writing")
    other = put(attribute, fields, "review", key=key)
    running = facts(other, interim).anchors                      # another step's write to the target ends nothing
    assert steps_at_work(running, (), None, LEARNING) == (step,) and step_exit(running, step, LEARNING) is None
    ended = facts(other, interim, put(attribute, fields, step, key=key)).anchors
    assert step not in steps_at_work(ended, (), None, LEARNING)
    assert step_exit(ended, step, LEARNING).id == "val-2"


def test_with_no_coach_write_the_start_is_at_work_and_a_binding_comes_before_it():
    by_code = facts(put("plan_check", {"status": "failed"}, "engine")).anchors
    for anchors in ({}, by_code):
        assert steps_at_work(anchors, (), None, LEARNING) == ("start",)
        assert steps_at_work(anchors, (), "goals", LEARNING) == ("goals",)


MILESTONES = KERNEL_MILESTONES + (NEXT_LEVEL, RE_AIM)
RECORD = {
    "goals": (value("val-1", "goals", {"what": "toy goal one", "date": date(2027, 6, 1)}, key="goal-1"),),
    "events": (value("val-2", "events", {"what": "toy event one", "date": date(2027, 4, 2)}, key="evt-1"),),
    "agreed_dates": (value("val-3", "agreed_dates", {"moved_from": date(2027, 3, 10), "moved_to": date(2027, 3, 12)},
                           key="date-1"),),
    "availability": (value("val-4", "availability", {"value": ["monday", "wednesday"]}, key="sittings"),),
    "learning:level": (value("val-5", "learning:level", {"value": "A2+"}, key="reading", standing="measured"),),
    "learning:item_label": (value("val-6", "learning:item_label", {"value": "known_use"}, key="G06:writing"),),
}


def test_both_plans_a_milestone_checks_are_covered():
    assert {m.id for m in LEARNING.steps.milestones} | set(LEARNING.steps.checker_inputs) == set(MILESTONES)


def test_the_checker_reads_the_same_attributes_at_every_milestone():
    read = {"goals", "events", "situations", "requests", "span", "rhythm", "availability", "agreed_dates", "time_outside",
            "learning:lesson_length", "learning:homework", "learning:return_pace", "interests", "material", "how_coached",
            "learning:level", "learning:level_certified", "learning:item_label", "learning:can_do"}
    inputs = dict(LEARNING.steps.checker_inputs) | {m.id: m.checker_input for m in LEARNING.steps.milestones}
    assert {milestone: set(names) for milestone, names in inputs.items()} == dict.fromkeys(MILESTONES, read)


@pytest.mark.parametrize("milestone", MILESTONES)
def test_the_checker_sees_the_goals_the_dates_the_week_and_the_levels_at_every_milestone(milestone):
    pending = value("val-9", "plan_check", {"status": "pending", "plan": "plan-1", "version": 1,
                                            "milestone": milestone}, by="plan")
    assert set(RECORD) <= set(input_attributes(LEARNING, (milestone,)))
    text = render_checker_input(CheckerFacts(pending, plan("plan-1"), Facts(DAY), values=RECORD), LEARNING)
    for shown in ("goals:goal-1 (val-1", "toy goal one", "2027-06-01",
                  "events:evt-1 (val-2", "toy event one", "2027-04-02",
                  "agreed_dates:date-1 (val-3", "2027-03-12", "availability:sittings (val-4", "monday", "wednesday",
                  "learning:level:reading (val-5", "A2+", "learning:item_label:G06:writing (val-6", "known_use"):
        assert shown in text, (milestone, shown)
    assert "situations: no value in force" in text and "learning:can_do: no value in force" in text
