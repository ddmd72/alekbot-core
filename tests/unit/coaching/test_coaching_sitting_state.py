"""How the parts of a sitting's plan stand, the pure half (`src/domain/coaching/sitting_state.py`, COACHING_PLATFORM_RFC
§5.3.2, §5.3.4): what a value says and what it does not, what a run makes of the state before it, which sitting it is of,
what the store refuses, and what the summary and the pages show. On the toy, a practice of balance drills. Every value
is invented."""
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.names import Outcome, PartMark, PartStands, SittingStatus
from src.domain.coaching.pages import sittings_page
from src.domain.coaching.sitting_plan import MAX_PARTS
from src.domain.coaching.sitting_state import (PartState, SittingState, StateOutcome, _stretch, next_state, part_in_work,
                                               state_field, state_line, stated_sitting, turns_line)
from src.domain.coaching.store_calls import sitting_change_problem
from src.domain.coaching.summary import SUMMARY_MAX, RunKind, render_summary
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY, closed, sitting, value
from tests.unit.coaching.test_coaching_sitting_plan import AT, D, LATER, PLAN, _changed, _first, _open, part

NOT_REACHED, IN_WORK, FINISHED = PartStands
ALONE, WITH_HELP, NOT_DONE = PartMark
MORE = _changed(PLAN, why="they asked for it", parts=[part("a hop", "hops once", "right")], leave_out=["p2"])
WHOLE = "p1 finished alone; p2 in work; p3 finished not_done; p4 not reached"
KEPT, PARTLY, MISSING, NONE, UNREADABLE, OVERTAKEN = list(StateOutcome)[:6]


def _step(said, state=None, plan=PLAN, at=LATER, started=None):
    return next_state(plan, state, said, at, started or at)


def _parts(step):
    return {p.id: (p.stands, p.mark) for p in step.state.parts}


STATE = _step(WHOLE).state
READ = {"p1": (FINISHED, ALONE), "p2": (IN_WORK, None), "p3": (FINISHED, NOT_DONE), "p4": (NOT_REACHED, None)}


# ----------------------------------------------------------------------------- the value


@pytest.mark.parametrize("said", [
    WHOLE, "P1: Finished, alone;\nP2 - in_work;\nP3 finished not done\nP4 NOT_REACHED.",
    "p1 warm stand: finished alone; p2 (left first) in work; p3 new drill finished not_done; p4 the whole round not reached;",
    "p4 not reached, p3 finished not_done, p2 in work, p1 finished alone",
    f"{WHOLE}; p9 in work",                                                         # a number the plan has not
])
def test_a_whole_value_is_kept_however_it_is_punctuated(said):
    step = _step(said)
    assert (step.outcome, _parts(step), step.due, step.unread) == (KEPT, READ, ("p1", "p2", "p3", "p4"), ())
    assert (step.state.at, step.state.missed, [p.id for p in step.state.parts]) == (LATER, None, list(step.due))


@pytest.mark.parametrize("said", [
    "1 finished alone; 2 in work; 3 finished not_done; 4 not reached",
    "1: finished, alone\n2 - in_work\n3. finished not done\n4) NOT REACHED.",
    "1 alone, 2 in work, 3 finished not_done, 4 not reached",
    "1 warm stand: finished alone; 2 in work; 3 new drill finished not_done; 4 the whole round not reached",
])
def test_a_bare_number_at_the_place_of_a_parts_id_is_that_part(said):
    assert (_step(said).outcome, _parts(_step(said))) == (KEPT, READ)


@pytest.mark.parametrize("said, stands", [
    ("1 in work; 2, 3 and 4 not reached", (IN_WORK, NOT_REACHED, NOT_REACHED, NOT_REACHED)),
    ("1-2 in work; 3 to 4 not reached", (IN_WORK, IN_WORK, NOT_REACHED, NOT_REACHED)),
    ("1/2 in work; 3 4 not reached", (IN_WORK, IN_WORK, NOT_REACHED, NOT_REACHED))])
def test_bare_numbers_stand_together_as_the_ids_do(said, stands):
    assert tuple(stood for stood, _ in _parts(_step(said)).values()) == stands


@pytest.mark.parametrize("said", [
    "held 1 not reached; 2 in work; 3 in work; 4 in work",                          # a word before it
    "1 of 4 in work; 2 not reached; 3 not reached; 4 not reached",
    "1 went on for 3 rounds, 2 in work; 3 not reached; 4 not reached",
    "1 in work after 20 minutes; 2 not reached; 3 not reached; 4 not reached",
    "1 finished alone; 3 not reached", "3 finished alone, 1 in work", "1 of 4 finished alone; 3 not reached",   # a count
    "1 in work; 1 not reached; 2 finished alone", "4 not reached", "3 alone", "2027-03-09 in work",
])
def test_bare_numbers_that_do_not_name_every_part_are_a_miss_and_change_nothing(said):
    step = _step(said, STATE, at=LATER + timedelta(minutes=5))
    assert step.outcome is UNREADABLE and step.unread == ("p1", "p2", "p3", "p4")
    assert _parts(step) == READ and step.state.missed is not None


