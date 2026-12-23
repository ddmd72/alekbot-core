"""Where a programme stands (`src/domain/coaching/standing.py`, COACHING_PLATFORM_RFC §5.3.4): what was done of a unit
over every version of its plan, what the course went past, the line after the one at hand. Every value is invented."""
from dataclasses import replace
from datetime import timedelta

from src.domain.coaching.names import Outcome, PlanKind
from src.domain.coaching.records import SittingLine
from src.domain.coaching.standing import Standing
from tests.support.coaching_store_kit import DAY, closed, plan, sitting


def unit_plan(id_, version, *whats):
    return replace(plan(id_, version), plan_kind=PlanKind.UNIT_PLAN.value, for_="u1",
                   outline=tuple({"what": w} for w in whats))


def held(line, version=1, days=0, outcome=Outcome.DONE, attempt=1, of=None):
    record = closed(sitting(1, DAY + timedelta(days=days)))
    return replace(record, line=SittingLine(of or f"plan-{version}", version, "u1", attempt, line), outcome=outcome)


FIRST = unit_plan("plan-1", 1, "toy one", "toy two", "toy three")
SECOND = unit_plan("plan-2", 2, "toy extra", "Toy  one", "toy two", "toy three", "toy four")


def standing(*sittings, line="u1:l4", plans=(FIRST, SECOND), **over):
    given = {"line": SittingLine("plan-2", 2, "u1", 1, line) if line else None, **over}
    return Standing(since=DAY, sittings=sittings, unit="u1", attempt=1, plan=plans[-1], versions=plans, **given)


def test_a_line_done_in_an_older_version_is_done_by_its_words_and_named_once():
    now = standing(held("u1:l1"), held("u1:l2", days=1, outcome=Outcome.PARTIAL), held("u1:l2", 2, days=2),
                   held("u1:l3", 2, days=3))
    assert now.done == ("toy one", "toy two") and len(now.held) == 4
    assert [line for line, _ in now.passed_over] == ["u1:l1"]           # the line the new version put first
    assert now.after == ("u1:l5", {"what": "toy four"})


def test_another_attempt_a_trial_and_an_open_sitting_are_no_part_of_what_was_done():
    trial = replace(held("u1:l1"), line="trial")
    now = standing(held("u1:l1", attempt=2), trial, sitting(2, DAY), line="u1:l1")
    assert now.done == () and now.held == () and now.passed_over == () and now.open_sitting == sitting(2, DAY)


def test_a_done_line_whose_version_was_not_read_goes_by_its_id():
    assert standing(held("u1:l9", of="plan-0")).done == ("u1:l9",)


def test_past_the_last_line_nothing_comes_after_and_every_line_not_done_was_passed_over():
    now = standing(held("u1:l1"), line=None, plans=(FIRST,))
    assert now.after is None and [line for line, _ in now.passed_over] == ["u1:l2", "u1:l3"]


def test_a_lines_beginnings_are_found_by_its_words_over_the_versions():
    """The new version put a line first, so `u1:l2` of the first is `u1:l3` now."""
    before, after = held("u1:l2", outcome=Outcome.PARTIAL), held("u1:l3", 2, days=1, outcome=Outcome.PARTIAL)
    other = held("u1:l2", 2, days=2, outcome=Outcome.PARTIAL)                       # the id of another line now
    now = standing(before, after, other, line="u1:l3")
    assert now.begun_in(before.box, DAY + timedelta(days=3), 30) == (before, after)
    assert now.begun_in(before.box, DAY + timedelta(days=40), 30) == ()             # too long ago to count
    assert (now.id_now(before.line), now.id_now(after.line)) == ("u1:l3", "u1:l3")
    gone = standing(held("u1:l1"), plans=(FIRST, unit_plan("plan-2", 2, "toy extra")))
    assert gone.id_now(gone.sittings[0].line) is None


def test_with_the_units_first_weeks_beyond_the_look_back_no_line_is_called_passed_over():
    now = replace(standing(plans=(FIRST,)), line=SittingLine("plan-1", 1, "u1", 1, "u1:l3"))
    assert now.whole and len(now.passed_over) == 2
    later = replace(now, since=DAY + timedelta(days=1))
    assert not later.whole and later.passed_over == ()


def test_a_line_whose_words_another_line_has_is_not_guessed_after_a_revision():
    twice = ("Toy review", "toy two", "Toy review")
    first, second = unit_plan("plan-1", 1, *twice), unit_plan("plan-2", 2, *twice, "toy four")
    old, new = held("u1:l3", outcome=Outcome.PARTIAL), held("u1:l3", 2, days=1, outcome=Outcome.PARTIAL)
    now = standing(old, new, line="u1:l1", plans=(first, second))
    assert now.id_now(old.line) is None and now.held_now(old.line)
    assert now.begun_in(old.box, DAY + timedelta(days=2), 30) == ()                 # the third was begun, not the first
    assert now.id_now(new.line) == "u1:l3" and now.id_now(held("u1:l2").line) == "u1:l2"
    parted = standing(held("u1:l3"), plans=(first, unit_plan("plan-2", 2, "toy extra", "Toy review", "toy four")))
    assert parted.id_now(parted.sittings[0].line) is None                           # one is left, and which is not said


def test_lines_with_the_same_words_are_done_each_for_itself():
    plans = (unit_plan("plan-1", 1, "Toy review", "toy two", "Toy review", "toy four"),)
    now = replace(standing(held("u1:l3"), plans=plans), line=SittingLine("plan-1", 1, "u1", 1, "u1:l4"))
    assert now.done == ("Toy review",) and [i for i, _ in now.passed_over] == ["u1:l1", "u1:l2"]
    both = replace(now, sittings=(held("u1:l1"), held("u1:l3", days=1)))
    assert both.done == ("Toy review", "Toy review") and [i for i, _ in both.passed_over] == ["u1:l2"]
    revised = standing(held("u1:l1"), line="u1:l4", plans=(plans[0], replace(plans[0], envelope=SECOND.envelope, version=2)))
    assert [i for i, _ in revised.passed_over] == ["u1:l2"]                         # one of the two was done: none is accused
