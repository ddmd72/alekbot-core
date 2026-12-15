"""A `store_only` owner inbox type (a box with no hand-over yet: the `money_transaction` box until its sorting skill
exists): its items are prepared to `pending` and listed in the Cabinet as new; `$inbox` never offers it, the Cabinet's
Process now queues nothing, and a run (forced or ticked) hands nothing on and leaves no retry behind.

Over the real `OwnerInboxService`, `OwnerInboxCabinet`, `OwnerInboxChat` and stores (evaluating), with the real
`MoneyTransactionItemType`. Alex Doe is `u1` / `usr-1`; the record is the hardware shop's invoice `FA-0137`.
"""
from datetime import datetime, time, timedelta, timezone
from types import SimpleNamespace

from src.domain.inbox_envelope import envelope_lines, envelope_payload, read_envelope
from src.domain.money_transaction import MONEY_TRANSACTION_INTAKE, MONEY_TRANSACTION_TYPE_ID
from src.domain.owner_inbox import OwnerInboxState, item_id_for
from src.domain.owner_inbox_cabinet_view import CabinetProcessResult, CabinetStatus
from src.domain.owner_inbox_policy import InboxInvariants, InboxSchedule, InboxSettings, InboxTypePolicy, Provenance
from src.services.money_transaction_item_type import MoneyTransactionItemType
from src.services.owner_inbox_cabinet import OwnerInboxCabinet
from src.services.owner_inbox_service import OwnerInboxService
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from tests.support.owner_inbox_chat_world import MEMORY, OWNER, OWNER_ACCOUNT, VOICE, ChatWorld
from tests.support.owner_inbox_test_type import CodeType
from tests.support.task_file_fakes import InMemoryMediaStorage
from tests.unit.services.test_owner_inbox_service import (
    DAILY, NOON, VOICE as VOICE_TYPE, Accounts, ScriptedType, Settings, Users, World)

MONEY = MONEY_TRANSACTION_TYPE_ID
SHOP = "Ferretería El Tornillo Feliz"
_ENVELOPE = read_envelope({"text": f"{SHOP}, invoice FA-0137: lock cylinder and two key copies, 249,00 EUR, "
                                     "card **** 0000"}, MONEY_TRANSACTION_INTAKE.accepted)
RECORD = SimpleNamespace(payload=envelope_payload(_ENVELOPE, [], "cli-1", "Bank feed"),
                         occurred_at=datetime(2026, 9, 15, tzinfo=timezone.utc), body_hash=_ENVELOPE.body_hash)


class MoneyWorld(World):
    """The service world of `test_owner_inbox_service` with the money box registered beside the voice note."""

    def __init__(self) -> None:
        super().__init__()
        types = {VOICE_TYPE: ScriptedType(VOICE_TYPE, DAILY), MONEY: MoneyTransactionItemType(InMemoryMediaStorage())}
        self.settings = Settings(types)
        self.svc = OwnerInboxService(store=self.inbox.repo, types=types, task_queue=self.queue,
                                     settings=self.settings, owner_zones=OwnerTimezoneResolver(Accounts(), Users()),
                                     clock=lambda: self.now)
        self.cabinet = OwnerInboxCabinet(self.inbox.repo, types, self.svc, self.settings)

    async def pending_money(self, source: str = "g1:FA-0137") -> None:
        await self.svc.receive(MONEY, "u1", "a1", source, dict(RECORD.payload), RECORD.occurred_at, RECORD.body_hash)
        prepared = await self.svc.prepare(item_id_for("u1", MONEY, source))
        assert prepared is not None and prepared.state is OwnerInboxState.PENDING


async def test_a_money_record_is_prepared_to_pending_and_listed_as_new_with_its_lines():
    world = MoneyWorld()
    await world.pending_money()
    [entry] = await world.cabinet.notes("u1")
    assert (entry.type_id, entry.status, entry.schedule, entry.next_run_at) == (
        MONEY, CabinetStatus.NEW, InboxSchedule.ON_DEMAND.value, None)
    assert entry.lines == tuple(envelope_lines(RECORD.payload))
    # reviewer edit, mailbox: no date or amount is parsed any more; the lines are the envelope's text and its sender
    assert entry.lines == (RECORD.payload["text"], "from: Bank feed") and SHOP in entry.lines[0]


