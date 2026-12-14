"""OwnerInboxCabinet (VOICE_NOTES_RFC §9.8): the Inbox tab's lists and decisions over the real service, stores, digest
and decisions seam (`ChatWorld`). Invented cast: `usr-1` Alex owns the inbox, `usr-2` Clara is another user."""
from datetime import timedelta

from src.domain.owner_inbox import MAX_ATTEMPTS, OwnerInboxState
from src.domain.owner_inbox_cabinet_view import CabinetAnswerResult
from src.domain.owner_inbox_proposal import InboxSurface
from src.services.owner_inbox_cabinet import OwnerInboxCabinet
from tests.support.owner_inbox_chat_world import MEMORY, OTHER, OWNER, VOICE, ChatWorld


def cabinet_of(world: ChatWorld) -> OwnerInboxCabinet:
    return OwnerInboxCabinet(world.inbox.repo, world.types, world.decisions, world.service)


async def failed_item(world: ChatWorld, source: str = "n1"):
    await world.pending("call dad", source)
    world.voice.process_fails = True
    for _ in range(MAX_ATTEMPTS):
        await world.service.run(OWNER, [VOICE])
    item = await world.item(source)
    assert item.state is OwnerInboxState.FAILED
    return item


# ------------------------------------------------------------------------------------------------ the lists

async def test_open_items_are_newest_first_across_two_types_each_rendered_by_its_type():
    world = ChatWorld()
    await world.pending("call dad", "n1", occurred=world.now - timedelta(minutes=30))
    await world.service.run(OWNER, [VOICE])
    world.now += timedelta(minutes=1)
    await world.pending("roofing felt (10 m²) priced and ordered", "m1", type_id=MEMORY)
    await world.service.run(OWNER, [MEMORY])

    entries = await cabinet_of(world).open_items(OWNER)

    assert [(e.type_id, e.state) for e in entries] == [(MEMORY, "proposed"), (VOICE, "proposed")]
    assert entries[1].lines == ("call dad", "Keep this note (1)")
    assert entries[0].controls == ("accept", "discard") and entries[0].revision == 1


async def test_a_failed_item_is_listed_with_retry_first_and_another_users_items_are_not():
    world = ChatWorld()
    await failed_item(world)
    await world.pending("call dad", "c1", user=OTHER, account="acc-2")

    entries = await cabinet_of(world).open_items(OWNER)

    assert [(e.state, e.controls, e.failed_step) for e in entries] == [("failed", ("retry", "discard"), "process")]


async def test_a_render_that_raises_leaves_the_item_listed_with_no_lines():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.service.run(OWNER, [VOICE])
    world.voice.render_fails = True

    entries = await cabinet_of(world).open_items(OWNER)

    assert [(e.lines, e.controls) for e in entries] == [((), ("accept", "discard"))]


async def test_an_item_of_an_unregistered_type_is_skipped():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.service.run(OWNER, [VOICE])
    cabinet = OwnerInboxCabinet(world.inbox.repo, {MEMORY: world.types[MEMORY]}, world.decisions, world.service)

    assert await cabinet.open_items(OWNER) == []


async def test_the_decided_list_holds_done_discarded_expired_and_accepted_items_not_open_ones():
    world = ChatWorld()
    await world.pending("call dad", "late")
    await world.service.run(OWNER, [VOICE])
    late = await world.item("late")
    await world.decisions.decide(late.item_id, 1, "defer", InboxSurface.CHAT, user_id=OWNER)
    world.now += timedelta(days=90)
    await world.service.tick(world.now)                  # the deferred item expires
    for n, source in enumerate(("done", "gone", "waits", "open")):
        await world.pending("call dad", source, occurred=world.now - timedelta(minutes=10 - n))
    await world.service.run(OWNER, [VOICE])
    ids = {s: (await world.item(s)) for s in ("done", "gone", "waits", "open")}
    await world.decisions.decide(ids["done"].item_id, 1, "accept", InboxSurface.CHAT, user_id=OWNER)
    await world.decisions.decide(ids["gone"].item_id, 1, "discard", InboxSurface.CABINET, user_id=OWNER)

    async def does_nothing(items, decision):
        return {}

    world.voice.execute = does_nothing                   # an accepted item that has not been executed yet
    await world.decisions.decide(ids["waits"].item_id, 1, "accept", InboxSurface.CHAT, user_id=OWNER)
    cabinet = cabinet_of(world)

    decided = await cabinet.decided_items(OWNER)

    assert {(e.item_id, e.state) for e in decided} == {
        (late.item_id, "expired"), (ids["done"].item_id, "done"), (ids["gone"].item_id, "discarded"),
        (ids["waits"].item_id, "accepted")}
    assert all(e.controls == () for e in decided)
    by_id = {e.item_id: e for e in decided}
    assert (by_id[ids["gone"].item_id].decision_option, by_id[ids["gone"].item_id].decision_surface) == (
        "discard", "cabinet")
    assert [e.item_id for e in await cabinet.open_items(OWNER)] == [ids["open"].item_id]


