"""The four owner inbox `/worker` runners (src/services/owner_inbox_worker_tasks.py) over the real `OwnerInboxService`,
the real owner inbox store on the evaluating fake, the real Cloud Tasks queue adapter over a recording client and a
minimal scripted type. Assertions are on the answers and on what the store holds afterwards."""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Union

import pytest

from src.domain.billing import BillingAccount
from src.domain.owner_inbox import STUCK_AFTER, InboxRunContext, OwnerInboxItem, OwnerInboxState, item_id_for
from src.domain.owner_inbox_policy import (
    ChatDetail, InboxExecution, InboxInvariants, InboxOption, InboxSchedule, InboxSettings, InboxTypePolicy,
    OptionEffect,
)
from src.domain.owner_inbox_proposal import InboxDecision, InboxProposal, InboxSurface
from src.domain.user import UserBotConfig, UserProfile
from src.ports.owner_inbox_item_type_port import InboxItemTypePort
from src.services.owner_inbox_service import OwnerInboxService
from src.services.owner_inbox_worker_tasks import (
    OwnerInboxExecuteTask, OwnerInboxPrepareTask, OwnerInboxProcessTask, OwnerInboxTickTask,
)
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from tests.support.owner_inbox_store import owner_inbox_store
from tests.support.recording_task_queue import make_task_queue

UTC = timezone.utc
NOW = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)
TYPE = "bank_transaction"
RAW = {"blob": "owner-inbox/u1/bank_transaction/t1"}


class _Accounts:
    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        return BillingAccount(account_id=account_id, iam_policy={"u1": "owner"})


class _Users:
    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return UserProfile(user_id=user_id, account_id="a1", config=UserBotConfig(timezone="Europe/Lisbon"))


class _Type(InboxItemTypePort):
    """A batched, on-demand type: an accepted item waits for the execute runner."""

    def __init__(self) -> None:
        self._policy = InboxTypePolicy(
            settings=InboxSettings(schedule=InboxSchedule.ON_DEMAND),
            invariants=InboxInvariants(
                chat_detail=ChatDetail.FULL, execution=InboxExecution.batched(timedelta(hours=1)),
                options=(InboxOption("accept", OptionEffect.ACCEPT), InboxOption("defer", OptionEffect.DEFER))))

    @property
    def type_id(self) -> str:
        return TYPE

    @property
    def policy(self) -> InboxTypePolicy:
        return self._policy

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], InboxDecision]:
        return {"text": "A card payment to a bakery"}

    async def process(self, items: Sequence[OwnerInboxItem],
                      context: InboxRunContext) -> Mapping[str, Union[InboxProposal, InboxDecision]]:
        return {i.item_id: InboxProposal(summary="A payment", action="file", action_line="File it",
                                         options=("accept", "defer")) for i in items}

    async def render(self, item: OwnerInboxItem) -> List[str]:
        return [str(item.payload.get("text", ""))]

    async def execute(self, items: Sequence[OwnerInboxItem], decision: InboxDecision) -> Mapping[str, Optional[str]]:
        return {i.item_id: f"filed:{i.source_id}" for i in items}

    async def on_final(self, item: OwnerInboxItem) -> None:
        return None


class _Settings:
    def __init__(self, item_type: _Type) -> None:
        self._type = item_type

    async def resolve(self, user_id: str, type_id: str) -> InboxSettings:
        return self._type.policy.settings


class _World:
    def __init__(self) -> None:
        self.store = owner_inbox_store()
        self.queue, self.client = make_task_queue()
        self.type = _Type()
        self.service = OwnerInboxService(
            store=self.store.repo, types={TYPE: self.type}, task_queue=self.queue, settings=_Settings(self.type),
            owner_zones=OwnerTimezoneResolver(_Accounts(), _Users()), clock=lambda: NOW)
        self.delivered: List[Any] = []

    async def receive(self, source: str = "t1") -> str:
        await self.service.receive(TYPE, "u1", "a1", source, RAW, NOW - timedelta(minutes=5), "h1")
        return item_id_for("u1", TYPE, source)

    async def stored(self, item_id: str) -> OwnerInboxItem:
        found = await self.store.repo.get(item_id)
        assert found is not None
        return found


@pytest.fixture
def world() -> _World:
    return _World()


# ------------------------------------------------------------------------------------------------ prepare

async def test_prepare_moves_a_received_item_to_pending_and_answers_its_state(world):
    item_id = await world.receive()

    answer = await OwnerInboxPrepareTask(service=world.service)({"user_id": "u1", "item_id": item_id}, {})

    assert answer == ({"state": "pending"}, 200)
    assert (await world.stored(item_id)).state is OwnerInboxState.PENDING


async def test_prepare_of_an_unknown_item_answers_no_item(world):
    answer = await OwnerInboxPrepareTask(service=world.service)({"user_id": "u1", "item_id": "nope"}, {})

    assert answer == ({"status": "no_item"}, 200)


@pytest.mark.parametrize("payload", [{}, {"user_id": "u1"}, {"item_id": "i1"}, {"user_id": "", "item_id": "i1"}])
async def test_prepare_without_both_keys_answers_400_and_stores_nothing(world, payload):
    answer = await OwnerInboxPrepareTask(service=world.service)(payload, {})

    assert answer == ({"error": "user_id and item_id are required"}, 400)
    assert world.store.items == {}


