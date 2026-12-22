"""The scheduler script carries every job the handler's recovery paths rely on, and config/firestore.indexes.json is the
live (env-prefixed) database's index configuration."""
import json
import re
from pathlib import Path

import pytest

from src.domain.coaching.names import (CLIENT_DAYS_COLLECTION, CURRENT_COLLECTION, PROGRAMME_COLLECTION,
                                       RECORD_COLLECTIONS)

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts" / "infrastructure" / "cloudbuild_scheduler_jobs.sh"
_INDEXES = _ROOT / "config" / "firestore.indexes.json"


def _job_blocks(job_name):
    """The `update` and the `create` branch of one job's describe && update || create statement."""
    script = _SCRIPT.read_text()
    start = script.index(f"gcloud scheduler jobs describe {job_name} ")
    end = script.find("\ngcloud scheduler jobs describe", start + 1)
    block = script[start:end if end != -1 else None]
    update, create = block.split("|| gcloud scheduler jobs create")
    return update, create


@pytest.mark.parametrize("job, task_type, schedule", [
    ("alek-bot-dev-email-indexing-watchdog", "email_indexing_watchdog", "27 */2 * * *"),
    ("alek-bot-dev-owner-inbox-tick", "owner_inbox_tick", "1-59/5 * * * *"),
])
def test_recovery_job_is_defined_with_its_task_type_schedule_and_oidc(job, task_type, schedule):
    for branch in _job_blocks(job):
        assert f"--schedule=\"{schedule}\"" in branch
        assert f"--message-body='{{\"task_type\":\"{task_type}\"}}'" in branch
        assert '--uri="$SERVICE_URL/worker"' in branch
        assert '--oidc-service-account-email="$SA"' in branch
        assert '--oidc-token-audience="$SERVICE_URL/worker"' in branch
        assert "--http-method=POST" in branch


def test_the_retired_companion_sweep_job_is_not_in_the_script():
    """PROJECT_CHANNELS_RFC §8: the script updates or creates every job it names on each deploy, so naming the retired
    sweep would bring back a live job the owner deleted; its task type stays a registered no-op (`RETIRED`)."""
    script = _SCRIPT.read_text()
    assert "sweep-companion-consolidation" not in script
    assert "sweep_companion_consolidation" not in script


def test_no_scheduler_job_is_created_twice():
    script = _SCRIPT.read_text()
    bodies = re.findall(r"jobs create http (\S+)", script)
    assert len(bodies) == len(set(bodies))


def _entries():
    return json.loads(_INDEXES.read_text())


# The coaching kernel's subcollections of the prefixed project record (COACHING_PLATFORM_RFC §5.2.2, §5.2.5). Firestore
# names a collection group by the collection's own id, whatever its parent, so their entries carry the bare name while
# their data lives under `development_projects`. Only these names, never the per-client top-level collection, and only
# COLLECTION scope: a collection-group index on a bare name would serve a query across every parent.
SUBCOLLECTION_GROUPS = frozenset(RECORD_COLLECTIONS.values()) | {PROGRAMME_COLLECTION, CURRENT_COLLECTION}


def test_every_collection_group_carries_the_env_prefix():
    stray = sorted({e["collectionGroup"] for e in _entries() if not e["collectionGroup"].startswith("development_")
                    and e["collectionGroup"] not in SUBCOLLECTION_GROUPS})
    assert not stray, f"collection groups without the development_ prefix: {stray}"
    assert CLIENT_DAYS_COLLECTION not in SUBCOLLECTION_GROUPS
    scopes = {e.get("queryScope", "COLLECTION") for e in _entries()
              if e["collectionGroup"] in SUBCOLLECTION_GROUPS and "fields" in e}
    assert scopes <= {"COLLECTION"}, f"a subcollection group indexed beyond its parent: {scopes}"


def _fields(collection):
    return [[(f["fieldPath"], f.get("order") or f.get("arrayConfig") or "vector") for f in e["fields"]]
            for e in _entries() if e["collectionGroup"] == collection and "fields" in e]


