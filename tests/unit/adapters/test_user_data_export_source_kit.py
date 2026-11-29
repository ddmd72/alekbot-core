"""Store kit: `FirestoreUserDataExportSource` against its port docstring on the evaluating Firestore fake. Tenancy per
selector (account, user, owner id), vectors as lists of floats, subcollections folded in, a transcript's parts of its own
write token only, `card_vector` left off a drive record."""
import pytest
from google.cloud.firestore_v1.vector import Vector

from src.adapters.firestore_user_data_export_source import FirestoreUserDataExportSource
from src.config.environment import EnvironmentConfig
from src.domain.user_data_export import ExportArea, ExportScope

ENV = EnvironmentConfig()
SCOPE = ExportScope("usr-1", "acc-1")


@pytest.fixture
def db(kit_db):
    return kit_db()


@pytest.fixture
def source(db):
    return FirestoreUserDataExportSource(db, ENV)


def put(db, collection, doc_id, data):
    db.collection(collection).docs[doc_id] = data


async def read(source, area, scope=SCOPE):
    return {d.doc_id: d.data async for d in source.documents(area, scope)}


async def test_account_keyed_areas_read_the_scopes_account_only(db, source):
    put(db, ENV.domain_facts_collection, "f1", {"account_id": "acc-1", "text": "Alex lives on Oak Street"})
    put(db, ENV.domain_facts_collection, "f2", {"account_id": "acc-2", "text": "Clara's passport is valid until 2026-12-09"})
    put(db, ENV.confirmed_people_collection, "acc-1", {"people": ["Maria Doe"]})
    put(db, ENV.confirmed_people_collection, "acc-2", {"people": ["Other"]})

    assert list(await read(source, ExportArea.FACTS)) == ["f1"]
    assert await read(source, ExportArea.CONFIRMED_PEOPLE) == {"acc-1": {"people": ["Maria Doe"]}}


async def test_user_keyed_areas_read_the_scopes_user_only_and_sessions_go_by_owner(db, source):
    put(db, ENV.sessions_collection, "usr-1:c", {"owner_id": "usr-1"})
    put(db, ENV.sessions_collection, "usr-2:c", {"owner_id": "usr-2"})
    put(db, ENV.orchestrator_notes_collection, "n1", {"user_id": "usr-1"})
    put(db, ENV.orchestrator_notes_collection, "n2", {"user_id": "usr-2"})
    put(db, ENV.task_config_collection, "usr-2", {"list_id": "L"})

    assert list(await read(source, ExportArea.SESSIONS)) == ["usr-1:c"]
    assert list(await read(source, ExportArea.REMINDERS)) == ["n1"]
    assert await read(source, ExportArea.TASK_CONFIG) == {}


async def test_a_vector_comes_back_as_a_list_of_floats_and_a_drive_record_without_its_card_vector(db, source):
    put(db, ENV.domain_email_facts_collection, "usr-1_e1", {"user_id": "usr-1", "card_vector": Vector([0.1, 2.0])})
    put(db, ENV.drive_index_records_collection, "c:r1", {"user_id": "usr-1", "card_vector": Vector([1.0]), "name": "x"})

    assert (await read(source, ExportArea.EMAIL_FACTS))["usr-1_e1"]["card_vector"] == [0.1, 2.0]
    assert await read(source, ExportArea.DRIVE_INDEX_RECORDS) == {"c:r1": {"user_id": "usr-1", "name": "x"}}


async def test_subcollections_are_folded_in_under_their_own_key(db, source):
    put(db, ENV.skills_collection, "usr-1:greet", {"user_id": "usr-1", "current": 1})
    put(db, f"{ENV.skills_collection}/usr-1:greet/versions", "v1", {"description": "first"})
    put(db, f"{ENV.skills_collection}/usr-1:greet/files", "sha", {"content": "# greet"})
    put(db, ENV.drive_notes_collection, "usr-1:n", {"user_id": "usr-1"})
    put(db, ENV.skill_drafts_collection, "usr-1:cd", {"user_id": "usr-1"})
    put(db, f"{ENV.skill_drafts_collection}/usr-1:cd/draft_files", "sha", {"content": "draft"})

    skill = (await read(source, ExportArea.SKILLS))["usr-1:greet"]
    assert skill["versions"] == {"v1": {"description": "first"}} and skill["files"] == {"sha": {"content": "# greet"}}
    assert (await read(source, ExportArea.DRIVE_NOTES))["usr-1:n"]["versions"] == {}
    assert (await read(source, ExportArea.SKILL_DRAFTS))["usr-1:cd"]["draft_files"] == {"sha": {"content": "draft"}}


async def test_a_transcript_is_whole_from_the_parts_of_its_own_write_and_a_missing_part_is_refused(db, source):
    parts = f"{ENV.drive_transcripts_collection}/usr-1:k/{ENV.drive_transcript_parts_subcollection}"
    put(db, ENV.drive_transcripts_collection, "usr-1:k", {"user_id": "usr-1", "parts": 2, "token": "t", "summary": "s"})
    put(db, parts, "t-1", {"index": 1, "token": "t", "segments": [{"text": "b"}]})
    put(db, parts, "t-0", {"index": 0, "token": "t", "segments": [{"text": "a"}]})
    put(db, parts, "x-0", {"index": 0, "token": "other", "segments": [{"text": "leftover"}]})

    assert await read(source, ExportArea.DRIVE_TRANSCRIPTS) == {
        "usr-1:k": {"user_id": "usr-1", "summary": "s", "segments": [{"text": "a"}, {"text": "b"}]}}

    db.collection(parts).docs.pop("t-1")
    with pytest.raises(RuntimeError):
        await read(source, ExportArea.DRIVE_TRANSCRIPTS)


async def test_an_inline_transcript_keeps_its_segments_and_loses_the_write_token(db, source):
    put(db, ENV.drive_transcripts_collection, "usr-1:k", {"user_id": "usr-1", "token": "t", "parts": 0,
                                                         "segments": [{"text": "a"}]})
    assert await read(source, ExportArea.DRIVE_TRANSCRIPTS) == {"usr-1:k": {"user_id": "usr-1", "segments": [{"text": "a"}]}}
