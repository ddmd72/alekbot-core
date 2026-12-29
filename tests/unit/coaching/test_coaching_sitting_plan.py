"""A sitting's plan, the pure half (`src/domain/coaching/sitting_plan.py`, COACHING_PLATFORM_RFC §5.3.2, §5.3.4): what an
opening must send, the numbers, a change under the plan as first written, what the summary, the sitting's page and a
type's section get of it, and what startup refuses. On the toy, a practice of balance drills, which has a plan by its
declarations alone. Every value is invented."""
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from src.domain.coaching import summary_texts as texts
from src.domain.coaching.api import PageSource, Planned, SummarySection, plan_schema
from src.domain.coaching.envelope import TurnRef
from src.domain.coaching.extension.views import PageExtra, PageRead
from src.domain.coaching.pages import WRAP, sittings_page
from src.domain.coaching.sitting_plan import (MAX_PARTS, PLAN_MAX, PlanChange, PlanPart, changed_plan,
                                              first_plan, plan_problem)
from src.domain.coaching.store_calls import sitting_change_problem
from src.domain.coaching.strands import state_reads
from src.domain.coaching.summary import SUMMARY_MAX, RunKind, render_summary
from src.domain.coaching.validation import TypeAssets, descriptor_problems
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY, closed, sitting, value
from tests.unit.coaching.test_coaching_strands import _inside

AT = datetime(2027, 3, 8, 10, 5, tzinfo=timezone.utc)
LATER = AT.replace(minute=20)
KNOWN = ("left", "right", "evt-1")
D = toy.planned_descriptor()
ASSETS = TypeAssets(toy.SKILLS, toy.TEXTS)
T1, T1_AGAIN, T2 = TurnRef("t-1", 1, 0, 1), TurnRef("t-1", 1, 0, 2), TurnRef("t-2", 1, 1, 1)


def part(name="short stand", text="stands on one foot for a slow count", *ids):
    return {"name": name, "text": text, **({"ids": list(ids)} if ids else {})}


SENT = {"why": "the left side was shaky last time", "leave_out_first": "p3", "parts": [
    part("warm stand", "stands on both feet, eyes closed", "left", "right"),
    part("left first", "holds the left side twice as long", "left"),
    part("new drill", "tries the walk along a line"),
    part("the whole round", "goes through the round with no pause", "right", "evt-1")]}


def _first(raw=SENT, turn=T1, known=KNOWN):
    return first_plan(raw, known, AT, turn, toy.PRACTICE)


def _changed(plan, turn=T2, known=KNOWN, **raw):
    return changed_plan(plan, raw, known, LATER, turn, toy.PRACTICE)


PLAN = _first()


# ----------------------------------------------------------------------------- the opening


def test_code_numbers_the_parts_in_the_order_sent():
    assert [(p.id, p.name) for p in PLAN.parts] == [("p1", "warm stand"), ("p2", "left first"), ("p3", "new drill"),
                                                    ("p4", "the whole round")]
    assert (PLAN.why, PLAN.leave_out_first, PLAN.at, PLAN.turn, PLAN.changes) == (SENT["why"], "p3", AT, T1, ())
    assert PLAN.touches == ("left", "right", "evt-1")
    turned = _first({**SENT, "parts": SENT["parts"][::-1], "leave_out_first": "2"})
    assert [p.name for p in turned.parts][:2] == ["the whole round", "new drill"] and turned.leave_out_first == "p2"


@pytest.mark.parametrize("raw", [None, {}, "short stand", {"why": "toy reason"}, {"why": "toy reason", "parts": []}])
def test_an_opening_without_a_plan_is_told_what_to_send(raw):
    assert _first(raw) == ("the practice has no plan yet, and it opens with one: send why, a few words, and parts, one to 8, "
                           "each with a name, a sentence (text) and the ids it works on")