@pytest.mark.parametrize("said, unread", [
    ("p1 in work, 5 rounds; p2 not reached; p3 not reached; p4 not reached", ("p1",)),
    ("p1 in work; 2 not reached; p3 not reached; p4 not reached", ("p2",)),          # the others go by their ids
])
def test_a_number_inside_a_sentence_is_no_part(said, unread):
    assert _step(said).unread == unread


@pytest.mark.parametrize("said, read", [
    ("p1 with_help; p2 in work; p3 alone; p4 not reached", {"p1": WITH_HELP, "p3": ALONE}),
    ("P1 With help, p2 in work, P3: alone. p4 not reached", {"p1": WITH_HELP, "p3": ALONE}),
    ("p1 warm stand alone; p2 in work; p3 new drill with_help; p4 not reached", {"p1": ALONE, "p3": WITH_HELP}),
    ("p1, p3 alone; p2 in work; p4 not reached", {"p1": ALONE, "p3": ALONE}),
])
def test_a_mark_without_finished_is_a_finished_part_with_that_mark(said, read):
    step = _step(said)
    assert (step.outcome, step.unread) == (KEPT, ())
    assert {n: (FINISHED, mark) for n, mark in read.items()}.items() <= _parts(step).items()
    assert _parts(step)["p2"] == (IN_WORK, None) and _parts(step)["p4"] == (NOT_REACHED, None)


@pytest.mark.parametrize("said", ["not_done", "not done", "not alone", "alone with_help", "almost alone", "help"])
def test_no_other_words_read_as_a_mark(said):
    assert _step(f"p1 {said}; p2 in work; p3 not reached; p4 not reached").unread == ("p1",)


TRIED = "p1 in work; p2 finished alone; p3 not reached; p4 not reached"


@pytest.mark.parametrize("said, read, unread", [
    ("p1 not_done; p2 not done; p3 in work; p4 not reached", {"p1", "p2"}, ()),
    ("p1, p2 not_done; p3 in work; p4 not reached", {"p1", "p2"}, ()),
    ("p1 not_done, p2 in work, p3 not reached, p4 not reached", {"p1"}, ()),
    ("p1 not_done; p2 in work; p3 not_done; p4 not reached", {"p1"}, ("p3",)),       # p3 may be still to do
    ("p1, p3 not_done, p2 in work; p4 not reached", {"p1"}, ("p2", "p3")),           # what follows it takes no guess
    ("not p1 not_done; p2 in work; p3 in work; p4 not reached", set(), ("p1",)),
    ("p1 not_done: p2 in work; p3 in work; p4 not reached", set(), ("p1", "p2")),
])
def test_a_bare_not_done_is_of_a_part_that_was_tried_before(said, read, unread):
    step = _step(said, _step(TRIED, at=AT).state)
    assert step.unread == unread
    assert {n for n, stood in _parts(step).items() if stood == (FINISHED, NOT_DONE)} == read


@pytest.mark.parametrize("said, unread", [
    ("p1 in work with_help; p2 not reached; p3 not reached; p4 not reached", ("p1",)),
    ("p1 in work, alone; p2 not reached; p3 not reached; p4 not reached", ("p1",)),
    ("only p1 alone; p2 not reached; p3 not reached; p4 not reached", ("p1",)),
    ("p1 alone is left; p2 not reached; p3 not reached; p4 not reached", ("p1",)),
    ("p1 not_done with_help; p2 not reached; p3 not reached; p4 not reached", ("p1",)),
    ("p1 finished, p2 alone; p3 not reached; p4 not reached", ("p1", "p2")),
    ("p1 alone not_done, p2 with_help; p3 not reached; p4 not reached", ("p1", "p2")),
])
def test_a_mark_beside_other_words_is_no_answer(said, unread):
    assert _step(said).unread == unread


def test_numbers_that_stand_together_share_what_follows():
    step = _step("p1 finished with_help; p2, p3, p4 not reached")
    assert _parts(step) == {"p1": (FINISHED, WITH_HELP), **{n: (NOT_REACHED, None) for n in ("p2", "p3", "p4")}}


def test_a_parts_own_name_is_not_read_as_what_is_said_of_it():
    plan = _first({"why": "toy", "parts": [part("p2 in work; the walk"), part("not reached yet")]})
    step = _step("p1 p2 in work; the walk finished alone; p2 not reached yet in work", plan=plan)
    assert (step.outcome, _parts(step)) == (KEPT, {"p1": (FINISHED, ALONE), "p2": (IN_WORK, None)})


@pytest.mark.parametrize("said, left", [
    ("p1 finished; p2 in work; p3 not_done; p4 not reached", ("p1", "p3")),                     # no mark; no stand
    ("p1 went well; p2 in work; p3 finished alone; p4 in work", ("p1",)),
    ("p1 finished alone; p1 in work; p2 in work; p3 not reached; p4 not reached", ("p1",)),      # two answers for one part
    ("p1 finished alone; p2 in work", ("p3", "p4")),
    ("p1 finished alone, in work: p2, not reached: p3; p4 in work", ("p1", "p2", "p3")),         # no neighbour's words
    ("finished: p1; in work: p2; p3 in work; p4 in work", ("p1", "p2")),
    ("p1 to p2 not reached, p3 went well; p4 in work", ("p3",)),            # beside a stretch that reads
])
def test_a_value_that_reads_in_part_keeps_that_and_names_the_rest(said, left):
    held = _step("p1 in work; p2 not reached; p3 not reached; p4 not reached", at=AT).state
    step = _step(said, held)
    assert (step.outcome, step.unread, step.state.unread) == (PARTLY, left, left)
    before = {p.id: (p.stands, p.mark) for p in held.parts}
    now = _parts(step)
    assert {n: now[n] for n in left} == {n: before[n] for n in left} and tuple(now) == step.due and step.state.at == LATER


