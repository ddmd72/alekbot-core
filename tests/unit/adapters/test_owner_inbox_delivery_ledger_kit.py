"""InboxDeliveryLedger kit (VOICE_NOTES_RFC §9.6): the port's docstring checked against `FirestoreInboxDeliveryLedger` on the
kits' database (`kit_db`). Assertions are on the raw stored documents and on what the readers return."""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.messaging import MessageRef
from src.domain.owner_inbox_delivery import InboxShowing, ShownRow
from tests.support.owner_inbox_delivery_store import GROUPS, INDEXES_FILE, owner_inbox_delivery_store

UTC = timezone.utc
AT = datetime(2026, 12, 10, 8, 30, tzinfo=UTC)
REF = MessageRef("slack", "D001", "1700000000.000100")


@pytest.fixture
def store(kit_db):
    return owner_inbox_delivery_store(kit_db(indexes=INDEXES_FILE, groups=GROUPS))


def digest(showing_id: str = "s1", user: str = "usr-1", ref: MessageRef = REF, items=("i1", "i2")) -> InboxShowing:
    rows = tuple(ShownRow(number=n, type_id=item) for n, item in enumerate(items, start=1))
    return InboxShowing(showing_id=showing_id, user_id=user, account_id="acc-1", ref=ref,
                        shown_at=AT, rows=rows, purge_after=AT + timedelta(days=30))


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
    picker = InboxShowing(showing_id="p1", user_id="usr-1", account_id="acc-1", ref=REF,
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


async def test_the_raw_document_carries_the_lookup_fields(store):
    await store.ledger.record(digest())
    await store.ledger.set_purge_after("s1", AT + timedelta(days=30))
    raw = store.docs["s1"]
    assert raw["message_key"] == "slack:D001:1700000000.000100"
    assert raw["item_ids"] == ["i1", "i2"]
    assert raw["purge_after"] == AT + timedelta(days=30)
    assert raw["kind"] == "digest"


async def test_a_picker_is_stored_as_a_picker_with_its_message_key_and_purge_after(store):
    await store.ledger.record(digest())
    raw = store.docs["s1"]
    assert (raw["kind"], raw["message_key"], raw["purge_after"]) == (
        "picker", "slack:D001:1700000000.000100", AT + timedelta(days=30))


async def test_a_phase_one_digest_record_is_no_picker_for_get_or_a_reply(store):
    await store.ledger.record(digest())
    store.docs["s1"] = {**store.docs["s1"], "kind": "digest"}

    assert await store.ledger.get("s1") is None
    assert await store.ledger.by_message("usr-1", REF) is None
