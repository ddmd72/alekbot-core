"""The sitting rule, applied (`src/domain/coaching/sittings.py`, COACHING_PLATFORM_RFC §5.3.2, ruling 12), over the
toy's session box."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.extension.boxes import Verdict
from src.domain.coaching.names import Actor, Flag, KernelCloser, Outcome, SittingStatus
from src.domain.coaching.records import (Amendment, EvidenceRecord, EvidenceSource, PlanRecord, SittingLine)
from src.domain.coaching.sittings import (NOT_ACTIVE, Act, Amend, Feed, NewSitting, SittingRead, advance, amended,
                                          amendment_problems, close_for_pause, closed, late_report,
                                          next_line_problem, open_decision, settle)
from src.domain.coaching.store_calls import PointerMark
from src.domain.coaching.switches import Switches
from tests.fixtures.coaching_types import toy
from tests.fixtures.coaching_types.toy import LINES, RULE, SESSION

from .kit import DAY, NOON, env, sitting

BOX = toy.descriptor().box(SESSION)      # record fields: drills (integer), felt (steady · shaky)
BOXES = {SESSION: BOX}


def _drills(count, on=DAY):
    """What was read for a sitting of `on` that holds `count` drills."""
    return SittingRead(evidence=tuple(EvidenceRecord(
        replace(env(f"ev-{n + 1}", "evidence", on=on), at=NOON), "toy:drill", {}, EvidenceSource("turn"))
        for n in range(count)))


def _act(closer="toy:close"):
    return Act(closer, NOON)


def _moved(pointer, outcome):
    """The pointer's line after a sitting of that line closed by the toy with `outcome`, in the toy's plan."""
    line = SittingLine("plan-1", 1, "u1", 1, pointer or LINES[0])
    plan = PlanRecord(env("plan-1", "plan"), "unit_plan", "u1", 1, outline=({}, {}, {}))
    drills = {Outcome.DONE: 2, Outcome.PARTIAL: 1}[outcome]
    judged = closed(sitting(SESSION, 1, line=line), BOX, _act(), replace(_drills(drills), plan=plan))
    mark = PointerMark(pointer, "plan-1", 1, 1) if pointer else None
    after = advance(RULE, mark, judged, None) or mark
    return after.line if after is not None else None


def test_two_sittings_of_one_box_on_one_day_get_two_sequence_numbers():
    first = open_decision((), SESSION, DAY, active=True)
    assert first == NewSitting(f"{DAY.isoformat()}:{SESSION}:1", 1)
    done = replace(sitting(SESSION, 1), status=SittingStatus.CLOSED)
    assert open_decision((done,), SESSION, DAY, active=True) == NewSitting(f"{DAY.isoformat()}:{SESSION}:2", 2)
    assert open_decision((done,), SESSION, DAY + timedelta(days=1), active=True).seq == 1


def test_a_second_opener_feeds_the_open_record_and_a_paused_programme_opens_nothing():
    open_one = sitting(SESSION, 1)
    assert open_decision((open_one,), SESSION, DAY, active=True) == Feed(open_one.envelope.id)
    assert open_decision((), SESSION, DAY, active=False) == NOT_ACTIVE


def test_the_box_rule_decides_the_outcome_and_what_was_done():
    record = closed(sitting(SESSION, 1), BOX, _act(), _drills(2)).record
    assert (record.status, record.outcome, record.closed_by, record.record) == (
        SittingStatus.CLOSED, Outcome.DONE, "toy:close", {"drills": 2})
    assert closed(sitting(SESSION, 1), BOX, _act(), _drills(1)).record.outcome is Outcome.PARTIAL


def test_settle_closes_only_what_an_ended_day_left_open():
    yesterday = replace(sitting(SESSION, 1, on=DAY - timedelta(days=1)), opened_at=NOON - timedelta(days=1))
    today = sitting(SESSION, 1)
    reads = {yesterday.envelope.id: _drills(1, on=DAY - timedelta(days=1))}
    shut = [j.record for j in settle((yesterday, today), DAY, BOXES, NOON, reads)]
    assert [s.envelope.id for s in shut] == [yesterday.envelope.id]
    assert (shut[0].closed_by, shut[0].outcome) == (KernelCloser.DAY_END.value, Outcome.PARTIAL)
    assert settle((yesterday,), DAY, BOXES, NOON)[0].record.outcome is Outcome.UNKNOWN


def test_a_pause_starting_today_closes_the_days_open_sittings_partial():
    shut = close_for_pause((sitting(SESSION, 1), sitting(SESSION, 1, on=DAY - timedelta(days=1))), DAY, BOXES,
                           _act("pause"), {})
    assert [(s.performed_on, s.outcome, s.closed_by) for s in shut] == [(DAY, Outcome.PARTIAL, "pause")]


def test_a_late_report_amends_the_days_latest_record_or_opens_one():
    first, second = replace(sitting(SESSION, 1), status=SittingStatus.CLOSED), sitting(SESSION, 2)
    assert late_report((first, second), SESSION, DAY) == Amend(second.envelope.id)
    assert late_report((first,), SESSION, DAY - timedelta(days=2)).seq == 1


def test_the_pointer_moves_only_to_a_line_of_the_unit_plan_in_force():
    assert _moved(None, Outcome.DONE) is None            # no unit plan came into force: there is nothing to move
    assert _moved("u1:l1", Outcome.DONE) == "u1:l2"
    assert _moved("u1:l1", Outcome.PARTIAL) == "u1:l1"   # the toy always names one line on; only a done line is left
    assert _moved("u1:l3", Outcome.DONE) == "u1:l3"      # past the plan: it stays


LATER = NOON + timedelta(days=1)


def _late(record, actor=Actor.COACH_TURN, why="they said so the next day"):
    return Amendment(DAY, LATER, actor, record, why)


def _unknown():
    return closed(sitting(SESSION, 1, on=DAY - timedelta(days=1)), BOX, _act("day_end")).record


def _amended(record, amendment, drills=0):
    done = amended(record, BOX, amendment, Act(None, LATER), _drills(drills, on=DAY - timedelta(days=1)))
    return done if isinstance(done, tuple) else done.record


def test_a_coach_amendment_reruns_the_boxs_outcome_over_what_the_sitting_holds():
    late = _late({"drills": 2, "felt": "steady"})
    record = _amended(_unknown(), late, 2)
    assert (record.outcome, record.record, record.amendments) == (Outcome.DONE, {"drills": 2, "felt": "steady"},
                                                                  (late,))


def test_a_code_amendment_keeps_the_outcome_and_none_clears_a_field():
    first = _amended(_unknown(), _late({"felt": "shaky"}), 1)
    record = _amended(first, _late({"felt": None}, actor=Actor.CODE, why=""), 2)
    assert record.outcome is Outcome.PARTIAL and record.record == {"drills": 1} and len(record.amendments) == 2


@pytest.mark.parametrize("record, why, problems", [
    ({"drills": 2, "felt": "steady"}, "late report", ()),
    ({"felt": None}, "late report", ()),                                     # None clears a field
    ({}, "late report", ("an amendment adds at least one field",)),
    ({"laps": 2}, "late report", ("field 'laps' is not declared",)),
    ({"drills": 2.0}, "late report", ("field 'drills' takes integer, got 2.0",)),
    ({"felt": "dizzy"}, "late report", ("field 'felt' takes enum of steady, shaky, got 'dizzy'",)),
    ({"drills": 1}, " ", ("a coach amendment needs its why",)),
])
def test_an_amendment_is_checked_against_its_box(record, why, problems):
    assert amendment_problems(_late(record, why=why), BOX) == problems


def test_an_amendment_outside_the_boxs_fields_or_of_an_open_sitting_is_refused():
    assert _amended(_unknown(), _late({"laps": 3})) == ("field 'laps' is not declared",)
    assert _amended(sitting(SESSION, 1), _late({"drills": 1})) == ("an open sitting is fed, not amended",)


# ----------------------------------------------------------------------------- the view, the line and the pointer
# (the toy with `COVER_RULE`: a line needs both sides, over one sitting or several, and the client's yes)

COVER = toy.COVER_BOX
PLAN = PlanRecord(env("plan-1", "plan"), "unit_plan", "u1", 1, outline=({"drill": "stand"}, {"drill": "hop"}))
MARK = PointerMark("u1:l1", "plan-1", 1, 1)
YES = {"ran": "yes"}


def _at(line="u1:l1", days=0, seq=1, version=1):
    on = DAY + timedelta(days=days)
    record = sitting(SESSION, seq, on=on, line=SittingLine("plan-1", version, "u1", 1, line))
    return replace(record, opened_at=NOON + timedelta(days=days))


def _side(name, days=0, minute=1, turn="", kind="toy:drill"):
    on = DAY + timedelta(days=days)
    stamp = replace(env(f"ev-{name}-{days}-{minute}", "evidence", on=on, minute=minute),
                    turn=TurnRef(turn, 1, 0, 1) if turn else None)
    return EvidenceRecord(stamp, kind, {"side": name}, EvidenceSource("turn"))


def _shut(record, *evidence, report=None, closer="toy:close", sittings=(), plan=PLAN, turn="t-close"):
    act = Act(closer, record.opened_at + timedelta(hours=1), turn, report or {})
    return closed(record, COVER, act, SittingRead(tuple(evidence), plan, tuple(sittings)))


def test_the_rule_sees_the_line_its_evidence_the_report_and_the_closer():
    judged = _shut(_at(), _side("left"), _side("right", kind="toy:kit"), report=YES)
    view = judged.view
    assert (view.box, view.origin, view.performed_on, view.closer) == (SESSION, "chat", DAY, "toy:close")
    assert view.line_fields == {"drill": "stand"} and view.lines == ("u1:l1", "u1:l2")
    assert [(e.id, e.kind, dict(e.fields)) for e in view.evidence] == [("ev-left-0-1", "toy:drill", {"side": "left"})]
    assert view.report == YES and view.record == YES and view.earlier == ()


def test_the_evidence_of_a_sitting_is_its_days_up_to_its_close_and_what_their_turns_wrote():
    opened = replace(_at(), envelope=replace(_at().envelope, turn=TurnRef("t-open", 1, 0, 1)))
    seen = _shut(opened, _side("left", minute=-9, turn="t-open"), _side("left", minute=-8, turn="t-before"),
                 _side("left", minute=5), _side("left", minute=90, turn="t-close"), _side("left", minute=91, turn="t-x"),
                 _side("left", days=1), _side("right", days=1, turn="t-close"))
    assert [e.id for e in seen.view.evidence] == ["ev-left-0--9", "ev-left-0--8", "ev-left-0-5", "ev-left-0-90",
                                                     "ev-right-1-1"]        # -8: before it was opened, on its day
    again = amended(seen.record, COVER, Amendment(DAY, LATER, Actor.COACH_TURN, {"felt": "steady"}, "late", "t-late"),
                    Act(None, LATER, "t-late", {"felt": "steady"}),
                    SittingRead((_side("right", days=1, turn="t-late"), _side("left", minute=90, turn="t-close")), PLAN))
    assert [e.id for e in again.view.evidence] == ["ev-left-0-90", "ev-right-1-1"] and again.view.closer is None
    third = amended(again.record, COVER, Amendment(DAY, LATER, Actor.COACH_TURN, YES, "late", "t-3"),
                    Act(None, LATER, "t-3", YES), SittingRead((_side("right", days=1, turn="t-late"),), PLAN))
    assert [e.id for e in third.view.evidence] == ["ev-right-1-1"]          # an earlier report's turn still counts


def test_a_line_is_finished_over_several_evenings_and_only_by_its_own():
    first = _shut(_at(), _side("left"), report=YES).record
    assert (first.outcome, first.envelope.flags) == (Outcome.PARTIAL, ("yes_kept_partial",))
    evening = _at(days=1)
    right = _side("right", days=1)
    done = _shut(evening, right, report=YES, sittings=(first,))
    assert done.record.outcome is Outcome.DONE and done.view.earlier == (first,) and done.record.envelope.flags == ()
    for other in (replace(first, line=replace(first.line, line="u1:l2")), replace(first, box="toy:other"),
                  replace(first, line=replace(first.line, version=2)), replace(first, line=replace(first.line, attempt=2)),
                  replace(first, status=SittingStatus.OPEN), replace(first, outcome=Outcome.UNKNOWN),
                  replace(first, performed_on=DAY + timedelta(days=2))):
        assert _shut(evening, right, report=YES, sittings=(other,)).view.earlier == ()


def test_a_line_run_again_after_it_was_done_starts_anew():
    begun = _shut(_at(), _side("left"), report=YES).record
    done = _shut(_at(days=1), _side("right", days=1), report=YES, sittings=(begun,)).record
    assert done.outcome is Outcome.DONE
    again = _shut(_at(days=2), _side("right", days=2), report=YES, sittings=(begun, done))
    assert again.view.earlier == () and again.record.outcome is Outcome.PARTIAL
    last = _shut(_at(days=3), _side("left", days=3), report=YES, sittings=(begun, done, again.record))
    assert last.view.earlier == (again.record,) and last.record.outcome is Outcome.DONE


def test_the_earlier_evenings_count_back_to_a_gap_of_the_switchs_days_between_two_sittings_of_the_box():
    def evening(day, line="u1:l1", box=SESSION):
        shut = _shut(_at(line, days=day), _side("left", days=day), report={"felt": "steady"}).record
        return replace(shut, box=box, envelope=replace(shut.envelope, id=f"{day}:{box}"))

    def earlier(*sittings, below):
        now = _at(days=30)
        read = SittingRead((), PLAN, sittings, below)
        return [s.performed_on for s in closed(now, COVER, Act("toy:close", now.opened_at), read).view.earlier]

    first, other_line, third = evening(0), evening(10, "u1:l2"), evening(20)
    days = [first.performed_on, third.performed_on]
    assert earlier(first, other_line, third, below=11) == days          # an evening on another line is no gap
    assert earlier(third, first, below=20) == days[1:]                  # 20 days between the first two, in any order
    assert earlier(first, evening(10, box="toy:other"), third, below=20) == days[1:]    # another box fills no gap
    assert earlier(first, other_line, third, below=10) == []            # the last gap itself is of ten days
    assert SittingRead().line_only_below == Switches().return_line_only_below


def test_a_pause_keeps_what_the_sitting_holds_and_an_undeclared_box_closes_too():
    kept = _side("left", minute=1)
    act = Act("pause", NOON + timedelta(minutes=5), "t-pause")
    gone = sitting("toy:gone", 1)
    shut = close_for_pause((_at(), gone), DAY, {SESSION: COVER}, act, {_at().envelope.id: SittingRead((kept,), PLAN)})
    assert [(s.box, s.outcome, s.closed_by, s.closed_turn, dict(s.record)) for s in shut] == [
        (SESSION, Outcome.PARTIAL, "pause", "t-pause", {"sides": ["left"]}),
        ("toy:gone", Outcome.PARTIAL, "pause", "t-pause", {})]


def test_an_opener_never_feeds_a_sitting_of_another_day():
    answer = open_decision((_at(days=-1),), SESSION, DAY, active=True)
    assert isinstance(answer, str) and _at(days=-1).envelope.id in answer


BOTH = (_side("left"), _side("right"))


def _pointer(judged, mark=MARK, was=None, sittings=()):
    return advance(COVER.rule, mark, judged, was, sittings)


def test_a_line_gone_through_moves_the_pointer_and_the_last_one_empties_it():
    assert _pointer(_shut(_at(), *BOTH, report=YES)) == replace(MARK, line="u1:l2")
    last = _shut(_at("u1:l2"), *BOTH, report=YES)
    assert _pointer(last, replace(MARK, line="u1:l2")) == replace(MARK, line=None)      # the stamp stays
    assert _pointer(_shut(_at(), _side("left"), report=YES)) is None                    # partial: it is run again


@pytest.mark.parametrize("mark", [
    None, replace(MARK, line="u1:l2"), replace(MARK, plan="plan-2"), replace(MARK, version=2), replace(MARK, attempt=2),
    replace(MARK, line=None),
])
def test_a_sitting_moves_only_the_pointer_that_stands_on_its_own_line(mark):
    assert _pointer(_shut(_at(), *BOTH, report=YES), mark) is None


def test_a_trial_and_a_line_whose_plan_was_not_read_move_nothing():
    trial = _shut(replace(_at(), line="trial"), *BOTH, report=YES, sittings=(_shut(_at(days=-1)).record,))
    assert trial.record.outcome is Outcome.DONE and trial.view.earlier == () and _pointer(trial) is None
    unread = _shut(_at(), *BOTH, report=YES, plan=None)
    assert unread.view.lines == () and _pointer(unread) is None
    gone = _shut(_at("u1:l7"), *BOTH, report=YES)
    assert gone.view.line_fields == {} and _pointer(gone) is None


def test_the_line_the_coach_names_is_taken_from_any_line_but_not_once_a_later_day_has_run():
    named = _shut(_at(), _side("left"), report={"next_line": "u1:l2"})
    assert _pointer(named) == replace(MARK, line="u1:l2")
    back = _shut(_at("u1:l2"), report={"next_line": "u1:l1"})
    assert _pointer(back, replace(MARK, line=None)) == MARK                             # an emptied pointer too
    assert _pointer(named, replace(MARK, line="u1:l2")) is None                         # it stands there already
    assert _pointer(named, replace(MARK, version=2)) is None                            # the plan was revised
    assert _pointer(named, sittings=(_at(days=1),)) is None
    assert _pointer(named, sittings=(replace(_at(days=1), box="toy:other"), _at())) is not None


def test_a_rule_may_not_pass_a_line_nor_name_one_outside_the_plan():
    plan = replace(PLAN, outline=PLAN.outline + ({},))
    judged = _shut(_at(), *BOTH, report=YES, plan=plan)
    for proposed, line in (("u1:l3", None), ("u1:l1", None), ("u1:l9", None), ("u1:l2", "u1:l2")):
        rule = replace(COVER.rule, advance=lambda view, verdict: proposed)
        moved = advance(rule, MARK, judged, None)
        assert (moved.line if moved is not None else None) == line


def test_an_amendment_moves_the_pointer_only_by_turning_the_line_done():
    held = _shut(_at(), _side("left")).record
    late = Amendment(DAY, LATER, Actor.COACH_TURN, YES, "they told it later", "t-late")
    read = SittingRead((_side("left"), _side("right", days=1, turn="t-late")), PLAN)
    judged = amended(held, COVER, late, Act(None, LATER, "t-late", YES), read)
    assert judged.record.outcome is Outcome.DONE and judged.record.record == {"ran": "yes", "sides": ["left", "right"]}
    assert _pointer(judged, was=held.outcome) == replace(MARK, line="u1:l2")
    assert _pointer(judged, was=Outcome.DONE) is None                   # it was done before
    assert _pointer(judged, replace(MARK, line="u1:l2"), held.outcome) is None      # a later sitting moved it


def test_an_amendment_may_take_done_back_and_replaces_what_an_earlier_verdict_flagged():
    flagged = _shut(replace(_at(), envelope=replace(_at().envelope, flags=("fallback_open",))), _side("left"),
                    report=YES).record
    assert flagged.envelope.flags == ("fallback_open", "yes_kept_partial")
    cut = {"ran": "cut_short"}
    judged = amended(flagged, COVER, Amendment(DAY, LATER, Actor.COACH_TURN, cut, "they stopped early"),
                     Act(None, LATER, "", cut), SittingRead((_side("left"),), PLAN))
    assert judged.record.envelope.flags == ("fallback_open",) and judged.record.record["sides"] == ["left"]
    assert _pointer(judged, was=Outcome.DONE) is None


def test_a_box_with_no_rule_closes_undecided_and_its_amendment_decides_nothing():
    plain = replace(COVER, rule=None)
    judged = closed(_at(), plain, Act("day_end", NOON))
    assert judged.record.outcome is Outcome.UNKNOWN and judged.record.record == {}
    later = amended(judged.record, plain, Amendment(DAY, LATER, Actor.COACH_TURN, YES, "late"), Act(None, LATER))
    assert later.record.outcome is Outcome.UNKNOWN and later.record.record == YES


def test_a_report_names_only_a_line_of_the_plan_its_sitting_runs():
    line, read = _at().line, SittingRead(plan=PLAN)
    assert next_line_problem({"next_line": "u1:l2"}, line, read) == ""
    assert next_line_problem(YES, line, read) == "" and next_line_problem({"next_line": "x"}, "trial", read) == ""
    assert next_line_problem({"next_line": "x"}, line, SittingRead()) == ""
    refused = next_line_problem({"next_line": "u2:l1"}, line, read)
    assert "u1:l1, u1:l2" in refused and refused.startswith("next_line")


# ----------------------------------------------------------------------------- the edges of the table


def test_an_open_sitting_of_another_box_neither_feeds_nor_stops_an_opener():
    assert open_decision((sitting("toy:other", 1),), SESSION, DAY, active=True) == NewSitting(
        sitting(SESSION, 1).envelope.id, 1)


def test_what_another_client_day_holds_is_no_part_of_a_sitting_still_open_then():
    late = Act("toy:close", NOON + timedelta(days=1, hours=1), "t-close")
    seen = closed(_at(), COVER, late, SittingRead((_side("left"), _side("right", days=1, turn="t-next")), PLAN))
    assert [e.id for e in seen.view.evidence] == ["ev-left-0-1"]


def test_a_flag_is_kept_once_however_often_the_sitting_is_judged():
    other = next(f for f in Flag if f is not Flag.YES_KEPT_PARTIAL)
    box = replace(COVER, rule=replace(COVER.rule, judge=lambda view: Verdict(Outcome.PARTIAL, {}, (other,))))
    first = closed(_at(), box, _act()).record
    again = amended(first, box, _late({"felt": "steady"}), Act(None, LATER)).record
    assert first.envelope.flags == again.envelope.flags == (other.value,)


def test_a_line_that_is_none_of_the_plan_or_that_code_closes_with_is_not_taken():
    assert _pointer(_shut(_at(), _side("left"), report={"next_line": "u9:l1"})) is None
    assert _pointer(_shut(_at(), *BOTH, report={**YES, "next_line": "u9:l1"})) is None
    assert _pointer(_shut(_at(), _side("left"), report={"next_line": "u1:l2"}, closer="day_end")) is None


def test_a_closed_sitting_keeps_from_the_next_one_of_the_day_only_what_its_line_takes():
    """The toy's line takes the left side alone; a trial, and a line whose plan was not read, take everything."""
    asked = []

    def takes(line_fields, evidence):
        asked.append(line_fields)
        return evidence.fields["side"] == "left"

    box = replace(COVER, rule=replace(COVER.rule, takes=takes))
    first = replace(_shut(_at(), report=YES).record, closed_at=NOON + timedelta(minutes=30))
    second = replace(_at("u1:l2"), seq=2, opened_at=NOON + timedelta(minutes=60),
                     envelope=replace(_at().envelope, id="second", turn=TurnRef("t-open", 1, 0, 1)))
    said = (_side("left", minute=5), _side("right", minute=10), _side("left", minute=20, turn="t-open"),
            _side("left", minute=40))

    def sees(rule_box, before, *versions):
        shut = closed(second, rule_box, Act("toy:close", NOON + timedelta(minutes=90), "t-close"),
                      SittingRead(said, PLAN, (before,), versions=versions))
        return [e.id for e in shut.view.evidence]

    assert sees(box, first) == ["ev-right-0-10", "ev-left-0-20", "ev-left-0-40"]
    assert asked and all(fields == PLAN.outline[0] for fields in asked)
    assert sees(COVER, first) == ["ev-left-0-20", "ev-left-0-40"]                # by default a line takes everything
    asked.clear()
    replaced = replace(first, line=replace(first.line, plan="plan-0"))
    for other in (replace(first, line="trial"), replaced):
        assert sees(box, other) == ["ev-left-0-20", "ev-left-0-40"] and not asked
    before = replace(PLAN, envelope=replace(PLAN.envelope, id="plan-0"), outline=({"drill": "sit"},))
    assert sees(box, replaced, before) == ["ev-right-0-10", "ev-left-0-20", "ev-left-0-40"]
    assert asked and all(fields == {"drill": "sit"} for fields in asked)        # by the version it ran