def test_a_line_that_does_not_read_costs_only_its_own_part_and_a_word_before_the_numbers_costs_what_it_opens():
    assert _step("p1 went well\np2 in work\np3 not reached\np4 not reached").unread == ("p1",)
    assert _step("not yet p1 finished alone, p2 in work; p3 not reached; p4 not reached").unread == ("p1", "p2")


@pytest.mark.parametrize("said, stands", [
    ("p1 to p4 not reached", (NOT_REACHED,) * 4), ("P1–P4: not reached.", (NOT_REACHED,) * 4),
    ("p1 - p3 in work; p4 not reached", (IN_WORK, IN_WORK, IN_WORK, NOT_REACHED)),
    ("p1 and p2 in work; p3 and p4 not reached", (IN_WORK, IN_WORK, NOT_REACHED, NOT_REACHED)),
    ("p1/p2 in work, p3 p4 not reached", (IN_WORK, IN_WORK, NOT_REACHED, NOT_REACHED)),
    ("p1, p2, and p3 in work; p4 not reached", (IN_WORK, IN_WORK, IN_WORK, NOT_REACHED)),
    ("p1, p3 to p4 in work; p2 not reached", (IN_WORK, NOT_REACHED, IN_WORK, IN_WORK)),
    ("p1 warm stand to p3 new drill in work; p4 not reached", (IN_WORK, IN_WORK, IN_WORK, NOT_REACHED)),
    ("p1 to p3 not reached; p4 in work", (NOT_REACHED, NOT_REACHED, NOT_REACHED, IN_WORK)),
    ("p1 to p9 in work", (IN_WORK,) * 4),                                           # past the plan's last part
])
def test_joined_numbers_share_the_words_and_a_stretch_is_every_part_of_it(said, stands):
    step = _step(said)
    assert (step.outcome, step.unread, tuple(p.stands for p in step.state.parts)) == (KEPT, (), stands)


@pytest.mark.parametrize("said, read", [
    ("p1 ✅, p2 in work", {"p2"}), ("p1 ?, p2 in work", {"p2"}), ("p1: p2 in work", {"p2"}), ("p1 + p2 in work", {"p2"}),
    ("p1, p2 ✅, p3 in work", {"p3"}), ("p1 to p3 ✅, p4 in work", {"p4"}), ("p1 to p2 ✅; p4 in work", {"p4"}),
    ("p1 or p2 in work; p4 in work", {"p4"}), ("p1 to p3; p4 in work", {"p4"}),
    ("p1 finished; p2 done; p3 not started; p4 in work", {"p4"}), ("p4 in work; the rest not reached", {"p4"}),
    ("p1 in work, they liked it; p4 in work", {"p4"}),
])
def test_another_sign_or_word_between_numbers_leaves_what_stands_before_it_unread(said, read):
    step = _step(said)
    assert (step.outcome, set(_parts(step))) == (PARTLY, read) and set(_parts(step).values()) == {(IN_WORK, None)}


@pytest.mark.parametrize("name, said, first", [
    ("in work", "p1 in work, p2 not reached", (IN_WORK, None)), ("in work", "p1 in work finished alone, p2 not reached", (FINISHED, ALONE)),
    ("in work", "p1 in work: in work; p2 not reached", (IN_WORK, None)), ("not", "p1 not reached, p2 not reached", (NOT_REACHED, None)),
    ("finished", "p1 finished with_help, p2 not reached", (FINISHED, WITH_HELP)),
    ("in work", "p1, p2 not reached", (NOT_REACHED, None)),
])
def test_a_part_named_with_the_states_own_words_is_read_by_them(name, said, first):
    plan = _first({"why": "toy", "parts": [part(name), part("hop")]})
    assert _parts(_step(said, plan=plan)) == {"p1": first, "p2": (NOT_REACHED, None)}


def test_a_very_long_value_is_not_read():
    step = _step("p1 in work; " + "toy " * 2000 + "; p2 in work")
    assert (step.outcome, step.unread, _parts(step)) == (UNREADABLE, step.due, {})


def test_a_stretch_makes_no_number_the_plan_has_not_and_a_value_too_long_is_a_miss():
    assert _stretch("p1", "p9999", PLAN.parts_now) == _stretch("p9999", "p1", PLAN.parts_now) == ("p1", "p2", "p3", "p4")
    assert _stretch("p7", "p9999", PLAN.parts_now) == ()
    assert _step("p2 to p9999 in work; p1 not reached").outcome is KEPT
    assert _step("p1 to p9999 to p3 in work; p9999 - p8 finished alone").unread == ()
    fits = "p1 to p4 in work" + " " * 3984
    assert (len(fits), _step(fits).outcome) == (4000, KEPT)
    step = _step(f"{fits} ", STATE, at=LATER.replace(minute=30))
    assert (step.outcome, step.state) == (UNREADABLE, replace(STATE, missed=LATER.replace(minute=30)))


