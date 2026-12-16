"""OwnerInboxRepository kit (VOICE_NOTES_RFC §9.2, §9.5, §7.3, §15): the docstring of `src/ports/owner_inbox_repository.py`
checked against `FirestoreOwnerInboxRepository` on the kits' database (`kit_db`: the evaluating fake with the index
refusal on, the test database in the cloud gate). Assertions are on the raw stored documents and on what the readers
return. The store is built once per test by `owner_inbox_store` (`tests/support/owner_inbox_store.py`).
"""
from datetime import datetime, timedelta, timezone

import pytest

from src.domain.owner_inbox import (
    ID_KEEP,
    InboxRunSummary,
    InboxScheduleState,
    OwnerInboxItem,
    OwnerInboxState,
    ReceiveOutcome,
    handed,
    prepare_discarded,
    prepared,
    received_item,
)
from tests.support.owner_inbox_store import GROUPS, INDEXES_FILE, owner_inbox_store

UTC = timezone.utc
AT = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
RETAIN = timedelta(days=30)
NOTE = {"text": "Call Peter about the Coimbra weekend"}
VOICE = "voice_note"
MEMORY = "memory_submission"


@pytest.fixture
def store(kit_db):
    return owner_inbox_store(kit_db(indexes=INDEXES_FILE, groups=GROUPS))


def item(source: str = "n1", user: str = "u1", type_id: str = VOICE, at: datetime = AT,
         body_hash: str = "h1") -> OwnerInboxItem:
    return received_item(user_id=user, account_id="a1", type_id=type_id, source_id=source, body_hash=body_hash,
                         payload=NOTE, occurred_at=at - timedelta(minutes=5), now=at)


async def stored(store, *items: OwnerInboxItem) -> None:
    for one in items:
        assert await store.repo.create_if_absent(one) is ReceiveOutcome.CREATED


async def moved(store, transition) -> OwnerInboxItem:
    assert await store.repo.apply(transition)
    return transition.item


async def a_done(store, source: str = "n1", at: datetime = AT) -> OwnerInboxItem:
    one = item(source, at=at)
    await stored(store, one)
    pending = await moved(store, prepared(one, NOTE, at))
    return await moved(store, handed(pending, "ref-1", at, RETAIN))


# ------------------------------------------------------------------------------------------------ receipt

async def test_a_new_item_is_stored_received_with_its_instants_as_timestamps(store):
    one = item()

    assert await store.repo.create_if_absent(one) is ReceiveOutcome.CREATED

    doc = store.items[one.item_id]
    assert doc["state"] == "received" and doc["state_at"] == AT and doc["received_at"] == AT
    assert doc["occurred_at"] == AT - timedelta(minutes=5) and doc["purge_after"] is None
    assert doc["payload"] == NOTE and doc["body_hash"] == "h1"
    assert not {"revision", "proposal", "proposed_at", "corrections", "decision"} & set(doc)    # phase 2: no proposals
    assert await store.repo.get(one.item_id) == one


@pytest.mark.parametrize("body_hash, outcome", [("h1", ReceiveOutcome.DUPLICATE), ("h2", ReceiveOutcome.CONFLICT)])
async def test_a_known_source_id_is_a_duplicate_or_a_conflict_and_writes_nothing(store, body_hash, outcome):
    first = item()
    await stored(store, first)
    before = dict(store.items[first.item_id])

    again = item(body_hash=body_hash, at=AT + timedelta(hours=1))

    assert await store.repo.create_if_absent(again) is outcome
    assert dict(store.items[first.item_id]) == before and len(store.items) == 1


@pytest.mark.parametrize("body_hash, outcome", [("h1", ReceiveOutcome.DUPLICATE), ("h2", ReceiveOutcome.CONFLICT)])
async def test_a_purged_items_tombstone_still_answers_for_its_id(store, body_hash, outcome):
    done = await a_done(store)
    assert await store.repo.purge(AT + RETAIN) == 1 and done.item_id in store.tombstones

    late = item(body_hash=body_hash, at=AT + RETAIN + timedelta(days=1))

    assert await store.repo.create_if_absent(late) is outcome
    assert store.items == {}


async def test_get_of_an_unknown_id_is_none(store):
    assert await store.repo.get("nope") is None
    assert await store.repo.get("") is None


# ------------------------------------------------------------------------------------------------ lists

