"""When a type's pack is copied into a programme and which version its evidence names (COACHING_PLATFORM_RFC §5.2.3,
§5.5.7; `src/domain/coaching/pack_copies.py`), through the real write tool over the store kit. The toy is given a pack,
chosen once a pack is named and the kit has an item, and a drill that names the pack's version."""
import asyncio
from dataclasses import replace

import pytest

from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.domain.coaching import coaching_tool_texts as texts
from src.domain.coaching.api import (PACK_COPY_AT_FRAME, PACK_COPY_AT_START, Attribute, FieldKind, FieldSpec, Layer,
                                     PackContent, PackSpec)
from src.domain.coaching.records import PackPart
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.validation import TypeAssets
from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
from src.services.coaching.write_service import CoachingWriteService
from tests.fixtures.coaching_types import toy
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, SLUG, USER
from tests.unit.coaching.write_world import World, item, programme_item

PACK_NAME = "toy:pack_name"
BOTH = (PACK_COPY_AT_START, PACK_COPY_AT_FRAME)
PARTS = {"drills-left": ({"id": "D1", "text": "toy drill one"}, {"id": "D2", "tags": ["one", "two"]}),
         "drills-right": ({"id": "D3", "text": "toy drill three"},)}


class Shelf:
    """The toy's packs as shipped now: a new release is a new version."""

    def __init__(self) -> None:
        self.version = 1
        self.packs = ("balance",)

    def copy(self, code):
        return PackContent(self.version, PARTS) if code in self.packs else None


def _chosen(facts):
    named = facts.value(PACK_NAME)
    return named.fields.get("value") if named is not None and facts.values.get("toy:kit") else None


def _toy(shelf, points=BOTH):
    plain = toy.descriptor()
    kinds = tuple(replace(k, fields=k.fields + (FieldSpec("pack_version", FieldKind.INTEGER),))
                  if k.id == "toy:drill" else k for k in plain.vocabulary.evidence_kinds)
    vocabulary = replace(plain.vocabulary, evidence_kinds=kinds, attributes=plain.vocabulary.attributes + (
        Attribute(PACK_NAME, Layer.GIVEN, fields=(
            FieldSpec("value", FieldKind.ENUM, values=("balance", "other")),), page="about.md"),))
    return replace(plain, vocabulary=vocabulary, pack=PackSpec(
        select=_chosen, select_by=(PACK_NAME, "toy:kit"), copy=shelf.copy, copy_points=points, parts=("drills-<side>",)))


class PackWorld(World):
    def __init__(self, kit_db, **pack) -> None:
        super().__init__(kit_db)
        self.shelf = Shelf()
        self.descriptor = _toy(self.shelf, **pack)
        self.store = FirestoreCoachingStore(self.kit.db, PROJECTS, CLIENT_DAYS, StoreSchema.of([self.descriptor]),
                                            meter=self.kit.meter)
        registry = CoachingRegistry.build([TypeRegistration(self.descriptor, TypeAssets(toy.SKILLS, toy.TEXTS))])
        self.writes = CoachingWriteService(self.store, registry, self.dispatch.dispatch, clock=self.clock)

    def copies(self) -> dict:
        return {id_: (c["pack"], c["pack_version"], c["serves"]) for id_, c in
                sorted(self.raw("coaching_code_pack_copies").items())}

    async def named(self, name="balance", days=0, turn="t-1"):
        return await self.ok("start", item("set", attribute=PACK_NAME, value=name), days=days, turn=turn)

    async def kitted(self, days=0, turn="t-1", thing="toy pad"):
        return await self.ok("start", item("add", attribute="toy:kit", fields={"item": thing}), days=days, turn=turn)

    async def ok(self, step, *items, days=0, turn="t-1"):
        answer = await self.write(step, *items, run=self.run(turn, days=days))
        assert not answer.failed, answer.text
        return answer

    async def drilled(self, turn="t-1", **fields):
        answer = await self.ok("intake", item("observe", kind="toy:drill", fields={"reps": 12, **fields}), turn=turn)
        return self.raw("coaching_evidence")[answer.written[0]]["fields"].get("pack_version")


@pytest.fixture
def world(kit_db):
    return PackWorld(kit_db)


# ----------------------------------------------------------------------------- the copy at the start