@pytest.mark.parametrize("said, unread", [
    ("p1, in work: p2, not reached: p3; p4 in work", ("p1", "p2", "p3")), ("p1 in work: p2; p3 in work; p4 in work", ("p1", "p2")),
    ("p1, in work:\np2, not reached:\np3\np4 in work", ("p1", "p2", "p3")), ("p1: in work; p2: in work; p3, p4: not reached", ()),
])
def test_words_that_head_the_next_numbers_are_not_said_of_those_before_them(said, unread):
    assert _step(said).unread == unread


def test_a_miss_after_a_partly_read_reply_no_longer_names_that_replys_parts():
    partly = _step("p1 finished alone; p2 went well; p3 not reached; p4 not reached").state
    missed = _step(None, partly, at=LATER.replace(minute=30)).state
    assert partly.unread == ("p2",) and (missed.unread, missed.parts) == ((), partly.parts)


def test_a_part_never_said_is_not_made_up():
    assert set(_parts(_step("p1 in work"))) == {"p1"}


def test_the_plan_as_it_stands_after_the_reply_says_which_parts_are_due():
    said = "p1 finished alone; p3 in work; p4 not reached; p5 in work"
    step = _step(said, STATE, plan=MORE, at=LATER.replace(minute=30))
    assert (step.outcome, step.due) == (KEPT, ("p1", "p3", "p4", "p5"))
    assert _parts(step)["p2"] == (IN_WORK, None)                                    # left out: what was said of it stays
    assert _step(said, STATE, at=LATER.replace(minute=30)).unread == ("p2",)        # the change did not come through
    assert _step(f"{said}; p2 finished alone", STATE, plan=MORE, at=LATER.replace(minute=30)).state == step.state


# ----------------------------------------------------------------------------- a miss, and two runs


@pytest.mark.parametrize("said, outcome", [
    (None, MISSING), ("  ", MISSING), ("none", NONE), (" None. ", NONE), ("all went well", UNREADABLE), ("p9 in work", UNREADABLE),
    ("finished: p1; in work: p2", UNREADABLE), ("p1", UNREADABLE),
])
def test_a_miss_leaves_the_state_as_it_was_and_the_next_reply_mends_it(said, outcome):
    later, last = LATER.replace(minute=30), LATER.replace(minute=40)
    step = _step(said, STATE, at=later)
    assert (step.outcome, step.outcome.missed, step.unread) == (outcome, True, step.due)
    assert step.state == replace(STATE, missed=later) and step.state.started == LATER      # the run that said it
    assert _step(WHOLE, step.state, at=last).state == replace(STATE, at=last, started=last)
    assert _step(said).state == SittingState(missed=LATER)           # with nothing said before


def test_of_two_runs_the_later_started_wins_and_a_repeated_one_changes_nothing():
    second = _step("p1 in work; p2 in work; p3 in work; p4 in work", at=LATER, started=AT + timedelta(minutes=2)).state
    for said in (WHOLE, None, "none"):
        for started in (AT, second.started):
            step = _step(said, second, at=LATER.replace(minute=50), started=started)
            assert (step.outcome, step.outcome.missed, step.state) == (OVERTAKEN, False, second)


@pytest.mark.parametrize("said", [None, "none", "all went well"])
@pytest.mark.parametrize("before", [None, _step("p1 in work; p2 not reached", at=AT).state])
def test_a_later_runs_miss_does_not_overtake_the_state_of_an_earlier_run(said, before):
    first, second = AT + timedelta(minutes=1), AT + timedelta(minutes=2)
    missed = _step(said, before, at=LATER, started=second).state
    assert missed.started == (before.started if before is not None else None)
    kept = _step(WHOLE, missed, at=LATER.replace(minute=30), started=first)
    assert (kept.outcome, _parts(kept), kept.state.missed, kept.state.started) == (KEPT, READ, None, first)


# ----------------------------------------------------------------------------- which sitting


def _held(seq, status=SittingStatus.CLOSED, on=DAY, plan=PLAN, opened=0, closed_at=5, turn=""):
    return replace(sitting(seq, on=on), plan=plan, status=status, opened_at=AT + timedelta(minutes=opened),
                   closed_at=AT + timedelta(minutes=closed_at) if status is SittingStatus.CLOSED else None, closed_turn=turn)


def test_the_state_is_of_the_open_sitting_else_of_the_days_last_with_a_plan():
    first, last, now = _held(1), _held(2, opened=10, closed_at=20), _held(3, SittingStatus.OPEN, opened=1)
    assert stated_sitting((first, now, last), DAY) is now
    assert stated_sitting((last, first), DAY) is last
    assert stated_sitting((last, _held(3, SittingStatus.OPEN, plan=None, opened=30)), DAY) is last
    assert stated_sitting((_held(1, on=DAY - timedelta(days=1)), _held(1, plan=None)), DAY) is None