async def test_process_now_and_a_forced_run_hand_nothing_on_and_leave_no_retry():
    world = MoneyWorld()
    await world.pending_money()
    before = len(world.worker_tasks("owner_inbox_process"))
    assert await world.cabinet.process_now("u1", MONEY) is CabinetProcessResult.NOTHING
    assert len(world.worker_tasks("owner_inbox_process")) == before
    result = await world.svc.run("u1", [MONEY])
    assert (result.handed, result.not_started, result.errors) == ((), (), ())
    item = await world.item("g1:FA-0137", MONEY)
    assert item.state is OwnerInboxState.PENDING
    schedule = await world.inbox.repo.schedule("u1", MONEY)
    assert schedule is not None and schedule.failed_runs == 0 and schedule.due_at is None
    world.now = NOON + timedelta(days=2)
    await world.svc.tick(world.now)
    assert len(world.worker_tasks("owner_inbox_process")) == before        # on no clock, nothing to retry


class StoreOnly(CodeType):
    def __init__(self) -> None:
        super().__init__(MEMORY)
        self.settings = InboxSettings(schedule=InboxSchedule.ON_DEMAND, run_times=(time(8, 30),))
        self._policy = InboxTypePolicy(settings=self.settings, invariants=InboxInvariants(
            provenance=Provenance.OUTSIDE, store_only=True))


async def test_the_inbox_picker_never_offers_a_store_only_type():
    world = ChatWorld(memory=StoreOnly())
    await world.pending("a record from outside", "m1", MEMORY)
    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") == "Nothing is waiting in your inbox."
    await world.pending("call dad", "n1")
    assert await world.chat.picker(OWNER, OWNER_ACCOUNT, "slack", "D001") is None
    assert [r.id for r in world.poster.posted[0][1].rows] == [VOICE]


async def test_a_run_never_calls_a_store_only_types_hand_over():
    store_only = StoreOnly()
    world = ChatWorld(memory=store_only)
    await world.pending("a record from outside", "m1", MEMORY)
    result = await world.run_once(types=(MEMORY,))
    assert store_only.executed == [] and result.handed == () and result.not_started == ()
    assert (await world.item("m1", MEMORY)).state is OwnerInboxState.PENDING


async def test_on_final_deletes_every_attachment_of_the_item_and_raises_the_first_failure_after_the_rest():
    from src.domain.owner_inbox import received_item
    media = InMemoryMediaStorage()
    keys = [f"owner-inbox/u1/{MONEY}/item-1/{n}-0123456789abcdef.pdf" for n in (1, 2, 3)]
    for key in keys:
        await media.store(b"%PDF-1.7", key, "application/pdf")
    await media.store(b"%PDF-1.7", "owner-inbox/u1/money_transaction/item-2/1-fedcba9876543210.pdf", "application/pdf")
    payload = dict(RECORD.payload, attachments=[{"path": key, "kind": "pdf"} for key in keys])
    item = received_item(user_id="u1", account_id="a1", type_id=MONEY, source_id="s1", body_hash="h", payload=payload,
                         occurred_at=RECORD.occurred_at, now=RECORD.occurred_at)
    money = MoneyTransactionItemType(media)
    await money.on_final(item)
    assert list(media.objects) == ["owner-inbox/u1/money_transaction/item-2/1-fedcba9876543210.pdf"]   # others' kept

    for key in keys:
        await media.store(b"%PDF-1.7", key, "application/pdf")
    delete = media.delete

    async def first_fails(key: str) -> None:
        if key == keys[0]:
            raise ConnectionError("bucket down")
        await delete(key)

    media.delete = first_fails          # type: ignore[method-assign]
    try:
        await money.on_final(item)
        raise AssertionError("on_final swallowed the failure")
    except ConnectionError:
        pass
    assert keys[0] in media.objects and keys[1] not in media.objects and keys[2] not in media.objects
