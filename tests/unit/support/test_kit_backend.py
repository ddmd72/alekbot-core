"""The store kits' backend seam and the cloud gate's index model, offline (tests/support/kit_backend.py,
tests/support/cloud_indexes.py). The real backend's clients are replaced by in-memory stand-ins that record what the
seam sends; the run on the test database itself is `tests/cloud/test_kits_cloud.py`."""
from types import SimpleNamespace

import pytest

from tests.support.cloud_indexes import (
    admin_index, existing_signature, of_group, render_indexes, rendered_group, wanted_signature,
)
from tests.support.firestore_eval import EvalDb
from tests.support.kit_backend import INDEXES_FILE, RawDocs, RealKitBackend, live_group, real_name

SESSIONS_INDEX = {"collectionGroup": "development_sessions", "queryScope": "COLLECTION",
                  "fields": [{"fieldPath": "owner_id", "order": "ASCENDING"},
                             {"fieldPath": "last_activity", "order": "DESCENDING"},
                             {"fieldPath": "__name__", "order": "DESCENDING"}]}
SHAPES = [
    SESSIONS_INDEX,
    {"collectionGroup": "g", "queryScope": "COLLECTION_GROUP",
     "fields": [{"fieldPath": "tags", "arrayConfig": "CONTAINS"}, {"fieldPath": "at", "order": "ASCENDING"}]},
    {"collectionGroup": "g", "fields": [{"fieldPath": "account_id"},
                                        {"fieldPath": "vector", "vectorConfig": {"dimension": 768, "flat": {}}}]},
]


# --------------------------------------------------------------------------------------------------- the fixture

def test_the_unit_suite_kit_db_is_the_evaluating_fake(kit_db):
    assert kit_db is EvalDb


# --------------------------------------------------------------------------------------------------- names

def test_a_grouped_or_live_name_renders_to_the_test_prefix_and_any_other_is_namespaced():
    groups = {"eval_sessions": "development_sessions"}
    assert live_group("eval_sessions", groups) == "development_sessions"
    assert real_name("eval_sessions", groups) == "test_sessions"
    assert real_name("development_users", None) == "test_users"
    assert live_group("eval_other", groups) is None
    assert real_name("eval_other", groups) == "test_kits_eval_other"
    assert rendered_group("users") is None


# --------------------------------------------------------------------------------------------------- index model

def test_render_keeps_the_groups_composites_renamed_and_drops_overrides_and_other_groups():
    raw = [SESSIONS_INDEX,
           {"collectionGroup": "development_sessions", "fieldPath": "history", "indexes": []},
           {"collectionGroup": "development_users", "fields": [{"fieldPath": "a"}, {"fieldPath": "b"}]}]
    assert render_indexes("development_sessions", raw) == [dict(SESSIONS_INDEX, collectionGroup="test_sessions")]
    assert render_indexes("sessions", raw) == []


def test_render_reads_the_repository_index_file():
    rendered = render_indexes("development_sessions", INDEXES_FILE)
    assert rendered and {i["collectionGroup"] for i in rendered} == {"test_sessions"}


def test_the_wanted_signature_drops_name_and_reads_order_array_and_vector():
    assert wanted_signature(SESSIONS_INDEX) == ("COLLECTION", (("owner_id", "ASCENDING"), ("last_activity", "DESCENDING")))
    assert wanted_signature(SHAPES[1]) == ("COLLECTION_GROUP", (("tags", "CONTAINS"), ("at", "ASCENDING")))
    assert wanted_signature(SHAPES[2]) == ("COLLECTION", (("account_id", "ASCENDING"), ("vector", "VECTOR")))


@pytest.mark.parametrize("index", SHAPES, ids=["descending", "array-group", "vector"])
def test_an_admin_index_built_from_a_shape_has_that_shapes_signature(index):
    assert existing_signature(admin_index(index)) == wanted_signature(index)


def test_listed_indexes_are_kept_only_for_their_own_group():
    listed = [SimpleNamespace(name=f"projects/p/databases/d/collectionGroups/{g}/indexes/{n}")
              for g, n in (("test_sessions", "a"), ("test_sessions_old", "b"), ("test_parity_idx_knn", "c"))]
    assert [i.name[-1] for i in of_group(listed, "test_sessions")] == ["a"]