def test_task_search_vector_indexes_are_declared():
    declared = _fields("development_task_search_index")
    for vector in ("content_vector", "context_vector"):
        assert [("user_id", "ASCENDING"), (vector, "vector")] in declared
        assert [("user_id", "ASCENDING"), ("status", "ASCENDING"), (vector, "vector")] in declared


def test_email_vector_indexes_use_the_live_field_order():
    declared = _fields("development_domain_email_facts_v1")
    vectors = [d for d in declared if d[-1][1] == "vector"]
    card = [d for d in vectors if d[-1][0] == "card_vector"]
    v1 = [d for d in vectors if d[-1][0] != "card_vector"]
    # email index v2 (slice 10): the eight v1 vector indexes are gone; the owner deletes the live ones.
    assert v1 == []
    # email index v2 (slice 6): the card vector index takes v1's live shape on its own state field.
    assert card == [[("card_state", "ASCENDING"), ("user_id", "ASCENDING"), ("card_vector", "vector")]]
    card_entry = next(e for e in _entries() if e["collectionGroup"] == "development_domain_email_facts_v1"
                      and "fields" in e and e["fields"][-1]["fieldPath"] == "card_vector")
    assert card_entry["fields"][-1]["vectorConfig"] == {"dimension": 768, "flat": {}}


def test_a_vector_entry_declares_dimension_768_flat():
    for e in _entries():
        for f in e.get("fields", []):
            if "vectorConfig" in f:
                assert f["vectorConfig"] == {"dimension": 768, "flat": {}}, e["collectionGroup"]


def test_the_unused_legacy_facts_collection_has_no_entries():
    assert not [e for e in _entries() if e["collectionGroup"] == "development_facts"]


def test_the_coaching_store_has_its_one_composite_and_its_text_exemptions():
    """COACHING_PLATFORM_RFC §5.2.5: one composite, `coaching_values` (attribute asc, on desc, at desc), and the large
    text fields (`answer_text`, `asked_text`, `note`, `text`, `outline`, `fields.text`) exempt where they are stored."""
    bare = [e for e in _entries() if e["collectionGroup"] in SUBCOLLECTION_GROUPS]
    assert [(e["collectionGroup"], [(f["fieldPath"], f["order"]) for f in e["fields"]]) for e in bare
            if "fields" in e] == [("coaching_values", [("attribute", "ASCENDING"), ("on", "DESCENDING"),
                                                      ("at", "DESCENDING")])]
    assert {(e["collectionGroup"], e["fieldPath"]) for e in bare if "fields" not in e and e.get("indexes") == []} == {
        ("coaching_values", "fields.text"), ("coaching_evidence", "answer_text"), ("coaching_evidence", "asked_text"),
        ("coaching_evidence", "note"), ("coaching_evidence", "fields.text"), ("coaching_notes", "text"),
        ("coaching_plans", "outline"), ("coaching_plans", "text"), ("coaching_code_findings", "text")}


def test_the_coaching_day_job_posts_the_tick_hourly_at_22_on_a_minute_of_its_own():
    """COACHING_PLATFORM_RFC §5.4.1 (P13): the engine's one job, in the slot the deleted learning clock left."""
    from tests.support.worker_triggers import scheduler_jobs
    jobs = scheduler_jobs(_SCRIPT)
    job = jobs["alek-bot-dev-coaching-day"]
    for branch in (job.update, job.create):
        assert branch["schedule"] == "22 * * * *" and branch["attempt-deadline"] == "180s"
        assert json.loads(branch["message-body"]) == {"task_type": "coaching_day_tick"}
        assert branch["uri"] == "$SERVICE_URL/worker" and branch["http-method"] == "POST"
        assert branch["oidc-service-account-email"] == "$SA"
        assert branch["oidc-token-audience"] == "$SERVICE_URL/worker"
    assert job.update["update-headers"] == job.create["headers"] == "Content-Type=application/json"
    hourly = [name for name, other in jobs.items() if other.update["schedule"].split()[0] == "22"]
    assert hourly == ["alek-bot-dev-coaching-day"]
