"""The kernel's rule of a line (`line_rule.py`, COACHING_PLATFORM_RFC §5.5.5) and one line over the versions of a plan
(`line_versions.py`, §5.3.2), on the toy type, which declares and has no rule code of its own: when a sitting ends as
done, what its record keeps, which evenings count after a revision, and that the summary and the rule tell a line by one
way. Every value is invented."""
from dataclasses import replace
from datetime import datetime, time, timedelta, timezone

import pytest

from src.domain.coaching import line_versions
from src.domain.coaching.api import LineRule, NamelessLine, missing_things, with_line_rule
from src.domain.coaching.facts import Facts
from src.domain.coaching.line_rule import RECORD_FIELDS
from src.domain.coaching.names import Actor, Outcome, RecordKind
from src.domain.coaching.records import Amendment, EvidenceRecord, EvidenceSource, PlanRecord, SittingLine
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.sittings import Act, SittingRead, amended, closed
from src.domain.coaching.standing import Standing
from src.domain.coaching.strands import last_sittings
from src.domain.coaching.switches import Switches
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from src.services.coaching.sitting_service import SittingService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import env, sitting
from tests.unit.coaching.test_coaching_sitting_service import CoverWorld
from tests.unit.coaching.write_world import DAY, item

BOX = toy.COVER_BOX
ASSETS = TypeAssets(toy.SKILLS, toy.TEXTS)
YES, CUT = {"ran": "yes"}, {"ran": "cut_short"}
STAND, HOP = {"what": "toy stand", "sides": ("left", "right")}, {"what": "toy hop"}
BELOW = Switches().return_line_only_below


def _plan(id_, version, *outline, days=-10):
    return PlanRecord(env(id_, RecordKind.PLAN, on=DAY + timedelta(days=days)), "unit_plan", "u1", version, outline=tuple(outline))


PLAN = _plan("plan-1", 1, STAND, HOP)


def _at(line="u1:l1", days=0):
    held = sitting(1, DAY + timedelta(days=days))
    return replace(held, line=line if line == "trial" else replace(held.line, line=line))


def _shows(side, kind="toy:drill", days=0):
    fields = {"side": side} if side else {"reps": 3}
    on = DAY + timedelta(days=days)
    return EvidenceRecord(env(f"ev-{kind}-{side}-{days}", RecordKind.EVIDENCE, on=on), kind, fields, EvidenceSource("turn"))


def _close(record, *evidence, report=None, closer="toy:close", earlier=(), box=BOX, plan=PLAN, versions=()):
    at = datetime.combine(record.performed_on, time(23), timezone.utc)
    return closed(record, box, Act(closer, at, "t-close", report or {}),
                  SittingRead(tuple(evidence), plan, tuple(earlier), versions=versions))


LEFT, RIGHT, TRIED = _shows("left"), _shows("right"), _shows("right", "toy:swing")


# ----------------------------------------------------------------------------- what a close decides


@pytest.mark.parametrize("evidence, report, closer, outcome, record, lacks", [
    ((LEFT, RIGHT), YES, "toy:close", "done", {"sides": ["left", "right"], **YES}, ()),
    ((LEFT, TRIED), YES, "toy:close", "done", {"sides": ["left", "right"], **YES}, ()),      # tried, not managed: an answer
    ((LEFT,), YES, "toy:close", "partial", {"sides": ["left"], **YES}, ("right",)),
    ((LEFT, _shows("right", "toy:remark")), YES, "toy:close", "partial", {"sides": ["left"], **YES}, ("right",)),
    ((LEFT, RIGHT), CUT, "toy:close", "partial", {"sides": ["left", "right"], **CUT}, ()),
    ((LEFT, RIGHT), {}, "toy:close", "partial", {"sides": ["left", "right"]}, ()),            # nobody said it was run
    ((), YES, "toy:close", "partial", {"sides": [], **YES}, ("left", "right")),
    ((), {}, "toy:close", "unknown", {"sides": []}, ("left", "right")),
    ((LEFT, RIGHT), {}, "day_end", "partial", {"sides": ["left", "right"]}, ()),
    ((), {}, "day_end", "unknown", {"sides": []}, ("left", "right")),
    ((LEFT,), {}, "pause", "partial", {"sides": ["left"]}, ("right",)),
])
def test_a_sitting_is_done_on_the_coachs_word_and_an_answer_to_everything_its_line_names(
        evidence, report, closer, outcome, record, lacks):
    judged = _close(_at(), *evidence, report=report, closer=closer)
    assert (judged.record.outcome.value, judged.record.record) == (outcome, record)
    assert missing_things(BOX, judged.view) == lacks
    assert judged.record.envelope.flags == (("yes_kept_partial",) if report == YES and lacks else ())


