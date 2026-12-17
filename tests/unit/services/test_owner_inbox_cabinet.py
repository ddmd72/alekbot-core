"""OwnerInboxCabinet (VOICE_NOTES_RFC §9.8): the Inbox tab's notes list, Process now and Retry over the real service
and stores (`ChatWorld`). Invented cast: `usr-1` Alex owns the inbox, `usr-2` Clara is another user."""
from datetime import timedelta

from src.domain.owner_inbox import RUN_LOCK_FOR, InboxRunSummary, OwnerInboxState, item_id_for
from src.domain.owner_inbox_cabinet_view import BoxRun, BoxRunState, CabinetBox, CabinetProcessResult, InboxCard
from src.services.owner_inbox_cabinet import OwnerInboxCabinet
from src.services.owner_inbox_worker_tasks import OwnerInboxProcessTask
from tests.support.owner_inbox_chat_world import MEMORY, NOW, OTHER, OWNER, OWNER_ACCOUNT, VOICE, ChatWorld


def cabinet_of(world: ChatWorld) -> OwnerInboxCabinet:
    return OwnerInboxCabinet(world.inbox.repo, world.types, world.service, world.settings)


# ------------------------------------------------------------------------------------------------ waiting to be processed

async def received(world: ChatWorld, source: str, type_id: str = VOICE) -> str:
    """An item that arrived and is not prepared yet (`received`)."""
    await world.service.receive(type_id, OWNER, OWNER_ACCOUNT, source, {"text": "call dad"},
                                world.now - timedelta(minutes=2), f"h-{source}")
    return item_id_for(OWNER, type_id, source)


def process_tasks(world: ChatWorld):
    return [body for task_type, body in world.tasks.worker_tasks() if task_type == "owner_inbox_process"]


async def test_process_now_queues_one_run_whose_task_hands_every_new_note_on():
    world = ChatWorld()
    first = await world.pending("call dad", "n1")
    second = await world.pending("call dad", "n2")
    cabinet = cabinet_of(world)

    result = await cabinet.process_now(OWNER, VOICE)

    assert result is CabinetProcessResult.STARTED
    [body] = process_tasks(world)
    assert body == {"task_type": "owner_inbox_process", "user_id": OWNER, "type_id": VOICE}
    runner = OwnerInboxProcessTask(service=world.service)
    answer, status = await runner({k: v for k, v in body.items() if k != "task_type"}, {})
    assert (status, answer["handed"]) == (200, 2)
    assert {(await world.item(s)).state for s in ("n1", "n2")} == {OwnerInboxState.DONE}
    assert sorted(world.voice.executed) == sorted([first.item_id, second.item_id])
    assert {n.status.value for n in await cabinet.notes(OWNER)} == {"handed"}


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


# ------------------------------------------------------------------------------------------------ the notes list (phase 2)

async def failed_note(world: ChatWorld, source: str, user: str = OWNER) -> str:
    """A note whose prepare failed MAX_ATTEMPTS times (`failed` at `prepare`)."""
    from src.domain.owner_inbox import MAX_ATTEMPTS, InboxStep, attempt_failed
    await world.service.receive(VOICE, user, f"acc-{user[-1]}", source, {"text": "call dad"},
                                world.now - timedelta(minutes=3), f"h-{source}")
    for _ in range(MAX_ATTEMPTS):
        item = await world.item(source, user=user)
        assert await world.inbox.repo.apply(attempt_failed(item, InboxStep.PREPARE, "prepare: RuntimeError", world.now))
    return item_id_for(user, VOICE, source)


async def test_the_notes_list_has_each_status_newest_first_and_never_another_users_or_a_discarded_note():
    world = ChatWorld()
    await world.pending("call dad", "handed", occurred=world.now - timedelta(minutes=40))
    await world.service.run(OWNER, [VOICE])
    world.now += timedelta(minutes=1)
    new = await world.pending("roofing felt (10 m²) priced and ordered", "new", occurred=world.now - timedelta(minutes=30))
    being_prepared = await received(world, "processing")
    failed = await failed_note(world, "failed")
    await world.pending("call dad", "clara", user=OTHER, account="acc-2")
    world.voice.prepare = _discarding                     # type: ignore[method-assign]
    await received(world, "empty")
    await world.service.prepare(item_id_for(OWNER, VOICE, "empty"))
    await world.inbox.repo.set_due(OWNER, VOICE, world.now + timedelta(hours=20))

    notes = await cabinet_of(world).notes(OWNER)

    by_source = {n.item_id: n for n in notes}
    assert [n.status.value for n in notes] == ["processing", "failed", "new", "handed"]       # newest occurred first
    assert item_id_for(OWNER, VOICE, "empty") not in by_source
    assert (await world.item("empty")).state is OwnerInboxState.DISCARDED
    entry = by_source[new.item_id]
    assert entry.card == InboxCard(title="roofing felt (10 m²) priced and ordered",
                                   text=("roofing felt (10 m²) priced and ordered",))
    assert (entry.schedule, entry.next_run_at) == ("daily", world.now + timedelta(hours=20))
    handed = next(n for n in notes if n.status.value == "handed")
    assert (handed.schedule, handed.next_run_at, handed.status_at) == (None, None, world.now - timedelta(minutes=1))
    assert by_source[failed].failed_step == "prepare" and by_source[being_prepared].failed_step is None


