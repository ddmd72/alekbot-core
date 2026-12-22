"""The fixed fact reader and the inbound contact (COACHING_PLATFORM_RFC §5.4.2, §5.4.5; P13): `EngineReader` over the
store kit with the toy type, and `ContactService`, which writes one `contact_in` per client day and origin, create-only.
The reader is the day task's one read; its document count is pinned, so a read added to it is a visible change."""
from datetime import timedelta

import pytest

from src.domain.coaching.facts import LOOKBACK_DAYS
from src.services.coaching.engine_reader import TYPE_FACTS, EngineReader
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import SLUG, USER, value
from tests.unit.coaching.day_world import DAY, START, DayWorld


class BrokenServices(toy.ToyServices):
    async def facts(self, kernel_facts, day):
        raise RuntimeError("toy provider down")


@pytest.fixture
def world(kit_db):
    return DayWorld(kit_db)


async def test_a_contact_is_written_once_per_day_and_origin(world):
    await world.programme()
    assert await world.contacts.record(USER, SLUG, DAY, "chat", turn_id="slack:ev-1") is True
    assert await world.contacts.record(USER, SLUG, DAY, "chat") is False
    assert await world.contacts.record(USER, SLUG, DAY, "call") is True
    stored = world.contacts_in()
    assert sorted(stored) == ["2027-03-08:call", "2027-03-08:chat"]
    assert stored["2027-03-08:chat"]["turn_id"] == "slack:ev-1" and stored["2027-03-08:chat"]["actor"] == "code"


async def test_the_facts_hold_the_contact_days_up_to_the_day_within_the_look_back(world):
    await world.programme()
    for days in (-1, 0, 3, 3):
        await world.contact(DAY - timedelta(days=days), "chat" if days != 3 else "call")
    await world.contact(DAY - timedelta(days=3))
    read = await world.reader.read(USER, SLUG, toy.PACKAGE, DAY, START)
    assert read.facts.contact_days == (DAY - timedelta(days=3), DAY)
    assert read.floor == START and read.next_what is None
    later = DAY + timedelta(days=LOOKBACK_DAYS + 30)
    assert (await world.reader.read(USER, SLUG, toy.PACKAGE, later, START)).floor == later - timedelta(days=LOOKBACK_DAYS)


async def test_the_facts_hold_the_values_in_force_and_the_spans(world):
    await world.programme(limit=2)
    await world.pause(DAY - timedelta(days=2))
    await world.kit.append(value("val-t1", "toy:level", {"grade": 3}, DAY))
    facts = await world.reader.facts(USER, SLUG, toy.PACKAGE, DAY, START)
    assert facts.value("availability", "limit").fields == {"value": 2}
    assert facts.value("toy:level").fields == {"grade": 3}
    assert [s.id for s in facts.spans] == ["brk-1"] and facts.day == DAY


async def test_a_failing_provider_leaves_the_kernels_facts_whole_and_marks_the_type_facts_unread(kit_db):
    world = DayWorld(kit_db)
    await world.programme(limit=2)
    reader = EngineReader(world.store, world.registry, {toy.PACKAGE: BrokenServices()})
    facts = await reader.facts(USER, SLUG, toy.PACKAGE, DAY, START)
    assert facts.unread_sources == (TYPE_FACTS,) and facts.value("availability", "limit") is not None


async def test_a_failed_kernel_read_raises(world, monkeypatch):
    await world.programme()

    async def broken(*args, **kwargs):
        raise RuntimeError("toy store down")

    monkeypatch.setattr(world.store, "records_on", broken)
    with pytest.raises(RuntimeError, match="toy store down"):
        await world.reader.read(USER, SLUG, toy.PACKAGE, DAY, START)


async def test_the_readers_document_count_for_a_small_programme(world):
    await world.programme(limit=2)
    await world.pause(DAY - timedelta(days=2))
    await world.contact(DAY - timedelta(days=1))
    world.kit.meter.take()
    await world.reader.read(USER, SLUG, toy.PACKAGE, DAY, START)
    # one projection document per attribute (the kernel's and the toy's, absent ones billed too), the pointer, the
    # sittings, the return marks and the contacts in the look-back
    assert world.kit.meter.take() == 45