def test_what_an_earlier_evening_answered_counts_and_one_thing_at_least_is_answered_now():
    first = _close(_at(), LEFT, RIGHT, report=CUT).record
    empty = _close(_at(days=1), report=YES, earlier=(first,))
    assert empty.record.outcome is Outcome.PARTIAL and missing_things(BOX, empty.view) == ()
    begun = _close(_at(), LEFT, report=CUT).record
    later = _close(_at(days=1), _shows("right", days=1), report=YES, earlier=(begun,))
    assert later.record.outcome is Outcome.DONE and later.record.record["sides"] == ["right"]


def test_a_line_asks_only_for_what_it_names():
    one = _plan("plan-1", 1, {"what": "toy lean", "sides": ("right",)})
    judged = _close(_at(), LEFT, RIGHT, report=YES, plan=one)
    assert judged.record.outcome is Outcome.DONE and judged.record.record["sides"] == ["right"]
    assert _close(_at(), LEFT, report=YES, plan=one).record.outcome is Outcome.PARTIAL


def test_what_a_closing_call_says_was_answered_is_not_taken_without_the_evidence():
    judged = _close(_at(), LEFT, report={**YES, "sides": ["left", "right"]})
    assert judged.record.outcome is Outcome.PARTIAL and judged.record.record["sides"] == ["left"]
    assert _close(_at("u1:l2"), report={**CUT, "sides": ["left"]}, box=_nameless()).record.record == CUT


def test_a_closer_that_itself_says_the_line_was_run_is_judged_as_the_coachs_yes():
    box = with_line_rule(replace(toy.BOXES[0], named=toy.NAMED, closers=("toy:close", "toy:slip")),
                         replace(toy.COVER_RULE, run_by=("toy:slip",)))
    done = _close(_at(), LEFT, RIGHT, report={"felt": "steady"}, closer="toy:slip", box=box).record
    assert done.outcome is Outcome.DONE and done.record["ran"] == "yes"
    short = _close(_at(), LEFT, closer="toy:slip", box=box).record
    assert (short.outcome, short.record["ran"], short.envelope.flags) == (Outcome.PARTIAL, "yes", ("yes_kept_partial",))


def test_only_evidence_is_an_answer_and_what_was_fed_into_the_sitting_is_none():
    fed = replace(_at(), record={"sides": ["left", "right"], "felt": "steady"})
    judged = _close(fed, LEFT, report=YES).record
    assert judged.outcome is Outcome.PARTIAL and judged.record == {"sides": ["left"], "felt": "steady", **YES}
    bare = _close(replace(_at("u1:l2"), record={"sides": ["left"]}), RIGHT, report=YES, box=_nameless()).record
    assert "sides" not in bare.record


@pytest.mark.parametrize("fed, outcome", [({"felt": "steady"}, "partial"), ({"sides": []}, "unknown"), ({}, "unknown")])
def test_the_days_end_after_something_was_fed_is_partial(fed, outcome):
    assert _close(replace(_at(), record=fed), closer="day_end").record.outcome.value == outcome


def test_a_thing_a_line_names_twice_is_asked_for_and_kept_once():
    twice = _plan("plan-1", 1, {"what": "toy lean", "sides": ("left", "right", "left")})
    judged = _close(_at(), LEFT, report=YES, plan=twice)
    assert judged.record.record["sides"] == ["left"] and missing_things(BOX, judged.view) == ("right",)
    trial = _close(_at("trial"), LEFT, box=_nameless(things={"sides": ("left", "left")}))
    assert trial.record.record["sides"] == ["left"]


# ----------------------------------------------------------------------------- why a sitting stopped


@pytest.mark.parametrize("why", [{"stopped": "too_much"}, {"stopped": "stuck", "stopped_words": "the toy slope"},
                                 {"stopped": "outside"}, {"stopped_words": "the toy mat was wet"}])
def test_a_sitting_that_ends_short_keeps_why_and_the_summary_says_it(why):
    held = _close(_at(), LEFT, report={**CUT, **why}).record
    assert held.outcome is Outcome.PARTIAL and {k: held.record[k] for k in why} == why
    facts = _facts(held)
    [strand] = last_sittings(toy.cover_descriptor(), facts, False)
    assert all(str(said) in strand.lines[1] for said in why.values())


