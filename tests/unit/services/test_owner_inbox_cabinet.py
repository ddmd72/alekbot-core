"""OwnerInboxCabinet (VOICE_NOTES_RFC §9.8): the Inbox tab's lists and decisions over the real service, stores, digest
and decisions seam (`ChatWorld`). Invented cast: `usr-1` Alex owns the inbox, `usr-2` Clara is another user."""
from datetime import timedelta

from src.domain.owner_inbox import MAX_ATTEMPTS, OwnerInboxState, item_id_for
from src.domain.owner_inbox_cabinet_view import CabinetAnswerResult, CabinetProcessResult
from src.domain.owner_inbox_policy import InboxSchedule, InboxSettings
from src.domain.owner_inbox_proposal import InboxSurface
from src.services.owner_inbox_cabinet import OwnerInboxCabinet
from src.services.owner_inbox_worker_tasks import OwnerInboxProcessTask
from tests.support.owner_inbox_chat_world import MEMORY, OTHER, OWNER, OWNER_ACCOUNT, VOICE, ChatWorld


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


async def test_the_decided_list_holds_done_expired_and_accepted_items_not_open_or_discarded_ones():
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
    await world.decisions.decide(ids["done"].item_id, 1, "accept", InboxSurface.CABINET, user_id=OWNER)
    await world.decisions.decide(ids["gone"].item_id, 1, "discard", InboxSurface.CABINET, user_id=OWNER)

    async def does_nothing(items, decision):
        return {}

    world.voice.execute = does_nothing                   # an accepted item that has not been executed yet
    await world.decisions.decide(ids["waits"].item_id, 1, "accept", InboxSurface.CHAT, user_id=OWNER)
    cabinet = cabinet_of(world)

    decided = await cabinet.decided_items(OWNER)

    assert sorted((e.item_id, e.state) for e in decided) == sorted([
        (late.item_id, "expired"), (ids["done"].item_id, "done"), (ids["waits"].item_id, "accepted")])
    assert (await world.item("gone")).state is OwnerInboxState.DISCARDED       # decided, stored, and listed nowhere
    assert all(e.controls == () for e in decided)
    by_id = {e.item_id: e for e in decided}
    assert [(by_id[ids[s].item_id].decision_option, by_id[ids[s].item_id].decision_surface) for s in ("done", "waits")] == [
        ("accept", "cabinet"), ("accept", "chat")]
    assert [e.item_id for e in await cabinet.open_items(OWNER)] == [ids["open"].item_id]


async def test_a_discarded_item_is_in_no_list_of_the_tab_and_stays_stored():
    world = ChatWorld()
    for source in ("n1", "n2", "kept"):
        await world.pending("call dad", source)
    await world.service.run(OWNER, [VOICE])
    failed = await failed_item(world, "n3")
    cabinet = cabinet_of(world)
    first, second, kept = [await world.item(s) for s in ("n1", "n2", "kept")]
    await cabinet.decide(OWNER, first.item_id, first.revision, "discard")
    await world.decisions.decide(second.item_id, second.revision, "discard", InboxSurface.CHAT, user_id=OWNER)
    await cabinet.decide(OWNER, failed.item_id, failed.revision, "discard")
    await cabinet.decide(OWNER, kept.item_id, kept.revision, "accept")

    listed = ([e.item_id for e in await cabinet.open_items(OWNER)], [e.item_id for e in await cabinet.decided_items(OWNER)],
              await cabinet.waiting_items(OWNER))

    assert listed == ([], [kept.item_id], [])
    assert {(await world.item(s)).state for s in ("n1", "n2", "n3")} == {OwnerInboxState.DISCARDED}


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



# ------------------------------------------------------------------------------------------------ waiting to be processed

async def received(world: ChatWorld, source: str, type_id: str = VOICE) -> str:
    """An item that arrived and is not prepared yet (`received`)."""
    await world.service.receive(type_id, OWNER, OWNER_ACCOUNT, source, {"text": "call dad"},
                                world.now - timedelta(minutes=2), f"h-{source}")
    return item_id_for(OWNER, type_id, source)


def process_tasks(world: ChatWorld):
    return [body for task_type, body in world.tasks.worker_tasks() if task_type == "owner_inbox_process"]


