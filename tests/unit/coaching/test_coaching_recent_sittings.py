"""`Facts.recent_sittings` (COACHING_PLATFORM_RFC §5.4.2): the sittings of the last two weeks and today, oldest first,
from both fact readers, at no read of their own in the day task's."""
from datetime import timedelta

import pytest

from src.domain.coaching.facts import RECENT_DAYS
from src.services.coaching.engine_reader import EngineReader
from src.services.coaching.programme_reader import ProgrammeReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, sitting
from tests.unit.coaching.day_world import DAY, START, DayWorld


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