# --------------------------------------------------------------------------------------------------- raw view

class SyncRef:
    def __init__(self, store, doc_id):
        self.store, self.id = store, doc_id

    def set(self, data):
        self.store.writes.append(("set", self.id, dict(data)))
        self.store.docs[self.id] = dict(data)

    def delete(self):
        self.store.writes.append(("delete", self.id))
        self.store.docs.pop(self.id, None)


class SyncCollection:
    """A synchronous collection reference held in memory: what `RawDocs` reads and writes through."""

    def __init__(self, docs=None):
        self.docs, self.writes = dict(docs or {}), []

    def document(self, doc_id):
        return SyncRef(self, doc_id)

    def stream(self):
        return [SimpleNamespace(id=k, reference=SyncRef(self, k), to_dict=lambda v=v: dict(v)) for k, v in sorted(self.docs.items())]


def test_raw_docs_read_the_collection_and_write_documents_through():
    col = SyncCollection({"b1": {"status": "pending"}})
    raw = RawDocs(col)
    assert raw == {"b1": {"status": "pending"}}
    raw["b2"] = {"status": "failed"}
    del raw["b1"]
    assert raw.pop("nope", None) is None
    assert col.docs == {"b2": {"status": "failed"}}
    assert col.writes == [("set", "b2", {"status": "failed"}), ("delete", "b1")]


def test_a_raw_documents_top_level_field_change_rewrites_the_document():
    col = SyncCollection({"b1": {"status": "pending", "attempts": 1}})
    doc = RawDocs(col)["b1"]
    doc["routed_by"] = "overflow-v0"
    del doc["attempts"]
    assert col.docs == {"b1": {"status": "pending", "routed_by": "overflow-v0"}}
    with pytest.raises(NotImplementedError):
        doc.setdefault("x", 1)


def test_a_copy_of_the_raw_view_or_of_a_raw_document_is_a_plain_snapshot_and_writes_nothing():
    import copy
    col = SyncCollection({"u1": {"config": {"tier": "eco"}, "tags": ["a"]}})
    raw = RawDocs(col)
    for snapshot in (copy.deepcopy(raw), copy.copy(raw)):
        assert snapshot == {"u1": {"config": {"tier": "eco"}, "tags": ["a"]}}
        assert type(snapshot) is dict and type(snapshot["u1"]) is dict and type(snapshot["u1"]["config"]) is dict
        snapshot["u1"]["config"]["tier"] = "performance"
    for doc in (copy.deepcopy(raw["u1"]), copy.copy(raw["u1"])):
        assert type(doc) is dict and type(doc["tags"]) is list
        doc["tags"].append("b")
    assert col.writes == [] and col.docs == {"u1": {"config": {"tier": "eco"}, "tags": ["a"]}}


BEFORE = {"doc-a": {"rev": 1}, "doc-b": {"rev": 1}}
AFTER = {"doc-a": {"rev": 2}, "doc-c": {"rev": 1}, "doc-d": {"rev": 1}}     # doc-a changed, doc-b deleted, two added
LIVE_READS = {
    "iter": lambda d: [k for k in d],
    "read-inside-iteration": lambda d: [(k, d[k]["rev"]) for k in d],
    "len": len,
    "in": lambda d: ("doc-b" in d, "doc-c" in d),
    "getitem": lambda d: d["doc-a"],
    "get": lambda d: (d.get("doc-a"), d.get("doc-b"), d.get("doc-c")),
    "keys": lambda d: set(d.keys()),
    "values": lambda d: sorted(v["rev"] for v in d.values()),
    "items": lambda d: sorted((k, v["rev"]) for k, v in d.items()),
    "eq": lambda d: d == AFTER,
    "ne": lambda d: d != AFTER,
    "reflected-eq": lambda d: AFTER == d,
    "repr": repr,
    "dict()": lambda d: dict(d),
    "unpack": lambda d: {**d},
    "set": set,
    "sorted": sorted,
    "copy-method": lambda d: d.copy(),
    "deepcopy": lambda d: __import__("copy").deepcopy(d),
}