def test_after_the_clients_message_only_a_sitting_the_run_met_or_made_owes_one():
    shut = _held(1, closed_at=5, turn="t-9")
    assert stated_sitting((shut,), DAY, AT + timedelta(minutes=5)) is shut          # closed in this run
    assert stated_sitting((shut,), DAY, AT + timedelta(minutes=6), "t-9") is shut   # by an earlier attempt of its turn
    assert stated_sitting((shut,), DAY, AT + timedelta(minutes=6), "t-10") is None
    assert stated_sitting((replace(shut, closed_turn=""),), DAY, AT + timedelta(minutes=6)) is None


def test_a_run_that_began_before_the_sitting_had_its_plan_owes_one_only_when_its_turn_gave_it():
    late = AT + timedelta(minutes=3)
    held = replace(_held(1, SittingStatus.OPEN), plan=replace(PLAN, at=late))       # the plan is of the turn t-1
    for since, turn, owed in ((AT, "t-2", False), (AT, "", False), (AT, "t-1", True), (late, "t-2", True)):
        assert (stated_sitting((held,), DAY, since, turn) is held) is owed
    assert stated_sitting((held,), DAY) is held
    shut = replace(held, status=SittingStatus.CLOSED, closed_at=late, closed_turn="t-2")
    assert stated_sitting((shut,), DAY, AT, "t-2") is shut and stated_sitting((shut,), DAY, AT, "t-3") is None


# ----------------------------------------------------------------------------- the store's invariant


def test_a_miss_is_put_beside_a_state_without_a_later_start_and_nothing_else_is():
    missed = replace(STATE, missed=LATER, unread=())
    assert sitting_change_problem(replace(SHUT, state=STATE), replace(SHUT, state=missed)) is None
    earlier = replace(missed, started=AT)
    assert "began earlier" in sitting_change_problem(replace(SHUT, state=STATE), replace(SHUT, state=earlier))
    moved = replace(missed, parts=(*STATE.parts[:3], PartState("p4", IN_WORK)))
    assert "began earlier" in sitting_change_problem(replace(SHUT, state=STATE), replace(SHUT, state=moved))


SHUT = replace(closed(sitting(1)), plan=PLAN, state=STATE)
NEWER = replace(STATE, started=LATER.replace(minute=30))


@pytest.mark.parametrize("old, new, said", [
    (replace(SHUT, state=None), SHUT, None), (SHUT, replace(SHUT, state=NEWER), None),
    (replace(SHUT, status=SittingStatus.OPEN), replace(SHUT, status=SittingStatus.OPEN, state=NEWER), None),
    (SHUT, replace(SHUT, state=None), "never erased"),
    (SHUT, replace(SHUT, state=replace(NEWER, parts=STATE.parts[:2])), "never erased"),
    (SHUT, replace(SHUT, state=replace(STATE, at=AT)), "began earlier"),
    (SHUT, replace(SHUT, state=NEWER, record={"felt": "easy"}), "only by an added amendment"),
    (SHUT, replace(SHUT, state=NEWER, outcome=Outcome.UNKNOWN), "only by an added amendment"),
    (SHUT, replace(SHUT, state=NEWER, closed_by="pause"), "keeps its close"),
])
def test_a_closed_sitting_takes_a_state_and_nothing_with_it(old, new, said):
    problem = sitting_change_problem(old, new)
    assert problem is None if said is None else said in problem


# ----------------------------------------------------------------------------- the key


def test_the_key_says_what_it_is_for_first_and_speaks_the_types_word():
    field = state_field(["practice", "practice"])
    assert field.name == "sitting_state" and field.description.startswith("How the parts of the practice's plan stand")
    assert all(word in field.description for word in ("not reached", "in work", "finished", *(m.value for m in PartMark)))
    assert field.description.endswith("write none.") and '"' not in field.description and "sitting" not in field.description
    assert len(field.description) < 1000


# ----------------------------------------------------------------------------- what is shown


def _shown(state, plan=PLAN, kind=RunKind.CHAT, d=D, uncut=False, events=(), **over):
    inp = _open(plan, d)
    held = replace(inp.open_sittings[0], state=state, **over)
    standing = replace(inp.facts.standing, sittings=(*inp.facts.standing.sittings[:-1], held))
    facts = replace(inp.facts, sittings=(held,), standing=standing, values={**inp.facts.values, "events": tuple(events)})
    still_open = held.status is SittingStatus.OPEN
    return render_summary(replace(inp, open_sittings=(held,) if still_open else (), facts=facts), kind, uncut)


EVENT = value("evt-1", "events", {"text": "toy fair"}, key="evt-1")
BLOCK = """
WHERE THIS PRACTICE STANDS, as you said it at 10:20 UTC
finished: p1 warm stand, alone
did not come right: p3 new drill
in work: p2 left first
not reached: p4 the whole round
  right today: right · right on an earlier day: left · no answer yet: both → client/evidence/2027-03.md; grep the id in client/gear.md
`sitting_state` in your answer: p1 to p4, each as it stands after this reply
"""