@pytest.mark.parametrize("change, said", [
    ({"parts": [part()] * 9}, "it has 9 parts and holds 8: send the 8 that matter most, and join or drop the rest"),
    ({"parts": [part(), part("lean", "leans to one side", "gone", "left", "lost")], "leave_out_first": ""},
     "no record knows gone (part 2), lost (part 2): name things by their ids, such as left, right, evt-1, or leave the id out"),
    ({"why": " "}, "why is missing: say the reason in a few words"),
    ({"parts": [{"ids": ["left"]}], "leave_out_first": ""}, "part 1 has no name and no text: send a short name and one sentence"),
    ({"parts": ["short stand"], "leave_out_first": ""}, "part 1 is no object: send its name, text and ids"),
    ({"leave_out_first": "p7"}, "leave_out_first names no part of it: send one of p1, p2, p3, p4"),
    ({"leave_out": ["p1"]}, "leave_out is for a change of the plan later on: send only the parts you mean to do"),
])
def test_a_plan_that_does_not_hold_is_refused_with_what_to_send(change, said):
    assert _first({**SENT, **change}) == f"the plan of the practice is not taken: {said}"


def test_everything_a_plan_lacks_is_said_at_once_and_what_just_fits_is_taken():
    refused = _first({"parts": [part("", "t" * 400, "gone")] * 9, "leave_out_first": "p10", "leave_out": ["p1"]})
    assert all(word in refused for word in (
        "why is missing", "has 9 parts", "part 9 has no name", "knows gone (part 1)", "leave_out_first names no part of it",
        "leave_out is for a change", "more than the 3000 it holds"))
    full = _first({"why": "a" * 300, "parts": [part("n" * 60, "t" * 240)] * MAX_PARTS})
    assert len(full.parts) == MAX_PARTS and full.leave_out_first == "" and full.touches == ()
    assert "such as" not in _first({"why": "toy reason", "parts": [part("lean", "leans", "gone")]}, known=())


def test_ids_without_end_are_too_much_for_a_plan_too():
    many = tuple(f"toy-{n}" for n in range(500))
    assert _first({"why": "toy reason", "parts": [part("lean", "leans", *many)]}, known=many) == (
        "the plan of the practice is not taken: it is 4426 characters long, 1426 more than the 3000 it holds: say it in fewer "
        "words, or name fewer ids")


def test_a_single_text_has_no_bound_of_its_own_and_the_whole_is_measured_as_it_is_shown():
    assert _first({"why": "toy reason", "parts": [part("lean", "t" * 2900)]}).parts[0].text == "t" * 2900
    assert f"more than the {PLAN_MAX} it holds" in _first({"why": "toy reason", "parts": [part("lean", '"' * 1600)]})


@pytest.mark.parametrize("sent", [["left", "right"], "left, right", '["left", "right"]', ["left, right"], "Left, RIGHT",
                                  ["LEFT", "left", "Right"]])
def test_ids_come_as_a_list_a_text_with_commas_or_json_and_are_stored_as_the_records_know_them(sent):
    plan = _first({"why": "toy reason", "parts": [{"name": "lean", "text": "leans", "ids": sent}]})
    assert plan.parts[0].ids == ("left", "right")


@pytest.mark.parametrize("sent", [["p1", "p2"], "p1, p2", '["p1", "p2"]', "1,2", [1, 2], "[1, 2]", "P1, P2"])
def test_the_parts_left_out_come_as_a_list_a_text_with_commas_or_json(sent):
    assert _changed(PLAN, why="late", leave_out=sent).changes[0].left_out == ("p1", "p2")


def test_an_id_known_in_two_spellings_is_the_one_sent_and_broken_json_is_shown_as_it_came():
    assert _first({"why": "toy reason", "parts": [part("lean", "leans", "Left")]}, known=("left", "Left")).touches == ("Left",)
    broken = _first({"why": "toy reason", "parts": [{"name": "lean", "text": "leans", "ids": '["left"'}]})
    assert 'no record knows ["left" (part 1)' in broken


def test_an_unknown_id_is_answered_with_the_known_ones_closest_to_it_first():
    many = tuple(f"drill-{n}" for n in range(100, 200)) + ("lean-7", "hop-31")
    refused = _first({"why": "toy reason", "parts": [part("lean", "leans", "Lean7", "hop_31")]}, known=many)
    assert "no record knows Lean7 (part 1), hop_31 (part 1): name things by their ids, such as lean-7, hop-31, " in refused
    assert refused.count("drill-") == 28                    # thirty are named, not the whole unit


