"""InboxDeliveryLedger kit (VOICE_NOTES_RFC §9.6): the port's docstring checked against `FirestoreInboxDeliveryLedger` on the
kits' database (`kit_db`). Assertions are on the raw stored documents and on what the readers return."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.messaging import MessageRef
from src.domain.owner_inbox_delivery import InboxShowing, ShowingKind, ShownEntry, ShownRow
from tests.support.owner_inbox_delivery_store import GROUPS, INDEXES_FILE, owner_inbox_delivery_store

UTC = timezone.utc
AT = datetime(2026, 12, 10, 8, 30, tzinfo=UTC)
REF = MessageRef("slack", "D001", "1700000000.000100")


@pytest.fixture
def store(kit_db):
    return owner_inbox_delivery_store(kit_db(indexes=INDEXES_FILE, groups=GROUPS))


def digest(showing_id: str = "s1", user: str = "usr-1", ref: MessageRef = REF, items=("i1", "i2")) -> InboxShowing:
    entries = tuple(ShownEntry(number=n, item_id=item, revision=1, type_id="voice_note", failed=n == 2)
                    for n, item in enumerate(items, start=1))
    return InboxShowing(showing_id=showing_id, user_id=user, account_id="acc-1", kind=ShowingKind.DIGEST, ref=ref,
                        shown_at=AT, entries=entries, summary_lines=("1 new — Other",), more_line="and 2 more")


async def test_record_then_get_returns_what_was_recorded(store):
    showing = digest()
    await store.ledger.record(showing)
    assert await store.ledger.get("s1") == showing
    assert await store.ledger.get("nope") is None


async def test_record_replaces_the_showing_with_the_same_id(store):
    await store.ledger.record(digest(items=("i1", "i2")))
    await store.ledger.record(digest(items=("i9",)))
    assert (await store.ledger.get("s1")).item_ids == ("i9",)
    assert len(store.docs) == 1


async def test_a_picker_showing_round_trips_its_rows(store):
    picker = InboxShowing(showing_id="p1", user_id="usr-1", account_id="acc-1", kind=ShowingKind.PICKER, ref=REF,
                          shown_at=AT, rows=(ShownRow(1, "voice_note"), ShownRow(2, "memory_submission")),
                          purge_after=AT + timedelta(days=30))
    await store.ledger.record(picker)
    assert await store.ledger.get("p1") == picker


async def test_by_message_finds_the_users_showing(store):
    await store.ledger.record(digest())
    found = await store.ledger.by_message("usr-1", REF)
    assert found is not None and found.showing_id == "s1"


async def test_by_message_answers_none_for_another_users_message_and_an_unknown_one(store):
    await store.ledger.record(digest())
    assert await store.ledger.by_message("usr-2", REF) is None
    assert await store.ledger.by_message("usr-1", MessageRef("slack", "D001", "1700000000.000999")) is None
    assert await store.ledger.by_message("usr-1", MessageRef("telegram", "D001", "1700000000.000100")) is None


async def test_showing_item_finds_every_message_that_showed_the_item(store):
    await store.ledger.record(digest("s1", ref=REF, items=("i1", "i2")))
    await store.ledger.record(digest("s2", ref=MessageRef("slack", "D001", "1700000001.000100"), items=("i2", "i3")))
    assert sorted(s.showing_id for s in await store.ledger.showing_item("i2")) == ["s1", "s2"]
    assert [s.showing_id for s in await store.ledger.showing_item("i3")] == ["s2"]
    assert await store.ledger.showing_item("i404") == []


async def test_set_purge_after_starts_the_clock_and_ignores_a_gone_showing(store):
    await store.ledger.record(digest())
    assert (await store.ledger.get("s1")).purge_after is None
    at = AT + timedelta(days=30)
    await store.ledger.set_purge_after("s1", at)
    assert (await store.ledger.get("s1")).purge_after == at
    await store.ledger.set_purge_after("gone", at)
    assert await store.ledger.get("gone") is None


async def test_the_raw_document_carries_the_lookup_fields(store):
    await store.ledger.record(digest())
    await store.ledger.set_purge_after("s1", AT + timedelta(days=30))
    raw = store.docs["s1"]
    assert raw["message_key"] == "slack:D001:1700000000.000100"
    assert raw["item_ids"] == ["i1", "i2"]
    assert raw["purge_after"] == AT + timedelta(days=30)
    assert raw["kind"] == "digest"


async def test_the_header_count_and_a_cut_entry_round_trip(store):
    showing = digest().model_copy(update={"header_count": 7, "entries": (
        ShownEntry(number=1, item_id="i1", revision=1, type_id="voice_note", cut=True),)})
    await store.ledger.record(showing)
    read = await store.ledger.get("s1")
    assert read == showing and read.entries[0].cut and read.header_count == 7
