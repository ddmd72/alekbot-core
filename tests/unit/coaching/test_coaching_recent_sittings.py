"""`Facts.recent_sittings` (COACHING_PLATFORM_RFC §5.4.2): the sittings of the last two weeks and today, oldest first,
from both fact readers, at no read of their own in the day task's; and what a chat's longer read adds to them
(`Facts.standing`, §5.3.4)."""
import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest

from src.domain.coaching.extension.views import PageRead, PageSource, StateView
from src.domain.coaching.facts import LOOKBACK_DAYS, RECENT_DAYS
from src.domain.coaching.names import Outcome, SittingStatus
from src.domain.coaching.records import ProgrammeRoot, SittingLine
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.store_calls import CommitNames, CommitWrites, PointerMark, SittingChange
from src.domain.coaching.validation import TypeAssets
from src.services.coaching.engine_reader import EngineReader
from src.services.coaching.programme_reader import ProgrammeReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, CoachingStoreKit, at, closed, drill, plan, sitting, three_years, value
from tests.unit.coaching.day_world import DAY, START, DayWorld
from tests.unit.coaching.write_world import REGISTRY


@pytest.fixture
async def world(kit_db):
    w = DayWorld(kit_db)
    await w.programme()
    for days in (RECENT_DAYS + 1, RECENT_DAYS, 3, 0, -1):         # the last is a day after the one read
        record = sitting(1, DAY - timedelta(days=days))
        await w.kit.open(record)
        await w.kit.close(record)
    return w


def _days(sittings):
    return [(DAY - s.performed_on).days for s in sittings]


async def test_the_summarys_reader_gives_the_last_two_weeks_and_todays_apart(world):
    reader = ProgrammeReader(world.store, world.registry)
    facts = (await reader.read(USER, SLUG, toy.PACKAGE, DAY, START)).facts
    assert _days(facts.recent_sittings) == [RECENT_DAYS, 3, 0] and _days(facts.sittings) == [0]


async def test_the_engines_reader_gives_the_same_from_its_look_back(world):
    facts = await EngineReader(world.store, world.registry, {}).facts(USER, SLUG, toy.PACKAGE, DAY, START)
    assert _days(facts.recent_sittings) == [RECENT_DAYS, 3, 0]
    assert _days(facts.sittings) == [RECENT_DAYS + 1, RECENT_DAYS, 3, 0]


SUMMARY_READ_BUDGET = 300      # the store kit's `FACTS_READ_BUDGET`: what a run's start may read


@pytest.mark.slow
async def test_the_summarys_read_over_three_years_holds_two_weeks_of_sittings_and_stays_under_its_budget(kit_db):
    """Every run of a course starts with this read, so it may not grow with the programme: of the store kit's 2,000
    sittings it reads those of two weeks, and the whole read stays under its budget."""
    kit = CoachingStoreKit(kit_db)
    fixture = await three_years(kit)
    await kit.store.create_root(USER, SLUG, ProgrammeRoot(package=toy.PACKAGE, form_version=1,
                                                         created_at=at(fixture.first), start_on=fixture.first))
    today = fixture.last
    # Out of the intake, as a course of three years is: a step whose checklist counts evidence reads its own window.
    await kit.append(value("val-90001", "bound_for", {"value": "unit_plan"}, on=today, minute=900, by="intake"))
    reader = ProgrammeReader(kit.store, REGISTRY, {toy.PACKAGE: toy.ToyServices()})
    kit.meter.take()
    facts = (await reader.read(USER, SLUG, toy.PACKAGE, today, fixture.first)).facts
    reads = kit.meter.take()
    stored = [s for s in kit.raw("coaching_sittings").values()
              if (today - timedelta(days=RECENT_DAYS)).isoformat() <= s["performed_on"] <= today.isoformat()]
    assert len(facts.recent_sittings) == len(stored) >= 2 * 12
    assert reads <= SUMMARY_READ_BUDGET, reads
    await kit.store.sittings_since(USER, SLUG, today)
    assert kit.meter.take() == len(facts.sittings) < len(stored)


# ----------------------------------------------------------------------------- a chat's longer read (`state=True`)