def test_an_open_sitting_shows_how_it_stands_under_its_plan_and_its_line():
    text = _shown(STATE, events=(EVENT,)).text
    assert BLOCK in text and text.index("p4 the whole round: ") < text.index("THIS SITTING ") < text.index(BLOCK)
    assert len(BLOCK) < 120 * 4                     # about four characters a token


def _head(state, **over):
    text = _shown(state, **over).text
    return next(line for line in text.splitlines() if line.startswith("WHERE THIS PRACTICE STANDS"))


def test_the_next_message_says_a_miss_in_one_line_and_what_stands_from_when():
    missed = _step(None, STATE, at=LATER.replace(minute=28))
    assert _head(missed.state).endswith(
        "your last reply, at 10:28 UTC, carried no sitting_state that reads; what follows stands as of 10:20 UTC")
    assert "\nfinished: p1 warm stand, alone\n" in _shown(missed.state).text
    assert _head(_step("none").state).endswith("nothing was said of its parts before it either")
    assert _head(None).endswith("STANDS: nothing was said of its parts yet")
    assert _head(_step("p1 in work; p2 in work", STATE, at=LATER.replace(minute=30)).state).endswith(
        "as you said it at 10:30 UTC; not read there, so shown as it stood before: p3, p4")
    assert "nothing said of: p2 left first · p3 new drill" in _shown(_step("p1 in work; p4 in work").state).text


def test_a_finished_part_with_none_of_its_ids_answered_says_so_and_keeps_its_mark():
    said = "p1 finished with_help; p2 finished not_done; p3 finished alone; p4 not reached"
    text = _shown(_step(said).state).text
    # The left side was answered on an earlier day only, the right one in this practice; p3 works on nothing.
    assert "finished: p1 warm stand, with help · p3 new drill, alone\n" in text
    assert "did not come right: p2 left first: no answer recorded for left\n" in text
    assert "no answer recorded" not in _shown(_step("p1 in work; p2 in work; p3 in work; p4 in work").state).text


def test_only_what_an_answer_can_be_of_is_called_unanswered():
    plan = _first({"why": "toy", "parts": [part("the fair", "talks it through", "evt-1"), part("both", "both sides", "left", "evt-1")]})
    state = _step("p1 finished alone; p2 finished alone", plan=plan).state
    text = _shown(state, plan, events=(EVENT,)).text
    assert "finished: p1 the fair, alone · p2 both, alone: no answer recorded for left\n" in text
    row = next(line for line in text.splitlines() if "client/evidence/" in line)
    assert "evt-1" not in row and "both" in row and "left" in row


def test_what_a_type_answers_in_its_own_ledger_is_asked_of_no_evidence():
    """The toy, as if the left side were answered in a ledger the kernel does not read."""
    inp, state = _open(), _step("p1 finished alone; p2 finished not_done; p3 in work; p4 in work").state
    box = inp.descriptor.sitting_box

    def text(own_ledger):
        d = replace(inp.descriptor, boxes=(replace(box, named=replace(box.named, line_fields=(), own_ledger=own_ledger)),
                                           inp.descriptor.boxes[1]))
        return _shown(state, d=d).text

    row = next(line for line in text(None).splitlines() if "client/evidence/" in line)
    assert "left" in row and "p2 left first: no answer recorded for left" in text(None)
    mine = text(lambda thing: thing == "left")
    assert "no answer recorded for left" not in mine and "p2 left first" in mine
    assert not [line for line in mine.splitlines() if "client/evidence/" in line and "left" in line]


def test_a_trial_shows_what_its_plan_works_on():
    inp = _open()
    held = replace(inp.open_sittings[0], line="trial", state=STATE)
    standing = replace(inp.facts.standing, sittings=(held,), line=None, begun=())
    text = render_summary(replace(inp, open_sittings=(held,), facts=replace(inp.facts, standing=standing)), RunKind.CHAT).text
    assert " · line trial · " in text and "right today: right" in text and "not computed" not in text


def test_evidence_that_was_not_read_accuses_no_part():
    inp = _open()
    held = replace(inp.open_sittings[0], state=_step("p1 finished alone; p2 finished alone; p3 in work; p4 in work").state)
    extra = replace(inp.facts.standing.extra, unread=("toy:drill",))
    standing = replace(inp.facts.standing, sittings=(held,), extra=extra)
    text = render_summary(replace(inp, open_sittings=(held,), facts=replace(inp.facts, standing=standing)), RunKind.CHAT).text
    assert "answers: not computed" in text and "no answer recorded" not in text


@pytest.mark.parametrize("numbers, said", [(("p1",), "p1, as it stands"), (("p1", "p2"), "p1, p2, each as"), (("p1", "p3", "p4"), "p1, p3, p4, each")])
def test_the_last_line_names_the_parts_due(numbers, said):
    parts = [part(f"stand {n}") for n in range(1, 5)]
    plan = _changed(_first({"why": "toy", "parts": parts}), why="less", leave_out=[f"p{n}" for n in range(1, 5) if f"p{n}" not in numbers])
    assert f"`sitting_state` in your answer: {said}" in _shown(None, plan).text


