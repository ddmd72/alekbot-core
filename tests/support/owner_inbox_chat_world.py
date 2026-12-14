"""The owner inbox's chat surface wired for tests: the real `OwnerInboxService`, the real stores (the evaluating database),
the real digest, decisions, chat and choice services, over a notifier that keeps what was posted and a picker poster that
keeps the selections. Invented cast only: `usr-1` Alex (`acc-1`) is the owner, `usr-2` Clara (`acc-2`) another user."""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from src.domain.billing import BillingAccount
from src.domain.interactive_selection import InteractiveSelection
from src.domain.messaging import MessageRef
from src.domain.owner_inbox import OwnerInboxItem, OwnerInboxState, item_id_for
from src.domain.owner_inbox_policy import InboxSettings
from src.domain.user import UserBotConfig, UserProfile
from src.ports.interactive_message_port import InteractiveMessagePort
from src.services.owner_inbox_chat import OwnerInboxChat
from src.services.owner_inbox_choice import OwnerInboxChoice
from src.services.owner_inbox_decisions import OwnerInboxDecisions
from src.services.owner_inbox_digest_service import OwnerInboxDigestService
from src.services.owner_inbox_pick_choice import OwnerInboxPickChoice
from src.services.owner_inbox_purging_type import PurgingInboxType
from src.services.owner_inbox_service import OwnerInboxService
from src.services.owner_inbox_showing_purge import OwnerInboxShowingPurge
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from tests.support.owner_inbox_delivery_store import owner_inbox_delivery_store
from tests.support.owner_inbox_notifier import FakeNotifier
from tests.support.owner_inbox_store import owner_inbox_store
from tests.support.owner_inbox_test_type import CodeType
from tests.support.recording_task_queue import make_task_queue

UTC = timezone.utc
NOW = datetime(2026, 12, 10, 8, 30, tzinfo=UTC)
ZONE = "Europe/Lisbon"
OWNER, OWNER_ACCOUNT = "usr-1", "acc-1"
OTHER, OTHER_ACCOUNT = "usr-2", "acc-2"
VOICE, MEMORY = "voice_note", "memory_submission"
CABINET = "https://cabinet.example/memory"
TRANSCRIPTS = ("Lukas Weber owns the Q3 budget", "roofing felt (10 m²) priced and ordered", "call dad")


class Accounts:
    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        return BillingAccount(account_id=account_id, iam_policy={f"usr-{account_id[-1]}": "owner"})


class Users:
    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        return UserProfile(user_id=user_id, account_id=f"acc-{user_id[-1]}", config=UserBotConfig(timezone=ZONE))


class Settings:
    async def resolve(self, user_id: str, type_id: str) -> InboxSettings:
        return self.types[type_id].settings

    def __init__(self, types: Dict[str, CodeType]) -> None:
        self.types = types


class PickerPoster(InteractiveMessagePort):
    """Keeps the posted selections and every redraw of them; a post lands as a new `MessageRef`."""

    def __init__(self) -> None:
        self.posted: List[Tuple[MessageRef, InteractiveSelection]] = []
        self.shown: List[Tuple[MessageRef, str, bool]] = []

    async def post(self, platform, channel_id, message):
        raise NotImplementedError

    async def show_choice(self, ref, outcome):
        raise NotImplementedError

    async def post_selection(self, platform: str, channel_id: str, selection: InteractiveSelection) -> MessageRef:
        ref = MessageRef(platform, channel_id, f"1700001000.{len(self.posted) + 1:06d}")
        self.posted.append((ref, selection))
        return ref

    async def show_selection(self, ref, selection, note, keep_controls) -> None:
        self.shown.append((ref, note, keep_controls))


class ChatWorld:
    def __init__(self, voice: Optional[CodeType] = None, memory: Optional[CodeType] = None, platform: str = "slack",
                 channel_id: str = "D001") -> None:
        self.now = NOW
        self.inbox = owner_inbox_store()
        self.ledger_store = owner_inbox_delivery_store()
        self.ledger = self.ledger_store.ledger
        self.queue, self.tasks = make_task_queue()
        self.voice = voice or CodeType(VOICE)
        self.memory = memory or CodeType(MEMORY)
        self.notifier = FakeNotifier(platform, channel_id)
        self.poster = PickerPoster()
        zones = OwnerTimezoneResolver(Accounts(), Users())
        clock = lambda: self.now          # noqa: E731
        purge = OwnerInboxShowingPurge(self.inbox.repo, self.ledger, clock)
        raw = {VOICE: self.voice, MEMORY: self.memory}
        self.types = {k: PurgingInboxType(v, purge.item_final) for k, v in raw.items()}
        self.settings = Settings(raw)
        self.service = OwnerInboxService(store=self.inbox.repo, types=self.types, task_queue=self.queue,
                                         settings=self.settings, owner_zones=zones, clock=clock)
        self.digests = OwnerInboxDigestService(self.inbox.repo, self.types, self.ledger, self.settings, zones,
                                               self.notifier, CABINET, purge, clock)
        self.decisions = OwnerInboxDecisions(self.service, self.digests)
        self.chat = OwnerInboxChat(self.service, self.inbox.repo, self.types, self.ledger, self.decisions,
                                   self.digests, self.poster, zones, clock)
        self.choice = OwnerInboxChoice(self.decisions)
        self.pick_choice = OwnerInboxPickChoice(self.chat, self.ledger, self.digests)

    async def pending(self, text: str, source: str, type_id: str = VOICE, user: str = OWNER,
                      account: str = OWNER_ACCOUNT, occurred: Optional[datetime] = None) -> OwnerInboxItem:
        await self.service.receive(type_id, user, account, source, {"text": text},
                                   occurred or self.now - timedelta(minutes=5), f"h-{source}")
        item = await self.service.prepare(item_id_for(user, type_id, source))
        assert item is not None and item.state is OwnerInboxState.PENDING
        return item

    async def item(self, source: str, type_id: str = VOICE, user: str = OWNER) -> OwnerInboxItem:
        found = await self.inbox.repo.get(item_id_for(user, type_id, source))
        assert found is not None
        return found

    async def run_once(self, user: str = OWNER, types: Tuple[str, ...] = (VOICE,)) -> Any:
        return await self.service.run(user, list(types))

    async def digest_of_run(self, *sources: str, type_id: str = VOICE) -> Tuple[MessageRef, Any]:
        """Receive and prepare each source, run the type, deliver: the ref of the posted digest and the run result."""
        for n, source in enumerate(sources):
            await self.pending(TRANSCRIPTS[n % 3], source, type_id, occurred=self.now - timedelta(minutes=10 - n))
        result = await self.service.run(OWNER, [type_id])
        assert await self.digests.deliver(result)
        return self.notifier.refs[-1], result

    def latest_text(self, ref: MessageRef) -> str:
        from src.domain.owner_inbox_digest import InboxDigest
        return InboxDigest.from_data(self.notifier.latest[ref].data).plain_text(100_000)
