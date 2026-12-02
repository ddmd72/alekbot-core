"""ChannelBindingPort kit (P11, G3 store 3): the docstring of `src/ports/channel_binding_port.py` checked against
`FirestoreChannelBindingAdapter` on the evaluating Firestore fake (H1), with the index refusal ON (the adapter issues no
query). Assertions are on the raw stored documents and on what `get` returns. The conditional writes (`bind_if_absent`,
`unbind_if`) read and write in one transaction: a binding stored meanwhile is never overwritten or deleted.

`_adapter(db)` is the one place the adapter is constructed.
"""
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.adapters.firestore_channel_binding_adapter import FirestoreChannelBindingAdapter
from src.domain.channel_binding import BINDING_KIND_AGENT, BINDING_KIND_PROJECT, ChannelBinding
from src.domain.companion_config import CompanionConfig, CompanionTextMode
from src.domain.fact_domains import Domain, config_key
from tests.support.redelivery_world import Rendezvous, require

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
COL = "eval_channel_bindings"


def _adapter(db) -> FirestoreChannelBindingAdapter:
    return FirestoreChannelBindingAdapter(db, SimpleNamespace(firestore_collection_prefix="eval_"))


class Store:
    def __init__(self, kit_db) -> None:
        self.db = kit_db(indexes=INDEXES_FILE)
        self.adapter = _adapter(self.db)

    @property
    def docs(self) -> dict:
        return self.db.collection(COL).docs


@pytest.fixture
def store(kit_db):
    return Store(kit_db)


FULL = CompanionConfig(window_threshold=30, batch_size=20, text_mode=CompanionTextMode.FULL, include_biographical=True,
                       session_domains=[Domain.BIOGRAPHY, Domain.SPORT],
                       include_standing_directives=True, include_own_records=False, history_recent_full_turns=3)


def binding(channel_id="C1", created_by="u1", companion_config=None) -> ChannelBinding:
    return ChannelBinding(channel_id=channel_id, agent_type="tutor", intent="tutor_chat", created_by=created_by,
                          companion_config=companion_config)


def raw_binding(store, companion_config, channel_id="C1") -> None:
    store.docs[channel_id] = {"channel_id": channel_id, "agent_type": "tutor", "intent": "tutor_chat",
                              "created_by": "u1", "companion_config": companion_config}


async def test_save_then_get_round_trips_every_field_and_stores_enums_as_values(store):
    await store.adapter.save(binding(companion_config=FULL))
    assert await store.adapter.get("C1") == binding(companion_config=FULL)
    assert store.docs["C1"] == {
        "channel_id": "C1", "agent_type": "tutor", "intent": "tutor_chat", "created_by": "u1",
        "companion_config": {"window_threshold": 30, "batch_size": 20, "text_mode": "full", "include_biographical": True,
                             "session_domains": ["biography", "sport"], "include_standing_directives": True,
                             "include_own_records": False, "history_recent_full_turns": 3},
        "kind": "agent", "project_slug": None}


async def test_old_domain_values_stored_before_the_registry_read_as_the_keys_that_replace_them(store):
    # fact profile RFC §6 row 8: the values the round trip above stored before the registry still load, mapped
    raw_binding(store, {"window_threshold": 30, "batch_size": 20, "session_domains": ["biographical", "preference"]})
    got = (await store.adapter.get("C1")).companion_config.session_domains
    assert got == [Domain.BIOGRAPHY, *config_key("preference")]
    assert Domain.SPORT in got and "preference" not in got


async def test_a_binding_without_a_companion_config_stores_null_and_reads_none(store):
    await store.adapter.save(binding())
    assert store.docs["C1"]["companion_config"] is None
    got = await store.adapter.get("C1")
    assert got == binding() and got.companion_config is None


async def test_save_overwrites_the_whole_binding_and_a_repeat_stores_the_same_document(store):
    await store.adapter.save(binding(companion_config=FULL))
    await store.adapter.save(binding(created_by="u2"))
    assert store.docs["C1"]["created_by"] == "u2" and store.docs["C1"]["companion_config"] is None
    first = dict(store.docs["C1"])
    await store.adapter.save(binding(created_by="u2"))
    assert store.docs["C1"] == first and list(store.docs) == ["C1"]


async def test_get_of_a_channel_that_is_not_bound_is_none(store):
    await store.adapter.save(binding("C1"))
    assert await store.adapter.get("C2") is None


async def test_delete_removes_the_binding_and_a_missing_one_is_a_no_op(store):
    await store.adapter.save(binding("C1"))
    await store.adapter.save(binding("C2"))
    await store.adapter.delete("C1")
    await store.adapter.delete("C1")
    await store.adapter.delete("C-never-bound")
    assert list(store.docs) == ["C2"]
    assert await store.adapter.get("C1") is None


async def test_a_partial_companion_config_takes_the_defaults_for_every_optional_field(store):
    raw_binding(store, {"window_threshold": 40, "batch_size": 25})
    config = (await store.adapter.get("C1")).companion_config
    assert config == CompanionConfig(window_threshold=40, batch_size=25)
    assert (config.text_mode, config.include_biographical, config.session_domains, config.include_standing_directives,
            config.include_own_records, config.history_recent_full_turns) == (CompanionTextMode.SUMMARY, False, [], False, True, 5)