def test_after_a_miss_or_a_part_unread_the_last_line_says_the_words_that_read():
    words = "after this reply. The words that read: not reached; in work; finished alone; finished with_help; finished not_done\n"
    for said in ("p1 went well; p2 in work; p3 in work; p4 in work", "all went well", None):
        assert words in _shown(_step(said, STATE, at=LATER.replace(minute=30)).state).text
    for state in (None, STATE):
        assert "after this reply\n" in _shown(state).text and "words that read" not in _shown(state).text


def test_each_state_the_last_line_offers_reads_as_it_is_written():
    shown = _shown(_step(None, STATE, at=LATER.replace(minute=30)).state).text
    offered = shown.partition("The words that read: ")[2].partition("\n")[0].split("; ")
    read = {said: _step(f"p1 {said}; p2 in work; p3 in work; p4 in work").state for said in offered}    # said of p1 for the first time
    assert all(state.unread == () for state in read.values())
    assert [(s.parts[0].stands, s.parts[0].mark) for s in read.values()] == [
        (PartStands.NOT_REACHED, None), (PartStands.IN_WORK, None), *((PartStands.FINISHED, mark) for mark in PartMark)]


def test_a_closed_sitting_says_how_many_parts_were_finished_and_what_the_others_came_to():
    over = {"status": SittingStatus.CLOSED, "closed_at": LATER, "closed_by": "toy:close", "outcome": Outcome.PARTIAL}
    line = ("1 of 4 parts finished: warm stand, alone · did not come right: new drill · begun: left first · "
            "not reached: the whole round")
    text = _shown(STATE, **over).text
    assert f" · partial · {line}\n" in text and "WHERE THIS" not in text and "in your answer" not in text
    missed = _step(None, STATE, at=LATER.replace(minute=30)).state
    assert f"{line} · its last reply did not say, so this is as it stood before\n" in _shown(missed, **over).text
    assert "how its 4 parts stood was not said" in _shown(None, **over).text
    held = replace(_open().open_sittings[0], state=STATE, **over)
    page = "".join(row.removeprefix(f"{held.envelope.id} sitting ") for row in sittings_page(f"{DAY:%Y-%m}", [held], D).splitlines())
    assert line in page and "parts" not in sittings_page(f"{DAY:%Y-%m}", [replace(held, plan=None, state=None)], D)


def test_a_part_left_out_is_not_counted():
    state = SittingState((PartState("p1", FINISHED, ALONE), PartState("p2", FINISHED, ALONE)), AT, AT)
    assert state_line(MORE, state) == ("1 of 4 parts finished: warm stand, alone · nothing said of: new drill; the whole round; a hop"
                                        " · left out: left first")


def test_the_page_of_now_shows_the_state_and_asks_for_none():
    text = _shown(STATE, uncut=True).text
    assert "WHERE THIS PRACTICE STANDS" in text and "in your answer" not in text


@pytest.mark.parametrize("over", [{}, {"status": SittingStatus.CLOSED, "closed_at": LATER, "closed_by": "day_end", "outcome": Outcome.PARTIAL}])
def test_the_review_of_a_call_is_given_the_plan_and_the_state_of_the_days_sitting(over):
    text = _shown(STATE, kind=RunKind.CALL_REVIEW, **over).text
    assert "THE PLAN OF THIS PRACTICE, u1:l2" in text and '\np1 warm stand: "stands on both feet, eyes closed"' in text
    assert "\nin work: p2 left first\nnot reached: p4 the whole round" in text
    asked = "not reached: p4 the whole round\n`sitting_state` in your answer: p1 to p4, "
    assert (asked in text, "in your answer" in text) == ((False, False) if over else (True, True))   # a closed one's marks stand
    assert ("cut off by the day's end" if over else " · open\n") in text
    assert "parts" not in _shown(None, plan=None, kind=RunKind.CALL_REVIEW).text


def test_the_review_of_a_call_says_that_the_days_answers_were_not_read():
    line = "\nthe day's answers were not read here, so no finished part below was checked against them\n"
    text = _shown(STATE, kind=RunKind.CALL_REVIEW).text
    assert text.count(line) == 1 and text.index(line) < text.index("WHERE THIS PRACTICE STANDS")
    assert "were not read here" not in _shown(STATE).text
    assert "were not read here" not in _shown(None, plan=None, kind=RunKind.CALL_REVIEW).text


@pytest.mark.parametrize("kind", [RunKind.REMINDER, RunKind.DAY_MESSAGE])
def test_a_run_whose_value_is_never_read_is_shown_nothing_of_it(kind):
    assert "warm stand" not in _shown(STATE, kind=kind).text


def test_the_fullest_plan_with_its_state_stays_under_the_summarys_bound():
    ids = [f"toy-{n}" for n in range(8)]
    plan = _first({"why": "a" * 300, "parts": [part("n" * 90, "t" * 150, *ids)] * MAX_PARTS}, known=ids)
    state = _step("; ".join(f"p{n} finished with_help" for n in range(1, 9)), plan=plan).state
    for one in (state, _step(None, state, plan=plan, at=LATER.replace(minute=30)).state):
        shown = _shown(one, plan)
        assert len(shown.text) < SUMMARY_MAX and shown.text.count("no answer recorded for toy-0, toy-1, toy-2, toy-3, 4 more") == 8
        assert "`sitting_state` in your answer" in shown.text


