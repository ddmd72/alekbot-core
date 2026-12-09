"""ProjectInboxPort kit (PROJECT_INBOX_RFC §4.3, §4.6, slice S1): the docstring of `src/ports/project_inbox_port.py`
checked against `FirestoreProjectInbox` on `kit_db`, with the index refusal ON (every query is one equality on `state`
within one project's subcollection). Assertions are on the raw stored documents and on what the store returns."""
from datetime import timedelta
from pathlib import Path

import pytest

from src.adapters.firestore_project_inbox import FirestoreProjectInbox
from src.domain.project_inbox import HOLD_LIVE_FOR, RETAIN_FOR, InboxDropReason, InboxSourceKind, InboxState
from tests.support.project_inbox_items import SLUG, T0, inbox_item

INDEXES_FILE = Path(__file__).resolve().parents[3] / "config" / "firestore.indexes.json"
PROJECTS = "eval_projects"
REC = f"u1:{SLUG}"
INBOX = f"{PROJECTS}/{REC}/project_inbox"
LATER = T0 + timedelta(minutes=5)


class Kit:
    def __init__(self, kit_db) -> None:
        self.db = kit_db(indexes=INDEXES_FILE, groups={PROJECTS: "development_projects"})
        self.inbox = FirestoreProjectInbox(self.db, PROJECTS)

    def docs(self, rec: str = REC) -> dict:
        return self.db.collection(f"{PROJECTS}/{rec}/project_inbox").docs


@pytest.fixture
def kit(kit_db):
    return Kit(kit_db)


async def _three(kit: Kit):
    items = [inbox_item(f"note {n}", sender_turn=f"chat:t{n}", created_at=T0 + timedelta(minutes=n)) for n in (3, 1, 2)]
    for item in items:
        await kit.inbox.put(item)
    return sorted(items, key=lambda i: i.created_at)


# ------------------------------------------------------------------------------------------------ put

async def test_put_stores_every_field_and_a_repeated_id_returns_the_stored_item_writing_nothing(kit):
    first = inbox_item(quote="hand the felt price to the shed project", file_ref="workspace:notes/felt.md")
    assert await kit.inbox.put(first) == first
    stored = kit.docs()[first.item_id]
    assert stored["account_id"] == "acc-1" and stored["state"] == "new" and stored["purge_after"] is None
    assert stored["addressee"] == {"kind": "project", "ref": SLUG, "subproject": None}   # sent to no subproject
    assert stored["source"] == {"kind": "main_chat", "ref": "", "turn_id": "chat:turn-1"}
    assert stored["whose"] == "owner_words" and stored["file_ref"] == "workspace:notes/felt.md"
    assert stored["created_at"] == T0                       # an instant stays a timestamp
    retry = first.model_copy(update={"text": "another wording of the same send", "created_at": LATER})
    assert await kit.inbox.put(retry) == first             # the stored item, not the retry
    assert kit.docs()[first.item_id]["text"] == first.text and len(kit.docs()) == 1


# ------------------------------------------------------------------------------------------------ hold

async def test_hold_open_holds_every_new_item_for_the_turn_oldest_first(kit):
    items = await _three(kit)
    held = await kit.inbox.hold_open("u1", SLUG, "turn-a", LATER)
    assert [i.item_id for i in held] == [i.item_id for i in items]
    assert all(i.held_by == "turn-a" and i.held_at == LATER for i in held)
    assert {d["held_by"] for d in kit.docs().values()} == {"turn-a"}


async def test_a_second_live_turn_skips_held_items_and_the_same_turn_keeps_them(kit):
    await _three(kit)
    await kit.inbox.hold_open("u1", SLUG, "turn-a", LATER)
    assert await kit.inbox.hold_open("u1", SLUG, "turn-b", LATER + timedelta(minutes=1)) == []
    again = await kit.inbox.hold_open("u1", SLUG, "turn-a", LATER + timedelta(minutes=2))
    assert len(again) == 3                                  # a retry of the same turn keeps its hold


async def test_a_hold_older_than_the_live_bound_is_retaken_by_the_next_turn(kit):
    await _three(kit)
    await kit.inbox.hold_open("u1", SLUG, "turn-a", LATER)
    stale = LATER + HOLD_LIVE_FOR
    held = await kit.inbox.hold_open("u1", SLUG, "turn-b", stale)
    assert len(held) == 3 and {d["held_by"] for d in kit.docs().values()} == {"turn-b"}


@pytest.mark.h1_only("forces the interleaving with the fake's interfere_on_txn_query hook")
async def test_two_turns_holding_at_once_show_each_item_once(kit):
    item = await kit.inbox.put(inbox_item())
    # Turn B commits its hold right after turn A's transactional query read the item: A's commit aborts and re-runs.
    kit.db.interfere_on_txn_query(INBOX, item.item_id, {"held_by": "turn-b", "held_at": LATER})
    assert await kit.inbox.hold_open("u1", SLUG, "turn-a", LATER) == []
    assert kit.docs()[item.item_id]["held_by"] == "turn-b"


# ------------------------------------------------------------------------------------------------ take