# ------------------------------------------------------------------------------------------------ process

async def _pending(world: _World) -> str:
    item_id = await world.receive()
    await world.service.prepare(item_id)
    return item_id


async def test_process_runs_the_users_pending_items_and_answers_the_counts(world):
    item_id = await _pending(world)

    answer = await OwnerInboxProcessTask(service=world.service)(
        {"user_id": "u1", "type_id": TYPE, "item_ids": [item_id]}, {})

    assert answer == ({"proposed": 1, "decided": 0, "failed": 0, "locked": [], "errors": []}, 200)
    assert (await world.stored(item_id)).state is OwnerInboxState.PROPOSED


async def test_process_of_a_type_nobody_registered_answers_200_with_it_in_errors(world):
    answer = await OwnerInboxProcessTask(service=world.service)(
        {"user_id": "u1", "type_id": "no_such_type", "item_ids": []}, {})

    assert answer == ({"proposed": 0, "decided": 0, "failed": 0, "locked": [], "errors": ["no_such_type"]}, 200)


@pytest.mark.parametrize("payload", [
    {"type_id": TYPE, "item_ids": []}, {"user_id": "u1", "item_ids": []}, {"user_id": "u1", "type_id": ""},
])
async def test_process_without_its_keys_answers_400(world, payload):
    answer = await OwnerInboxProcessTask(service=world.service)(payload, {})

    assert answer == ({"error": "user_id and type_id are required"}, 400)


@pytest.mark.parametrize("item_ids", [None, "i1", [1], ["i1", 2]])
async def test_process_with_item_ids_that_are_no_list_of_strings_answers_400(world, item_ids):
    payload = {"user_id": "u1", "type_id": TYPE, "item_ids": item_ids}

    answer = await OwnerInboxProcessTask(service=world.service)(payload, {})

    assert answer == ({"error": "item_ids must be a list of strings"}, 400)


async def test_a_run_that_proposed_items_is_handed_to_deliver_run_and_an_empty_one_is_not(world):
    async def deliver(result) -> None:
        world.delivered.append(result)

    task = OwnerInboxProcessTask(service=world.service, deliver_run=deliver)
    await task({"user_id": "u1", "type_id": TYPE, "item_ids": []}, {})
    assert world.delivered == []

    item_id = await _pending(world)
    await task({"user_id": "u1", "type_id": TYPE, "item_ids": [item_id]}, {})

    [result] = world.delivered
    assert [i.item_id for i in result.proposed] == [item_id]


async def test_a_delivery_that_raises_is_logged_and_never_fails_the_task(world, caplog):
    async def deliver(result) -> None:
        raise RuntimeError("chat unavailable")

    item_id = await _pending(world)

    answer = await OwnerInboxProcessTask(service=world.service, deliver_run=deliver)(
        {"user_id": "u1", "type_id": TYPE, "item_ids": [item_id]}, {})

    assert answer[1] == 200 and answer[0]["proposed"] == 1
    assert "delivery of the run failed: RuntimeError" in caplog.text


# ------------------------------------------------------------------------------------------------ execute

async def test_execute_files_the_accepted_items_and_answers_how_many_are_done(world):
    item_id = await _pending(world)
    await world.service.run("u1", [TYPE], [item_id])
    await world.service.decide(item_id, 1, "accept", InboxSurface.CHAT, user_id="u1")
    assert (await world.stored(item_id)).state is OwnerInboxState.ACCEPTED

    answer = await OwnerInboxExecuteTask(service=world.service)({"user_id": "u1", "type_id": TYPE, "item_ids": [item_id]}, {})

    assert answer == ({"done": 1}, 200)
    assert (await world.stored(item_id)).state is OwnerInboxState.DONE


async def test_execute_with_nothing_accepted_answers_done_zero(world):
    answer = await OwnerInboxExecuteTask(service=world.service)({"user_id": "u1", "type_id": TYPE, "item_ids": []}, {})

    assert answer == ({"done": 0}, 200)


@pytest.mark.parametrize("payload, error", [
    ({"type_id": TYPE, "item_ids": []}, "user_id and type_id are required"),
    ({"user_id": "u1", "type_id": TYPE}, "item_ids must be a list of strings"),
])
async def test_execute_refuses_a_payload_without_its_keys(world, payload, error):
    assert await OwnerInboxExecuteTask(service=world.service)(payload, {}) == ({"error": error}, 400)


# ------------------------------------------------------------------------------------------------ tick

async def test_tick_on_an_empty_inbox_answers_the_report_of_zeros(world):
    answer = await OwnerInboxTickTask(service=world.service, clock=lambda: NOW)({}, {})

    assert answer == ({"runs": 0, "executions": 0, "to_cabinet": 0, "expired": 0, "requeued": 0, "purged": 0,
                       "errors": 0}, 200)


async def test_tick_re_enqueues_an_item_stuck_in_received_and_answers_it_as_requeued(world):
    await world.receive()
    world.client.names.clear()        # the first prepare task is long gone from Cloud Tasks' dedup window

    answer = await OwnerInboxTickTask(service=world.service, clock=lambda: NOW + STUCK_AFTER + timedelta(minutes=1))({}, {})

    assert answer[1] == 200 and answer[0]["requeued"] == 1
    assert [kind for kind, _ in world.client.worker_tasks()].count("owner_inbox_prepare") == 2