async def test_list_items_filters_by_user_state_and_type_oldest_first(store):
    newer, older = item("n2", at=AT + timedelta(minutes=1)), item("n1")
    other_type, other_user = item("m1", type_id=MEMORY, at=AT + timedelta(seconds=30)), item("n9", user="u2")
    await stored(store, newer, older, other_type, other_user)
    await moved(store, prepared(older, NOTE, AT))

    received = await store.repo.list_items("u1", {OwnerInboxState.RECEIVED}, VOICE)
    open_ones = await store.repo.list_items("u1", {OwnerInboxState.RECEIVED, OwnerInboxState.PENDING})
    first = await store.repo.list_items("u1", {OwnerInboxState.RECEIVED, OwnerInboxState.PENDING}, VOICE, limit=1)

    assert [i.source_id for i in received] == ["n2"]
    assert [i.source_id for i in open_ones] == ["n1", "m1", "n2"]
    assert [i.source_id for i in first] == ["n1"]
    assert await store.repo.list_items("u1", set()) == []


# ------------------------------------------------------------------------------------------------ precondition writes

async def test_apply_writes_while_the_state_and_revision_still_hold(store):
    one = item()
    await stored(store, one)

    pending = await moved(store, prepared(one, {"text": "Book the Coimbra hotel"}, AT + timedelta(minutes=1)))

    doc = store.items[one.item_id]
    assert doc["state"] == "pending" and doc["payload"] == {"text": "Book the Coimbra hotel"}
    assert doc["state_at"] == AT + timedelta(minutes=1)
    assert await store.repo.get(one.item_id) == pending


async def test_apply_refuses_a_moved_state_and_a_gone_item(store):
    one = item()
    await stored(store, one)
    discarding = prepare_discarded(one, AT, RETAIN)
    await moved(store, prepared(one, NOTE, AT))
    before = dict(store.items[one.item_id])

    assert await store.repo.apply(discarding) is False                  # computed from `received`, now `pending`
    assert dict(store.items[one.item_id]) == before

    gone = prepared(item("n7"), NOTE, AT)
    assert await store.repo.apply(gone) is False and gone.item_id not in store.items


# ------------------------------------------------------------------------------------------------ the tick's queries

async def test_in_state_before_lists_every_users_items_that_entered_a_state_before_a_time(store):
    stuck, fresh, other = item("n1"), item("n2", at=AT + timedelta(hours=1)), item("n3", user="u2")
    await stored(store, stuck, fresh, other)

    found = await store.repo.in_state_before(OwnerInboxState.RECEIVED, AT + timedelta(minutes=30))

    assert {i.item_id for i in found} == {stuck.item_id, other.item_id}
    assert await store.repo.in_state_before(OwnerInboxState.PENDING, AT + timedelta(days=1)) == []


# ------------------------------------------------------------------------------------------------ purge

async def test_purge_deletes_final_items_past_purge_after_and_keeps_their_id_until_id_keep(store):
    done = await a_done(store)
    open_one = item("n2")
    await stored(store, open_one)

    assert await store.repo.purge(AT + RETAIN - timedelta(seconds=1)) == 0
    assert await store.repo.purge(AT + RETAIN) == 1

    assert set(store.items) == {open_one.item_id}
    tombstone = store.tombstones[done.item_id]
    assert tombstone["purge_after"] == AT + ID_KEEP and tombstone["body_hash"] == "h1"
    assert tombstone["source_id"] == "n1" and tombstone["type_id"] == VOICE and tombstone["user_id"] == "u1"


async def test_purge_leaves_no_tombstone_past_id_keep_and_deletes_old_tombstones(store):
    done = await a_done(store)
    await store.repo.purge(AT + RETAIN)
    late = await a_done(store, "n5", at=AT + ID_KEEP)        # received at the old tombstone's end, final at once

    assert await store.repo.purge(AT + ID_KEEP) == 0          # the old tombstone goes, the new item is not due yet
    assert done.item_id not in store.tombstones
    assert await store.repo.purge(AT + ID_KEEP + RETAIN) == 1
    assert late.item_id in store.tombstones

    # An item whose id was already kept for ID_KEEP leaves no tombstone.
    old = item("n6", at=AT)
    await stored(store, old)
    pending = await moved(store, prepared(old, NOTE, AT))
    await moved(store, handed(pending, None, AT + ID_KEEP, RETAIN))
    assert await store.repo.purge(AT + ID_KEEP + RETAIN + timedelta(days=1)) == 1
    assert old.item_id not in store.tombstones and old.item_id not in store.items


# ------------------------------------------------------------------------------------------------ schedule states

