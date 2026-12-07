"""ProjectAwaitingAnswersPort kit: the docstring of `src/ports/project_awaiting_answers_port.py` checked against `FirestoreProjectAwaitingAnswers`
on `kit_db`, with the index refusal ON (every query is one equality on `state` within one project's subcollection).
Assertions are on the raw stored documents and on what the store returns."""
import asyncio
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.adapters.firestore_project_awaiting_answers import FirestoreProjectAwaitingAnswers
from src.domain.project_awaiting_answers import MAX_OPEN_ENTRIES, AskDraft, Asked, AskOutcome, AskVerdict

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
PROJECTS = "eval_projects"
SLUG = "garden-shed"
REC = f"u1:{SLUG}"
T0 = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
DAY = date(2026, 12, 7)


def _draft(question: str = "Which roofing felt to order for the shed roof: bitumen or rubber", **over) -> AskDraft:
    base = dict(asked=Asked.OWNER, question=question, why="order it this week so the roof is fixed before the rain")
    base.update(over)
    return AskDraft(**base)


class Kit:
    def __init__(self, kit_db) -> None:
        self.db = kit_db(indexes=INDEXES_FILE, groups={PROJECTS: "development_projects"})
        self.log = FirestoreProjectAwaitingAnswers(self.db, PROJECTS)

    def docs(self, rec: str = REC) -> dict:
        return self.db.collection(f"{PROJECTS}/{rec}/project_awaiting_answers").docs

    async def record(self, n: int = 1, user: str = "u1", slug: str = SLUG) -> list:
        return [await self.log.record(user, slug, _draft(f"question {i}"), DAY, T0 + timedelta(minutes=i))
                for i in range(n)]


@pytest.fixture
def kit(kit_db):
    return Kit(kit_db)


async def test_entries_come_in_order_and_store_every_field(kit):
    a1, a2, a3 = await kit.record(3)
    assert [a1.entry_id, a2.entry_id, a3.entry_id] == ["A1", "A2", "A3"]
    stored = kit.docs()["A2"]
    assert stored["number"] == 2 and stored["state"] == "open" and stored["asked"] == "owner"
    assert stored["since"] == "2026-12-07" and stored["check_on"] is None and stored["created_at"] == a2.created_at
    assert [e.entry_id for e in await kit.log.list_open("u1", SLUG)] == ["A1", "A2", "A3"]
    with_check = await kit.log.record("u1", SLUG, _draft(check_on=date(2026, 12, 10)), DAY, T0)
    assert kit.docs()[with_check.entry_id]["check_on"] == "2026-12-10"


async def test_concurrent_records_get_distinct_numbers(kit):
    got = await asyncio.gather(*[kit.log.record("u1", SLUG, _draft(f"q{i}"), DAY, T0) for i in range(4)])
    assert sorted(e.number for e in got) == [1, 2, 3, 4] and len(kit.docs()) == 4


async def test_a_closed_number_is_never_reused(kit):
    await kit.record(3)
    closed = await kit.log.close("u1", SLUG, AskVerdict("A2", AskOutcome.ANSWERED, "bitumen"), "fold-1", T0)
    assert closed.outcome is AskOutcome.ANSWERED and closed.note == "bitumen" and closed.closed_by_fold == "fold-1"
    assert (await kit.record(1))[0].entry_id == "A4"
    assert [e.entry_id for e in await kit.log.list_open("u1", SLUG)] == ["A1", "A3", "A4"]
    assert [e.entry_id for e in await kit.log.list_all("u1", SLUG)] == ["A1", "A2", "A3", "A4"]


async def test_the_entry_over_the_cap_is_refused_and_nothing_is_written(kit):
    await kit.record(MAX_OPEN_ENTRIES)
    assert await kit.log.record("u1", SLUG, _draft("one more"), DAY, T0) is None
    assert len(kit.docs()) == MAX_OPEN_ENTRIES
    await kit.log.close("u1", SLUG, AskVerdict("A1", AskOutcome.NOT_NEEDED), "f", T0)
    assert (await kit.log.record("u1", SLUG, _draft("one more"), DAY, T0)).entry_id == f"A{MAX_OPEN_ENTRIES + 1}"


async def test_close_is_idempotent_and_a_missing_entry_closes_nothing(kit):
    await kit.record(1)
    verdict = AskVerdict("A1", AskOutcome.ANSWERED)
    assert await kit.log.close("u1", SLUG, verdict, "fold-1", T0) is not None
    again = await kit.log.close("u1", SLUG, AskVerdict("A1", AskOutcome.NOT_NEEDED), "fold-2", T0)
    assert again is None
    assert kit.docs()["A1"]["outcome"] == "answered" and kit.docs()["A1"]["closed_by_fold"] == "fold-1"
    assert await kit.log.close("u1", SLUG, AskVerdict("A9", AskOutcome.ANSWERED), "fold-1", T0) is None


async def test_the_same_fold_closing_again_gets_its_own_close_back_and_changes_nothing(kit):
    await kit.record(1)
    first = await kit.log.close("u1", SLUG, AskVerdict("A1", AskOutcome.ANSWERED), "fold-1", T0)
    again = await kit.log.close("u1", SLUG, AskVerdict("A1", AskOutcome.NOT_NEEDED), "fold-1", T0)
    assert again == first and kit.docs()["A1"]["outcome"] == "answered"


async def test_set_reminder_on_an_open_entry_only(kit):
    await kit.record(2)
    assert await kit.log.set_reminder("u1", SLUG, "A1", "note-1") is True
    assert kit.docs()["A1"]["reminder_note_id"] == "note-1"
    await kit.log.close("u1", SLUG, AskVerdict("A2", AskOutcome.ANSWERED), "f", T0)
    assert await kit.log.set_reminder("u1", SLUG, "A2", "note-2") is False
    assert await kit.log.set_reminder("u1", SLUG, "A7", "note-3") is False
    assert kit.docs()["A2"]["reminder_note_id"] is None


async def test_no_document_carries_purge_after(kit):
    await kit.record(2)
    await kit.log.close("u1", SLUG, AskVerdict("A1", AskOutcome.ANSWERED), "f", T0)
    assert all("purge_after" not in doc for doc in kit.docs().values())


async def test_tenancy_holds(kit):
    await kit.record(2)
    await kit.record(1, user="u2")
    await kit.record(1, slug="other-project")
    assert [e.entry_id for e in await kit.log.list_all("u2", SLUG)] == ["A1"]
    assert [e.entry_id for e in await kit.log.list_open("u1", "other-project")] == ["A1"]
    assert await kit.log.close("u2", SLUG, AskVerdict("A2", AskOutcome.ANSWERED), "f", T0) is None
    assert len(kit.docs()) == 2 and len(kit.docs(f"u2:{SLUG}")) == 1