async def test_items_not_processed_yet_are_grouped_by_type_with_the_next_run_and_processed_ones_are_not():
    world = ChatWorld()
    world.memory.settings = InboxSettings(schedule=InboxSchedule.ON_DEMAND)
    await world.pending("call dad", "done")
    await world.service.run(OWNER, [VOICE])                   # proposed: listed to decide, not as waiting
    gone = await world.item("done")
    await world.decisions.decide(gone.item_id, gone.revision, "accept", InboxSurface.CHAT, user_id=OWNER)
    world.now += timedelta(minutes=1)
    older = await world.pending("call dad", "n1")
    world.now += timedelta(minutes=1)
    newer = await received(world, "n2")
    memory = await world.pending("Lukas Weber owns the Q3 budget", "m1", type_id=MEMORY)
    await world.pending("call dad", "c1", user=OTHER, account="acc-2")
    await world.service.tick(world.now)                       # the tick stores each pair's next run

    groups = await cabinet_of(world).waiting_items(OWNER)

    voice_due = (await world.inbox.repo.schedule(OWNER, VOICE)).due_at
    assert voice_due is not None and voice_due > world.now
    assert [(g.type_id, g.next_run_at) for g in groups] == [(VOICE, voice_due), (MEMORY, None)]
    assert [(i.item_id, i.state) for i in groups[0].items] == [(newer, "received"), (older.item_id, "pending")]
    assert [i.item_id for i in groups[1].items] == [memory.item_id]
    assert groups[0].items[1].received_at == older.received_at
    assert [e.item_id for e in await cabinet_of(world).open_items(OWNER)] == []      # done: decided, not open


async def test_a_type_with_nothing_waiting_has_no_group():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.service.run(OWNER, [VOICE])

    assert await cabinet_of(world).waiting_items(OWNER) == []


async def test_process_now_queues_one_run_whose_task_proposes_the_items_and_posts_one_digest():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.pending("call dad", "n2")
    cabinet = cabinet_of(world)

    result = await cabinet.process_now(OWNER, VOICE)

    assert result is CabinetProcessResult.STARTED
    [body] = process_tasks(world)
    assert body == {"task_type": "owner_inbox_process", "user_id": OWNER, "type_id": VOICE, "item_ids": []}
    runner = OwnerInboxProcessTask(service=world.service, deliver_run=world.digests.deliver_run)
    answer, status = await runner({k: v for k, v in body.items() if k != "task_type"}, {})
    assert (status, answer["proposed"]) == (200, 2)
    assert {(await world.item(s)).state for s in ("n1", "n2")} == {OwnerInboxState.PROPOSED}
    assert len(world.notifier.posted) == 1
    assert await cabinet.waiting_items(OWNER) == []


async def test_two_presses_in_one_second_queue_one_run():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    cabinet = cabinet_of(world)

    answers = [await cabinet.process_now(OWNER, VOICE), await cabinet.process_now(OWNER, VOICE)]

    assert answers == [CabinetProcessResult.STARTED] * 2 and len(process_tasks(world)) == 1


async def test_process_now_with_nothing_ready_or_an_unknown_type_queues_nothing():
    world = ChatWorld()
    await received(world, "n1")                               # still being prepared: nothing a run would take
    await world.pending("call dad", "c1", user=OTHER, account="acc-2")
    cabinet = cabinet_of(world)

    answers = [await cabinet.process_now(OWNER, VOICE), await cabinet.process_now(OWNER, MEMORY),
               await cabinet.process_now(OWNER, "bank_transaction")]

    assert answers == [CabinetProcessResult.NOTHING, CabinetProcessResult.NOTHING, CabinetProcessResult.UNKNOWN_TYPE]
    assert process_tasks(world) == []


async def test_a_run_that_cannot_be_queued_is_not_started(monkeypatch):
    world = ChatWorld()
    await world.pending("call dad", "n1")

    async def queue_down(*args, **kwargs):
        raise RuntimeError("queue unavailable")

    monkeypatch.setattr(world.queue, "enqueue_worker_task", queue_down)

    assert await cabinet_of(world).process_now(OWNER, VOICE) is CabinetProcessResult.NOT_STARTED
    assert (await world.item("n1")).state is OwnerInboxState.PENDING
