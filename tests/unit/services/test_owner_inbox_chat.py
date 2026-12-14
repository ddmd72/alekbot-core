"""OwnerInboxChat (VOICE_NOTES_RFC §9.6, §9.7, §10.6): the reply intake, `$inbox`, `$inbox status`. Over the real service and
stores (`ChatWorld`); nothing is written to any session."""
from datetime import datetime, timedelta, timezone

from src.domain.owner_inbox import OwnerInboxState
from src.domain.owner_inbox_delivery import ShowingKind
from src.domain.owner_inbox_proposal import InboxSurface
from tests.support.owner_inbox_chat_world import MEMORY, OTHER, OTHER_ACCOUNT, OWNER, OWNER_ACCOUNT, VOICE, ChatWorld
from tests.support.owner_inbox_test_type import CodeType


async def reply(world: ChatWorld, ref, text: str, user: str = OWNER):
    return await world.chat.answer_reply(user, OWNER_ACCOUNT, ref.platform, ref.channel_id, ref.message_id, text)


async def state_of(world: ChatWorld, source: str) -> OwnerInboxState:
    return (await world.item(source)).state


async def test_numbers_accept_those_entries_and_the_digest_is_redrawn():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1", "n2", "n3")

    answer = await reply(world, ref, "1 3")

    assert answer == "Done: 1, 3."
    assert [await state_of(world, s) for s in ("n1", "n2", "n3")] == [
        OwnerInboxState.DONE, OwnerInboxState.PROPOSED, OwnerInboxState.DONE]
    text = world.latest_text(ref)
    assert text.count("✓ Accepted") == 2 and "— Accept  To Cabinet" in text


async def test_the_cabinet_word_and_numbers_defer():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1", "n2")
    assert await reply(world, ref, "Cabinet 2") == "Done: 2."
    assert await state_of(world, "n2") is OwnerInboxState.DEFERRED
    assert "In the Cabinet" in world.latest_text(ref)


async def test_an_unknown_form_gets_the_form_line_and_nothing_is_decided():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1")
    for text in ("2: call dad", "thanks", "7"):
        answer = await reply(world, ref, text)
        assert answer.startswith("I take numbers to accept") and answer.endswith("Nothing was decided.")
    assert await state_of(world, "n1") is OwnerInboxState.PROPOSED


async def test_a_stale_number_gets_the_stale_line():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1", "n2")
    item = await world.item("n1")
    await world.service.decide(item.item_id, 1, "discard", InboxSurface.CABINET, user_id=OWNER)

    answer = await reply(world, ref, "1 2")

    assert answer == "Done: 2.\nAlready changed, nothing done for: 1."


async def test_a_reply_to_an_unknown_message_or_another_users_digest_is_not_ours():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1")
    assert await world.chat.answer_reply(OWNER, OWNER_ACCOUNT, "slack", "D001", "1.1", "1") is None
    assert await reply(world, ref, "1", user=OTHER) is None
    assert await state_of(world, "n1") is OwnerInboxState.PROPOSED


async def test_a_number_on_a_failed_entry_retries_it():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    world.voice.process_fails = True
    for _ in range(3):
        result = await world.service.run(OWNER, [VOICE])
    await world.digests.deliver(result)
    ref = world.notifier.refs[0]

    assert await reply(world, ref, "1") == "Done: 1."

    assert await state_of(world, "n1") in (OwnerInboxState.RECEIVED, OwnerInboxState.PENDING)
    assert "Processing…" in world.latest_text(ref)


async def test_a_number_never_accepts_an_entry_that_was_shown_cut_and_points_to_the_cabinet():
    world = ChatWorld()
    await world.pending("short note", "n1", occurred=world.now - timedelta(minutes=9))
    await world.pending("w" * 3500, "n2", occurred=world.now - timedelta(minutes=8))
    await world.digests.deliver(await world.run_once())
    ref = world.notifier.refs[0]

    answer = await reply(world, ref, "1 2")

    assert await state_of(world, "n1") is OwnerInboxState.DONE
    assert await state_of(world, "n2") is OwnerInboxState.PROPOSED
    assert "Not accepted: 2" in answer and "Cabinet" in answer
    # the owner can still defer it
    assert await reply(world, ref, "cabinet 2") == "Done: 2."
    assert await state_of(world, "n2") is OwnerInboxState.DEFERRED


