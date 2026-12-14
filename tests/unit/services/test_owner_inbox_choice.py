"""The owner inbox's choice handler (VOICE_NOTES_RFC §9.7): the picker's OK. Over the real service and stores
(`ChatWorld`); the click handler acts for the resolved clicker."""
from datetime import timezone, datetime

from src.domain.interactive_binding import InteractiveBinding
from src.domain.interactive_choice import InteractiveChoice
from src.domain.messaging import MessageRef
from src.domain.owner_inbox import OwnerInboxState
from tests.support.owner_inbox_chat_world import (
    MEMORY, OTHER, OTHER_ACCOUNT, OWNER, OWNER_ACCOUNT, VOICE, ChatWorld)

AT = datetime(2026, 12, 10, 8, 35, tzinfo=timezone.utc)


def press(binding: InteractiveBinding, option: str, ref: MessageRef, selected=()) -> InteractiveChoice:
    return InteractiveChoice(binding=binding, option_id=option, platform=ref.platform, platform_user_id="U001",
                             message_ref=ref, at=AT, selected=tuple(selected))


async def _picker(world: ChatWorld):
    await world.pending("call dad", "n1")
    await world.pending("from an assistant", "m1", MEMORY)
    await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001")
    return world.poster.posted[0]


async def test_picker_ok_queues_only_the_ticked_kinds_and_says_so_on_the_picker():
    world = ChatWorld()
    ref, selection = await _picker(world)

    assert await world.pick_choice.handle(press(selection.binding, "ok", ref, [MEMORY]), OWNER, OWNER_ACCOUNT) is None

    assert [b["type_id"] for kind, b in world.tasks.worker_tasks() if kind == "owner_inbox_process"] == [MEMORY]
    assert (await world.item("n1")).state is OwnerInboxState.PENDING
    assert [note for _, note, _ in world.poster.shown] == [
        "Handing memory_submission to me now: I will go through them in this chat in a moment."]


async def test_picker_ok_with_nothing_ticked_keeps_the_controls_with_the_note():
    world = ChatWorld()
    ref, selection = await _picker(world)
    await world.pick_choice.handle(press(selection.binding, "ok", ref), OWNER, OWNER_ACCOUNT)
    assert world.poster.shown == [(ref, "Pick at least one kind.", True)]
    assert world.notifier.posted == []


async def test_a_picker_of_another_user_or_an_unknown_one_is_ignored():
    world = ChatWorld()
    ref, selection = await _picker(world)
    await world.pick_choice.handle(press(selection.binding, "ok", ref, [VOICE]), OTHER, OTHER_ACCOUNT)
    await world.pick_choice.handle(press(InteractiveBinding(kind="owner_inbox_pick", id="nope"), "ok", ref, [VOICE]),
                                   OWNER, OWNER_ACCOUNT)
    assert world.poster.shown == [] and world.notifier.posted == []
    assert (await world.item("n1")).state is OwnerInboxState.PENDING


async def test_picker_ok_queues_only_the_ticked_kinds_runs_and_hands_nothing_in_the_press():
    world = ChatWorld()
    ref, selection = await _picker(world)

    assert await world.pick_choice.handle(press(selection.binding, "ok", ref, [MEMORY]), OWNER, OWNER_ACCOUNT) is None

    assert [b for kind, b in world.tasks.worker_tasks() if kind == "owner_inbox_process"] == [
        {"task_type": "owner_inbox_process", "user_id": OWNER, "type_id": MEMORY}]
    assert (await world.item("m1", MEMORY)).state is OwnerInboxState.PENDING
    assert world.memory.executed == [] and [keep for _, _, keep in world.poster.shown] == [False]