async def test_ensure_schedule_creates_once_and_lists(store):
    await store.repo.ensure_schedule("u1", "a1", VOICE, AT)
    await store.repo.set_due("u1", VOICE, AT + timedelta(days=1))
    await store.repo.ensure_schedule("u1", "a1", VOICE, AT + timedelta(hours=5))   # exists: untouched

    state = await store.repo.schedule("u1", VOICE)

    assert state == InboxScheduleState(user_id="u1", account_id="a1", type_id=VOICE, created_at=AT,
                                       due_at=AT + timedelta(days=1))
    assert await store.repo.schedules() == [state]
    assert await store.repo.schedule("u1", MEMORY) is None
    assert store.schedules[f"u1:{VOICE}"]["created_at"] == AT


async def test_the_run_lock_is_taken_once_until_it_ends(store):
    await store.repo.ensure_schedule("u1", "a1", VOICE, AT)
    until = AT + timedelta(minutes=30)

    assert await store.repo.take_run_lock("u1", VOICE, "r1", AT, until) is True
    assert await store.repo.take_run_lock("u1", VOICE, "r2", AT + timedelta(minutes=1), until) is False
    assert await store.repo.take_run_lock("u1", VOICE, "r3", until + timedelta(seconds=1),
                                          until + timedelta(minutes=30)) is True     # a dead run's lock ended
    assert store.schedules[f"u1:{VOICE}"]["run_id"] == "r3"
    assert await store.repo.take_run_lock("u1", MEMORY, "r4", AT, until) is False   # no schedule state


async def test_finish_run_releases_only_its_own_lock_and_marks_a_good_run(store):
    await store.repo.ensure_schedule("u1", "a1", VOICE, AT)
    await store.repo.take_run_lock("u1", VOICE, "r1", AT, AT + timedelta(minutes=30))

    await store.repo.finish_run("u1", VOICE, "r0", AT + timedelta(minutes=2), ok=False)   # not the holder
    held = await store.repo.schedule("u1", VOICE)
    await store.repo.finish_run("u1", VOICE, "r1", AT + timedelta(minutes=3), ok=False)
    failed = await store.repo.schedule("u1", VOICE)
    await store.repo.take_run_lock("u1", VOICE, "r2", AT + timedelta(minutes=4), AT + timedelta(minutes=34))
    await store.repo.finish_run("u1", VOICE, "r2", AT + timedelta(minutes=5), ok=True)
    good = await store.repo.schedule("u1", VOICE)

    assert held.run_id == "r1" and held.last_run_at is None
    assert failed.run_id is None and failed.lock_until is None and failed.last_run_at is None
    assert good.run_id is None and good.last_run_at == AT + timedelta(minutes=5)


# ------------------------------------------------------------------------------------------------ phase 2

async def test_apply_refuses_a_transition_computed_from_an_older_entry_into_the_same_state(store):
    one = item()
    await stored(store, one)
    pending = await moved(store, prepared(one, NOTE, AT))
    stale = handed(pending, "ref-1", AT + timedelta(minutes=2), RETAIN)
    back = pending.model_copy(update={"state_at": AT + timedelta(minutes=1)})     # left pending and came back
    store.items[one.item_id] = {**store.items[one.item_id], "state_at": back.state_at}

    assert await store.repo.apply(stale) is False
    assert store.items[one.item_id]["state"] == "pending"


async def test_finish_run_counts_the_runs_that_did_not_start_and_a_good_run_clears_the_count(store):
    await store.repo.ensure_schedule("u1", "a1", VOICE, AT)
    assert store.schedules[f"u1:{VOICE}"]["failed_runs"] == 0
    for n, ok in enumerate((False, False, True)):
        at = AT + timedelta(minutes=n)
        assert await store.repo.take_run_lock("u1", VOICE, f"r{n}", at, at + timedelta(minutes=30))
        await store.repo.finish_run("u1", VOICE, f"r{n}", at, ok=ok)
        if n == 1:
            assert (await store.repo.schedule("u1", VOICE)).failed_runs == 2
    state = await store.repo.schedule("u1", VOICE)
    assert (state.failed_runs, state.last_run_at) == (0, AT + timedelta(minutes=2))


async def test_a_phase_one_item_reads_without_its_proposal_and_decision_fields(store):
    done = await a_done(store)
    store.items[done.item_id] = {**store.items[done.item_id], "revision": 1, "proposed_at": AT, "corrections": [],
                                 "proposal": {"revision": 1, "action": "keep"},
                                 "decision": {"option": "accept", "surface": "chat", "at": AT}}

    assert await store.repo.get(done.item_id) == done
    assert [i.item_id for i in await store.repo.list_items("u1", {OwnerInboxState.DONE})] == [done.item_id]


async def test_a_phase_one_schedule_without_a_failed_count_reads_as_zero(store):
    await store.repo.ensure_schedule("u1", "a1", VOICE, AT)
    raw = {k: v for k, v in store.schedules[f"u1:{VOICE}"].items() if k != "failed_runs"}
    store.schedules[f"u1:{VOICE}"] = raw

    assert (await store.repo.schedule("u1", VOICE)).failed_runs == 0