@pytest.mark.parametrize("read", LIVE_READS.values(), ids=LIVE_READS.keys())
def test_a_raw_view_kept_in_a_variable_reads_what_another_writer_stored_afterwards(read):
    """The fake's `.docs` is its live dict, so a kit may keep the view and assert on it after the adapter wrote."""
    assert read(dict(BEFORE)) != read(dict(AFTER))          # the read tells the two states apart
    col = SyncCollection(BEFORE)
    view = RawDocs(col)
    col.docs.clear()
    col.docs.update({k: dict(v) for k, v in AFTER.items()})     # another writer: the adapter, not the view
    assert read(view) == read(dict(AFTER))


def test_a_kept_raw_view_sees_its_collection_emptied_and_writes_through_on_the_current_documents():
    col = SyncCollection(BEFORE)
    view = RawDocs(col)
    col.docs.clear()
    assert view == {} and {} == view and not view and len(view) == 0
    col.docs["doc-c"] = {"rev": 1}
    del view["doc-c"]                                        # added by another writer after the view was taken
    with pytest.raises(KeyError):
        del view["doc-a"]                                    # deleted by another writer, as on the fake
    assert col.docs == {} and col.writes == [("delete", "doc-c")]


# --------------------------------------------------------------------------------------------------- the backend

class Sync:
    def __init__(self):
        self.purged = []

    def collection(self, path):
        return SimpleNamespace(path=path)

    def recursive_delete(self, ref):
        self.purged.append(ref.path)


class Async:
    def __init__(self):
        self.groups = []

    def collection(self, path):
        return SimpleNamespace(path=path, document=lambda doc_id: f"{path}/{doc_id}")

    def collection_group(self, name):
        self.groups.append(name)
        return name

    def transaction(self):
        return "txn"


def test_the_backend_maps_names_makes_indexes_ready_once_and_purges_before_first_use_and_after():
    ensured, sync, client = [], Sync(), Async()
    backend = RealKitBackend(client, sync, lambda group, wanted: ensured.append((group, wanted)), [SESSIONS_INDEX])
    db = backend(indexes=INDEXES_FILE, groups={"eval_sessions": "development_sessions"})
    assert db.collection("eval_sessions").document("u1:C1") == "test_sessions/u1:C1"
    assert db.collection("eval_sessions/u1/versions").path == "test_sessions/u1/versions"
    assert db.collection("eval_notes").path == "test_kits_eval_notes"
    assert db.collection_group("versions") == "versions"
    assert db.transaction() == "txn"
    assert ensured == [("test_sessions", [dict(SESSIONS_INDEX, collectionGroup="test_sessions")])]
    assert sync.purged == ["test_sessions", "test_kits_eval_notes"]
    backend.purge_touched()
    assert sync.purged[2:] == ["test_kits_eval_notes", "test_sessions"]


# --------------------------------------------------------------------------------------------------- nothing is silently lost

def test_a_nested_raw_value_is_frozen_equal_to_the_plain_value_and_copies_thaw():
    import copy
    col = SyncCollection({"u1": {"config": {"tier": "eco"}, "history": [{"text": "hi"}]}})
    doc = RawDocs(col)["u1"]
    assert doc == {"config": {"tier": "eco"}, "history": [{"text": "hi"}]}
    for edit in (lambda: doc["config"].__setitem__("tier", "x"), lambda: doc["history"].append({}),
                 lambda: doc["history"][0].update(text="y"), lambda: doc["config"].pop("tier")):
        with pytest.raises(TypeError, match="frozen"):
            edit()
    plain = copy.deepcopy(doc["history"])
    plain[0]["text"] = "changed"
    assert type(plain) is list and type(plain[0]) is dict
    doc["config"] = {"tier": "performance"}
    with pytest.raises(TypeError):
        doc["config"]["tier"] = "eco"
    assert col.docs["u1"]["config"] == {"tier": "performance"} and type(col.writes[-1][2]["config"]) is dict


class Client(Async):
    def document(self, path):
        return f"doc:{path}"

    def batch(self):
        return "batch"


