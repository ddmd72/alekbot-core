"""The toy type end to end through the kernel's domain (COACHING_PLATFORM_RFC §7.4): registered, a day with two
sittings of one box, the day's settle, the pointer, the facts with the type's provider, its due kind, card and
return sign, and the day plan composed by its box. The kernel is reached only as a type's descriptor."""
from dataclasses import replace
from datetime import timedelta

from src.domain.coaching.anchors import Anchors, with_record
from src.domain.coaching.breaks import registered_break_kinds
from src.domain.coaching.day_plan import DayRow, SittingDay, plan_day
from src.domain.coaching.extension.dues import DueLine, RankedCard
from src.domain.coaching.extension.services import ProgrammeRef
from src.domain.coaching.facts import Facts, TypeFacts, type_facts_problems
from src.domain.coaching.names import Outcome, SittingStatus
from src.domain.coaching.records import EvidenceRecord, EvidenceSource, PlanRecord, SittingLine
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.sittings import Act, NewSitting, SittingRead, advance, closed, open_decision, settle
from src.domain.coaching.store_calls import PointerMark
from src.domain.coaching.switches import Switches
from src.domain.coaching.validation import TypeAssets
from tests.fixtures.coaching_types import toy

from .kit import DAY, NOON, env, sitting, value

UNIT_PLAN = PlanRecord(env("plan-1", "plan"), "unit_plan", "u1", 1, outline=({}, {}, {}))


def _holding(drills):
    """What was read for a sitting of the day that holds `drills` drills."""
    return SittingRead(evidence=tuple(EvidenceRecord(
        env(f"ev-{n + 1}", "evidence"), "toy:drill", {}, EvidenceSource("turn")) for n in range(drills)),
        plan=UNIT_PLAN)


def _moved(rule, pointer, judged):
    """The pointer's line after the sitting `judged`, moved from its line of the toy's unit plan."""
    mark = PointerMark(pointer, "plan-1", 1, 1) if pointer else None
    after = advance(rule, mark, judged, None) or mark
    return after.line if after is not None else None


def _line(id):
    return SittingLine("plan-1", 1, "u1", 1, id)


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
    ended = closed(sitting(session.id, 1, line=_line("u1:l1")), session, Act("toy:close", NOON), _holding(2))
    one = ended.record
    second = open_decision((one,), session.id, DAY, active=True)
    assert isinstance(second, NewSitting) and second.seq == 2
    two = sitting(session.id, 2, line=_line("u1:l1"))

    # The next day's settle closes the second one by the box's rule; the pointer moves by the box's advance.
    settled = settle((one, two), DAY + timedelta(days=1), {session.id: session}, NOON,
                     {two.envelope.id: _holding(1)})
    shut = [j.record for j in settled]
    assert [(s.seq, s.outcome, s.status) for s in shut] == [(2, Outcome.PARTIAL, SittingStatus.CLOSED)]
    # The first one, done, leaves its line; the second one, partial, and of a line left already, leaves the pointer.
    pointer = _moved(session.rule, "u1:l1", ended)
    assert pointer == "u1:l2" and _moved(session.rule, pointer, settled[0]) == "u1:l2"
    assert _moved(session.rule, "u1:l1", settled[0]) == "u1:l1"
    # After two lines gone through one of the unit plan is still ahead: the unit ends by its lines alone (§5.4.3).
    third = closed(sitting(session.id, 3, line=_line("u1:l2")), session, Act("toy:close", NOON), _holding(2))
    assert _moved(session.rule, pointer, third) == toy.LINES[-1]

    # The facts: a flat check result anchors the type's due kind; the provider's typed fact feeds its card.
    flat = value("val-4", "toy:check_result", {"result": "flat"}, by="toy:retest_check")
    anchors = with_record(Anchors(), flat, d.vocabulary.attribute("toy:check_result").anchor_values)
    kernel_facts = Facts(day=DAY, values={"toy:check_result": (flat,)}, anchors={"toy:check_result": anchors},
                         sittings=(one, shut[0]), contact_days=(DAY - timedelta(days=2),))
    services = toy.ToyServices(due_items=("drill-a", "drill-b", "drill-c"))
    type_facts = await services.facts(ProgrammeRef("user-toy", "toy-course"), kernel_facts, DAY)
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
                    SittingDay(next_line="stand on the left foot"))
    assert plan.row is DayRow.PRACTICE and not plan.smaller and plan.lines == ()
    assert session.compose(facts, plan) == ("Practice: one balance drill",)
    smaller = plan_day(replace(facts, contact_days=(DAY - timedelta(days=4),)), entry.switches,
                       registered_break_kinds(d.vocabulary), DAY - timedelta(days=20), None, SittingDay())
    assert smaller.smaller and session.compose(facts, smaller) == ("Practice smaller: drill-a, drill-b",)
    # Review: the override is what decides. Two full silent days are smaller under a ladder of (2, 7), full under the
    # toy's (3, 9); day 7 is the comeback under the kernel's default and none under the toy's, whose day is 9.
    two_silent = replace(facts, contact_days=(DAY - timedelta(days=3),))
    kinds, start = registered_break_kinds(d.vocabulary), DAY - timedelta(days=20)
    assert plan_day(two_silent, Switches(day_ladder=(2, 7)), kinds, start, None, SittingDay()).smaller
    assert not plan_day(two_silent, entry.switches, kinds, start, None, SittingDay()).smaller
    rows = [plan_day(replace(facts, contact_days=(DAY - timedelta(days=n),)), entry.switches, kinds, start, None,
                     SittingDay()).row for n in (7, 9)]
    assert rows == [DayRow.PRACTICE, DayRow.COMEBACK]
    assert plan_day(replace(facts, contact_days=(DAY - timedelta(days=7),)), Switches(), kinds, start, None,
                    SittingDay()).row is DayRow.COMEBACK


def test_the_provider_is_refused_an_undeclared_name_or_a_wrong_type():
    d = toy.descriptor()
    assert type_facts_problems(d.vocabulary, TypeFacts(typed={"toy:mood": 1})) == (
        "type fact 'toy:mood' is not declared in the vocabulary",)
    assert type_facts_problems(d.vocabulary, TypeFacts(typed={"toy:due_count": True})) == (
        "type fact 'toy:due_count' is declared number, got bool",)