def _facts(*sittings):
    return Facts(day=DAY, values={}, recent_sittings=sittings)


@pytest.mark.parametrize("closer", ["day_end", "pause"])
def test_the_days_end_and_a_pause_give_no_reason_and_a_later_report_may(closer):
    shut = _close(_at(), LEFT, closer=closer).record
    assert shut.record == {"sides": ["left"]}
    told = _amend(shut, {"stopped": "outside"}, LEFT).record
    assert told.outcome is Outcome.PARTIAL and told.record == {"sides": ["left"], "stopped": "outside"}


def _amend(record, fields, *evidence):
    at = record.closed_at + timedelta(hours=10)
    change = Amendment(record.performed_on, at, Actor.COACH_TURN, fields, "they told it later", "t-late")
    return amended(record, BOX, change, Act(None, at, "t-late", fields), SittingRead(evidence, PLAN))


def test_an_addition_by_code_names_no_answer_since_nothing_judges_it():
    shut = _close(_at(), LEFT, report=CUT).record
    at = shut.closed_at + timedelta(hours=1)

    def added(box=BOX, **fields):
        change = Amendment(shut.performed_on, at, Actor.CODE, fields, "", "t-code")
        return amended(shut, box, change, Act(None, at, "t-code", fields), SittingRead((LEFT,), PLAN))

    told = added(sides=["left", "right"], felt="steady").record
    assert told.record == {"sides": ["left"], "felt": "steady", **CUT}
    assert told.amendments[-1].record == {"felt": "steady"} and told.outcome is Outcome.PARTIAL
    later = _close(_at(days=1), _shows("left", days=1), LEFT, report=YES, earlier=(told,))
    assert later.record.outcome is Outcome.PARTIAL and missing_things(BOX, later.view) == ("right",)
    assert added(sides=["right"]) == ("an amendment adds at least one field",)
    own = replace(BOX, rule=replace(BOX.rule, by_line=None))
    assert added(own, sides=["right"]).record.record["sides"] == ["right"]       # a type's own rule is left as it was


def test_a_line_that_is_done_did_not_end_short_so_no_reason_stays_on_it():
    short = _close(_at(), LEFT, RIGHT, report={**CUT, "stopped": "stuck", "stopped_words": "the toy slope"}).record
    done = _amend(short, YES, LEFT, RIGHT).record
    assert done.outcome is Outcome.DONE and done.record == {"sides": ["left", "right"], **YES}


def test_a_line_kept_by_an_earlier_call_is_left_once_an_addition_turns_it_done():
    kept = _close(_at(), LEFT, RIGHT, report={**CUT, "next_line": "u1:l1"})
    assert BOX.rule.advance(kept.view, kept.verdict) == "u1:l1"
    done = _amend(kept.record, YES, LEFT, RIGHT)
    assert done.record.outcome is Outcome.DONE and BOX.rule.advance(done.view, done.verdict) == "u1:l2"


# ----------------------------------------------------------------------------- a line that names nothing


def test_a_line_that_names_nothing_works_on_what_the_type_says_every_such_line_does():
    for line in ("u1:l2", "trial"):
        assert _close(_at(line), LEFT, report=YES).record.outcome is Outcome.PARTIAL
        assert _close(_at(line), LEFT, RIGHT, report=YES).record.outcome is Outcome.DONE


def _nameless(**said):
    return with_line_rule(replace(toy.BOXES[0], named=toy.NAMED), LineRule(toy.COVER_RULE.opens_on, nameless=NamelessLine(**said)))


def test_with_nothing_said_any_evidence_covers_it_unless_the_type_says_what_does():
    remark = _shows(None, "toy:remark")
    for box, done in ((_nameless(), True), (_nameless(worked=lambda view: any(e.kind == "toy:drill" for e in view.evidence)), False)):
        judged = _close(_at("u1:l2"), remark, report=YES, box=box)
        assert (judged.record.outcome is Outcome.DONE) == done and missing_things(box, judged.view) == ()
        assert judged.record.record == YES
        assert _close(_at("u1:l2"), report=YES, box=box).record.outcome is Outcome.PARTIAL


@pytest.mark.parametrize("evidence, by_left, by_none", [(LEFT, True, False), (RIGHT, False, False), (_shows(None), True, True)])
def test_a_line_takes_what_names_its_own_things_or_none(evidence, by_left, by_none):
    seen = _close(_at(), evidence).view.evidence[0]
    takes = _nameless().rule.takes
    assert (takes({"sides": ("left",)}, seen), takes(HOP, seen)) == (by_left, by_none)


