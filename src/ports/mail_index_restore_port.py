from abc import ABC, abstractmethod
from typing import Any, Dict, Mapping, Tuple


class MailIndexRestorePort(ABC):
    """Where the index restore writes a user's mail documents back (docs/05_building_blocks/user_cabinet/README.md
    "Import"): the live mail index's own documents (`{user_id}_{email_id}`, the v1 record beside the card fields and
    `card_vector`).

    Holds for every method: a document is written only when none exists under its id, so nothing the live index holds
    is ever overwritten, even by a write landing between the check and the commit; tenancy is the user id (a document
    whose `user_id` is another user's, or whose id does not start with `{user_id}_`, is refused with ValueError before
    any I/O); backend errors propagate."""

    @abstractmethod
    async def insert_absent(self, user_id: str, documents: Mapping[str, Dict[str, Any]]) -> Tuple[int, int]:
        """Create each document (id -> fields) that does not exist; `card_vector` (a list of floats) is stored as the
        store's vector type, every float as given. Returns `(created, present)`: present ones are left untouched."""
