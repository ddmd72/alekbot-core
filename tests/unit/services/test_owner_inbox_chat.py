"""OwnerInboxChat (VOICE_NOTES_RFC §9.7): the picker reply intake, `$inbox`, `$inbox status`. Over the real service and
stores (`ChatWorld`); nothing is written to any session."""
from datetime import datetime, timedelta, timezone

from src.domain.owner_inbox import OwnerInboxState
from tests.support.owner_inbox_chat_world import MEMORY, OTHER, OTHER_ACCOUNT, OWNER, OWNER_ACCOUNT, VOICE, ChatWorld
from tests.support.owner_inbox_test_type import CodeType


async def reply(world: ChatWorld, ref, text: str, user: str = OWNER):
    return await world.chat.answer_reply(user, OWNER_ACCOUNT, ref.platform, ref.channel_id, ref.message_id, text)


async def state_of(world: ChatWorld, source: str) -> OwnerInboxState:
    return (await world.item(source)).state


async def test_the_picker_lists_only_kinds_with_pending_items_in_registration_order():
    world = ChatWorld()
    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") == "Nothing is waiting in your inbox."
    await world.pending("call dad", "n1")
    await world.pending("a note", "n2")
    await world.pending("from an assistant", "m1", MEMORY)

    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") is None

    [(ref, selection)] = world.poster.posted
    # the voice note's localized name; a type with no name of its own (the test's memory type) shows its id (§9.7)
    assert [(r.id, r.label) for r in selection.rows] == [(VOICE, "Voice notes (2)"), (MEMORY, "memory_submission (1)")]
    assert selection.binding.kind == "owner_inbox_pick"
    showing = await world.ledger.get(selection.binding.id)
    assert showing.ref == ref and [(r.number, r.type_id) for r in showing.rows] == [(1, VOICE), (2, MEMORY)]
    assert showing.purge_after == world.now + timedelta(days=30)


async def test_one_pending_kind_still_shows_a_picker():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") is None
    assert [r.id for r in world.poster.posted[0][1].rows] == [VOICE]


async def test_a_picker_reply_with_a_number_or_the_all_word_queues_the_picked_kinds():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.pending("from an assistant", "m1", MEMORY)
    await world.chat.picker(OWNER, OWNER_ACCOUNT, "telegram", "1001")
    ref = world.poster.posted[0][0]

    one = await reply(world, ref, "1")
    assert one == "Handing Voice notes to me now: I will go through them in this chat in a moment."
    assert [b["type_id"] for b in _process_tasks(world)] == [VOICE]

    every = await reply(world, ref, "ALL")
    assert every == ("Handing Voice notes, memory_submission to me now: I will go through them in this chat in a "
                     "moment.")
    assert sorted(b["type_id"] for b in _process_tasks(world)) == [MEMORY, VOICE]     # one run per kind (task names)
    assert {await state_of(world, "n1"), (await world.item("m1", MEMORY)).state} == {OwnerInboxState.PENDING}
    assert [note for _, note, _ in world.poster.shown][:2] == [one, every]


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
    await world.run_once()                                  # n1 and n2 handed: no longer counted
    await world.pending("third", "n3")
    await world.inbox.repo.set_due(OWNER, VOICE, datetime(2026, 12, 11, 8, 30, tzinfo=timezone.utc))

    lines = (await world.chat.status(OWNER, OWNER_ACCOUNT)).split("\n")

    assert lines[0] == "Voice notes: 1 new, 0 failed. Next run: 2026-12-11 08:30."
    assert lines[1] == "memory_submission: 0 new, 0 failed. Next run: no scheduled run."


async def test_other_users_items_are_not_counted_or_picked():
    world = ChatWorld()
    await world.pending("clara's note", "c1", user=OTHER, account=OTHER_ACCOUNT)
    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") == "Nothing is waiting in your inbox."


# ------------------------------------------------------------------------------------------------ phase 2: the picker queues

def _ui(message) -> str:
    from src.locales import en
    return en.UI_STRINGS[message.value]