# ----------------------------------------------------------------------------- one line over the versions of a plan


LEAN = {"what": "toy lean", "sides": ("left",)}
OLD = SittingLine("plan-1", 1, "u1", 1, "u1:l1")
NOW = SittingLine("plan-2", 2, "u1", 1, "u1:l2")
MOVED = _plan("plan-2", 2, LEAN, {**STAND, "what": "Toy  Stand"}, days=-1)      # a line put in before it moves its id


@pytest.mark.parametrize("first, second, now, same", [
    (PLAN, MOVED, NOW, True),
    (PLAN, MOVED, replace(NOW, line="u1:l1"), False),                            # the old id is another line's now
    (PLAN, MOVED, replace(NOW, attempt=2), False),
    (PLAN, _plan("plan-2", 2, LEAN, {**STAND, "what": "toy stand on sand"}), NOW, False),       # worded anew
    (PLAN, _plan("plan-2", 2, STAND, STAND), NOW, False), (_plan("plan-1", 1, STAND, STAND), MOVED, NOW, False),   # ambiguous
    (_plan("plan-1", 1, {"drill": "stand"}), _plan("plan-2", 2, LEAN, {"drill": "stand"}), NOW, False),            # no words
])
def test_the_rule_and_the_summary_count_the_same_evenings_of_a_line_over_its_versions(first, second, now, same):
    versions = (first, second)
    begun = _close(_at(), LEFT, report=CUT, plan=first).record
    begun = replace(begun, record={"sides": ["left"]})
    tonight = replace(_at(days=1), line=now)
    judged = _close(tonight, _shows("right", days=1), earlier=(begun,), plan=second, versions=versions)
    standing = Standing(since=DAY, sittings=(begun,), unit="u1", attempt=now.attempt, plan=second, versions=versions, line=now)
    counted = (begun,) if same else ()
    assert judged.view.earlier == counted == standing.begun_in(toy.SESSION, DAY + timedelta(days=1), BELOW)
    assert line_versions.same_line(OLD, now, versions) is same
    assert line_versions.same_line(now, OLD, versions) is same


def test_a_line_done_in_an_older_version_starts_anew_in_the_next():
    done = _close(_at(), LEFT, RIGHT, report=YES).record
    again = _close(replace(_at(days=1), line=NOW), _shows("left", days=1), report=YES, earlier=(done,), plan=MOVED,
                   versions=(PLAN, MOVED))
    assert again.view.earlier == () and missing_things(BOX, again.view) == ("right",)


def test_a_rule_a_type_wrote_itself_sees_the_evenings_of_its_lines_own_version_alone():
    begun = _close(_at(), LEFT, report=CUT).record
    own = replace(BOX, rule=replace(BOX.rule, by_line=None))
    judged = _close(replace(_at(days=1), line=NOW), earlier=(begun,), plan=MOVED, versions=(PLAN, MOVED), box=own)
    assert judged.view.earlier == ()
    again = _close(_at(days=1), LEFT, earlier=(begun,), box=own).view
    assert again.earlier == (begun,) and again.before == ()                      # their records, as it was written for
    assert [e.id for e in _close(_at(days=1), LEFT, earlier=(begun,)).view.before] == [LEFT.envelope.id]


def test_the_first_day_a_version_held_the_line_and_none_for_a_version_that_was_not_read():
    assert line_versions.since(NOW, (PLAN, MOVED)) == PLAN.envelope.on
    assert line_versions.since(replace(NOW, line="u1:l1"), (PLAN, MOVED)) == MOVED.envelope.on
    assert line_versions.since(NOW, (PLAN,)) is None
    another_unit = replace(PLAN, envelope=replace(PLAN.envelope, id="plan-0", on=DAY - timedelta(days=40)), for_="u0")
    assert line_versions.since(NOW, (another_unit, PLAN, MOVED)) == PLAN.envelope.on


# ----------------------------------------------------------------------------- through the service


@pytest.fixture
async def cover(kit_db):
    world = CoverWorld(kit_db)
    await _put(world, [{"what": "toy stand", "sides": ["left", "right"]}, {"what": "toy hop"}])
    return world


async def _put(world, outline, days=0):
    answer = await world.write("unit_plan", item("plan", kind="unit_plan", for_="u1", outline=outline, in_force=True,
                                                 why="correction: toy reason"), run=world.run(f"t-plan-{days}", days=days))
    assert not answer.failed, answer.text