def test_a_text_is_kept_on_one_line_and_an_id_once():
    kept = _first({"why": "toy\n reason", "parts": [part("short\nstand", "stands\n\n still", "left", "left", " ")]})
    assert (kept.why, kept.parts) == ("toy reason", (PlanPart("p1", "short stand", "stands still", ("left",)),))


def test_the_schema_names_what_the_check_reads_and_says_the_types_word():
    schema = plan_schema(toy.PRACTICE)
    assert set(schema["properties"]) == {*SENT, "leave_out"} and "practice" in schema["description"]
    items = schema["properties"]["parts"]["items"]
    assert set(items["properties"]) == {"name", "text", "ids"} and items["required"] == ["name", "text"]
    assert schema["required"] == ["why"]                    # a change need not add a part
    assert "sees what you decided at its start" in schema["description"] and "the order stays free" in schema["description"]
    assert "sitting" not in str(schema)


# ----------------------------------------------------------------------------- a change


def test_a_change_stands_under_the_plan_as_first_written():
    more = _changed(PLAN, why="they asked for it", parts=[part("a hop", "hops once", "right")], leave_out=["p2", "3"])
    assert replace(more, changes=()) == PLAN
    assert more.changes == (PlanChange(LATER, "they asked for it", (PlanPart("p5", "a hop", "hops once", ("right",)),),
                                       ("p2", "p3"), T2),)
    assert [p.id for p in more.parts_now] == ["p1", "p4", "p5"]
    less = _changed(more, TurnRef("t-3", 1, 2, 1), why="late", leave_out=["p1", "p4"])
    assert [p.id for p in less.parts_now] == ["p5"] and less.touches == ("right",)
    last = _changed(less, TurnRef("t-4", 1, 3, 1), why="time after all", parts=[part("lean", "leans", "left")])
    assert [p.id for p in last.parts_now] == ["p5", "p6"]          # a number is never given twice


@pytest.mark.parametrize("raw, said", [
    ({"why": "late", "leave_out": ["p9"]}, "leave_out: p9 does not stand in the plan: send one of p1, p2, p3, p4"),
    ({"why": "late", "leave_out": ["p1", "p2", "p3", "p4"]}, "no part would stand: keep one, or close the practice"),
    ({"why": "late"}, "it changes nothing: send parts to add, or leave_out with the numbers of those left out"),
    ({"leave_out": ["p1"]}, "why is missing: say the reason in a few words"),
    ({"why": "more", "parts": [part()] * 5, "leave_out": ["p9"]},
     "leave_out: p9 does not stand in the plan: send one of p1, p2, p3, p4; 9 parts would stand and a plan holds 8: leave some out with leave_out, or add fewer"),
    ({"why": "more", "parts": [part("lean", "leans", "gone")]},
     "no record knows gone (part 1): name things by their ids, such as left, right, evt-1, or leave the id out"),
    ({"why": "late", "leave_out": ["p1"], "leave_out_first": "p2"},
     "leave_out_first is said with the plan as first written: a part to drop now goes in leave_out"),
])
def test_a_change_that_does_not_hold_is_refused_with_what_to_send(raw, said):
    assert _changed(PLAN, **raw) == f"the plan of the practice is not taken: {said}"


def test_parts_left_out_make_room_for_as_many():
    swapped = _changed(PLAN, why="another day", parts=[part()] * 8, leave_out=["p1", "p2", "p3", "p4"])
    assert [p.id for p in swapped.parts_now] == [f"p{n}" for n in range(5, 13)]


def test_a_part_left_out_is_left_out_once():
    less = _changed(PLAN, why="late", leave_out=["p2"])
    assert "p2 does not stand in the plan" in _changed(less, TurnRef("t-3", 1, 2, 1), why="late again", leave_out=["p2"])


