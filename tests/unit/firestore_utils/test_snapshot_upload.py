import importlib.util
import os

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))  # tests/unit/firestore_utils -> repo root
_MODPATH = os.path.join(_ROOT, "firestore_utils", "snapshot_upload.py")
_spec = importlib.util.spec_from_file_location("snapshot_upload", _MODPATH)
up = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(up)


def _write(base, rel, text):
    path = os.path.join(base, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def test_parse_file_token(tmp_path, monkeypatch):
    monkeypatch.setattr(up, "_SNAPSHOT_DIR", str(tmp_path))
    text = up.serializer.token_to_file(
        {"token_id": "X", "category": "c", "class": "C", "content": "body\ntext", "metadata": {}}
    )
    path = _write(str(tmp_path), "tokens/system/X.groovy", text)
    kind, doc_id, doc = up.parse_file(path)
    assert kind == "tokens_system"
    assert doc_id == "X"
    assert doc["content"] == "body\ntext"


def test_parse_file_blueprint_and_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(up, "_SNAPSHOT_DIR", str(tmp_path))
    bp = _write(str(tmp_path), "blueprints/B.yaml", up.serializer.doc_to_yaml({"blueprint_id": "B", "outer_class": "a", "class_order": ["X"]}))
    pr = _write(str(tmp_path), "profiles/P.yaml", up.serializer.doc_to_yaml({"blueprint_id": "B", "tokens": {"T": {"order": 1}}}))
    bp_kind, bp_id, bp_doc = up.parse_file(bp)
    assert (bp_kind, bp_id, bp_doc["class_order"]) == ("blueprints", "B", ["X"])
    pr_kind, pr_id, pr_doc = up.parse_file(pr)
    assert (pr_kind, pr_id, pr_doc["tokens"]) == ("profiles", "P", {"T": {"order": 1}})


def test_parse_file_token_user_path(tmp_path, monkeypatch):
    monkeypatch.setattr(up, "_SNAPSHOT_DIR", str(tmp_path))
    text = up.serializer.token_to_file({"token_id": "VOICE", "category": "voice", "class": "C", "content": "x", "metadata": {}})
    path = _write(str(tmp_path), "tokens/user/VOICE.groovy", text)
    kind, doc_id, _doc = up.parse_file(path)
    assert (kind, doc_id) == ("tokens_user", "VOICE")


def test_parse_file_rejects_unknown_path(tmp_path, monkeypatch):
    monkeypatch.setattr(up, "_SNAPSHOT_DIR", str(tmp_path))
    bad = _write(str(tmp_path), "random/thing.txt", "x")
    with pytest.raises(ValueError):
        up.parse_file(bad)


def test_diff_doc_reports_changed_new_kept():
    current = {"content": "old", "created_at": "2026-01-01"}
    new = {"content": "new", "category": "c"}
    lines = up.diff_doc(current, new)
    assert any(l.startswith("  M content") for l in lines)
    assert any(l.startswith("  + category") for l in lines)
    assert any("created_at" in l and "merge keeps" in l for l in lines)


def test_confirm_aborts_non_interactive(monkeypatch):
    def _raise(_):
        raise EOFError
    monkeypatch.setattr("builtins.input", _raise)
    assert up._confirm("X") is False


def test_confirm_requires_exact_id(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "X")
    assert up._confirm("X") is True
    monkeypatch.setattr("builtins.input", lambda _: "wrong")
    assert up._confirm("X") is False


class _FakeRef:
    def __init__(self, store, key):
        self._store, self._key = store, key

    def set(self, doc, merge=False):
        if merge:
            _deep_merge(self._store.setdefault(self._key, {}), doc)
        else:
            self._store[self._key] = dict(doc)

    def update(self, fields):
        self._store[self._key].update(fields)


def _deep_merge(target, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(target.get(k), dict):
            _deep_merge(target[k], v)
        else:
            target[k] = v


class _FakeBatch:
    def __init__(self):
        self._ops = []

    def set(self, ref, doc, merge=False):
        self._ops.append(lambda: ref.set(doc, merge=merge))

    def update(self, ref, fields):
        self._ops.append(lambda: ref.update(fields))

    def commit(self):
        for op in self._ops:
            op()


class _FakeDb:
    def __init__(self, store):
        self.store = store

    def collection(self, name):
        db = self

        class _Col:
            def document(self, doc_id):
                return _FakeRef(db.store, (name, doc_id))

        return _Col()

    def batch(self):
        return _FakeBatch()


def test_apply_profile_drops_removed_token_and_keeps_firestore_only_fields():
    store = {("profiles", "P"): {
        "tokens": {"A": {"order": 1}, "GONE": {"order": 2}},
        "updated_at": "ts", "uploaded_by": "local_script", "metadata": {"k": 1, "old": 2},
    }}
    new = {"tokens": {"A": {"order": 5}}, "metadata": {"k": 1}}
    up.apply_doc(_FakeDb(store), "profiles", "P", "profiles", new, exists=True)
    doc = store[("profiles", "P")]
    assert doc["tokens"] == {"A": {"order": 5}}
    assert doc["metadata"] == {"k": 1}
    assert doc["updated_at"] == "ts" and doc["uploaded_by"] == "local_script"


def test_apply_token_replaces_metadata_whole_and_blueprint_still_merges():
    store = {("t", "X"): {"content": "c", "metadata": {"a": 1, "b": 2}, "updated_at": "ts"},
             ("bp", "B"): {"class_order": ["Z"], "updated_at": "ts"}}
    db = _FakeDb(store)
    up.apply_doc(db, "t", "X", "tokens_system", {"content": "n", "metadata": {"a": 1}}, exists=True)
    up.apply_doc(db, "bp", "B", "blueprints", {"class_order": ["Y"]}, exists=True)
    assert store[("t", "X")] == {"content": "n", "metadata": {"a": 1}, "updated_at": "ts"}
    assert store[("bp", "B")] == {"class_order": ["Y"], "updated_at": "ts"}


def test_apply_new_doc_is_plain_set():
    store = {}
    up.apply_doc(_FakeDb(store), "profiles", "P", "profiles", {"tokens": {"A": {}}}, exists=False)
    assert store[("profiles", "P")] == {"tokens": {"A": {}}}


def test_diff_lists_removed_keys_of_replaced_map():
    current = {"tokens": {"A": {"order": 1}, "POLICY_SYSTEM_PROVENANCE": {"order": 2}}}
    new = {"tokens": {"A": {"order": 1}}}
    lines = up.diff_doc(current, new, "profiles")
    assert "  - tokens.POLICY_SYSTEM_PROVENANCE (removed)" in lines
    assert not any("(removed)" in l for l in up.diff_doc(current, new, "blueprints"))
