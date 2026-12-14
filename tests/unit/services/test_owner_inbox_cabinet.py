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


# ------------------------------------------------------------------------------------------------ waiting to be processed

async def received(world: ChatWorld, source: str, type_id: str = VOICE) -> str:
    """An item that arrived and is not prepared yet (`received`)."""
    await world.service.receive(type_id, OWNER, OWNER_ACCOUNT, source, {"text": "call dad"},
                                world.now - timedelta(minutes=2), f"h-{source}")
    return item_id_for(OWNER, type_id, source)


def process_tasks(world: ChatWorld):
    return [body for task_type, body in world.tasks.worker_tasks() if task_type == "owner_inbox_process"]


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