def backend_and_db(groups=None):
    backend = RealKitBackend(Client(), Sync(), lambda *_: None, [SESSIONS_INDEX])
    return backend, backend(groups=groups or {"eval_sessions": "development_sessions"})


def test_a_public_attribute_set_on_the_database_or_a_collection_raises_except_yield_on_get():
    _, db = backend_and_db()
    col = db.collection("eval_sessions")
    col.yield_on_get = True
    for target in (col, db):
        with pytest.raises(AttributeError, match="h1_only"):
            target.fail = RuntimeError("down")


def test_document_paths_are_mapped_and_database_wide_calls_raise():
    _, db = backend_and_db()
    assert db.document("eval_sessions/u1:C1") == "doc:test_sessions/u1:C1"
    assert db.document("eval_notes", "n1") == "doc:test_kits_eval_notes/n1"
    with pytest.raises(NotImplementedError):
        db.collections()
    with pytest.raises(NotImplementedError):
        db.recursive_delete(db.collection("eval_sessions"))


def test_a_collection_group_is_mapped_when_grouped_or_already_used_and_left_alone_otherwise():
    backend, db = backend_and_db()
    assert db.collection_group("eval_sessions") == "test_sessions"
    assert db.collection_group("eval_notes") == "eval_notes"
    db.collection("eval_notes")
    assert db.collection_group("eval_notes") == "test_kits_eval_notes"
    assert backend.client.groups == ["test_sessions", "eval_notes", "test_kits_eval_notes"]


def fresh_backend():
    return RealKitBackend(Client(), Sync(), lambda *_: None, [SESSIONS_INDEX])


def test_an_index_set_the_real_database_cannot_honour_is_refused():
    for indexes in (None, INDEXES_FILE, str(INDEXES_FILE)):
        assert fresh_backend()(indexes=indexes)
    for indexes in ([], [SESSIONS_INDEX], "elsewhere.json"):
        with pytest.raises(ValueError, match="cannot be honoured"):
            fresh_backend()(indexes=indexes)


# --------------------------------------------------------------------------------------------------- the client guard

@pytest.mark.parametrize("name", ["Client", "AsyncClient"])
def test_the_client_guard_refuses_another_database_or_project_and_passes_the_test_one(monkeypatch, name):
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import firestore
    from google.cloud.firestore_v1 import async_client, client

    from tests.support.kit_backend import guard_clients

    cls = getattr(firestore, name)
    assert cls is {"Client": client.Client, "AsyncClient": async_client.AsyncClient}[name]
    guard_clients(monkeypatch, "kits-test", "p")
    for project, database in (("p", "other-test"), ("q", "kits-test")):
        with pytest.raises(pytest.fail.Exception, match="not on the test database"):
            cls(project=project, database=database, credentials=AnonymousCredentials())
    assert cls(project="p", database="kits-test", credentials=AnonymousCredentials())._database == "kits-test"


def test_a_fault_injected_on_a_collection_method_reaches_every_user_and_is_undone(monkeypatch):
    _, db = backend_and_db()
    held = db.collection("eval_sessions")             # what a store keeps from its constructor
    assert db.collection("eval_sessions") is held     # one wrapper per path, as the fake keeps one collection per name

    def down(_doc_id):
        raise RuntimeError("backend down")

    with monkeypatch.context() as m:
        m.setattr(db.collection("eval_sessions"), "document", down)
        with pytest.raises(RuntimeError, match="backend down"):
            held.document("u1:C1")
        m.setattr(db, "transaction", lambda: "failing txn")
        assert db.transaction() == "failing txn"
    assert held.document("u1:C1") == "test_sessions/u1:C1" and db.transaction() == "txn"
    for target, attr in ((held, "path"), (held, "fail"), (db, "groups")):   # a non-method or unknown name is still refused
        with pytest.raises(AttributeError, match="h1_only"):
            setattr(target, attr, None)


def test_a_second_database_in_one_test_is_refused():
    backend, _ = backend_and_db()
    with pytest.raises(ValueError, match="one database per test"):
        backend(groups={"eval_sessions": "development_sessions"})


