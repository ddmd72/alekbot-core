"""`project_slug` on the reminder store (PROJECT_CHANNELS_RFC §5.8): written on create only when set, read back by every
reader, absent reads as None, and never changed by an update. The real adapter on the evaluating Firestore fake."""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

import src.adapters.firestore_agent_note_adapter as note_module
from src.adapters.firestore_agent_note_adapter import FirestoreAgentNoteAdapter
from src.domain.agent_note import NoteCreate, NoteUpdate
from src.domain.task_complexity import TaskComplexity
from tests.support.clock_instants import UTC_MIDNIGHT, pin_datetime

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
NOTES = "eval_orchestrator_notes"
T0 = UTC_MIDNIGHT.utc + timedelta(hours=8)
DUE = T0 + timedelta(days=1)


@pytest.fixture
def store(monkeypatch, kit_db):
    pin_datetime(monkeypatch, note_module, T0)
    db = kit_db(indexes=INDEXES_FILE, groups={NOTES: "development_orchestrator_notes"})
    return SimpleNamespace(port=FirestoreAgentNoteAdapter(db, SimpleNamespace(orchestrator_notes_collection=NOTES)),
                           docs=db.collection(NOTES).docs)


async def _create(store, **extra):
    return await store.port.create_note(NoteCreate(
        user_id="u1", text="Topic alpha", instruction="Check the venue.", due=DUE, **extra))


async def test_a_project_reminder_is_stored_returned_and_read_back(store):
    note = await _create(store, project_slug="demo-project")

    assert note.project_slug == "demo-project"
    assert store.docs[note.note_id]["project_slug"] == "demo-project"
    assert (await store.port.get_note("u1", note.note_id)).project_slug == "demo-project"
    [listed] = await store.port.list_active_notes("u1", as_of=T0)
    assert listed.project_slug == "demo-project"


async def test_an_ordinary_reminder_writes_no_key_and_reads_none(store):
    note = await _create(store)

    assert "project_slug" not in store.docs[note.note_id]
    assert note.project_slug is None
    assert (await store.port.get_note("u1", note.note_id)).project_slug is None


async def test_an_update_never_changes_the_project(store):
    note = await _create(store, project_slug="demo-project")

    updated = await store.port.update_note(NoteUpdate(
        note_id=note.note_id, user_id="u1", text="Topic beta", instruction="Check again.", due=DUE + timedelta(days=1),
        recurrence="FREQ=DAILY", complexity=TaskComplexity.SMALL_TALK, workspace_file="projects/demo-project/state.md"))
    cleared = await store.port.update_note(NoteUpdate(
        note_id=note.note_id, user_id="u1", clear_recurrence=True, clear_workspace_file=True))

    assert updated.project_slug == cleared.project_slug == "demo-project"
    assert store.docs[note.note_id]["project_slug"] == "demo-project"
    assert store.docs[note.note_id]["text"] == "Topic beta"