def test_a_change_made_already_in_its_turn_changes_nothing():
    late = {"why": "late", "leave_out": ["p2"]}
    less = _changed(PLAN, **late)
    assert _changed(less, **late) is less                                                       # the same call again
    assert _changed(less, replace(T2, attempt=2), why="no time", leave_out=["p4"]) is less      # the turn run again
    both = _changed(less, why="late", leave_out=["p4"])                                         # another one of the turn
    assert [p.id for p in both.parts_now] == ["p1", "p3"]
    assert changed_plan(PLAN, SENT, KNOWN, LATER, T1, toy.PRACTICE) is PLAN                     # the opening's own piece
    assert _changed(PLAN, T1_AGAIN, why="late", leave_out=["p1"]) is PLAN                       # its turn run again


def test_a_part_that_stands_already_is_not_added_again():
    assert _changed(PLAN, **SENT) is PLAN                                                       # the whole plan, a turn later
    turned = {"name": "warm stand", "text": SENT["parts"][0]["text"], "ids": "right, left"}
    assert _changed(PLAN, why="again", parts=[turned]) is PLAN
    more = _changed(PLAN, **{**SENT, "parts": [*SENT["parts"], part("lean", "leans", "left")]})
    assert [(p.id, p.name) for p in more.changes[0].added] == [("p5", "lean")]
    less = _changed(PLAN, why="late", parts=[turned], leave_out=["p2"])
    assert less.changes[0].added == () and less.changes[0].left_out == ("p2",)
    assert [p.id for p in _changed(less, None, why="time after all", parts=[SENT["parts"][1]]).parts_now] == [
        "p1", "p3", "p4", "p5"]                                                                 # left out, so not standing
    assert "leave_out_first is said with the plan" in _changed(PLAN, **{**SENT, "leave_out_first": "p2"})


def test_the_whole_plan_sent_again_with_a_part_left_out_leaves_it_out_for_good():
    less = _changed(PLAN, **{**SENT, "why": "late"}, leave_out=["p1"])
    assert [p.id for p in less.parts_now] == ["p2", "p3", "p4"] and less.changes[0].added == ()
    refused = _changed(PLAN, **{**SENT, "why": "late"}, leave_out=["p1", "p2", "p3", "p4"])
    assert "no part would stand" in refused


def test_a_call_with_a_known_part_a_new_one_and_one_left_out_is_made_once_in_a_turn():
    call = {"why": "late", "parts": [SENT["parts"][0], part("lean", "leans", "left")], "leave_out": ["p2"]}
    made = _changed(PLAN, **call)
    assert [p.id for p in made.parts_now] == ["p1", "p3", "p4", "p5"]
    assert _changed(made, **call) is made
    later = _changed(made, why="more", parts=[part("hop", "hops")])
    assert _changed(later, **call) is later                                 # with another change of the turn in between
    assert "p2 does not stand" in _changed(made, TurnRef("t-3", 1, 2, 1), **call)


@pytest.mark.parametrize("sent, ids", [
    (["Left, slow", "right"], ("left, slow", "right")), ('["left, slow", "right"]', ("left, slow", "right")),
    ("left, slow", ("left, slow",)), (["right, up"], ("right", "up"))])
def test_an_id_that_holds_a_comma_can_be_named(sent, ids):
    plan = _first({"why": "toy reason", "parts": [{"name": "lean", "text": "leans", "ids": sent}]},
                  known=("left, slow", "right", "up"))
    assert plan.touches == ids


def test_everything_a_change_lacks_is_said_at_once():
    refused = _changed(PLAN, parts=[part("lean", "t" * 3600, "gone")], leave_out=["p9"], leave_out_first="p2")
    assert all(word in refused for word in (
        "why is missing", "knows gone (part 1)", "p9 does not stand", "leave_out_first is said with",
        "the plan with its changes is ", "more than the 3600 it holds"))


def test_a_part_may_name_what_the_plan_works_on_already():
    assert _changed(PLAN, known=(), why="again", parts=[part("once more", "holds it", "evt-1")]).parts_now[-1].ids == ("evt-1",)