def test_a_fault_injected_where_the_adapter_never_calls_fails_on_undo_and_at_the_end(monkeypatch):
    backend, db = backend_and_db()

    def down(_doc_id):
        raise RuntimeError("backend down")

    with pytest.raises(pytest.fail.Exception, match="never reached on the real backend"):
        with monkeypatch.context() as m:
            m.setattr(db.collection("eval_notes/d/sub"), "document", down)   # the fake routes doc_ref.collection here
            backend.client.collection("test_kits_eval_notes/d/sub").document("n1")   # the real doc ref's own subcollection
    with pytest.raises(pytest.fail.Exception, match="never reached on the real backend"):
        backend.purge_touched()


def test_a_replacement_that_is_called_and_then_restored_passes(monkeypatch):
    backend, db = backend_and_db()
    real_batch = db.batch
    calls = []

    def batch_whose_commit_is_counted():
        calls.append(1)
        return real_batch()

    monkeypatch.setattr(db, "batch", batch_whose_commit_is_counted)
    assert db.batch() == "batch" and calls == [1]
    monkeypatch.setattr(db, "batch", real_batch)          # the restore the skill kit makes inside its test
    assert db.batch() == "batch" and calls == [1]
    monkeypatch.undo()
    backend.purge_touched()
    assert db.batch() == "batch"


# --------------------------------------------------------------------------------------------------- vectors, private names

VECTOR_INDEX = {"collectionGroup": "development_task_search_index", "queryScope": "COLLECTION",
                "fields": [{"fieldPath": "user_id", "order": "ASCENDING"},
                           {"fieldPath": "content_vector", "vectorConfig": {"dimension": 768, "flat": {}}}]}


def test_vector_indexes_render_at_the_kits_dimension_and_differ_by_dimension():
    from tests.support.cloud_indexes import existing_key, wanted_key
    [kept] = render_indexes("development_task_search_index", [VECTOR_INDEX])
    [short] = render_indexes("development_task_search_index", [VECTOR_INDEX], vector_dimension=2)
    assert kept["fields"][1]["vectorConfig"]["dimension"] == 768 and VECTOR_INDEX["fields"][1]["vectorConfig"]["dimension"] == 768
    assert short["fields"] == [VECTOR_INDEX["fields"][0], {"fieldPath": "content_vector", "vectorConfig": {"dimension": 2, "flat": {}}}]
    assert wanted_signature(short) == wanted_signature(kept) and wanted_key(short) != wanted_key(kept)
    assert existing_key(admin_index(short)) == wanted_key(short)


def test_the_backend_renders_the_vector_indexes_at_the_dimension_the_kit_passes():
    ensured = []
    backend = RealKitBackend(Client(), Sync(), lambda group, wanted: ensured.append(wanted), [VECTOR_INDEX])
    backend(groups={"eval_tasks": "development_task_search_index"}, vector_dimension=2).collection("eval_tasks")
    assert [f.get("vectorConfig", {}).get("dimension") for f in ensured[0][0]["fields"]] == [None, 2]


def test_a_private_name_of_a_fake_set_on_a_wrapper_is_refused():
    _, db = backend_and_db()
    for target in (db, db.collection("eval_sessions")):
        with pytest.raises(AttributeError, match="h1_only"):
            target._check_index = lambda *a: None


# --------------------------------------------------------------------------------------------------- guards, several dimensions

def test_a_declared_guard_that_is_never_called_passes_and_one_that_is_called_fails(monkeypatch):
    from tests.support.kit_backend import never_called
    backend, db = backend_and_db()
    spied = []
    with monkeypatch.context() as m:
        m.setattr(db, "transaction", never_called(lambda: spied.append(1)))
    backend.purge_touched()                                   # not reached, and that is the point: no failure
    with monkeypatch.context() as m:
        m.setattr(db, "transaction", never_called(lambda: spied.append(1)))
        with pytest.raises(pytest.fail.Exception, match="declared it never_called"):
            db.transaction()
    assert spied == []