@pytest.mark.parametrize("first, second", [("named", "kitted"), ("kitted", "named")])
async def test_the_write_that_first_names_a_pack_copies_it_whole_in_its_own_commit(world, first, second):
    await getattr(world, first)()
    assert world.copies() == {}
    answer = await getattr(world, second)()
    assert world.copies() == {"pc-1": ("balance", 1, "start")}
    copy = world.raw("coaching_code_pack_copies")["pc-1"]
    assert (copy["by"], copy["actor"], copy["parts"]) == ("engine", "code", ["drills-left", "drills-right"])
    assert copy["why"] == "the pack balance, version 1, copied for start" and copy["turn"]["id"] == "t-1"
    stored = world.raw("coaching_code_pack_copies/pc-1/parts")
    assert stored == {part: {"part": part, "records": [dict(r) for r in records]} for part, records in PARTS.items()}
    assert "pc-1" not in answer.text and answer.written == ("val-2",)        # code's record, not the coach's


async def test_a_programme_has_one_first_copy_whatever_is_written_after_it(world):
    await world.named()
    await world.kitted()
    world.shelf.version = 2
    await world.kitted(days=1, turn="t-2", thing="toy mat")
    await world.named(days=1, turn="t-3")
    assert len(world.values()) == 4                      # both were written: other turns, so no repeated item
    assert world.copies() == {"pc-1": ("balance", 1, "start")}


async def test_two_writes_at_once_that_both_name_a_pack_leave_one_first_copy(world):
    await world.named()
    await asyncio.gather(world.kitted(turn="t-2", thing="toy mat"), world.kitted(turn="t-3", thing="toy rope"))
    assert len(world.values()) == 3 and world.copies() == {"pc-1": ("balance", 1, "start")}
    assert set(world.raw("coaching_code_pack_copies/pc-1/parts")) == set(PARTS)


async def test_a_refused_write_and_a_repeated_one_copy_nothing(world):
    await world.named()
    refused = await world.write("start", item("add", attribute="toy:kit", fields={"score": 1}))
    assert refused.failed and world.copies() == {} and "pack_copy" not in world.raw("coaching_current/_ids/counters")
    await world.kitted()
    await world.kitted()                                 # the same item in the same turn: answered, not written again
    assert list(world.values()) == ["val-1", "val-2"] and list(world.copies()) == ["pc-1"]


async def test_a_name_with_no_pack_behind_it_copies_nothing_and_a_later_one_does(world):
    await world.named("other")
    await world.kitted()
    assert world.copies() == {}
    await world.named("balance", days=1)
    assert world.copies() == {"pc-1": ("balance", 1, "start")}


async def test_a_write_the_commit_refuses_copies_nothing(world):
    """A second value of one day that is no correction (I2) is refused inside the transaction, where the copy is made."""
    await world.named("other")
    await world.kitted()
    refused = await world.write("start", item("set", attribute=PACK_NAME, value="balance"))
    assert refused.failed, refused.text
    assert world.copies() == {} and "pack_copy" not in world.raw("coaching_current/_ids/counters")


async def test_a_write_the_commit_refuses_makes_no_copy_that_was_missing(world):
    """The pack shipped after it was chosen: the next write of its name copies it, a refused one does not."""
    world.shelf.packs = ()
    await world.named()
    await world.kitted()
    assert world.copies() == {}
    world.shelf.packs = ("balance",)
    refused = await world.write("start", item("set", attribute=PACK_NAME, value="other"), run=world.run("t-2"))
    assert refused.failed and world.copies() == {}
    await world.kitted(turn="t-3", thing="toy mat")
    assert world.copies() == {"pc-1": ("balance", 1, "start")}


# ----------------------------------------------------------------------------- the copy at a frame's first plan


async def test_a_frames_first_programme_plan_copies_the_pack_as_it_is_that_day(world):
    await world.named()
    await world.kitted()
    world.shelf.version = 2
    await world.ok("plan", programme_item("toy:first_stand"))
    assert world.copies() == {"pc-1": ("balance", 1, "start"), "pc-2": ("balance", 2, "toy:first_stand")}
    assert set(world.raw("coaching_code_pack_copies/pc-2/parts")) == set(PARTS)
    world.shelf.version = 3
    await world.ok("plan", programme_item("toy:first_stand", text="toy second version"), days=1)
    assert len(world.copies()) == 2                      # a later version of the frame's plan is taught by the same copy
    await world.ok("plan", programme_item("toy:long_stand"), days=1)
    assert world.copies()["pc-3"] == ("balance", 3, "toy:long_stand")


async def test_a_plan_with_no_pack_chosen_and_a_unit_plan_copy_nothing(world):
    await world.ok("plan", programme_item())
    assert world.copies() == {}


