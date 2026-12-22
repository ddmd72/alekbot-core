"""What the plan checker is given, pure (COACHING_PLATFORM_RFC §5.3.6; `src/domain/coaching/checker_input.py`): the
sections by plan kind and milestone, over ALL the milestones that held at the save. The whole way from the store is in
`test_coaching_plan_check_task.py`. Records are invented; the toy's subject is balance drills."""
from dataclasses import replace
from datetime import date, timedelta

from src.domain.coaching.api import Milestone, PackSpec
from src.domain.coaching.checker_input import CheckerFacts, input_attributes, render_checker_input
from src.domain.coaching.breaks import parse_span, registered_break_kinds
from src.domain.coaching.facts import Facts
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import DAY, plan, value

D = toy.descriptor()
D = replace(D, steps=replace(
    D.steps, milestones=(Milestone("toy:after_shift", when="toy.shifted", checks="programme_plan",
                                   checker_input=("toy:level", "setting", "toy:kit")),),
    checker_inputs={"first_plan": ("toy:level", "self_view"), "plateau_option": ("toy:check_result",)}))


def pending(milestone, **fields):
    return value("val-1", "plan_check", {"status": "pending", "plan": "plan-1", "version": 1, "milestone": milestone,
                                         **fields}, by="plan")


def read(milestone="first_plan", facts=None, plan_=None, pending_=None, **over):
    return CheckerFacts(pending_ or pending(milestone), plan_ or plan("plan-1"), facts or Facts(DAY), **over)


def sections(text):
    return [block.split("\n", 1)[0][3:] for block in text.split("\n\n")]


def test_every_milestone_that_held_adds_its_inputs_each_attribute_once():
    assert input_attributes(D, ("first_plan", "toy:after_shift", "toy:gone")) == (
        "toy:level", "self_view", "setting", "toy:kit")
    text = render_checker_input(read(pending_=pending("first_plan", held=["toy:after_shift"]), values={
        "toy:kit": (value("val-5", "toy:kit", {"item": "foam pad"}, key="kit-1"),)}), D)
    assert "saved at: first_plan, toy:after_shift" in text
    assert "toy:level: no value in force" in text and "toy:kit:kit-1 (val-5, 2027-03-08): item: foam pad" in text
    assert text.count("setting: no value in force") == 1        # given with the frame, never twice


def test_a_programme_plan_is_shown_whole_with_what_it_was_made_from():
    whole = replace(plan("plan-1", 2), derived_from="plan-0", cites=("find-1",), text="toy prose " * 200)
    text = render_checker_input(read(plan_=whole, frame="toy:first_stand", made_by="toy text of the step"), D)
    assert "version 2 · derived from plan-0 · cites find-1" in text
    assert ("toy prose " * 200).strip() in text and "unit 2: drill: heel walk" in text
    assert "frame: toy:first_stand" in text and "## the text it was made by\ntoy text of the step" in text
    assert sections(text) == ["the plan to check", "frame and setting in force", "the text it was made by",
                              "open breaks", "what the record holds about the client"]


def test_the_content_to_cover_is_the_types_part_for_the_frame():
    def given(part):
        d = replace(D, pack=PackSpec(part_for=lambda frame, facts, parts: part))
        return render_checker_input(read(frame="toy:first_stand"), d)
    assert "## the content it must cover\ntoy content as text" in given("toy content as text")
    assert '## the content it must cover\n{"drills": 4}' in given({"drills": 4})
    assert "the content it must cover" not in given(None)


def _span(id, start, **fields):
    span = parse_span(id, {"start": start, "practice": "none", "contact": "unsaid", "break_kind": "toy:travel",
                           "span_kind": "pause", **fields}, registered_break_kinds(D.vocabulary))
    assert not isinstance(span, str), span
    return span


def test_breaks_that_have_not_ended_are_shown_and_ended_ones_are_not():
    week = timedelta(days=7)
    facts = replace(Facts(DAY), spans=(
        _span("brk-1", DAY - 2 * week, ended_on=DAY - week), _span("brk-2", DAY - week, resumes_on=DAY + week),
        _span("brk-3", DAY + 2 * week), _span("brk-4", DAY - week, ended_on=DAY)))
    text = render_checker_input(read(facts=facts), D)
    assert "brk-1" not in text and "brk-4" not in text          # one that ended this very day binds nothing any more
    assert "brk-2: pause · break kind toy:travel · practice none · contact unsaid · from 2027-03-01 to 2027-03-15" in text
    assert "brk-3" in text and "from 2027-03-22, no end set" in text
    assert "## open breaks\nnone" in render_checker_input(read(), D)


def test_the_plateaus_option_shows_the_checks_so_far_and_the_last_replan():
    gain = value("val-3", "check_progress", {"value": "no_gain"}, on=date(2027, 3, 1), by="check")
    replan = value("val-4", "last_replan", {"route": "toy route"}, by="plateau")
    text = render_checker_input(read("plateau_option", facts=replace(Facts(DAY), values={
        "last_replan": (replan,)}), progress=(gain,)), D)
    block = text.split("## the checks so far and the last re-plan\n")[1]
    assert block.startswith("check_progress (val-3, 2027-03-01): ") and "last_replan (val-4" in block
    assert "toy:check_result: no value in force" in text


def test_a_milestone_that_names_no_input_adds_no_section_of_values():
    assert "what the record holds about the client" not in render_checker_input(read("setting_change"), D)