async def test_a_reached_never_called_fails_on_the_plain_evaldb_too_and_no_except_exception_swallows_it(monkeypatch):
    from tests.support.kit_backend import never_called
    db = EvalDb()
    ran = []

    def failing():
        ran.append(1)
        raise RuntimeError("backend down")

    monkeypatch.setattr(db, "transaction", never_called(failing))

    def adapter_that_swallows_errors():
        try:
            db.transaction()
        except Exception:
            return "swallowed"

    with pytest.raises(pytest.fail.Exception, match="failing was called, but the test declared it never_called"):
        adapter_that_swallows_errors()
    assert ran == []


def test_an_undeclared_replacement_still_has_to_be_reached(monkeypatch):
    backend, db = backend_and_db()
    with pytest.raises(pytest.fail.Exception, match="never reached"):
        with monkeypatch.context() as m:
            m.setattr(db, "transaction", lambda: None)
    with pytest.raises(pytest.fail.Exception, match="never reached"):
        backend.purge_touched()


def test_several_vector_dimensions_render_one_vector_index_each_and_the_rest_once():
    from tests.support.cloud_indexes import wanted_key
    plain = dict(VECTOR_INDEX, fields=[{"fieldPath": "user_id", "order": "ASCENDING"}, {"fieldPath": "at", "order": "DESCENDING"}])
    rendered = render_indexes("development_task_search_index", [VECTOR_INDEX, plain], vector_dimension={768, 3})
    assert [[f.get("vectorConfig", {}).get("dimension") for f in i["fields"]] for i in rendered] == \
        [[None, 3], [None, 768], [None, None]]
    assert len({wanted_key(i) for i in rendered}) == 3
    assert render_indexes("development_task_search_index", [VECTOR_INDEX], vector_dimension=2) == \
        render_indexes("development_task_search_index", [VECTOR_INDEX], vector_dimension={2})


# --------------------------------------------------------------------------------------------------- coaching subcollections

COACHING_VALUES_INDEX = {"collectionGroup": "coaching_values", "queryScope": "COLLECTION",
                         "fields": [{"fieldPath": "attribute", "order": "ASCENDING"},
                                    {"fieldPath": "on", "order": "DESCENDING"}, {"fieldPath": "at", "order": "DESCENDING"}]}


def test_a_coaching_subcollection_group_renders_its_composites_under_its_own_name():
    from tests.support.cloud_indexes import SUBCOLLECTION_GROUPS, render_subcollection_indexes

    assert render_subcollection_indexes("coaching_values", INDEXES_FILE) == [COACHING_VALUES_INDEX]
    raw = [COACHING_VALUES_INDEX, {"collectionGroup": "coaching_values", "fieldPath": "fields.text", "indexes": []},
           SESSIONS_INDEX, {"collectionGroup": "versions", "fields": [{"fieldPath": "a"}, {"fieldPath": "b"}]}]
    assert render_subcollection_indexes("coaching_values", raw) == [COACHING_VALUES_INDEX]   # overrides dropped
    assert render_subcollection_indexes("coaching_evidence", raw) == []
    assert render_subcollection_indexes("versions", raw) == []                                # not a coaching group
    assert render_subcollection_indexes("development_sessions", raw) == []
    assert render_indexes("coaching_values", raw) == []                                       # never renamed
    assert "coaching_client_days" not in SUBCOLLECTION_GROUPS and "coaching_values" in SUBCOLLECTION_GROUPS


def test_the_backend_makes_a_coaching_subcollections_composites_ready_once_and_purges_only_the_parent():
    ensured, sync = [], Sync()
    backend = RealKitBackend(Client(), sync, lambda group, wanted: ensured.append((group, wanted)),
                             [SESSIONS_INDEX, COACHING_VALUES_INDEX])
    db = backend(indexes=INDEXES_FILE, groups={"eval_projects": "development_projects"})
    assert db.collection("eval_projects/u1:s/coaching_values").path == "test_projects/u1:s/coaching_values"
    db.collection("eval_projects/u2:t/coaching_values")
    assert db.document("eval_projects/u1:s/coaching_current/toy:skill_label/keys/k") == \
        "doc:test_projects/u1:s/coaching_current/toy:skill_label/keys/k"
    db.collection("eval_projects/u1:s/versions")
    assert ensured == [("coaching_values", [COACHING_VALUES_INDEX])]
    assert sync.purged == ["test_projects"]