async def test_take_moves_only_the_shown_items_of_that_turn_and_releases_its_others(kit):
    first, second, third = await _three(kit)
    await kit.inbox.hold_open("u1", SLUG, "turn-a", LATER)
    taken = await kit.inbox.take("u1", SLUG, "turn-a", [first.item_id, second.item_id], 7, 2, LATER)
    assert taken == sorted([first.item_id, second.item_id])
    docs = kit.docs()
    assert docs[first.item_id]["state"] == "taken" and docs[first.item_id]["taken_seq"] == 7
    assert docs[first.item_id]["taken_generation"] == 2 and docs[first.item_id]["taken_at"] == LATER
    assert docs[first.item_id]["purge_after"] == LATER + RETAIN_FOR
    # Held and not shown (past the cap): free at once for the owner's next message.
    assert docs[third.item_id]["state"] == "new" and docs[third.item_id]["held_by"] is None
    assert docs[third.item_id]["purge_after"] is None
    assert [i.item_id for i in await kit.inbox.hold_open("u1", SLUG, "turn-b", LATER)] == [third.item_id]


async def test_take_by_another_turn_and_a_second_take_change_nothing(kit):
    first, _, _ = await _three(kit)
    await kit.inbox.hold_open("u1", SLUG, "turn-a", LATER)
    assert await kit.inbox.take("u1", SLUG, "turn-b", [first.item_id], 9, 2, LATER) == []
    assert kit.docs()[first.item_id]["state"] == "new" and kit.docs()[first.item_id]["held_by"] == "turn-a"
    assert await kit.inbox.take("u1", SLUG, "turn-a", [first.item_id], 7, 2, LATER) == [first.item_id]
    before = dict(kit.docs()[first.item_id])
    assert await kit.inbox.take("u1", SLUG, "turn-a", [first.item_id], 8, 3, LATER + timedelta(minutes=1)) == []
    assert kit.docs()[first.item_id] == before


# ------------------------------------------------------------------------------------------------ drop, count, list

async def test_drop_sets_the_reason_and_purge_after_and_only_while_new(kit):
    first, second, _ = await _three(kit)
    assert await kit.inbox.drop("u1", SLUG, first.item_id, InboxDropReason.OWNER, LATER) is True
    doc = kit.docs()[first.item_id]
    assert doc["state"] == "dropped" and doc["drop_reason"] == "owner" and doc["dropped_at"] == LATER
    assert doc["purge_after"] == LATER + RETAIN_FOR
    assert await kit.inbox.drop("u1", SLUG, first.item_id, InboxDropReason.OWNER, LATER) is False
    assert await kit.inbox.drop("u1", SLUG, "no-such-item", InboxDropReason.OWNER, LATER) is False
    await kit.inbox.hold_open("u1", SLUG, "turn-a", LATER)
    await kit.inbox.take("u1", SLUG, "turn-a", [second.item_id], 4, 1, LATER)
    assert await kit.inbox.drop("u1", SLUG, second.item_id, InboxDropReason.OWNER, LATER) is False


async def test_drop_all_drops_every_waiting_item_once(kit):
    first, second, third = await _three(kit)
    await kit.inbox.hold_open("u1", SLUG, "turn-a", LATER)
    await kit.inbox.take("u1", SLUG, "turn-a", [first.item_id], 4, 1, LATER)
    assert await kit.inbox.drop_all("u1", SLUG, InboxDropReason.PROJECT_CLOSED, LATER) == 2
    docs = kit.docs()
    assert {docs[i.item_id]["drop_reason"] for i in (second, third)} == {"project_closed"}
    assert docs[first.item_id]["state"] == "taken"
    assert await kit.inbox.drop_all("u1", SLUG, InboxDropReason.PROJECT_CLOSED, LATER) == 0
    assert await kit.inbox.open_count("u1", SLUG) == 0


async def test_open_count_and_list_open_read_the_new_items_of_one_project_only(kit):
    items = await _three(kit)
    await kit.inbox.put(inbox_item("for the north bed", slug="community-garden"))
    await kit.inbox.put(inbox_item("for another owner", user_id="u2"))
    await kit.inbox.drop("u1", SLUG, items[0].item_id, InboxDropReason.OWNER, LATER)
    assert await kit.inbox.open_count("u1", SLUG) == 2
    assert [i.item_id for i in await kit.inbox.list_open("u1", SLUG)] == [items[1].item_id, items[2].item_id]
    assert await kit.inbox.open_count("u1", "missing-project") == 0


async def test_every_stored_document_carries_the_account_and_no_expires_at(kit):
    first, _, _ = await _three(kit)
    await kit.inbox.put(inbox_item("from a background run", source=InboxSourceKind.BACKGROUND,
                                   source_ref="background:daily_email_review", sender_turn="bg:1"))
    await kit.inbox.hold_open("u1", SLUG, "turn-a", LATER)
    await kit.inbox.take("u1", SLUG, "turn-a", [first.item_id], 4, 1, LATER)
    await kit.inbox.drop_all("u1", SLUG, InboxDropReason.PROJECT_CLOSED, LATER)
    for doc in kit.docs().values():
        assert doc["account_id"] == "acc-1" and "expires_at" not in doc
        assert (doc["state"] == InboxState.NEW.value) == (doc["purge_after"] is None)