async def test_an_evening_before_the_plan_was_revised_finishes_the_line_with_one_after_it(cover):
    await cover.open()
    await cover.side("left")
    await cover.close({**CUT, "stopped": "too_much"})
    await _put(cover, [{"what": "toy lean"}, {"what": "Toy stand", "sides": ["left", "right"]}, {"what": "toy hop"}], days=5)
    await cover.open(days=6, line=cover.line("u1:l2", plan="plan-2", version=2))
    await cover.side("right", days=6)
    done = await cover.close(YES, days=6)
    assert [s.envelope.id for s in done.view.earlier] == [f"{DAY}:{toy.SESSION}:1"]
    assert done.record.outcome is Outcome.DONE
    stored = cover.stored()[f"{DAY}:{toy.SESSION}:1"]
    assert stored["record"] == {"sides": ["left"], "ran": "cut_short", "stopped": "too_much"}


async def test_under_a_types_own_rule_the_same_evening_is_not_read(cover):
    descriptor = toy.cover_descriptor()
    own = replace(toy.COVER_BOX, rule=replace(toy.COVER_BOX.rule, by_line=None))
    registry = CoachingRegistry.build([TypeRegistration(replace(descriptor, boxes=(own, *descriptor.boxes[1:])), assets=ASSETS)])
    cover.sittings = SittingService(cover.store, registry, cover.sittings._replay, clock=cover.clock)
    await cover.open()
    await cover.side("left")
    await cover.close(CUT)
    await _put(cover, [{"what": "toy stand", "sides": ["left", "right"]}], days=5)
    await cover.open(days=6, line=cover.line(plan="plan-2", version=2))
    await cover.side("right", days=6)
    held = await cover.close(YES, days=6)
    assert held.view.earlier == () and held.record.outcome is Outcome.PARTIAL


# ----------------------------------------------------------------------------- what a type declares


def test_the_rule_brings_its_record_fields_and_the_type_declares_only_its_own():
    assert [f.name for f in BOX.record_fields] == [
        "drills", "felt", "sides", "ran", "stopped", "stopped_words", "next_line"]
    assert {f.name: f.values for f in RECORD_FIELDS if f.values} == {
        "ran": ("yes", "cut_short"), "stopped": ("too_much", "stuck", "outside")}
    assert BOX.ending_field == "ran" and BOX.rule.by_line is toy.COVER_RULE


def _declared(rule=toy.COVER_RULE, **box):
    made = with_line_rule(replace(toy.BOXES[0], **{"named": toy.NAMED, "evidence_kinds": BOX.evidence_kinds, **box}), rule)
    return replace(toy.cover_descriptor(), boxes=(made, toy.BOXES[1]))


@pytest.mark.parametrize("descriptor, problem", [
    (_declared(replace(toy.COVER_RULE, run_by=("toy:note",))), "line rule: 'toy:note' is no closer of the box"),
    (_declared(replace(toy.COVER_RULE, nameless=NamelessLine({"arms": ("left",)}))),
     "line rule: 'arms' is no field a line names things in"),
    (_declared(record_fields=RECORD_FIELDS[:1]), "record field 'ran' is the line rule's own"),
    (_declared(replace(toy.COVER_RULE, nameless=NamelessLine({"sides": ()}))),
     "line rule: a line that names nothing is given no 'sides' to work on"),
    (_declared(replace(toy.COVER_RULE, nameless=NamelessLine({"felt": ("left",)}))),
     "line rule: 'felt' is no field a line names things in"),
    (_declared(record_fields=toy.BOXES[0].record_fields + toy.BOXES[0].record_fields[1:]),
     "record field 'felt' is declared twice"),
    (_declared(evidence_kinds=("toy:drill",)), "named: 'toy:swing' answers and the box takes no such evidence"),
])
def test_startup_refuses_a_line_rule_that_cannot_be_gone_by(descriptor, problem):
    assert descriptor_problems(_declared(), ASSETS) == ()
    assert descriptor_problems(descriptor, ASSETS) == (f"box {toy.SESSION}: {problem}",)


def test_one_declaration_says_where_an_id_is_looked_up_under_a_message_and_beside_the_plan():
    facts = _facts()
    assert toy.NAMED.look_up == "client/gear.md" and toy.NAMED.where(facts) == "grep it in client/gear.md"
    sorted_ids = replace(toy.NAMED, addresses=lambda facts: "client/gear.md for a side, client/sides.md for a grade")
    assert sorted_ids.where(facts).endswith("for a grade") and sorted_ids.look_up == "client/gear.md"
    assert replace(toy.NAMED, pages=()).where(facts) == ""