def test_a_sitting_with_no_plan_yet_takes_the_first_one_whole():
    assert changed_plan(None, SENT, KNOWN, AT, T1, toy.PRACTICE) == PLAN
    assert "the practice has no plan yet" in _changed(None, why="late", leave_out=["p1"])


MORE = _changed(PLAN, why="they asked for it", parts=[part("a hop", "hops once", "right")], leave_out=["p2"])


@pytest.mark.parametrize("old, new, open_now, said", [
    (None, None, True, None), (PLAN, PLAN, False, None), (None, PLAN, True, None), (PLAN, MORE, True, None),
    (None, PLAN, False, "only while it is open"), (PLAN, MORE, False, "only while it is open"),
    (PLAN, None, True, "as first written"), (MORE, PLAN, True, "as first written"),
    (PLAN, replace(PLAN, why="another"), True, "as first written"),
    (MORE, replace(MORE, changes=(replace(MORE.changes[0], why="another"),)), True, "as first written"),
])
def test_the_store_keeps_a_plan_as_written_and_lets_it_grow_only_while_the_sitting_is_open(old, new, open_now, said):
    problem = plan_problem(old, new, open_now)
    assert problem is None if said is None else said in problem


def test_the_stores_check_of_a_sitting_holds_its_plan_too():
    bare = sitting(1)
    held, grown = replace(bare, plan=PLAN), replace(bare, plan=MORE)
    assert sitting_change_problem(bare, held) is None and sitting_change_problem(held, grown) is None
    assert sitting_change_problem(held, closed(held)) is None
    assert "as first written" in sitting_change_problem(held, replace(bare, plan=replace(PLAN, why="another")))
    for old in (held, closed(held)):                            # neither at the close nor after it
        assert "only while it is open" in sitting_change_problem(old, replace(closed(held), plan=MORE))


# ----------------------------------------------------------------------------- what is shown


def _open(plan=PLAN, d=D, **over):
    inp = _inside(d=d, **over)
    held = replace(inp.open_sittings[0], plan=plan)
    standing = replace(inp.facts.standing, sittings=(*inp.facts.standing.sittings[:-1], held))
    return replace(inp, open_sittings=(held,), facts=replace(inp.facts, sittings=(held,), standing=standing))


BLOCK = """\
THE PLAN OF THIS PRACTICE, u1:l2, as you made it at 10:05 UTC: what you meant to reach. The order is free, and what the client brings can open any part.
why: "the left side was shaky last time"
p1 warm stand: "stands on both feet, eyes closed" · left, right
p2 left first: "holds the left side twice as long" · left
p3 new drill: "tries the walk along a line" · the first to leave out when not all fits
p4 the whole round: "goes through the round with no pause" · right, evt-1
"""


def test_an_open_sitting_shows_its_plan_whole_above_its_line():
    text = render_summary(_open(), RunKind.CHAT).text
    assert BLOCK + "THIS SITTING " in text
    assert len(BLOCK) < 230 * 4                     # about four characters a token: the size the plan was allowed


def test_a_change_is_one_line_under_the_plan_as_first_written():
    text = render_summary(_open(MORE), RunKind.CHAT).text
    assert BLOCK + ('changed 10:20 UTC, "they asked for it": added p5 a hop: "hops once" · right; left out p2 left first\n'
                    "THIS SITTING ") in text


def test_the_times_are_the_clients_own():
    text = render_summary(replace(_open(MORE), zone="Asia/Tokyo"), RunKind.CHAT).text
    assert "as you made it at 19:05: what you meant" in text and "changed 19:20, " in text and " · opened 18:20 · " in text
    assert "UTC" not in text
    page = sittings_page(f"{DAY:%Y-%m}", _open(MORE).open_sittings, D, "Asia/Tokyo")
    assert "plan of 19:05 · why" in page and "changed 19:20, " in page and "UTC" not in page