def _process_tasks(world: ChatWorld):
    return [body for kind, body in world.tasks.worker_tasks() if kind == "owner_inbox_process"]


async def test_a_picker_reply_queues_the_picked_kinds_runs_and_runs_nothing_in_the_request():
    from src.domain.ui_messages import UIMessage
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.pending("from an assistant", "m1", MEMORY)
    await world.chat.picker(OWNER, OWNER_ACCOUNT, "telegram", "1001")
    ref = world.poster.posted[0][0]

    answer = await reply(world, ref, "1")

    assert answer == _ui(UIMessage.OWNER_INBOX_PICKER_QUEUED).format(types=_ui(UIMessage.OWNER_INBOX_TYPE_VOICE_NOTE))
    assert _process_tasks(world) == [{"task_type": "owner_inbox_process", "user_id": OWNER, "type_id": VOICE}]
    assert await state_of(world, "n1") is OwnerInboxState.PENDING and world.voice.executed == []
    assert world.poster.shown == [(ref, answer, False)]


async def test_the_all_word_queues_every_kind_with_new_items_and_a_kind_with_none_is_nothing_new():
    from src.domain.ui_messages import UIMessage
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.pending("from an assistant", "m1", MEMORY)
    await world.chat.picker(OWNER, OWNER_ACCOUNT, "telegram", "1001")
    ref = world.poster.posted[0][0]

    await reply(world, ref, "all")
    await world.service.run(OWNER, [VOICE, MEMORY])
    again = await reply(world, ref, "all")

    assert sorted(b["type_id"] for b in _process_tasks(world)) == [MEMORY, VOICE]
    assert again == _ui(UIMessage.OWNER_INBOX_PICKER_NOTHING_NEW)


async def test_a_run_that_cannot_be_queued_says_the_inbox_is_unavailable(monkeypatch):
    from src.domain.ui_messages import UIMessage
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.chat.picker(OWNER, OWNER_ACCOUNT, "telegram", "1001")

    async def queue_down(*args, **kwargs):
        raise RuntimeError("queue unavailable")

    monkeypatch.setattr(world.queue, "enqueue_worker_task", queue_down)

    assert await reply(world, world.poster.posted[0][0], "1") == _ui(UIMessage.OWNER_INBOX_UNAVAILABLE)


async def test_a_reply_to_an_unknown_message_or_to_another_users_picker_is_not_ours():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.chat.picker(OWNER, OWNER_ACCOUNT, "telegram", "1001")
    ref = world.poster.posted[0][0]

    assert await world.chat.answer_reply(OWNER, OWNER_ACCOUNT, "telegram", "1001", "999", "1") is None
    assert await reply(world, ref, "1", user=OTHER) is None
    assert _process_tasks(world) == []


async def test_status_counts_the_new_and_the_failed_notes_and_the_next_run_in_the_owners_zone():
    from src.domain.owner_inbox import MAX_ATTEMPTS, InboxStep, attempt_failed
    from src.domain.ui_messages import UIMessage
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.pending("a note", "n2")
    await world.service.receive(VOICE, OWNER, OWNER_ACCOUNT, "n3", {"text": "x"}, world.now, "h-n3")
    for _ in range(MAX_ATTEMPTS):
        item = await world.item("n3")
        await world.inbox.repo.apply(attempt_failed(item, InboxStep.PREPARE, "prepare: RuntimeError", world.now))
    await world.inbox.repo.set_due(OWNER, VOICE, datetime(2026, 12, 11, 8, 30, tzinfo=timezone.utc))

    lines = (await world.chat.status(OWNER, OWNER_ACCOUNT)).split("\n")

    line = _ui(UIMessage.OWNER_INBOX_STATUS_LINE)
    assert lines == [
        line.format(type=_ui(UIMessage.OWNER_INBOX_TYPE_VOICE_NOTE), pending=2, failed=1, next="2026-12-11 08:30"),
        line.format(type=MEMORY, pending=0, failed=0, next=_ui(UIMessage.OWNER_INBOX_STATUS_NO_RUN))]
