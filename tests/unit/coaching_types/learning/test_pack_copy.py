"""A course's first copy of its pack, whole: Learning's own descriptor over the invented pack, through the real write
tool and the store kit (COACHING_PLATFORM_RFC §5.2.2, §5.6.4). The rules of when a copy is made are the kernel's
(`tests/unit/coaching/test_coaching_pack_copies.py`)."""
from dataclasses import replace

import pytest

from src.adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages,
                                                             load_yaml_text)
from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.composition.coaching_setup import _type_data
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.coaching_types.learning.pack import parts_of
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.write_service import CoachingWriteService
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, SLUG, USER, CoachingStoreKit
from tests.support.invented_pack import replaced, under
from tests.unit.coaching.write_world import Clock, World, item

SHIPPED = _type_data(load_project_packages(PROJECT_PACKAGES_ROOT), "learning")
FILES = under(replaced("pack.yaml", "code: tt", "code: es"), "es")
LEARNING = descriptor(replace(SHIPPED, packs=FILES))
PARTS = parts_of(parse_packs(FILES, load_yaml_text)[0])


@pytest.fixture
def course(kit_db):
    kit = CoachingStoreKit(kit_db)
    kit.store = FirestoreCoachingStore(kit.db, PROJECTS, CLIENT_DAYS, StoreSchema.of([LEARNING]), meter=kit.meter)
    texts = frozenset(use.skill for use in LEARNING.steps.uses) | {t for box in LEARNING.boxes for t in box.texts}
    registry = CoachingRegistry.build([TypeRegistration(LEARNING, TypeAssets(texts, texts))])
    kit.writes = CoachingWriteService(kit.store, registry, AfterWriteDispatch({}).dispatch, clock=Clock())
    kit.run = replace(World.run(None), package="learning")
    return kit


async def test_the_language_told_at_the_start_copies_every_part_of_its_pack(course):
    answer = await course.writes.write(course.run, {"step": "start", "records": [
        item("set", attribute="learning:language", fields={"value": "es"})]})
    assert not answer.failed, answer.text
    copy = course.raw("coaching_code_pack_copies")["pc-1"]
    assert (copy["pack"], copy["pack_version"], copy["serves"]) == ("es", 3, "start") and set(copy["parts"]) == set(PARTS)
    for part, records in PARTS.items():
        assert (await course.store.read_pack_part(USER, SLUG, "pc-1", part)).records == records


async def test_a_language_with_no_pack_starts_a_course_with_no_copy(course):
    answer = await course.writes.write(course.run, {"step": "start", "records": [
        item("set", attribute="learning:language", fields={"value": "other", "name": "Testish"})]})
    assert not answer.failed and course.raw("coaching_code_pack_copies") == {}