def test_the_plan_is_shown_to_a_chat_and_to_the_review_of_a_call_and_whole_on_the_page_of_now():
    for kind in (RunKind.REMINDER, RunKind.DAY_MESSAGE):
        assert "warm stand" not in render_summary(_open(), kind).text
    line = 'p1 warm stand: "stands on both feet, eyes closed" · left, right'
    for kind in (RunKind.CHAT, RunKind.CALL_REVIEW):
        assert line in render_summary(_open(), kind).text
    assert "p1 warm stand: stands on both feet, eyes closed · left, right" in render_summary(_open(), RunKind.CHAT, uncut=True).text


def test_a_sitting_with_no_plan_reads_as_it_does_for_a_type_that_plans_none_but_for_the_line_that_says_so():
    without = replace(D, boxes=toy.cover_descriptor().boxes)
    has_none = texts.sitting_unplanned("practice", "u1:l2") + "\n"
    kept, other = (render_summary(_open(None, d=d), RunKind.CHAT) for d in (D, without))
    assert kept.text.count(has_none) == 1 and "HAS NO PLAN" not in other.text       # the one line between them
    assert replace(kept, text=kept.text.replace(has_none, "")) == other
    assert "PLAN OF THIS" not in kept.text


def test_an_open_sitting_with_no_plan_is_said_to_have_none_of_a_type_that_plans_alone():
    says = texts.sitting_unplanned("practice", "u1:l2")
    assert says in render_summary(_open(None), RunKind.CHAT).text.split("\n")
    assert says not in render_summary(_open(), RunKind.CHAT).text
    assert "HAS NO PLAN" not in render_summary(_open(None, d=toy.cover_descriptor()), RunKind.CHAT).text


def test_a_trials_plan_stands_over_no_line():
    held = _open(line="trial", begun=())
    assert "THE PLAN OF THIS PRACTICE, trial, as you made it" in render_summary(held, RunKind.CHAT).text


def test_the_fullest_plan_with_its_changes_stands_whole_under_the_summarys_bound():
    text = "t" * 240
    full = _first({"why": "a" * 300, "parts": [part("n" * 60, text, "left", "right")] * MAX_PARTS})
    turns = (TurnRef(f"t-{n}", 1, n, 1) for n in range(2, 40))
    while not isinstance(more := _changed(full, next(turns), why="toy " * 10, leave_out=[full.parts_now[-1].id],
                                          parts=[part(f"stand {len(full.changes)}")]), str):
        full = more
    assert len(full.changes) > 2 and "the plan with its changes is 36" in more and "more than the 3600 it holds" in more
    assert not isinstance(_changed(full, next(turns), why="late", leave_out=["p1"]), str)      # a word always fits
    loud = replace(D, views=replace(D.views, sections=(
        SummarySection("toy:loud", 4000, lambda facts, kind: "toy " * 900, inside=True),)))
    shown = render_summary(_open(full, d=loud), RunKind.CHAT)
    assert shown.text.count(text) == MAX_PARTS and "THIS SITTING" in shown.text
    assert len(shown.text) < SUMMARY_MAX and shown.cut == ("toy:loud",)


def test_the_page_of_the_sittings_keeps_a_closed_sittings_plan_with_its_changes():
    held = _open(MORE).open_sittings[0]
    page = sittings_page(f"{DAY:%Y-%m}", [held], D).splitlines()[1:]
    assert all(line.startswith(f"{held.envelope.id} sitting ") and len(line) < WRAP + 100 for line in page)
    whole = "".join(line.removeprefix(f"{held.envelope.id} sitting ") for line in page)
    assert ("plan of 10:05 UTC · why: the left side was shaky last time · p1 warm stand: stands on both feet, eyes closed "
            "· left, right · p2") in whole
    assert "changed 10:20 UTC, they asked for it: added p5 a hop: hops once · right; left out p2 left first" in whole
    assert "plan of" not in sittings_page(f"{DAY:%Y-%m}", [replace(held, plan=None)], D)


# ----------------------------------------------------------------------------- what a type's section gets

LABELS = tuple(value(f"val-{side}", "toy:skill_label", {"label": label}, key=side)
               for side, label in (("left", "shaky"), ("right", "steady"), ("both", "new")))


