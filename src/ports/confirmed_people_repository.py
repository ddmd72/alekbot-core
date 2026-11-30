from abc import ABC, abstractmethod
from typing import Optional

from ..domain.confirmed_people import ConfirmedPeople


class ConfirmedPeopleRepository(ABC):
    """The owner-confirmed people list (docs/10_rfcs/FACT_PROFILE_RFC.md §4.5). Written only from the owner's
    confirmation; never by the profiler, the consolidator or the review pass.

    Tenancy: the document id is the account id; one account never reads or replaces another's list. Backend errors
    propagate.
    """

    @abstractmethod
    async def get(self, account_id: str) -> Optional[ConfirmedPeople]:
        """The account's list; None when it has none. A stored document that does not parse raises ValueError
        (never None: an unreadable list is not an empty one)."""

    @abstractmethod
    async def replace(self, account_id: str, people: ConfirmedPeople, source: str) -> None:
        """Make `people` the account's whole list (one transaction over the one document) with `source` and the time
        of the write. The store assigns each person's `entry_id` and the counter `next_entry_id` from the stored list
        (`assign_entry_ids`) and ignores any ids on `people`; a stored list that does not parse raises ValueError before
        any write. `source` is "owner_script" or "review_answer"; anything else raises ValueError before any I/O."""

    @abstractmethod
    async def create_absent(self, account_id: str, people: ConfirmedPeople, source: str) -> bool:
        """Make `people` the account's list only when the account has none (one transaction over the one document: read,
        then create when absent), with `source` and the time of the write; True when it was written. Each `entry_id` on
        `people` and the counter are kept, and any missing ones assigned, as `assign_entry_ids(people, people)` does.
        False, and nothing written, when a list is stored, whatever it holds: a stored list is the owner's, never
        replaced here. A stored list of another account or that does not parse raises ValueError, nothing written.
        `source` follows `replace`'s rule (ValueError before any I/O). Used by the restore from a data export."""
