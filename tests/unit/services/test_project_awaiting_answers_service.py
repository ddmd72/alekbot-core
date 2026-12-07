"""The awaiting-answers list's service over the in-memory store and a fake note port: record (refusals, check reminder, caps) and the
fold's settle (idempotent close, close_rest, reminder deletion)."""
from datetime import datetime, timezone
from typing import Optional

import pytest

from src.domain.agent_note import AgentNote, NoteCreate
from src.domain.project_awaiting_answers import AskOutcome, AskVerdict, MAX_OPEN_ENTRIES
from src.services.project_awaiting_answers_service import ProjectAwaitingAnswersService
from tests.support.fake_project_awaiting_answers import FakeProjectAwaitingAnswers

USER, SLUG, ZONE = "usr-1", "garden-shed", "Europe/Lisbon"
NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
ASK = {"asked": "owner", "question": "Which roofing felt to order for the shed roof: bitumen or rubber",
       "why": "order it this week so the roof is fixed before the rain"}


class FakeNotes:
    """The two note-port calls the service makes, with the failures it must survive."""

    def __init__(self) -> None:
        self.created: dict = {}
        self.deleted: list = []
        self.create_error: Optional[Exception] = None
        self.delete_error: Optional[Exception] = None

    async def create_note(self, data: NoteCreate) -> AgentNote:
        if self.create_error:
            raise self.create_error
        note_id = f"n{len(self.created) + len(self.deleted) + 1}"
        self.created[note_id] = data
        return AgentNote(note_id=note_id, user_id=data.user_id, text=data.text, instruction=data.instruction,
                         due=data.due, created_at=NOW)

    async def delete_note(self, note_id: str, user_id: str) -> bool:
        if self.delete_error:
            raise self.delete_error
        self.deleted.append(note_id)
        return self.created.pop(note_id, None) is not None


@pytest.fixture
def world():
    store, notes = FakeProjectAwaitingAnswers(), FakeNotes()
    return store, notes, ProjectAwaitingAnswersService(store=store, notes=notes, clock=lambda: NOW)  # type: ignore[arg-type]


async def test_a_record_without_a_check_stores_one_entry_and_sets_no_note(world):
    store, notes, svc = world
    line = await svc.record(USER, SLUG, ASK, ZONE)
    assert line.startswith("Tool note: recorded as A1") and notes.created == {}
    assert [e.entry_id for e in await svc.list_open(USER, SLUG)] == ["A1"]


async def test_a_record_with_a_check_sets_one_id_free_note_due_at_nine_owner_local(world):
    store, notes, svc = world
    line = await svc.record(USER, SLUG, {**ASK, "asked": "async-call", "check_on": "2026-12-10"}, ZONE)
    (note,) = notes.created.values()
    assert "A check is set for the morning of 2026-12-10" in line
    assert note.due == datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc) and note.project_slug == SLUG
    assert "A1" not in note.text and "A1" in note.instruction
    (entry,) = await svc.list_open(USER, SLUG)
    assert entry.reminder_note_id is not None


async def test_the_note_cap_keeps_the_entry_without_a_check_and_says_why(world):
    store, notes, svc = world
    notes.create_error = ValueError("30 active notes")
    line = await svc.record(USER, SLUG, {**ASK, "check_on": "2026-12-10"}, ZONE)
    assert "reminders are at their limit" in line
    (entry,) = await svc.list_open(USER, SLUG)
    assert entry.reminder_note_id is None


async def test_a_failing_note_store_says_so(world):
    store, notes, svc = world
    notes.create_error = RuntimeError("down")
    line = await svc.record(USER, SLUG, {**ASK, "check_on": "2026-12-10"}, ZONE)
    assert "the reminder store failed" in line and len(await svc.list_open(USER, SLUG)) == 1


async def test_a_failing_link_deletes_the_note(world):
    store, notes, svc = world

    async def no_link(*args, **kwargs):
        return False
    store.set_reminder = no_link  # type: ignore[method-assign]
    line = await svc.record(USER, SLUG, {**ASK, "check_on": "2026-12-10"}, ZONE)
    assert notes.created == {} and len(notes.deleted) == 1 and "the reminder store failed" in line


@pytest.mark.parametrize("args", [{}, {**ASK, "asked": "other"}, {**ASK, "question": " "},
                                  {**ASK, "check_on": "2026-12-07"}, {**ASK, "check_on": "soon"}])