@pytest.mark.parametrize("plan, touched, said", [
    (PLAN, ("left", "right", "evt-1"), "LABELS · left shaky · right steady\n"),
    (_changed(PLAN, why="late", leave_out=["p1", "p2"]), ("right", "evt-1"), "LABELS · right steady\n"),
    (_first({"why": "toy reason", "parts": [part()]}), (), None),
    (None, None, "LABELS · left shaky · right steady · both new\n"),
])
def test_a_types_section_inside_a_sitting_is_given_what_the_plan_touches(plan, touched, said):
    inp = _open(plan)
    extra = PageExtra(values={"toy:skill_label": LABELS}, evidence=inp.facts.standing.extra.evidence)
    facts = replace(inp.facts, standing=replace(inp.facts.standing, extra=extra))
    assert facts.standing.touched == touched
    text = render_summary(replace(inp, facts=facts), RunKind.CHAT).text
    assert said in text if said else "LABELS" not in text


def test_what_falls_due_is_read_for_the_line_and_for_what_the_plan_touches():
    def label(*asked, d=D):
        return next((r.source, r.keys) for r in state_reads(d, 0, *asked) if r.name == "toy:skill_label")

    line = {"sides": ("both", "left")}
    assert label() == (PageSource.DUE_VALUES, None)                                 # no sitting open
    assert label(line) == label(line, None) == (PageSource.ATTRIBUTE, ("both", "left"))
    assert label(line, ("left", "evt-1")) == (PageSource.ATTRIBUTE, ("both", "left", "evt-1"))
    own = replace(D, views=replace(D.views, state=replace(D.views.state, reads=(
        replace(D.views.state.reads[0], line_keys=None),))))
    assert label(line, ("left",), d=own) == (PageSource.ATTRIBUTE, ("left",))
    assert label(line, None, d=own) == (PageSource.DUE_VALUES, None)


# ----------------------------------------------------------------------------- the declaration


def _with(plan, box=None):
    return descriptor_problems(replace(D, boxes=(replace(box or toy.PLANNED_BOX, plan=plan), toy.BOXES[1])), ASSETS)


def test_the_toy_declares_a_plan_and_starts():
    assert descriptor_problems(D, ASSETS) == ()


def test_a_plan_no_opening_could_go_by_stops_the_start():
    assert _with(Planned("  ")) == _with(Planned("two\nlines")) == (
        "box toy:session: plan: the type's word for a sitting is a word or two on one line",)
    assert _with(Planned("practice", ("chat", "toy:gone"))) == ("box toy:session: plan: 'toy:gone' is no origin of the box",)
    idle = descriptor_problems(replace(D, boxes=(D.boxes[0], replace(toy.BOXES[1], plan=Planned("practice")))), ASSETS)
    assert idle == ("box toy:checkin: plan: a box that makes no sittings plans none",)


def test_a_change_whose_part_does_not_read_is_refused_for_that_alone():
    unread = "the plan of the practice is not taken: part 1 is no object: send its name, text and ids"
    assert changed_plan(PLAN, {"why": "late", "parts": ["short stand"]}, KNOWN, AT, T2, "practice") == unread
    every = [p.id for p in PLAN.parts_now]
    assert changed_plan(PLAN, {"why": "late", "parts": ["short stand"], "leave_out": every}, KNOWN, AT, T2, "practice") == unread


def test_only_a_read_of_what_falls_due_goes_by_the_plans_ids():
    read = PageRead(PageSource.ATTRIBUTE, "toy:skill_label", plan_keys=lambda ids: ids)
    said = descriptor_problems(replace(D, views=replace(D.views, state=replace(D.views.state, reads=(read,)))), ASSETS)
    assert said == ("state: reads: 'toy:skill_label': the keys of a plan are for a read of what falls due, and made by the "
                    "kernel",)


def _next_line_read(**over):
    return PageRead(**{"source": PageSource.LINE_VALUES, "name": "toy:skill_label", "line_keys": lambda line: tuple(line.get("sides") or ()), **over})


@pytest.mark.parametrize("over, problem", [
    ({"line_keys": None}, "says which keys the line makes"), ({"plan_keys": lambda ids: ids}, "says which keys the line makes"),
    ({"name": "toy:level"}, "'toy:level' is no attribute of open keys"), ({"days": 3}, "a window of days is for evidence alone")])