async def test_mark_skill_seeded_sets_the_marker_once_and_refuses_a_second_write(store):
    await store.repo.ensure_schedule("u1", "a1", VOICE, AT)

    assert await store.repo.mark_skill_seeded("u1", VOICE, AT, "SkillCapExceeded: cap") is True
    assert await store.repo.mark_skill_seeded("u1", VOICE, AT + timedelta(hours=1)) is False

    state = await store.repo.schedule("u1", VOICE)
    assert state.skill_seeded_at == AT and state.skill_seed_refusal == "SkillCapExceeded: cap"
    assert store.schedules[f"u1:{VOICE}"]["skill_seeded_at"] == AT


async def test_mark_skill_seeded_without_a_schedule_state_writes_nothing(store):
    assert await store.repo.mark_skill_seeded("u1", VOICE, AT) is False
    assert store.schedules == {}


# ------------------------------------------------------------------------------------------------ the run display

async def test_a_request_and_a_runs_progress_are_stored_and_taking_the_lock_clears_them(store):
    await store.repo.ensure_schedule("u1", "a1", VOICE, AT)

    await store.repo.mark_requested("u1", VOICE, AT + timedelta(minutes=1))
    await store.repo.run_progress("u1", VOICE, 3, 12)
    asked = await store.repo.schedule("u1", VOICE)
    assert await store.repo.take_run_lock("u1", VOICE, "r1", AT + timedelta(minutes=2), AT + timedelta(minutes=32))
    taken = await store.repo.schedule("u1", VOICE)
    await store.repo.run_progress("u1", VOICE, 0, 20)
    going = await store.repo.schedule("u1", VOICE)

    assert (asked.requested_at, asked.run_done, asked.run_total) == (AT + timedelta(minutes=1), 3, 12)
    assert store.schedules[f"u1:{VOICE}"]["run_id"] == "r1"
    assert (taken.requested_at, taken.run_done, taken.run_total) == (None, None, None)
    assert (going.run_done, going.run_total) == (0, 20)


async def test_a_request_without_a_schedule_state_writes_nothing(store):
    await store.repo.mark_requested("u1", VOICE, AT)

    assert store.schedules == {}


async def test_finish_run_writes_the_runs_result_when_given_and_keeps_the_last_one_otherwise(store):
    await store.repo.ensure_schedule("u1", "a1", VOICE, AT)
    result = InboxRunSummary(finished_at=AT + timedelta(minutes=5), handed=20, not_read=1, left=3)
    await store.repo.take_run_lock("u1", VOICE, "r1", AT, AT + timedelta(minutes=30))
    await store.repo.finish_run("u1", VOICE, "r1", AT + timedelta(minutes=5), ok=True, result=result)
    first = await store.repo.schedule("u1", VOICE)
    await store.repo.take_run_lock("u1", VOICE, "r2", AT + timedelta(hours=1), AT + timedelta(hours=1, minutes=30))
    await store.repo.finish_run("u1", VOICE, "r2", AT + timedelta(hours=1), ok=True)     # nothing to do: no result
    second = await store.repo.schedule("u1", VOICE)

    assert first.last_result == result and first.last_run_at == AT + timedelta(minutes=5)
    assert store.schedules[f"u1:{VOICE}"]["last_result"] == {"finished_at": AT + timedelta(minutes=5), "handed": 20,
                                                              "not_read": 1, "left": 3}
    assert second.last_result == result and second.last_run_at == AT + timedelta(hours=1)


async def test_a_schedule_written_before_the_run_display_reads_its_fields_as_none(store):
    await store.repo.ensure_schedule("u1", "a1", VOICE, AT)
    raw = {k: v for k, v in store.schedules[f"u1:{VOICE}"].items()
           if k not in ("requested_at", "run_done", "run_total", "last_result")}
    store.schedules[f"u1:{VOICE}"] = raw

    state = await store.repo.schedule("u1", VOICE)

    assert (state.requested_at, state.run_done, state.run_total, state.last_result) == (None, None, None, None)


async def test_an_items_read_note_round_trips_and_an_item_stored_without_it_reads_none(store):
    done = await a_done(store)
    noted = done.model_copy(update={"read_note": "letter_refused"})
    store.items[done.item_id] = {**store.items[done.item_id], "read_note": "letter_refused"}
    with_note = await store.repo.get(done.item_id)
    store.items[done.item_id] = {k: v for k, v in store.items[done.item_id].items() if k != "read_note"}

    assert with_note == noted
    assert (await store.repo.get(done.item_id)).read_note is None
