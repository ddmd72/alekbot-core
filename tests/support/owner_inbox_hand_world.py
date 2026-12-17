"""The owner inbox's run and hand-over wired for tests (VOICE_NOTES_RFC §9.3-§9.5): the real `OwnerInboxService` over the
real store (`owner_inbox_store`, the evaluating database) and the real Cloud Tasks adapter over a client that refuses a
used task name (`make_task_queue`), with one scripted type, `HandType`, whose `hand` answers as the test sets it and keeps
what it was handed. The service knows no type, so one scripted type stands for any.

Invented cast only: `usr-1` Alex (`acc-1`) owns the inbox, `usr-2` Clara (`acc-2`) is another user. The schedule zone
is a technical id (Europe/Berlin), not anyone's home."""
import hashlib
from datetime import datetime, time, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Union

from src.domain.billing import BillingAccount
from src.domain.owner_inbox import (
    HandOutcome,
    InboxRunContext,
    OwnerInboxItem,
    OwnerInboxState,
    PrepareDiscard,
    item_id_for,
)
from src.domain.owner_inbox_cabinet_view import InboxCard
from src.domain.owner_inbox_policy import (
    InboxInvariants,
    InboxSchedule,
    InboxSettings,
    InboxTypePolicy,
    Provenance,
)
from src.domain.user import UserBotConfig, UserProfile
from src.ports.owner_inbox_item_type_port import InboxItemTypePort
from src.services.owner_inbox_service import OwnerInboxService
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from tests.support.owner_inbox_store import owner_inbox_store
from tests.support.recording_task_queue import make_task_queue

UTC = timezone.utc
NOON = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)          # 12:00 in Berlin (winter)
NIGHT = datetime(2026, 12, 1, 22, 30, tzinfo=UTC)        # 23:30 in Berlin, inside the default quiet hours
ZONE = "Europe/Berlin"
OWNER, OWNER_ACCOUNT = "usr-1", "acc-1"
OTHER, OTHER_ACCOUNT = "usr-2", "acc-2"
NOTE = "roofing felt (10 m²) priced and ordered"

DAILY = InboxSettings(schedule=InboxSchedule.DAILY, run_times=(time(8, 30),))
IMMEDIATE = InboxSettings(schedule=InboxSchedule.IMMEDIATE)


class Accounts:
    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        return BillingAccount(account_id=account_id, iam_policy={f"usr-{account_id[-1]}": "owner"})


class Users:
    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return UserProfile(user_id=user_id, account_id=f"acc-{user_id[-1]}", config=UserBotConfig(timezone=ZONE))


class HandType(InboxItemTypePort):
    """A type whose `hand` answers `answer` (`"all"`: every item handed; `"none"`: not started; `"raise"`: raises; a
    set of source ids: only those handed), and keeps each call's items and context."""

    def __init__(self, type_id: str = "voice_note", settings: InboxSettings = DAILY) -> None:
        self._type_id = type_id
        self._policy = InboxTypePolicy(settings=settings, invariants=InboxInvariants(provenance=Provenance.OWNER_DEVICE, wakes_bot=True))
        self.answer: Union[str, set] = "all"
        self.discard = False
        self.calls: List[List[OwnerInboxItem]] = []
        self.contexts: List[InboxRunContext] = []
        self.finals: List[str] = []

    @property
    def type_id(self) -> str:
        return self._type_id

    @property
    def policy(self) -> InboxTypePolicy:
        return self._policy

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], PrepareDiscard]:
        if self.discard:
            return PrepareDiscard(reason="empty_transcript")
        return {"text": NOTE}

    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        self.calls.append(list(items))
        self.contexts.append(context)
        if self.answer == "raise":
            raise RuntimeError("the hand-over failed")
        if self.answer == "none":
            return HandOutcome.not_started()
        chosen = [i for i in items if self.answer == "all" or i.source_id in self.answer]
        return HandOutcome.handed({i.item_id: f"ref:{i.source_id}" for i in chosen})

    async def render(self, item: OwnerInboxItem) -> InboxCard:
        text = str(item.payload.get("text", ""))
        return InboxCard(title=text, text=(text,))

    async def on_final(self, item: OwnerInboxItem) -> None:
        self.finals.append(item.source_id)


class HandWorld:
    def __init__(self, now: datetime = NOON, settings: InboxSettings = DAILY) -> None:
        self.now = now
        self.inbox = owner_inbox_store()
        self.queue, self.client = make_task_queue()
        self.type = HandType(settings=settings)
        self.service = OwnerInboxService(store=self.inbox.repo, types={self.type.type_id: self.type},
                                         task_queue=self.queue, settings=self, owner_zones=OwnerTimezoneResolver(
                                             Accounts(), Users()), clock=lambda: self.now)

    async def resolve(self, user_id: str, type_id: str) -> InboxSettings:       # the settings port: the built-in
        return self.type.policy.settings

    @property
    def type_id(self) -> str:
        return self.type.type_id

    async def received(self, source: str = "n1", user: str = OWNER, minutes_ago: int = 5) -> str:
        await self.service.receive(self.type_id, user, f"acc-{user[-1]}", source, {"blob": f"owner-inbox/{source}"},
                                   self.now - timedelta(minutes=minutes_ago), f"h-{source}")
        return item_id_for(user, self.type_id, source)

    async def pending(self, source: str = "n1", user: str = OWNER, minutes_ago: int = 5) -> OwnerInboxItem:
        item_id = await self.received(source, user, minutes_ago)
        item = await self.service.prepare(item_id)
        assert item is not None and item.state is OwnerInboxState.PENDING
        return item

    async def item(self, source: str = "n1", user: str = OWNER) -> OwnerInboxItem:
        found = await self.inbox.repo.get(item_id_for(user, self.type_id, source))
        assert found is not None
        return found

    async def schedule(self, user: str = OWNER):
        return await self.inbox.repo.schedule(user, self.type_id)

    def process_tasks(self) -> List[Dict[str, Any]]:
        return [body for kind, body in self.client.worker_tasks() if kind == "owner_inbox_process"]

    def process_names(self) -> List[str]:
        """The last segment of each created process task's name, in creation order."""
        return [r["task"]["name"].rsplit("/", 1)[-1] for r in self.client.create_task_requests
                if "owner_inbox_process-" in r["task"].get("name", "")]

    def process_name(self, key: str, user: str = OWNER) -> str:
        """The task name the service's run key `key` makes (the adapter hashes the dedup key)."""
        dedup = f"owner-inbox-process:{user}:{self.type_id}:{key}"
        return f"owner_inbox_process-{hashlib.sha256(dedup.encode()).hexdigest()[:32]}"
