from abc import ABC, abstractmethod
from datetime import datetime
from typing import AbstractSet, List, Optional

from ..domain.owner_inbox import (
    InboxRunSummary,
    InboxScheduleState,
    InboxTransition,
    OwnerInboxItem,
    OwnerInboxState,
    ReceiveOutcome,
)


class OwnerInboxRepository(ABC):
    """The owner inbox's store (VOICE_NOTES_RFC §9.2, §9.3, §9.5, §7.3, §15): items, their id tombstones, and one schedule
    state per `(user, type)`.

    Every change of an item is a precondition write (`apply`): the store writes the transition's item only while the
    stored item is still in the transition's `expect_state`, entered at its `expect_state_at`, in one atomic step, so two
    writers racing on one item never overwrite each other. The run lock is taken the same way. Lists are oldest first by
    `received_at`. Backend errors propagate.
    """

    # ------------------------------------------------------------------------------------------------ items

    @abstractmethod
    async def create_if_absent(self, item: OwnerInboxItem) -> ReceiveOutcome:
        """Store `item` (a new `received` one) unless its id is known. Known, as a stored item or as the tombstone of a
        purged one: DUPLICATE when the known body hash equals `item.body_hash`, else CONFLICT; nothing is written."""

    @abstractmethod
    async def get(self, item_id: str) -> Optional[OwnerInboxItem]:
        """The item, or None (never stored, or purged)."""

    @abstractmethod
    async def list_items(self, user_id: str, states: AbstractSet[OwnerInboxState], type_id: Optional[str] = None,
                         limit: Optional[int] = None) -> List[OwnerInboxItem]:
        """The user's items in any of `states` (of `type_id` only, when given), oldest first, at most `limit`."""

    @abstractmethod
    async def apply(self, transition: InboxTransition) -> bool:
        """Write `transition.item` when the stored item is still `expect_state` entered at `expect_state_at` (True);
        otherwise, or when the item is gone, write nothing (False)."""

    # ------------------------------------------------------------------------------------------------ the tick's queries

    @abstractmethod
    async def in_state_before(self, state: OwnerInboxState, before: datetime) -> List[OwnerInboxItem]:
        """Every user's items in `state` that entered it before `before` (items stuck in `received`)."""

    @abstractmethod
    async def purge(self, now: datetime) -> int:
        """Delete every item whose `purge_after` <= `now`, leaving a tombstone (its id, user, type, source id and body hash)
        until `received_at` + ID_KEEP when that is still ahead; delete every tombstone past its own `purge_after`. How
        many items were deleted."""

    # ------------------------------------------------------------------------------------------------ schedule states

    @abstractmethod
    async def ensure_schedule(self, user_id: str, account_id: str, type_id: str, now: datetime) -> None:
        """Create the `(user, type)` schedule state, created at `now`, unless it exists (an existing one is untouched)."""

    @abstractmethod
    async def schedule(self, user_id: str, type_id: str) -> Optional[InboxScheduleState]:
        """The `(user, type)` schedule state, or None."""

    @abstractmethod
    async def schedules(self) -> List[InboxScheduleState]:
        """Every schedule state (the tick walks them all: a settings edit applies at the next tick)."""

    @abstractmethod
    async def set_due(self, user_id: str, type_id: str, due_at: Optional[datetime]) -> None:
        """Store the pair's next scheduled run (None: none)."""

    @abstractmethod
    async def take_run_lock(self, user_id: str, type_id: str, run_id: str, now: datetime, until: datetime) -> bool:
        """Take the pair's run lock for `run_id` until `until`, when no lock is held or the held one ended before `now`
        (True), clearing the pair's `requested_at` and its run progress (`run_done`, `run_total`) in the same write;
        otherwise write nothing (False). The pair's schedule state must exist (False when it does not)."""

    @abstractmethod
    async def mark_requested(self, user_id: str, type_id: str, now: datetime) -> None:
        """Set the pair's `requested_at` = `now` (the owner's Process now, its task enqueued); nothing when the schedule
        state does not exist."""

    @abstractmethod
    async def run_progress(self, user_id: str, type_id: str, done: int, total: int) -> None:
        """Set the pair's `run_done` and `run_total` (the holding run's progress; no lock check)."""

    @abstractmethod
    async def finish_run(self, user_id: str, type_id: str, run_id: str, now: datetime, ok: bool,
                         result: Optional[InboxRunSummary] = None) -> None:
        """Release the lock when `run_id` still holds it, and record how the run ended: `ok` (its work is done: items
        handed on, or none to hand) sets `last_run_at` = `now` and `failed_runs` = 0; not `ok` (the hand-over did not
        start) adds 1 to `failed_runs` and leaves `last_run_at`. A lock another run took after this one's ended is left
        alone. `result` (given only by a run that had items) replaces `last_result`; None leaves it."""

    @abstractmethod
    async def mark_skill_seeded(self, user_id: str, type_id: str, now: datetime, refusal: Optional[str] = None) -> bool:
        """Set the pair's `skill_seeded_at` = `now` (and `skill_seed_refusal` = `refusal`) only while it is unset, in one
        atomic step (True); when it is already set, or the schedule state does not exist, write nothing (False). The core
        stores the marker and never interprets it (§10.2 step 3)."""