async def test_a_binding_belongs_to_its_channel_not_to_the_user_who_made_it(store):
    await store.adapter.save(binding("C1", created_by="u1"))
    await store.adapter.save(binding("C2", created_by="u2"))
    first, second = await store.adapter.get("C1"), await store.adapter.get("C2")
    assert (first.created_by, second.created_by) == ("u1", "u2")
    # the store has no notion of the asking user: whoever reads C1 gets u1's binding, and anyone may overwrite it
    await store.adapter.save(binding("C1", created_by="u2"))
    assert (await store.adapter.get("C1")).created_by == "u2"


async def test_a_project_binding_round_trips_its_kind_and_slug_and_an_old_document_reads_as_an_agent_binding(store):
    project = ChannelBinding(channel_id="C1", agent_type="project", intent="project", created_by="u1",
                             kind="project", project_slug="demo-project")
    await store.adapter.save(project)
    assert await store.adapter.get("C1") == project
    assert (store.docs["C1"]["kind"], store.docs["C1"]["project_slug"]) == ("project", "demo-project")

    store.docs["C2"] = {"channel_id": "C2", "agent_type": "tutor", "intent": "tutor_chat", "created_by": "u1",
                        "companion_config": None}
    old = await store.adapter.get("C2")
    assert old is not None and (old.kind, old.project_slug, old.is_project) == ("agent", None, False)


# --- conditional writes (C2) ----------------------------------------------------------------------------------------

def project(channel_id="C1", created_by="u1", slug="demo-project") -> ChannelBinding:
    return ChannelBinding(channel_id=channel_id, agent_type=BINDING_KIND_PROJECT, intent=BINDING_KIND_PROJECT,
                          created_by=created_by, kind=BINDING_KIND_PROJECT, project_slug=slug)


async def test_bind_if_absent_writes_the_whole_document_on_a_free_channel(store):
    assert await store.adapter.bind_if_absent(project()) is True
    await _adapter(store.db).save(project(channel_id="C2"))
    expected = dict(store.docs["C2"], channel_id="C1")
    assert store.docs["C1"] == expected
    assert await store.adapter.get("C1") == project()


async def test_bind_if_absent_replaces_only_the_replaceable_kind(store):
    await store.adapter.save(binding())
    assert await store.adapter.bind_if_absent(binding(created_by="u2"), replaceable_kind=BINDING_KIND_AGENT) is True
    assert store.docs["C1"]["created_by"] == "u2"
    assert await store.adapter.bind_if_absent(project()) is False                 # an agent binding, no replaceable kind
    assert store.docs["C1"]["created_by"] == "u2" and store.docs["C1"]["kind"] == BINDING_KIND_AGENT


@pytest.mark.parametrize("replaceable", [BINDING_KIND_AGENT, None])
async def test_bind_if_absent_never_replaces_a_project_binding(store, replaceable):
    await store.adapter.save(project())
    before = dict(store.docs["C1"])
    assert await store.adapter.bind_if_absent(binding(), replaceable_kind=replaceable) is False
    assert store.docs["C1"] == before


async def test_a_legacy_document_without_kind_counts_as_an_agent_binding(store):
    raw_binding(store, None)
    assert await store.adapter.bind_if_absent(project(), replaceable_kind=BINDING_KIND_AGENT) is True
    raw_binding(store, None)
    assert await store.adapter.unbind_if("C1", kind=BINDING_KIND_AGENT) is True
    assert "C1" not in store.docs


async def test_two_binds_racing_on_a_free_channel_bind_one(store):
    rv = Rendezvous(parties=2)
    real_get = store.adapter._collection.document

    def document(channel_id):
        ref = real_get(channel_id)
        original = ref.get

        async def get(*a, **kw):
            snap = await original(*a, **kw)
            await rv.arrive()
            return snap
        ref.get = get
        return ref

    store.adapter._collection.document = document

    async def bind(created_by):
        try:
            return await store.adapter.bind_if_absent(project(created_by=created_by))
        finally:
            rv.done()

    results = await asyncio.gather(bind("u1"), bind("u2"))
    require(rv.met and not rv.stalled, "both binds read the channel before either committed")
    assert sorted(results) == [False, True]
    winner = "u1" if results[0] else "u2"
    assert store.docs["C1"]["created_by"] == winner


@pytest.mark.parametrize("kw", [{"kind": BINDING_KIND_PROJECT, "owner": "u1", "slug": "demo-project"},
                                {"kind": BINDING_KIND_PROJECT}, {"kind": BINDING_KIND_PROJECT, "owner": "u1"}])
async def test_unbind_if_deletes_a_matching_binding(store, kw):
    await store.adapter.save(project())
    assert await store.adapter.unbind_if("C1", **kw) is True
    assert "C1" not in store.docs


@pytest.mark.parametrize("kw", [{"kind": BINDING_KIND_AGENT}, {"kind": BINDING_KIND_PROJECT, "owner": "u2"},
                                {"kind": BINDING_KIND_PROJECT, "owner": "u1", "slug": "garden-plan"}])
async def test_unbind_if_leaves_a_binding_that_does_not_match(store, kw):
    await store.adapter.save(project())
    before = dict(store.docs["C1"])
    assert await store.adapter.unbind_if("C1", **kw) is False
    assert store.docs["C1"] == before


async def test_unbind_if_on_a_free_channel_writes_nothing(store):
    assert await store.adapter.unbind_if("C1", kind=BINDING_KIND_AGENT) is False
    assert "C1" not in store.docs


async def test_unbind_if_removes_an_agent_binding_without_owner_or_slug(store):
    await store.adapter.save(binding())
    assert await store.adapter.unbind_if("C1", kind=BINDING_KIND_AGENT) is True
    assert "C1" not in store.docs
