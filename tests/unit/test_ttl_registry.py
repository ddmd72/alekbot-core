"""P22 TTL registry: every writer of `expires_at` / `purge_after` under src/ is in config/ttl_registry.json, both ways,
the facts rows say "janitor, no TTL", and the runbook block of the deployment README is the one generated from the registry."""
from pathlib import Path

import pytest

from scripts import generate_ttl_runbook as gen
from src.config.environment import EnvironmentConfig
from tests.support import ttl_registry as reg

ENTRIES = reg.load()
ROOT = reg.REPO_ROOT
FORBIDDEN_POLICY = ("domain_facts", "fact_lifecycle_", "memory_write_leases", "fact_review_state")


def test_every_writer_is_registered_and_every_registered_writer_exists():
    found, listed = reg.scan_tree(), reg.registered(ENTRIES)
    assert sorted(found - listed) == [], "a writer of the field is not in config/ttl_registry.json"
    assert sorted(listed - found) == [], "a registry writer no longer writes the field (or the file is gone)"


def test_every_entry_has_a_known_deleter_and_what_a_reader_needs():
    ids = [e["id"] for e in ENTRIES]
    assert len(ids) == len(set(ids))
    for e in ENTRIES:
        assert e["field"] in reg.FIELDS and e["deleted_by"] in reg.DELETED_BY, e["id"]
        assert e["writers"] and all((ROOT / w).is_file() for w in e["writers"]), e["id"]
        if e["deleted_by"] == "ttl-policy":
            assert e["collection"] and e.get("what_expires"), e["id"]
        else:
            assert len(e.get("note", "").split()) >= 3, f"{e['id']}: a row without a policy says why"
        if e["deleted_by"] in ("provider", "not-stored"):
            assert e["collection"] is None, e["id"]


def test_the_facts_rows_say_janitor_and_no_ttl():
    facts = [e for e in ENTRIES if (e["collection"] or "").startswith("domain_facts")]
    assert [e["deleted_by"] for e in facts] == ["janitor"]
    assert "no TTL" in facts[0]["note"]


def test_no_ttl_policy_row_is_on_a_collection_whose_field_is_a_decision():
    bad = [e["id"] for e in ENTRIES if e["deleted_by"] == "ttl-policy" and any(m in (e["collection"] or "") for m in FORBIDDEN_POLICY)]
    assert bad == []


def test_a_collection_field_pair_has_one_row():
    pairs = [(e["collection"], e["field"]) for e in ENTRIES if e["collection"]]
    assert len(pairs) == len(set(pairs))


def test_the_committed_runbook_block_is_the_generated_one():
    text = (ROOT / "docs" / "07_deployment" / "README.md").read_text(encoding="utf-8")
    assert gen.apply(text, gen.render_block(ENTRIES), gen.render_unverified(ENTRIES)) == text, "run python -m scripts.generate_ttl_runbook"


def test_the_generated_block_holds_exactly_the_policy_and_unverified_rows():
    block = gen.render_block(ENTRIES) + gen.render_unverified(ENTRIES)
    listed = {e["collection"] for e in ENTRIES if e["collection"] and e["deleted_by"] in ("ttl-policy", "unverified")}
    every = {e["collection"] for e in ENTRIES if e["collection"]}
    for collection in every:
        assert (f"`<prefix>{collection}`" in block or f"`{collection}`" in block) == (collection in listed), collection
    assert listed


def test_every_ephemeral_store_collection_is_a_registry_collection_and_back():
    prefix = EnvironmentConfig().firestore_collection_prefix
    config = EnvironmentConfig()
    constructed = {getattr(config, prop).removeprefix(prefix) for prop in reg.ephemeral_store_collections()}
    writer = "src/adapters/firestore_ephemeral_store.py"
    registered = {e["collection"] for e in ENTRIES if writer in e["writers"] and e["collection"]}
    assert constructed == registered


@pytest.mark.parametrize("call", [
    'FirestoreEphemeralStore(db, "voice_tickets")',
    "FirestoreEphemeralStore(db, name)",
    "FirestoreEphemeralStore(db)",
    "FirestoreEphemeralStore(db, collection=other.voice_tickets_collection)",
])
def test_an_ephemeral_store_collection_that_is_not_an_env_config_property_fails(call):
    with pytest.raises(ValueError):
        reg.ephemeral_collections_in_source(call)


def test_an_env_config_property_argument_is_read_positionally_or_by_keyword():
    source = "A(db, env_config.a_collection)\nFirestoreEphemeralStore(db, env_config.x_collection)\nFirestoreEphemeralStore(db, collection=env_config.y_collection)\n"
    assert reg.ephemeral_collections_in_source(source) == {"x_collection", "y_collection"}


def test_draft_files_is_an_unprefixed_subcollection_group():
    entry = next(e for e in ENTRIES if e["id"] == "draft_files")
    assert entry["prefixed"] is False
    source = (ROOT / "src" / "adapters" / "firestore_skill_repository.py").read_text(encoding="utf-8")
    assert '_DRAFT_FILES = "draft_files"' in source and "draft_ref.collection(_DRAFT_FILES)" in source
    block = gen.render_block(ENTRIES)
    assert "| `<prefix>skill_drafts` and `draft_files` |" in block
    assert "<prefix>draft_files" not in block


def test_the_runbook_keeps_its_original_words():
    block = gen.render_block(ENTRIES)
    # Reviewer edits: `memory_inbox` is the eighth `purge_after` policy (MCP_MEMORY_SUBMISSIONS_RFC §6.3),
    # `invite_codes_v2` the ninth (decisions/team_invite_lifecycle.md), `project_inbox` the tenth (PROJECT_INBOX_RFC §4.3
    # "Retention"), `owner_inbox_deliveries` the eleventh (VOICE_NOTES_RFC §15, the delivery ledger: 30 days after the
    # item is final). The count stays spelled out, as in the original hand-written sentence.
    assert "Eleven collections expire on a different field, **`purge_after`**, which exists only in storage:" in block
    assert "unsaved skill drafts (30 days) and their staged file contents |" in block


# --- the scanner, on invented sources ----------------------------------------------------------------------------------

@pytest.mark.parametrize("source,fields", [
    ('d = {"expires_at": 1}', {"expires_at"}),
    ('C = "purge_after"\nd = {C: 1}', {"purge_after"}),
    ('x["expires_at"] = 1', {"expires_at"}),
    ('Model(expires_at=1, other=2)', {"expires_at"}),
    ('class M:\n    expires_at: int = 0', {"expires_at"}),
    ('obj.purge_after = 3', {"purge_after"}),
    ('v = data.get("expires_at")\nif v < now: pass', set()),
    ('doc = {"other": data["expires_at"]}', set()),
])
def test_the_scanner_tells_a_writer_from_a_reader(source, fields):
    assert reg.writers_in_source(source) == fields


def test_the_generator_check_names_drift(tmp_path, monkeypatch):
    readme = tmp_path / "README.md"
    readme.write_text(f"head\n{gen.BEGIN}\nstale\n{gen.END}\n{gen.BEGIN_U}\nold\n{gen.END_U}\ntail\n")
    monkeypatch.setattr(gen, "README", readme)
    assert gen.main(["--check"]) == 1
    assert gen.main([]) == 0
    assert gen.main(["--check"]) == 0
    assert readme.read_text().startswith("head\n") and readme.read_text().endswith("tail\n")