async def test_each_refusal_writes_nothing(world, args):
    store, notes, svc = world
    line = await svc.record(USER, SLUG, args, ZONE)
    assert line.startswith("Tool error: nothing was recorded") and await svc.list_open(USER, SLUG) == []
    assert notes.created == {}


async def test_a_full_log_is_refused(world):
    store, notes, svc = world
    for _ in range(MAX_OPEN_ENTRIES):
        await svc.record(USER, SLUG, ASK, ZONE)
    line = await svc.record(USER, SLUG, ASK, ZONE)
    assert line.startswith("Tool error:") and "20 open entries" in line
    assert len(await svc.list_open(USER, SLUG)) == MAX_OPEN_ENTRIES


async def test_a_store_failure_is_a_refusal(world):
    store, notes, svc = world

    async def boom(*args, **kwargs):
        raise RuntimeError("down")
    store.record = boom  # type: ignore[method-assign]
    assert (await svc.record(USER, SLUG, ASK, ZONE)).startswith("Tool error: nothing was recorded")


async def _two_with_checks(svc):
    for _ in range(2):
        await svc.record(USER, SLUG, {**ASK, "check_on": "2026-12-10"}, ZONE)


async def test_settle_closes_two_entries_deletes_their_notes_and_a_repeat_changes_nothing(world):
    store, notes, svc = world
    await _two_with_checks(svc)
    verdicts = [AskVerdict("A1", AskOutcome.ANSWERED), AskVerdict("A2", AskOutcome.NOT_NEEDED, "dropped")]
    closed = await svc.settle(USER, SLUG, verdicts, fold_id="f1", close_rest=False)
    assert [e.entry_id for e in closed] == ["A1", "A2"] and len(notes.deleted) == 2 and notes.created == {}
    assert await svc.list_open(USER, SLUG) == []
    assert await svc.settle(USER, SLUG, verdicts, fold_id="f2", close_rest=False) == []   # another fold: nothing
    assert len(notes.deleted) == 2


async def test_a_partial_settle_re_applied_by_the_same_fold_deletes_the_reminder_it_missed(world):
    store, notes, svc = world
    await _two_with_checks(svc)
    real_close = store.close

    async def close_or_raise(user_id, slug, verdict, fold_id, now):
        if verdict.entry_id == "A2":
            raise RuntimeError("down")
        return await real_close(user_id, slug, verdict, fold_id, now)
    store.close = close_or_raise  # type: ignore[method-assign]
    verdicts = [AskVerdict("A1", AskOutcome.ANSWERED), AskVerdict("A2", AskOutcome.ANSWERED)]
    with pytest.raises(RuntimeError):
        await svc.settle(USER, SLUG, verdicts, fold_id="f1", close_rest=False)
    assert notes.deleted == []                                  # A1 closed, its reminder not yet deleted
    store.close = real_close  # type: ignore[method-assign]
    closed = await svc.settle(USER, SLUG, verdicts, fold_id="f1", close_rest=False)
    assert [e.entry_id for e in closed] == ["A1", "A2"] and len(notes.deleted) == 2 and notes.created == {}


async def test_the_receipt_drops_the_check_is_set_sentence_when_the_reminder_failed(world):
    store, notes, svc = world
    notes.create_error = ValueError("30 active notes")
    line = await svc.record(USER, SLUG, {**ASK, "check_on": "2026-12-10"}, ZONE)
    assert "A check is set" not in line and "could not be set" in line


async def test_settle_skips_an_unknown_id(world):
    store, notes, svc = world
    assert await svc.settle(USER, SLUG, [AskVerdict("A9", AskOutcome.ANSWERED)], fold_id="f", close_rest=False) == []


async def test_close_rest_closes_what_is_left_as_not_needed(world):
    store, notes, svc = world
    await _two_with_checks(svc)
    closed = await svc.settle(USER, SLUG, [AskVerdict("A1", AskOutcome.ANSWERED)], fold_id="f", close_rest=True)
    assert [e.entry_id for e in closed] == ["A1", "A2"]
    assert closed[1].outcome is AskOutcome.NOT_NEEDED and closed[1].note == "the project was closed"
    assert await svc.list_open(USER, SLUG) == []


async def test_a_failing_note_delete_does_not_stop_the_next_one(world):
    store, notes, svc = world
    await _two_with_checks(svc)
    notes.delete_error = RuntimeError("down")
    closed = await svc.settle(USER, SLUG, [AskVerdict("A1", AskOutcome.ANSWERED), AskVerdict("A2", AskOutcome.ANSWERED)],
                              fold_id="f", close_rest=False)
    assert len(closed) == 2 and await svc.list_open(USER, SLUG) == []
