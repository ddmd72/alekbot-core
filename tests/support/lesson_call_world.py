"""The lesson call's world for tests (decisions/lesson_calls_in_owner_inbox.md): the real `OwnerInboxService` over the
real owner inbox store on the evaluating fake (`owner_inbox_store`), the real Cloud Tasks queue adapter over its
recording client, the real `LessonCallItemType`, the real `TutorCallHandoff` over the in-memory voice store, and the
call-file service at the type's two calls (`Files`: `save` recorded with scripted answers, `call_title` scripted). A
test that needs the real send to the project passes the real `CallTextFileService` as `files`.

The cast: Alex Doe (the owner persona, `u1`/`a1`) and the project `vokabeln`; the call's words are generic language
samples.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from src.domain.billing import BillingAccount
from src.domain.call_text_file import CallTextFileOutcome
from src.domain.lesson_call import LESSON_CALL_TYPE_ID
from src.domain.owner_inbox import OwnerInboxItem, item_id_for
from src.domain.owner_inbox_policy import InboxSettings
from src.domain.tutor_call_block import MustSayWord
from src.domain.tutor_lesson_opening import OPENING_FIELD, LessonOpening
from src.domain.user import UserBotConfig, UserProfile
from src.domain.voice_ticket_keys import lesson_call_source
from src.services.inactive_user_check import InactiveUserCheck
from src.services.lesson_call_item_type import LessonCallItemType
from src.services.owner_inbox_service import OwnerInboxService
from src.services.owner_timezone_resolver import OwnerTimezoneResolver
from src.services.tutor_call_handoff_service import TutorCallHandoff
from tests.support.owner_inbox_store import owner_inbox_store
from tests.support.recording_task_queue import make_task_queue
from tests.support.voice_tickets import DIGEST_KEY

UTC = timezone.utc
USER, ACCOUNT = "u1", "a1"
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
OPENING = LessonOpening("vokabeln", (MustSayWord("W1", "das Haus"),))
BOUND = {"call_kind": "web", "mode": "tutor", OPENING_FIELD: OPENING.to_record()}
UNBOUND = {"call_kind": "web", "mode": "tutor"}


def turns(said: str = "Guten Morgen", start: datetime = NOW - timedelta(minutes=10),
          minutes: int = 6) -> List[Dict[str, Any]]:
    """A reported call: Lelik's greeting, then what the learner said and Lelik's reply."""
    return [
        {"request_text": "", "response_text": "Hallo Alex!", "started_at": start.isoformat(),
         "ended_at": (start + timedelta(seconds=5)).isoformat(), "finish_reason": "completed"},
        {"request_text": said, "response_text": "Sehr gut.", "started_at": (start + timedelta(seconds=10)).isoformat(),
         "ended_at": (start + timedelta(minutes=minutes)).isoformat(), "finish_reason": "completed"},
    ]


class Files:
    """`CallTextFileService` at the lesson call type's two calls: `save` recorded, its answers scripted in order (the
    last repeats); `call_title` answers `title` (raises when `title_fails`)."""

    def __init__(self, *outcomes: CallTextFileOutcome, title: str = "Greetings in the morning") -> None:
        self.outcomes = list(outcomes) or [CallTextFileOutcome(saved=True)]
        self.sent: List[Any] = []
        self.titled: List[Any] = []
        self.title = title
        self.title_fails = False
        self.save_raises: Optional[BaseException] = None

    async def save(self, user_id: str, account_id: str, request: Any) -> CallTextFileOutcome:
        self.sent.append(request)
        if self.save_raises is not None:
            raise self.save_raises
        return self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]

    async def call_title(self, user_id: str, account_id: str, request: Any) -> str:
        self.titled.append(request)
        if self.title_fails:
            raise RuntimeError("summarizer down")
        return self.title


class _Accounts:
    async def get_account(self, account_id: str) -> Optional[BillingAccount]:
        return BillingAccount(account_id=account_id, iam_policy={USER: "owner"})


class Users:
    """The user store as the zone resolver and the account-lock check read it; `active` is the lock flag."""

    def __init__(self) -> None:
        self.active = True
        self.reads = 0

    async def get_user(self, user_id: str) -> Optional[UserProfile]:
        self.reads += 1
        return UserProfile(user_id=user_id, account_id=ACCOUNT, config=UserBotConfig(timezone="Europe/Berlin"),
                           is_active=self.active)


class _Settings:
    """The settings port: the type's built-in, or `override` (a level that tried to put it on a clock)."""

    def __init__(self, item_type: LessonCallItemType) -> None:
        self.item_type = item_type
        self.override: Optional[InboxSettings] = None

    async def resolve(self, user_id: str, type_id: str) -> InboxSettings:
        return self.override or self.item_type.policy.settings


class MemoryStore:
    """The voice tickets store (`EphemeralStore`) in memory."""

    def __init__(self) -> None:
        self.data: Dict[str, Any] = {}

    async def set(self, key: str, value: Any, ttl_s: int) -> None:
        self.data[key] = value

    async def set_if_absent(self, key: str, value: Any, ttl_s: int) -> bool:
        if key in self.data:
            return False
        self.data[key] = value
        return True

    async def get(self, key: str) -> Any:
        return self.data.get(key)

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)

    async def get_and_delete(self, key: str) -> Any:
        return self.data.pop(key, None)


class LessonCallWorld:
    def __init__(self, files: Any = None, wait_s: float = 0.0) -> None:
        self.now = NOW
        self.inbox = owner_inbox_store()
        self.queue, self.tasks = make_task_queue()
        self.files = files if files is not None else Files()
        self.type = LessonCallItemType(files=self.files)
        self.settings = _Settings(self.type)
        self.users = Users()
        self.service = OwnerInboxService(
            store=self.inbox.repo, types={LESSON_CALL_TYPE_ID: self.type}, task_queue=self.queue,
            settings=self.settings, owner_zones=OwnerTimezoneResolver(_Accounts(), self.users),  # type: ignore[arg-type]
            clock=lambda: self.now, inactive_users=InactiveUserCheck(self.users))  # type: ignore[arg-type]
        self.voice = MemoryStore()
        self.days: List[Any] = []

        async def call_day(user_id: str, slug: str, started: datetime) -> bool:
            self.days.append((user_id, slug, started))
            return True

        async def no_wait(_: float) -> None:
            self.now += timedelta(seconds=1)
        self.handoff = TutorCallHandoff(self.voice, self.service, digest_key=DIGEST_KEY, call_day=call_day,
                                        wait_s=wait_s, poll_s=0.01, now=lambda: self.now, sleep=no_wait)

    def item_id(self, ticket: str) -> str:
        return item_id_for(USER, LESSON_CALL_TYPE_ID, lesson_call_source(DIGEST_KEY, ticket))

    async def item(self, ticket: str) -> Optional[OwnerInboxItem]:
        return await self.inbox.repo.get(self.item_id(ticket))

    async def ended(self, ticket: str, kind: Any = None, said: str = "Guten Morgen", send: bool = False,
                    **turn_args: Any) -> None:
        """The relay's end-of-call report of the call `ticket` reaches the handoff."""
        await self.handoff.call_ended(USER, ACCOUNT, ticket, BOUND if kind is None else kind,
                                      turns(said, **turn_args), send_requested=send)

    def sent_said(self) -> List[str]:
        """What the learner said in each call sent to the project, in send order."""
        return [request.entries[-1].source for request in self.files.sent]

    def worker_tasks(self, task_type: str) -> List[Dict[str, Any]]:
        return [body for kind, body in self.tasks.worker_tasks() if kind == task_type]
