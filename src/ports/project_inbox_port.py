"""Port: a project's inbox (docs/10_rfcs/PROJECT_INBOX_RFC.md §4.3). Narrow on purpose, beside `ProjectStorePort` as
`ProjectSpendRecorder` is: the sending specialist, the chat handler and the `$project` service use the inbox without
holding the whole project store. Items are `InboxItem`s; the state transitions are the domain's (`project_inbox`).

Waived on purpose (one concept): `InboxHandover` is the frozen bundle a sender of items gets, the port and the copy a
workspace file takes into the project's folder (decision `workspace_cases_root.md`)."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Awaitable, Callable, List, Optional, Sequence

from ..domain.project_inbox import InboxDropReason, InboxItem
from ..domain.workspace import BackgroundWrite

# (user_id, source path, destination path, origin): copy a workspace file by code (`WorkspaceService.keep_copy_background`).
KeepCopy = Callable[[str, str, str, str], Awaitable[BackgroundWrite]]


class ProjectInboxPort(ABC):
    """The items handed to one owner's projects. Every method is scoped to (`user_id`, `slug`)."""

    @abstractmethod
    async def put(self, item: InboxItem) -> InboxItem:
        """Store `item` create-only by its id under its addressee project. An item with that id already stored is
        returned as stored and nothing is written (a retried send is one item)."""

    @abstractmethod
    async def hold_open(self, user_id: str, slug: str, turn_id: str, now: datetime) -> List[InboxItem]:
        """In one transaction: every `new` item not held by another live turn becomes held by `turn_id` (an item this
        turn already holds stays held), and those items are returned oldest first. Items held by another live turn are
        skipped; a hold older than `HOLD_LIVE_FOR` is not live."""

    @abstractmethod
    async def take(self, user_id: str, slug: str, turn_id: str, item_ids: Sequence[str], seq: int,
                   generation: Optional[int], now: datetime) -> List[str]:
        """In one transaction: each of `item_ids` that is `new` and held by `turn_id` becomes `taken` by the stored turn
        `seq` of `generation`; every other `new` item `turn_id` holds is released (the turn did not show it, so the
        owner's next message may). Returns the ids taken; a second call takes nothing."""

    @abstractmethod
    async def drop(self, user_id: str, slug: str, item_id: str, reason: InboxDropReason, now: datetime) -> bool:
        """The item, while still `new`, becomes `dropped` for `reason`. False when it is not there or not `new`."""

    @abstractmethod
    async def drop_all(self, user_id: str, slug: str, reason: InboxDropReason, now: datetime) -> int:
        """Every `new` item of the project becomes `dropped` for `reason`; returns how many."""

    @abstractmethod
    async def open_count(self, user_id: str, slug: str) -> int:
        """How many items of the project are `new`."""

    @abstractmethod
    async def list_open(self, user_id: str, slug: str) -> List[InboxItem]:
        """The project's `new` items, oldest first (the user data export)."""


@dataclass(frozen=True)
class InboxHandover:
    """What hands items to projects: the inbox (`port`) and `keep_copy`, which copies a workspace file the item names
    into the target project's folder, since a project's run reads only its own folder."""
    port: ProjectInboxPort
    keep_copy: KeepCopy
