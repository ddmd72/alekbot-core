"""`Facts.recent_sittings` (COACHING_PLATFORM_RFC §5.4.2): the sittings of the last two weeks and today, oldest first,
from both fact readers, at no read of their own in the day task's."""
from datetime import timedelta

import pytest

from src.domain.coaching.facts import RECENT_DAYS
from src.domain.coaching.records import ProgrammeRoot
from src.services.coaching.engine_reader import EngineReader
from src.services.coaching.programme_reader import ProgrammeReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, CoachingStoreKit, at, sitting, three_years, value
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
