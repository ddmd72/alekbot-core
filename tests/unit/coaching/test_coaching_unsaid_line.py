"""A closer that says nothing of the line (`LineRule.unsaid_by`, COACHING_PLATFORM_RFC §5.3.2), on the toy type: the answers
decide whether it is done, and only the coach's own word is a judgement. Every value is invented."""
from dataclasses import replace
from datetime import datetime, time, timedelta, timezone

import pytest

from src.domain.coaching.api import with_line_rule
from src.domain.coaching.names import Actor, Outcome
from src.domain.coaching.records import Amendment
from src.domain.coaching.sittings import Act, SittingRead, amended
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from tests.fixtures.coaching_types import toy
from tests.unit.coaching.test_coaching_line_rule import CUT, LEFT, PLAN, RIGHT, YES, _at, _close
from tests.unit.coaching.write_world import DAY

QUIET = with_line_rule(replace(toy.BOXES[0], named=toy.NAMED, evidence_kinds=toy.COVER_BOX.evidence_kinds,
                               closers=("toy:close", "toy:slip")),
                       replace(toy.COVER_RULE, unsaid_by=("toy:slip", "day_end")))


def _added(held, *evidence, **fields):
    at = datetime.combine(DAY + timedelta(days=1), time(9), timezone.utc)
    return amended(held, QUIET, Amendment(at.date(), at, Actor.COACH_TURN, fields, "toy reason"), Act(None, at, report=fields),
                   SittingRead(evidence, PLAN)).record


@pytest.mark.parametrize("closer", ["toy:slip", "day_end"])
@pytest.mark.parametrize("evidence, outcome, ran", [((LEFT, RIGHT), "done", "yes"), ((LEFT,), "partial", "cut_short"),
                                                    ((), "partial", "cut_short")])
def test_the_answers_decide_whatever_the_closer_calls_it(closer, evidence, outcome, ran):
    held = _close(_at(), *evidence, report={**CUT, "stopped_words": "toy silence"}, closer=closer, box=QUIET).record
    assert (held.outcome.value, held.record["ran"], held.envelope.flags) == (outcome, ran, ())
    assert held.record["stopped_words"] == "toy silence"


def test_what_is_added_later_is_judged_the_same_way_until_the_coach_says_how_it_ran():
    short = _close(_at(), LEFT, report=CUT, closer="toy:slip", box=QUIET).record
    assert _added(short, LEFT, RIGHT, felt="steady").outcome is Outcome.DONE
    judged = _added(short, LEFT, **CUT)
    assert judged.outcome is Outcome.PARTIAL and _added(judged, LEFT, RIGHT, felt="steady").outcome is Outcome.PARTIAL
    lacks = _added(short, LEFT, **YES)
    assert (lacks.outcome, lacks.envelope.flags) == (Outcome.PARTIAL, ("yes_kept_partial",))


def test_an_answer_taken_back_takes_the_word_of_the_rule_back_too():
    whole = _close(_at(), LEFT, RIGHT, closer="toy:slip", box=QUIET).record
    less = _added(whole, LEFT, felt="steady")
    assert less.outcome is Outcome.PARTIAL and "ran" not in less.record


def test_the_trial_waits_for_the_coachs_word():
    assert _close(_at("trial"), LEFT, RIGHT, closer="toy:slip", box=QUIET).record.outcome is Outcome.PARTIAL


def test_startup_refuses_a_name_that_closes_nothing():
    box = with_line_rule(replace(toy.BOXES[0], named=toy.NAMED, evidence_kinds=toy.COVER_BOX.evidence_kinds),
                         replace(toy.COVER_RULE, unsaid_by=("toy:note",)))
    problems = descriptor_problems(replace(toy.cover_descriptor(), boxes=(box, toy.BOXES[1])), TypeAssets(toy.SKILLS, toy.TEXTS))
    assert problems == (f"box {toy.SESSION}: line rule: 'toy:note' closes no sitting of the box",)
