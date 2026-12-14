"""The two choice handlers of the owner inbox (VOICE_NOTES_RFC §9.6, §9.7): a digest button press and the picker's OK.
Over the real service and stores (`ChatWorld`); the click handler decides for the resolved clicker."""
from datetime import timezone, datetime

from src.domain.interactive_binding import InteractiveBinding
from src.domain.interactive_choice import InteractiveChoice
from src.domain.messaging import MessageRef
from src.domain.owner_inbox import OwnerInboxState
from src.domain.owner_inbox_digest import InboxDigest, item_binding
from tests.support.owner_inbox_chat_world import (
    MEMORY, OTHER, OTHER_ACCOUNT, OWNER, OWNER_ACCOUNT, VOICE, ChatWorld)

AT = datetime(2026, 12, 10, 8, 35, tzinfo=timezone.utc)


def press(binding: InteractiveBinding, option: str, ref: MessageRef, selected=()) -> InteractiveChoice:
    return InteractiveChoice(binding=binding, option_id=option, platform=ref.platform, platform_user_id="U001",
                             message_ref=ref, at=AT, selected=tuple(selected))


async def test_a_digest_press_applies_the_decision_and_redraws_the_digest():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1", "n2")
    item = await world.item("n1")

    outcome = await world.choice.handle(press(item_binding(item.item_id, 1), "accept", ref), OWNER, OWNER_ACCOUNT)

    assert outcome is None
    assert (await world.item("n1")).state is OwnerInboxState.DONE
    digest = InboxDigest.from_data(world.notifier.latest[ref].data)
    assert digest.entries[0].outcome == "✓ Accepted" and digest.entries[1].options


async def test_another_users_press_changes_nothing():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1")
    item = await world.item("n1")
    await world.choice.handle(press(item_binding(item.item_id, 1), "accept", ref), OTHER, OTHER_ACCOUNT)
    assert (await world.item("n1")).state is OwnerInboxState.PROPOSED
    assert world.notifier.edits == []


async def test_a_stale_press_changes_nothing():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1")
    item = await world.item("n1")
    await world.choice.handle(press(item_binding(item.item_id, 0), "accept", ref), OWNER, OWNER_ACCOUNT)
    assert (await world.item("n1")).state is OwnerInboxState.PROPOSED


async def test_a_malformed_binding_is_ignored():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1")
    binding = InteractiveBinding(kind="owner_inbox", id="no-revision")
    assert await world.choice.handle(press(binding, "accept", ref), OWNER, OWNER_ACCOUNT) is None


async def _picker(world: ChatWorld):
    await world.pending("call dad", "n1")
    await world.pending("from an assistant", "m1", MEMORY)
    await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001")
    return world.poster.posted[0]


async def test_picker_ok_runs_only_the_ticked_kinds():
    world = ChatWorld()
    ref, selection = await _picker(world)

    assert await world.pick_choice.handle(press(selection.binding, "ok", ref, [MEMORY]), OWNER, OWNER_ACCOUNT) is None

    assert (await world.item("m1", MEMORY)).state is OwnerInboxState.PROPOSED
    assert (await world.item("n1")).state is OwnerInboxState.PENDING
    assert len(world.notifier.posted) == 1
    assert [note for _, note, _ in world.poster.shown] == ["Processing: From your assistants…", "Done, see below."]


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