def test_the_times_of_the_state_are_the_clients_own():
    missed = _step(None, STATE, at=LATER.replace(minute=30)).state
    inp = _open(PLAN)
    text = render_summary(replace(inp, zone="Asia/Tokyo", open_sittings=(held := replace(inp.open_sittings[0], state=missed),),
                                  facts=replace(inp.facts, sittings=(held,))), RunKind.CHAT).text
    assert "your last reply, at 19:30, carried no sitting_state that reads; what follows stands as of 19:20\n" in text


def test_a_sitting_with_no_plan_is_shown_as_before():
    assert _shown(None, plan=None).text == render_summary(_open(plan=None), RunKind.CHAT).text
    assert "sitting_state" not in _shown(None, plan=None, d=toy.cover_descriptor()).text


def test_a_part_left_out_on_the_way_is_named_after_the_close_so_a_short_sitting_does_not_read_as_a_whole_one():
    whole = tuple(PartState(p, FINISHED, ALONE) for p in ("p1", "p3", "p4", "p5"))
    line = state_line(MORE, SittingState(whole, AT, AT))
    assert line.startswith("4 of 4 parts finished: ") and line.endswith(" · left out: left first")
    assert state_line(MORE, SittingState(whole, AT, AT), cap=6).endswith(" · left out: left…")
    assert state_line(MORE, None) == "how its 4 parts stood was not said · left out: left first"
    assert "left out" not in state_line(PLAN, STATE)


# ----------------------------------------------------------------------------- the turns


def _with_turns(*turns):
    return replace(PLAN, parts=tuple(replace(p, turns=n) for p, n in zip(PLAN.parts, turns)))


@pytest.mark.parametrize("said, heard_in, shown", [
    ("p1 in work; p2 not reached; p3 not reached; p4 not reached", ("p1",),
     "p1 2/0 · p2 3/0 · p3 1/0 · p4 4/0 · the whole lesson 10 planned, this is message 1 · turns left with this one: 10; "
     "the parts not finished still need: 10"),
    ("p1 finished alone; p2 in work; p3 not reached; p4 not reached", ("p1", "p1", "p2"),          # nothing over its number
     "p1 2/2 · p2 3/0 · p3 1/0 · p4 4/0 · the whole lesson 10 planned, this is message 3 · turns left with this one: 8; "
     "the parts not finished still need: 8"),
    ("p1 in work; p2 not reached; p3 not reached; p4 not reached", ("p1",) * 12,                  # over it, one is still needed
     "p1 2/11 · p2 3/0 · p3 1/0 · p4 4/0 · the whole lesson 10 planned, this is message 12 · turns left with this one: 0; "
     "the parts not finished still need: 9"),
])
def test_the_turns_line_sets_what_each_part_had_beside_its_number(said, heard_in, shown):
    line = turns_line(_with_turns(2, 3, 1, 4), _step(said).state, heard_in)
    assert line == f"TURNS · planned / had so far, this message not counted: {shown}"


def test_a_plan_without_turns_or_a_sitting_no_message_came_to_yet_has_no_turns_line():
    assert turns_line(PLAN, STATE, ("p1", "p1")) == "" and turns_line(_with_turns(2, 3, 1, 4), STATE, ()) == ""
    assert "p2 no number/0" in turns_line(_with_turns(2, None, 1, 4), STATE, ("p1",))


def test_a_message_is_of_the_latest_part_in_work():
    both = _step("p1 in work; p2 finished alone; p3 in work; p4 not reached").state
    assert (part_in_work(PLAN, both), part_in_work(PLAN, None), part_in_work(None, None)) == ("p3", "", "")


@pytest.mark.parametrize("state, credited", [
    (None, "p1"),                                                                                    # nothing said yet
    (next_state(PLAN, None, "it goes well", LATER, LATER).state, "p1"),                              # said, and not readable
    (_step("p1 finished alone; p2 not reached; p3 not reached; p4 not reached").state, "p2"),        # between two parts
    (_step("p1 finished alone").state, "p2"),                                                        # and nothing said of the rest
    (_step("p1 finished alone; p2 finished not_done; p3 not reached; p4 not reached").state, "p3"),  # tried and given up
    (_step("p1 not reached; p2 finished alone; p3 finished alone; p4 not reached").state, "p1"),     # the plan's order
    (_step("p1 finished alone; p2 finished alone; p3 finished alone; p4 finished alone").state, ""),
])
def test_with_no_part_in_work_a_message_is_of_the_next_open_part(state, credited):
    assert part_in_work(PLAN, state) == credited


def test_a_part_the_plan_left_out_takes_no_message():
    assert part_in_work(MORE, _step("p1 finished alone", plan=MORE).state) == "p3"


def test_turns_left_and_turns_needed_fall_together_when_no_part_is_in_work():
    plan = replace(PLAN, parts=tuple(replace(p, turns=n) for p, n in zip(PLAN.parts[:2], (4, 5))))
    had = []
    for state, left in ((None, 9), (None, 8), (_step("p1 not reached; p2 not reached", plan=plan).state, 7)):
        had.append(part_in_work(plan, state))
        assert turns_line(plan, state, had).endswith(
            f"turns left with this one: {left}; the parts not finished still need: {left}")