async def test_the_picker_lists_only_kinds_with_pending_items_in_registration_order():
    world = ChatWorld()
    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") == "Nothing is waiting in your inbox."
    await world.pending("call dad", "n1")
    await world.pending("a note", "n2")
    await world.pending("from an assistant", "m1", MEMORY)

    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") is None

    [(ref, selection)] = world.poster.posted
    assert [(r.id, r.label) for r in selection.rows] == [(VOICE, "Voice notes (2)"), (MEMORY, "From your assistants (1)")]
    assert selection.binding.kind == "owner_inbox_pick"
    showing = await world.ledger.get(selection.binding.id)
    assert showing.kind is ShowingKind.PICKER and showing.ref == ref
    assert showing.purge_after == world.now + timedelta(days=30)


async def test_one_pending_kind_still_shows_a_picker():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") is None
    assert [r.id for r in world.poster.posted[0][1].rows] == [VOICE]


async def test_a_picker_reply_with_a_number_or_the_all_word_runs_the_picked_kinds_and_posts_one_digest():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.pending("from an assistant", "m1", MEMORY)
    await world.chat.picker(OWNER, OWNER_ACCOUNT, "telegram", "1001")
    ref = world.poster.posted[0][0]

    assert await reply(world, ref, "1") == "Done, see below."
    assert len(world.notifier.posted) == 1 and await state_of(world, "n1") is OwnerInboxState.PROPOSED
    assert (await world.item("m1", MEMORY)).state is OwnerInboxState.PENDING

    assert await reply(world, ref, "ALL") == "Done, see below."
    assert len(world.notifier.posted) == 2 and (await world.item("m1", MEMORY)).state is OwnerInboxState.PROPOSED
    assert [note for _, note, _ in world.poster.shown][:2] == ["Processing: Voice notes…", "Done, see below."]


async def test_a_picker_reply_that_names_no_kind_gets_the_picker_form_line():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001")
    ref = world.poster.posted[0][0]
    assert (await reply(world, ref, "banana")).startswith("I take the numbers of the kinds")
    assert world.notifier.posted == []


async def test_a_stale_picker_runs_whatever_is_pending_now_and_says_nothing_new_when_nothing_is():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001")
    ref = world.poster.posted[0][0]
    await world.run_once()                       # the item is proposed meanwhile: nothing is pending now
    assert await reply(world, ref, "1") == "Nothing new."


async def test_status_counts_per_kind_and_state_and_the_next_run_in_the_owners_zone():
    world = ChatWorld(voice=CodeType(VOICE), memory=CodeType(MEMORY))
    await world.pending("call dad", "n1")
    await world.pending("a note", "n2")
    await world.run_once()
    await world.pending("third", "n3")
    await world.service.decide((await world.item("n1")).item_id, 1, "defer", InboxSurface.CABINET, user_id=OWNER)
    await world.inbox.repo.set_due(OWNER, VOICE, datetime(2026, 12, 11, 8, 30, tzinfo=timezone.utc))

    lines = (await world.chat.status(OWNER, OWNER_ACCOUNT)).split("\n")

    assert lines[0] == "Voice notes: 1 waiting, 1 proposed, 1 in the Cabinet, 0 failed. Next run: 2026-12-11 08:30."
    assert lines[1] == "From your assistants: 0 waiting, 0 proposed, 0 in the Cabinet, 0 failed. Next run: no scheduled run."


async def test_other_users_items_are_not_counted_or_picked():
    world = ChatWorld()
    await world.pending("clara's note", "c1", user=OTHER, account=OTHER_ACCOUNT)
    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") == "Nothing is waiting in your inbox."
