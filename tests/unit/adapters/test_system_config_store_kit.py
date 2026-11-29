"""SystemConfigStore kit: the docstring of `src/ports/system_config_store.py` checked against `FirestoreSystemConfigStore`
on the evaluating Firestore fake (H1) and, in the cloud gate, on the test database, and against the in-memory
`FakeSystemConfigStore` the services' tests use: the same tests run on both, so the fake is proven equivalent.

`store` is the one fixture that selects the backend; the raw stored document is asserted only on the Firestore side.
"""
from pathlib import Path

import pytest

from src.adapters.firestore_system_config_store import FirestoreSystemConfigStore
from src.domain.config_resolution import SystemEntry, SystemLevel
from src.domain.field_update import UNSET
from src.ports.system_config_store import SystemConfigStore
from tests.support.system_config_store import FakeSystemConfigStore

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
SYSTEM_CONFIG = "eval_system_config_v1"

TUTOR = "intent_access.tutor_chat"
TASKS = "external_tasks_enabled"


class Store:
    def __init__(self, kit_db, backend: str) -> None:
        self.backend = backend
        if backend == "firestore":
            self.db = kit_db(indexes=INDEXES_FILE, groups={SYSTEM_CONFIG: "development_system_config_v1"})
            self.repo: SystemConfigStore = FirestoreSystemConfigStore(self.db, SYSTEM_CONFIG)
        else:
            self.repo = FakeSystemConfigStore()

    async def seed(self, **entries: SystemEntry) -> None:
        """Entries by path (`__` stands for the dot): stored through the port's own write."""
        updates = {path.replace("__", "."): (None, entry) for path, entry in entries.items()}
        assert await self.repo.compare_and_set(updates)


@pytest.fixture(params=["fake", "firestore"])
def store(request, kit_db):
    return Store(kit_db, request.param)


def test_the_adapter_and_the_fake_implement_the_port():
    assert issubclass(FirestoreSystemConfigStore, SystemConfigStore)
    assert issubclass(FakeSystemConfigStore, SystemConfigStore)


async def test_a_missing_document_is_an_empty_level(store):
    assert await store.repo.get() == SystemLevel()


async def test_a_first_write_creates_the_document_and_get_returns_the_entries(store):
    assert await store.repo.compare_and_set({
        TUTOR: (None, SystemEntry(False, True)), TASKS: (None, SystemEntry(True, False))})
    level = await store.repo.get()
    assert level.entries == {TUTOR: SystemEntry(False, True), TASKS: SystemEntry(True, False)}
    assert level.value(TUTOR) is False and level.value("intent_access.other") is None


async def test_a_family_path_stays_one_key_and_never_nests(store):
    await store.seed(**{"intent_access__tutor_chat": SystemEntry(False, True)})
    if store.backend == "firestore":
        assert store.db.collection(SYSTEM_CONFIG).docs["system"] == {
            "entries": {TUTOR: {"value": False, "set_over": True}}}


async def test_a_differing_expected_value_writes_nothing(store):
    await store.seed(**{"intent_access__tutor_chat": SystemEntry(False, True)})
    before = await store.repo.get()

    assert not await store.repo.compare_and_set({
        TASKS: (None, SystemEntry(True, False)),                       # would hold on its own
        TUTOR: (True, SystemEntry(True, True))})                       # stored is False
    assert await store.repo.get() == before


async def test_an_absent_path_expects_none_and_a_stored_one_refuses_it(store):
    await store.seed(**{TASKS: SystemEntry(True, False)})
    assert not await store.repo.compare_and_set({TASKS: (None, SystemEntry(False, False))})
    assert (await store.repo.get()).value(TASKS) is True


async def test_a_matching_write_replaces_the_entry_with_the_new_built_in(store):
    await store.seed(**{TASKS: SystemEntry(True, False)})
    assert await store.repo.compare_and_set({TASKS: (True, SystemEntry(False, True))})
    assert (await store.repo.get()).entries == {TASKS: SystemEntry(False, True)}


async def test_unset_removes_only_its_entry(store):
    await store.seed(**{"intent_access__tutor_chat": SystemEntry(False, True), TASKS: SystemEntry(True, False)})
    assert await store.repo.compare_and_set({TUTOR: (False, UNSET)})
    assert (await store.repo.get()).entries == {TASKS: SystemEntry(True, False)}


async def test_unset_of_the_only_entry_leaves_an_empty_level(store):
    await store.seed(**{TASKS: SystemEntry(True, False)})
    assert await store.repo.compare_and_set({TASKS: (True, UNSET)})
    assert await store.repo.get() == SystemLevel()


async def test_unset_of_an_absent_path_on_a_missing_document_is_a_no_op_success(store):
    assert await store.repo.compare_and_set({TASKS: (None, UNSET)})
    assert await store.repo.get() == SystemLevel()