NAMED = CoachingRegistry.build([TypeRegistration(toy.named_descriptor(), assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
UNIT_DAY = DAY - timedelta(days=30)


async def _unit(kit, on=UNIT_DAY, revised=DAY - timedelta(days=5), line="u1:l2"):
    """A unit since `on`, its plan revised on `revised`, the pointer on `line`."""
    lines = ({"what": "toy stand"}, {"what": "toy walk", "sides": ("left", "right")})
    first = replace(plan("plan-1", 1, on), plan_kind="unit_plan", for_="u1", outline=lines[:1])
    second = replace(plan("plan-92", 2, revised), plan_kind="unit_plan", for_="u1", outline=lines)
    in_force = (value("val-90101", "unit_plan", {"plan": "plan-92", "version": 2}, revised, by="unit_plan"),
                value("val-90102", "unit", {"id": "u1", "attempt": 1, "kind": "block"}, on, by="unit_plan"))
    await kit.store.commit(USER, SLUG, CommitNames(pointer=True), lambda reads: CommitWrites(
        records=(first, second, *in_force), pointer=PointerMark(line, "plan-92", 2, 1) if line else None))


async def _standing(world, registry=NAMED, services=None):
    reader = ProgrammeReader(world.store, registry, {toy.PACKAGE: services or toy.ToyServices()})
    return (await reader.read(USER, SLUG, toy.PACKAGE, DAY, START, state=True)).facts


async def test_a_chat_reads_a_unit_back_to_its_first_plan_and_what_answers_its_line(world):
    await _unit(world.kit)
    for days, line in ((31, "u1:l1"), (25, "u1:l1"), (2, "u1:l2")):
        at_line = SittingLine("plan-92" if line == "u1:l2" else "plan-1", 1 + (line == "u1:l2"), "u1", 1, line)
        record = replace(sitting(2, DAY - timedelta(days=days)), line=at_line)
        await world.kit.open(record)
        await world.store.sitting_conditional(USER, SLUG, record.envelope.id, SittingStatus.OPEN, lambda s, _, d=line: (
            SittingChange(replace(closed(s), outcome=Outcome.DONE if d == "u1:l1" else Outcome.PARTIAL))))
    await world.kit.append(drill("ev-901", DAY - timedelta(days=2)), drill("ev-902", DAY - timedelta(days=RECENT_DAYS + 1)))
    facts = await _standing(world)
    held = facts.standing
    assert held.since == UNIT_DAY and _days(held.sittings) == [25, RECENT_DAYS + 1, RECENT_DAYS, 3, 2, 0]
    assert _days(facts.recent_sittings) == [RECENT_DAYS, 3, 2, 0]                  # these stay the last two weeks
    assert (held.unit, held.attempt, held.line.line, held.done) == ("u1", 1, "u1:l2", ("toy stand",))
    assert _days(held.begun) == [2] and held.plan.version == 2 and len(held.versions) == 2
    assert [e.envelope.id for e in held.extra.evidence["toy:drill"]] == ["ev-901"]
    assert (await ProgrammeReader(world.store, NAMED).read(USER, SLUG, toy.PACKAGE, DAY, START)).facts.standing is None


async def test_the_look_back_is_the_furthest_a_chat_reads_and_with_no_unit_two_weeks_are(world):
    assert (await _standing(world)).standing.since == DAY - timedelta(days=RECENT_DAYS)
    await _unit(world.kit, on=DAY - timedelta(days=LOOKBACK_DAYS + 40), line=None)
    held = (await _standing(world)).standing
    assert held.since == DAY - timedelta(days=LOOKBACK_DAYS) and held.line is None and held.begun == ()
    assert held.plan is not None                                    # with no line left what was done is still read


async def test_an_open_sittings_line_is_the_line_at_hand(world):
    await _unit(world.kit)
    trial = replace(sitting(5, DAY), line="trial")
    await world.kit.open(trial)
    assert (await _standing(world)).standing.line is None
    await world.kit.open(replace(sitting(6, DAY), line=SittingLine("plan-92", 2, "u1", 1, "u1:l1")))
    held = (await _standing(world)).standing
    assert held.open_sitting.seq == 6 and held.line.line == "u1:l1"


async def test_a_failed_read_of_what_answers_leaves_the_rest_of_the_standing(world, monkeypatch):
    await _unit(world.kit)

    async def down(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(world.store, "evidence_since", down)
    due = PageRead(PageSource.DUE_VALUES, "toy:skill_label")
    asked = replace(toy.named_descriptor(), views=replace(toy.VIEWS, state=StateView(reads=(due,))))
    registry = CoachingRegistry.build([TypeRegistration(asked, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
    await world.kit.append(value("val-901", "toy:skill_label", {"label": "new", "again": DAY}, key="one-leg"))
    held = (await _standing(world, registry)).standing
    assert held.unit == "u1" and held.sittings
    assert held.extra.unread == ("toy:drill", "toy:swing") and held.extra.evidence == {}
    assert [v.key for v in held.extra.values["toy:skill_label"]] == ["one-leg"]             # the other read stands


async def test_a_line_begun_long_ago_brings_the_answers_of_that_day(world):
    """How a thing was answered is read, not guessed from the sitting's record, however long the line was left."""
    await _unit(world.kit, revised=UNIT_DAY)
    record = replace(sitting(2, DAY - timedelta(days=20)), line=SittingLine("plan-92", 2, "u1", 1, "u1:l2"))
    await world.kit.open(record)
    await world.store.sitting_conditional(USER, SLUG, record.envelope.id, SittingStatus.OPEN, lambda s, _: (
        SittingChange(replace(closed(s), outcome=Outcome.PARTIAL, record={"sides": ("left",)}))))
    missed = replace(drill("ev-901", DAY - timedelta(days=20)), evidence_kind="toy:swing")
    await world.kit.append(missed)
    held = (await _standing(world)).standing
    assert _days(held.begun) == [20] and [e.envelope.id for e in held.extra.evidence["toy:swing"]] == ["ev-901"]


async def test_with_a_sitting_open_its_lines_own_keys_are_read_in_place_of_what_falls_due_first(world, monkeypatch):
    """After a long break more is overdue than one read gives, and what the open line stands on must not be lost."""
    monkeypatch.setattr("src.services.coaching.page_reads.DUE_READ_LIMIT", 1)
    await _unit(world.kit)
    await world.kit.append(*(value(f"val-9{n}", "toy:skill_label", {"label": "new", "again": DAY - timedelta(days=9 - n)},
                                   minute=n, key=key) for n, key in enumerate(("heel-walk", "left", "side-step"))))
    due = PageRead(PageSource.DUE_VALUES, "toy:skill_label", line_keys=lambda line: tuple(line.get("sides") or ()))
    asked = replace(toy.named_descriptor(), views=replace(toy.VIEWS, state=StateView(reads=(due,))))
    registry = CoachingRegistry.build([TypeRegistration(asked, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])

    async def labels():
        extra = (await _standing(world, registry)).standing.extra
        return [v.key for v in extra.values["toy:skill_label"]], extra.cut

    assert await labels() == (["heel-walk"], ("toy:skill_label",))
    await world.kit.open(replace(sitting(5, DAY), line=SittingLine("plan-92", 2, "u1", 1, "u1:l2")))
    assert await labels() == (["left"], ())


async def test_a_chat_waits_no_round_longer_than_another_run_when_the_facts_bring_the_ledger(world, monkeypatch):
    """The client waits for every one of these reads, so they may not stand in a row."""
    await _unit(world.kit)
    due, log = PageRead(PageSource.DUE_VALUES, "toy:skill_label"), PageRead(PageSource.LEDGER, "log")
    asked = replace(toy.named_descriptor(), views=replace(toy.VIEWS, state=StateView(reads=(due, log))))
    registry = CoachingRegistry.build([TypeRegistration(asked, assets=TypeAssets(toy.SKILLS, toy.TEXTS))])
    assert (await _standing(world, registry)).standing.extra.ledgers == {"log": ()}         # given by no facts: read
    together = asyncio.Barrier(3)

    def met(read):
        async def waits(*args, **kwargs):
            await asyncio.wait_for(together.wait(), 1)              # each goes on only once all three were asked for
            return await read(*args, **kwargs)
        return waits

    class Bringing(toy.ToyServices):
        async def facts(self, programme, kernel_facts, day):
            return replace(await super().facts(programme, kernel_facts, day), ledgers={"log": ({"id": "toy-1"},)})

    services = Bringing()
    services.facts = met(services.facts)
    monkeypatch.setattr(world.store, "values_due", met(world.store.values_due))
    monkeypatch.setattr(world.store, "evidence_since", met(world.store.evidence_since))
    held = (await _standing(world, registry, services)).standing
    assert services.log_asked == [] and held.extra.ledgers == {"log": ({"id": "toy-1"},)} and held.extra.unread == ()


@pytest.mark.slow
async def test_a_chats_longer_read_over_three_years_adds_the_units_sittings_and_two_weeks_of_evidence(kit_db):
    """The read grows with the unit up to the look-back and never with the course: the rest is its fixed windows."""
    kit = CoachingStoreKit(kit_db)
    fixture = await three_years(kit)
    await kit.store.create_root(USER, SLUG, ProgrammeRoot(package=toy.PACKAGE, form_version=1,
                                                         created_at=at(fixture.first), start_on=fixture.first))
    today = fixture.last
    await kit.append(value("val-90001", "bound_for", {"value": "unit_plan"}, on=today, minute=900, by="intake"))
    reader = ProgrammeReader(kit.store, NAMED, {toy.PACKAGE: toy.ToyServices()})

    async def cost(**more):
        kit.meter.take()
        await reader.read(USER, SLUG, toy.PACKAGE, today, fixture.first, **more)
        return kit.meter.take()

    def stored(sub, field, days):
        first = (today - timedelta(days=days)).isoformat()
        return sum(1 for d in kit.raw(sub).values() if first <= str(d[field]) <= today.isoformat())

    two_weeks = stored("coaching_evidence", "on", RECENT_DAYS)
    await _unit(kit, on=today - timedelta(days=40), revised=today)
    base, chat = await cost(), await cost(state=True)
    unit = stored("coaching_sittings", "performed_on", 40) - stored("coaching_sittings", "performed_on", RECENT_DAYS)
    assert chat - base == unit + two_weeks + 1, (base, chat)        # the day claims of two weeks: none, one read
