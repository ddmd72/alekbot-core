"""The toy type end to end through the kernel's domain (COACHING_PLATFORM_RFC §7.4): registered, a day with two
sittings of one box, the day's settle, the pointer, the facts with the type's provider, its due kind, card and
return sign, and the day plan composed by its box. The kernel is reached only as a type's descriptor."""
from dataclasses import replace
from datetime import timedelta

from src.domain.coaching.anchors import Anchors, with_record
from src.domain.coaching.breaks import registered_break_kinds
from src.domain.coaching.day_plan import DayRow, SittingDay, plan_day
from src.domain.coaching.extension.dues import DueLine, RankedCard
from src.domain.coaching.facts import Facts, TypeFacts, type_facts_problems
from src.domain.coaching.names import Outcome, SittingStatus
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.sittings import NewSitting, advance, closed, open_decision, settle
from src.domain.coaching.switches import Switches
from src.domain.coaching.validation import TypeAssets
from tests.fixtures.coaching_types import toy

from .kit import DAY, NOON, sitting, value

DRILL = {"kind": "toy:drill"}


def _registered():
    registry = CoachingRegistry.build([TypeRegistration(toy.descriptor(), assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
    assert registry.problems() == ()
    return registry.entry("toy")


async def test_a_day_of_the_toy_runs_through_the_kernels_rules():
    entry = _registered()
    d = entry.descriptor
    session = d.box(toy.SESSION)
    assert session.rule is not None and [o.origin for o in session.rule.opens_on] == ["chat"]

    # Two sittings of the session box on one client day: the second gets the next sequence number.
    first = open_decision((), session.id, DAY, active=True)
    assert isinstance(first, NewSitting) and first.seq == 1
    one = closed(sitting(session.id, 1), session.rule, "toy:close", (DRILL, DRILL), NOON)
    second = open_decision((one,), session.id, DAY, active=True)
    assert isinstance(second, NewSitting) and second.seq == 2
    two = sitting(session.id, 2)

    # The next day's settle closes the second one by the box's rule; the pointer moves by the box's advance.
    shut = settle((one, two), DAY + timedelta(days=1), {session.id: session.rule}, NOON, {two.envelope.id: (DRILL,)})
    assert [(s.seq, s.outcome, s.status) for s in shut] == [(2, Outcome.PARTIAL, SittingStatus.CLOSED)]
    pointer = advance(session.rule, None, one.outcome, one.record, toy.LINES)
    assert advance(session.rule, pointer, shut[0].outcome, shut[0].record, toy.LINES) == "u1:l2"
    # After two sittings a line of the unit plan is still ahead: the unit ends by its lines alone (§5.4.3).
    assert advance(session.rule, "u1:l2", shut[0].outcome, shut[0].record, toy.LINES) == toy.LINES[-1]

    # The facts: a flat check result anchors the type's due kind; the provider's typed fact feeds its card.
    flat = value("val-4", "toy:check_result", {"result": "flat"}, by="toy:retest_check")
    anchors = with_record(Anchors(), flat, d.vocabulary.attribute("toy:check_result").anchor_values)
    kernel_facts = Facts(day=DAY, values={"toy:check_result": (flat,)}, anchors={"toy:check_result": anchors},
                         sittings=(one, shut[0]), contact_days=(DAY - timedelta(days=2),))
    services = toy.ToyServices(due_items=("drill-a", "drill-b", "drill-c"))
    type_facts = await services.facts(kernel_facts, DAY)
    assert type_facts_problems(d.vocabulary, type_facts) == ()
    facts = replace(kernel_facts, type_facts=type_facts)

    due = d.dues.due_kinds[0]
    assert due.evaluate(facts) == DueLine("toy:retest", DAY, "val-4", "toy:check_result")
    assert d.dues.cards[0].evaluate(facts) == RankedCard("toy:streak", "cards/streak.md", {"count": 3})
    assert d.dues.return_sign(facts)
    assert d.predicates["toy.shifted"](facts) is False

    # The day plan under the toy's override (smaller after three full silent days): two are still a full practice row,
    # composed by the box.
    plan = plan_day(facts, entry.switches, registered_break_kinds(d.vocabulary), DAY - timedelta(days=20), None,
                    SittingDay(agreed_today=True, next_line="stand on the left foot", sat_today=True))
    assert plan.row is DayRow.PRACTICE and not plan.smaller and plan.lines == ()
    assert session.compose(facts, plan) == ("Practice: one balance drill",)
    smaller = plan_day(replace(facts, contact_days=(DAY - timedelta(days=4),)), entry.switches,
                       registered_break_kinds(d.vocabulary), DAY - timedelta(days=20), None, SittingDay())
    assert smaller.smaller and session.compose(facts, smaller) == ("Practice smaller: drill-a, drill-b",)
    # Review: the override is what decides. Two full silent days are smaller under the kernel's default, full under
    # the toy's (3, 9); day 7 is no comeback under it, day 9 is.
    two_silent = replace(facts, contact_days=(DAY - timedelta(days=3),))
    kinds, start = registered_break_kinds(d.vocabulary), DAY - timedelta(days=20)
    assert plan_day(two_silent, Switches(), kinds, start, None, SittingDay()).smaller
    assert not plan_day(two_silent, entry.switches, kinds, start, None, SittingDay()).smaller
    rows = [plan_day(replace(facts, contact_days=(DAY - timedelta(days=n),)), entry.switches, kinds, start, None,
                     SittingDay()).row for n in (7, 9)]
    assert rows == [DayRow.PRACTICE, DayRow.COMEBACK]


def test_the_provider_is_refused_an_undeclared_name_or_a_wrong_type():
    d = toy.descriptor()
    assert type_facts_problems(d.vocabulary, TypeFacts(typed={"toy:mood": 1})) == (
        "type fact 'toy:mood' is not declared in the vocabulary",)
    assert type_facts_problems(d.vocabulary, TypeFacts(typed={"toy:due_count": True})) == (
        "type fact 'toy:due_count' is declared number, got bool",)