def test_a_read_of_the_next_lines_values_is_a_chats_alone_and_says_which_keys(over, problem):
    def problems(read):
        return descriptor_problems(replace(D, views=replace(D.views, state=replace(D.views.state, reads=(read,)))), ASSETS)
    assert problems(_next_line_read()) == () and [problem in said for said in problems(_next_line_read(**over))] == [True]
    page = replace(D.views.pages[0], reads=(_next_line_read(),))
    [said] = descriptor_problems(replace(D, views=replace(D.views, pages=(page, *D.views.pages[1:]))), ASSETS)
    assert said.endswith("what is read of the next line is for a chat's sections alone")


def test_the_next_lines_values_are_read_only_with_no_sitting_open_and_a_line_that_has_some():
    d = replace(D, views=replace(D.views, state=replace(D.views.state, reads=(_next_line_read(),))))

    def asked(*args, **more):
        return [(r.keys, r.answer) for r in state_reads(d, *args, **more) if r.source is PageSource.LINE_VALUES]
    line = {"sides": ("left", "right")}
    assert asked(next_line=line) == [(("left", "right"), "line_values:toy:skill_label")]
    assert asked() == asked(next_line={"sides": ()}) == asked(0, line, None, line) == []


def test_a_longer_window_for_the_next_line_leaves_the_other_readers_of_the_kind_theirs():
    line = PageRead(PageSource.LINE_EVIDENCE, "toy:remark", days=100)
    reads = (PageRead(PageSource.EVIDENCE, "toy:remark", days=14), line)
    d = replace(D, views=replace(D.views, state=replace(D.views.state, reads=reads)))
    assert descriptor_problems(d, ASSETS) == ()

    def asked(*args, **more):
        return [(r.answer, r.days) for r in state_reads(d, *args, **more) if r.name == "toy:remark"]
    assert asked(30, next_line={}) == [("toy:remark", 14), ("line_evidence:toy:remark", 100)]
    assert asked(30) == asked(30, {}, None, {}) == [("toy:remark", 14)]


# ----------------------------------------------------------------------------- the turns of a part


def _turned(*turns):
    return {"why": "toy", "parts": [{**part(f"part {i}"), **({} if n is None else {"turns": n})} for i, n in enumerate(turns, 1)]}


def test_a_plan_that_owes_turns_is_refused_without_them_and_names_each_part_that_has_none():
    owed = first_plan(_turned(2, None, 0, "3", 4.0, "many"), KNOWN, AT, T1, toy.PRACTICE, turns=True)
    assert [f"part {i} does not say its turns" in owed for i in range(1, 7)] == [False, True, True, False, False, True]
    kept = first_plan(_turned(2, "3", 4.0), KNOWN, AT, T1, toy.PRACTICE, turns=True)
    assert [p.turns for p in kept.parts] == [2, 3, 4]
    assert [p.turns for p in PLAN.parts] == [None] * 4                      # a type that asks for none


def test_a_part_added_by_a_change_may_say_its_turns_and_one_sent_again_with_others_is_new():
    plan = first_plan(_turned(2, 3), KNOWN, AT, T1, toy.PRACTICE, turns=True)

    def sent(number, **turns):
        return changed_plan(plan, {"why": "more", "parts": [{**part(f"part {number}"), **turns}]}, KNOWN, LATER, T2, toy.PRACTICE,
                            turns=True)
    assert [p.turns for p in sent(3).parts_now] == [2, 3, None]
    assert [p.turns for p in sent(2, turns=5).parts_now] == [2, 3, 5]
    assert sent(2) == plan                                                  # the part that stands, said again


def test_the_schema_asks_for_turns_only_where_the_type_does():
    asked, plain = (plan_schema("toy", turns=t)["properties"]["parts"]["items"] for t in (True, False))
    assert "turns" in asked["required"] and "turns" in asked["properties"]
    assert "turns" not in plain["required"] and "turns" not in plain["properties"]