@pytest.mark.parametrize("points, copied", [((), {}), ((PACK_COPY_AT_START,), {"pc-1": ("balance", 1, "start")}),
                                            ((PACK_COPY_AT_FRAME,), {"pc-1": ("balance", 1, "toy:first_stand")})])
async def test_a_type_copies_only_at_the_points_it_names(kit_db, points, copied):
    world = PackWorld(kit_db, points=points)
    await world.named()
    await world.kitted()
    await world.ok("plan", programme_item())
    assert world.copies() == copied


# ----------------------------------------------------------------------------- the version evidence names


async def test_evidence_before_any_copy_is_stored_without_a_version(world):
    assert await world.drilled() is None
    assert "pack_version" not in world.raw("coaching_evidence")["ev-1"]["fields"]


async def test_evidence_names_the_copy_of_the_frame_in_force(world):
    await world.named()
    await world.kitted()
    assert await world.drilled() == 1
    world.shelf.version = 2
    await world.ok("goals", item("set", attribute="frame", value="toy:first_stand"))
    assert await world.drilled("t-2") == 1               # the frame has no copy yet: the newest, made at the start
    await world.ok("plan", programme_item("toy:first_stand"))
    assert await world.drilled("t-3") == 2
    world.shelf.version = 3
    await world.ok("plan", programme_item("toy:long_stand"))
    assert await world.drilled("t-4") == 2               # a plan for the next frame does not move the present one


async def test_a_frame_with_no_copy_is_judged_by_the_newest_one(world):
    """Two copies of one day: the later one is the newest, whichever frame it serves."""
    await world.named()
    await world.kitted()
    world.shelf.version = 2
    await world.ok("plan", programme_item("toy:long_stand"))
    assert set(world.copies()) == {"pc-1", "pc-2"}
    await world.ok("goals", item("set", attribute="frame", value="toy:first_stand"))
    assert await world.drilled() == 2


async def test_the_coach_cannot_write_the_version_and_the_tool_does_not_offer_it(world):
    answer = await world.write("intake", item("observe", kind="toy:drill", fields={"reps": 12, "pack_version": 9}))
    assert answer.failed and texts.field_by_code("pack_version") in answer.text
    assert world.raw("coaching_evidence") == {}
    assert "pack_version" not in str(build_coaching_declaration(world.descriptor))


async def test_the_same_observation_in_one_turn_is_one_record_though_a_copy_came_between(world):
    await world.drilled()
    await world.named()
    await world.kitted()
    await world.ok("intake", item("observe", kind="toy:drill", fields={"reps": 12}))
    assert list(world.raw("coaching_evidence")) == ["ev-1"]


# ----------------------------------------------------------------------------- what it costs, and the read


@pytest.mark.parametrize("points, start, plan, evidence", [((), 4, 67, 4), (BOTH, 6, 70, 5)])
async def test_the_documents_each_write_reads(kit_db, points, start, plan, evidence):
    """What a copy adds to the write's own reads: at the start the copies' counter and each other attribute `select`
    reads (one here), at a plan the counter and every one of them (two). Evidence with a version reads the frame and the
    copies' records (two here; one read when there are none), never a part."""
    world = PackWorld(kit_db, points=points)
    await world.named()
    world.kit.meter.take()
    found = []
    for write in (world.kitted(), world.ok("plan", programme_item()), world.drilled()):
        await write
        found.append(world.kit.meter.take())
    assert found == [start, plan, evidence]


async def test_evidence_that_names_no_version_reads_no_copy(world):
    """Two copies stand; a remark reads the same with them as with none."""
    remark = item("observe", kind="toy:remark", fields={"text": "toy remark"}, source="turn_quote",
                  quote="Toy answer two came quickly.")
    world.kit.meter.take()
    await world.ok("intake", remark)
    without = world.kit.meter.take()
    await world.named()
    await world.kitted()
    await world.ok("plan", programme_item())
    assert len(world.copies()) == 2
    world.kit.meter.take()
    await world.ok("intake", remark, turn="t-2")
    assert world.kit.meter.take() == without


async def test_a_part_is_read_back_alone(world):
    await world.named()
    await world.kitted()
    world.kit.meter.take()
    part = await world.store.read_pack_part(USER, SLUG, "pc-1", "drills-left")
    assert part == PackPart("drills-left", ({"id": "D1", "text": "toy drill one"}, {"id": "D2", "tags": ["one", "two"]}))
    assert world.kit.meter.take() == 1
    assert await world.store.read_pack_part(USER, SLUG, "pc-1", "drills-up") is None