async def _discarding(item):
    from src.domain.owner_inbox import PrepareDiscard
    return PrepareDiscard(reason="empty_transcript")


async def test_a_render_that_raises_leaves_the_note_listed_with_no_card_and_an_unregistered_type_is_skipped():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    world.voice.render_fails = True

    [entry] = await cabinet_of(world).notes(OWNER)
    without_voice = OwnerInboxCabinet(world.inbox.repo, {MEMORY: world.types[MEMORY]}, world.service, world.settings)

    assert entry.card is None and entry.status.value == "new"
    assert await without_voice.notes(OWNER) == []


async def test_retry_from_the_cabinet_puts_a_failed_note_back_and_refuses_the_rest():
    from src.domain.owner_inbox import RetryOutcome
    world = ChatWorld()
    failed = await failed_note(world, "n1")
    pending = await world.pending("call dad", "n2")
    cabinet = cabinet_of(world)

    answers = [await cabinet.retry(OTHER, failed), await cabinet.retry(OWNER, failed),
               await cabinet.retry(OWNER, pending.item_id), await cabinet.retry(OWNER, "i-unknown")]

    assert answers == [RetryOutcome.OTHER_USER, RetryOutcome.RETRIED, RetryOutcome.STALE, RetryOutcome.NOT_FOUND]
    assert (await world.item("n1")).state is OwnerInboxState.RECEIVED


async def test_process_now_queues_one_run_and_hands_nothing_in_the_request():
    world = ChatWorld()
    await world.pending("call dad", "n1")

    assert await cabinet_of(world).process_now(OWNER, VOICE) is CabinetProcessResult.STARTED

    assert process_tasks(world) == [{"task_type": "owner_inbox_process", "user_id": OWNER, "type_id": VOICE}]
    assert world.voice.executed == [] and (await world.item("n1")).state is OwnerInboxState.PENDING
    answer, status = await OwnerInboxProcessTask(service=world.service)(
        {"user_id": OWNER, "type_id": VOICE}, {})
    assert (status, answer["handed"]) == (200, 1) and (await world.item("n1")).state is OwnerInboxState.DONE


# ------------------------------------------------------------------------------------------------ the boxes' runs

async def test_each_registered_box_is_listed_with_its_run_queued_then_idle_with_its_result():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    await world.pending("call dad", "n2")
    cabinet = OwnerInboxCabinet(world.inbox.repo, world.types, world.service, world.settings, clock=lambda: world.now)
    before = await cabinet.boxes(OWNER)

    assert await cabinet.process_now(OWNER, VOICE) is CabinetProcessResult.STARTED
    queued = await cabinet.boxes(OWNER)
    world.now += timedelta(minutes=1)
    await world.service.run(OWNER, [VOICE])
    after = await cabinet.boxes(OWNER)

    assert [(b.type_id, b.run.state) for b in before] == [(VOICE, BoxRunState.IDLE), (MEMORY, BoxRunState.IDLE)]
    assert before[0].last_result is None and before[1] == CabinetBox(type_id=MEMORY, run=BoxRun(BoxRunState.IDLE))
    assert queued[0].run == BoxRun(BoxRunState.QUEUED, requested_at=NOW)
    assert after[0] == CabinetBox(type_id=VOICE, run=BoxRun(BoxRunState.IDLE),
                                  last_result=InboxRunSummary(finished_at=world.now, handed=2, not_read=0, left=0),
                                  last_run_at=world.now)


async def test_a_box_whose_run_holds_the_lock_is_running_with_the_progress_it_reported():
    world = ChatWorld()
    await world.pending("call dad", "n1")
    cabinet = OwnerInboxCabinet(world.inbox.repo, world.types, world.service, world.settings, clock=lambda: world.now)
    await world.inbox.repo.take_run_lock(OWNER, VOICE, "r1", NOW, NOW + RUN_LOCK_FOR)
    await world.inbox.repo.run_progress(OWNER, VOICE, 12, 45)
    world.now = NOW + timedelta(minutes=3)

    [voice, _] = await cabinet.boxes(OWNER)

    assert voice.run == BoxRun(BoxRunState.RUNNING, started_at=NOW, done=12, total=45)
