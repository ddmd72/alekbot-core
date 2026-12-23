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
    async def facts(self, programme, kernel_facts, day):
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
    # one projection document per attribute that is not `keyed: open` (the kernel's and the toy's, absent ones billed
    # too), the pointer, the sittings, the return marks and the contacts in the look-back. Reviewed in P14: `finding` is
    # keyed by the finding it answers (`set attribute=finding key=find-2`, §5.3.6 item 3), so its one document left the
    # fixed read (§5.2.5: a keyed-open attribute's documents are read only when a due kind declares them), 45 to 44.
    # Reviewed in P16a: the attribute `last_sitting`, with no writer and no reader, left the vocabulary, 44 to 43.
    # The day claims of the look-back came in (`Facts.invited_days`), 43 to 44.
    # The attribute `project_closed` came in, 44 to 45.
    assert world.kit.meter.take() == 45




# The look-back (`LOOKBACK_DAYS`, 140) fixes the ceiling: about 43 projection documents and the next line, the
# sittings of 140 days (two a day on six days of seven: about 240), two contacts a day (a chat and a call: 280) and
# the return marks: about 563 on the three-year fixture, with margin.
ENGINE_READ_BUDGET = 600
SMALL_DOCUMENTS = 6     # `_latest_evidence`, `_pointer`, `_mirror`, `_exit_plan`, `_exit_sitting`, `_last_note`


@pytest.mark.slow
async def test_the_engine_read_over_three_years_is_its_parts_and_stays_under_its_ceiling(kit_db):
    """`EngineReader.read` on the store kit's three-year fixture (§5.2.5: about 12,000 values, 9,000 evidence, 2,000
    sittings), the day after its last, with a chat and a call contact and a claim on every look-back day and one return
    mark in it; of the claims those from the last sitting on are read: the reads are the projection's documents, the small documents, the next line's reads and the sittings,
    contacts and marks of the look-back, each counted from the stored documents."""
    from src.domain.coaching.envelope import Envelope
    from src.domain.coaching.kernel_vocabulary import KERNEL_VOCABULARY
    from src.domain.coaching.names import ENGINE, LET_GO, RECORD_COLLECTIONS, Actor, RecordKind
    from src.domain.coaching.records import ProgrammeRoot, ReturnMark
    from src.domain.coaching.extension.vocabulary import KeyKind
    from src.services.coaching.contact_service import ContactService
    from src.services.coaching.next_line import next_line
    from tests.support.coaching_store_kit import CoachingStoreKit, at, three_years
    from tests.unit.coaching.write_world import REGISTRY
    kit = CoachingStoreKit(kit_db)
    fixture = await three_years(kit)
    await kit.store.create_root(USER, SLUG, ProgrammeRoot(package=toy.PACKAGE, form_version=1,
                                                         created_at=at(fixture.first), start_on=fixture.first))
    today = fixture.last + timedelta(days=1)
    floor = today - timedelta(days=LOOKBACK_DAYS)
    contacts = ContactService(kit.store)
    for back in range(LOOKBACK_DAYS):
        for origin in ("chat", "call"):
            await contacts.record(USER, SLUG, today - timedelta(days=back), origin)
    for back in reversed(range(LOOKBACK_DAYS)):
        on = today - timedelta(days=back)
        assert await kit.store.claim_day(USER, SLUG, on, at(on), task="toy")
    marked = today - timedelta(days=10)
    await kit.store.append_code_record(USER, SLUG, ReturnMark(
        envelope=Envelope(id="rm-1", kind=RecordKind.RETURN_MARK.value, form_version=1, on=marked, at=at(marked),
                          by=ENGINE, actor=Actor.CODE.value, why=""), entry="brk-1", days_away=10, band="short"), key="rm-1")
    reader = EngineReader(kit.store, REGISTRY, {toy.PACKAGE: toy.ToyServices()})
    kit.meter.take()
    read = await reader.read(USER, SLUG, toy.PACKAGE, today, fixture.first)
    reads = kit.meter.take()
    attributes = [a for a in KERNEL_VOCABULARY.attributes + toy.VOCABULARY.attributes
                  if a.key_kind is not KeyKind.KEYED_OPEN and a.key != LET_GO]       # the toy declares no open points
    pointer = (await kit.store.read_projection(USER, SLUG, ())).pointer
    kit.meter.take()
    await next_line(kit.store, USER, SLUG, read.facts, pointer)
    next_reads = kit.meter.take()

    def in_lookback(sub: str, field: str) -> int:
        return sum(1 for d in kit.raw(sub).values() if floor.isoformat() <= str(d[field]) <= today.isoformat())

    sittings = in_lookback("coaching_sittings", "performed_on")
    in_contacts = in_lookback(RECORD_COLLECTIONS[RecordKind.CONTACT_IN], "day")
    marks = in_lookback(RECORD_COLLECTIONS[RecordKind.RETURN_MARK], "on")
    last_sat = max(s.performed_on for s in read.facts.sittings if s.performed_on < today)
    claims = (today - last_sat).days + 1
    assert (sittings, in_contacts, marks) == (len(read.facts.sittings), 2 * LOOKBACK_DAYS, 1)
    assert reads == len(attributes) + SMALL_DOCUMENTS + next_reads + sittings + in_contacts + marks + claims
    assert reads <= ENGINE_READ_BUDGET, reads