# ------------------------------------------------------------------------------------------------ decisions

async def test_accept_from_the_cabinet_finishes_the_item_and_redraws_the_digest_that_showed_it():
    world = ChatWorld()
    ref, _ = await world.digest_of_run("n1")
    item = await world.item("n1")
    posted = len(world.notifier.posted)

    answer = await cabinet_of(world).decide(OWNER, item.item_id, item.revision, "accept")

    assert (answer.result, answer.state) == (CabinetAnswerResult.APPLIED, "done")
    assert (await world.item("n1")).state is OwnerInboxState.DONE
    assert "✓ Accepted" in world.latest_text(ref) and ref in world.notifier.edits
    assert len(world.notifier.posted) == posted


async def test_discard_on_a_proposed_and_on_a_failed_item_discards_it():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.service.run(OWNER, [VOICE])
    proposed = await world.item("n1")
    failed = await failed_item(world, "n2")
    cabinet = cabinet_of(world)

    first = await cabinet.decide(OWNER, proposed.item_id, proposed.revision, "discard")
    second = await cabinet.decide(OWNER, failed.item_id, failed.revision, "discard")

    assert (first.state, second.state) == ("discarded", "discarded")


async def test_retry_on_a_failed_item_puts_it_back_to_the_failed_steps_state():
    world = ChatWorld()
    failed = await failed_item(world)

    answer = await cabinet_of(world).decide(OWNER, failed.item_id, failed.revision, "retry")

    assert (answer.result, answer.state) == (CabinetAnswerResult.APPLIED, "pending")
    assert (await world.item("n1")).failed_step is None


async def test_a_stale_revision_changes_nothing():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.service.run(OWNER, [VOICE])
    item = await world.item("n1")

    answer = await cabinet_of(world).decide(OWNER, item.item_id, item.revision + 1, "accept")

    assert answer.result is CabinetAnswerResult.STALE
    assert (await world.item("n1")).state is OwnerInboxState.PROPOSED


async def test_an_item_decided_in_chat_meanwhile_answers_stale():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.service.run(OWNER, [VOICE])
    item = await world.item("n1")
    await world.decisions.decide(item.item_id, item.revision, "accept", InboxSurface.CHAT, user_id=OWNER)

    answer = await cabinet_of(world).decide(OWNER, item.item_id, item.revision, "discard")

    assert answer.result is CabinetAnswerResult.STALE
    assert (await world.item("n1")).state is OwnerInboxState.DONE


async def test_another_users_item_and_an_unknown_id_change_nothing():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.service.run(OWNER, [VOICE])
    item = await world.item("n1")
    cabinet = cabinet_of(world)

    other = await cabinet.decide(OTHER, item.item_id, item.revision, "discard")
    unknown = await cabinet.decide(OWNER, "i-unknown", 1, "accept")

    assert (other.result, unknown.result) == (CabinetAnswerResult.OTHER_USER, CabinetAnswerResult.NOT_FOUND)
    assert (await world.item("n1")).state is OwnerInboxState.PROPOSED


async def test_defer_edit_and_a_made_up_option_are_invalid_and_change_nothing():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.service.run(OWNER, [VOICE])
    item = await world.item("n1")
    cabinet = cabinet_of(world)

    answers = [await cabinet.decide(OWNER, item.item_id, item.revision, option)
               for option in ("defer", "edit", "retry", "approve")]

    assert [a.result for a in answers] == [CabinetAnswerResult.INVALID] * 4
    assert (await world.item("n1")).state is OwnerInboxState.PROPOSED
