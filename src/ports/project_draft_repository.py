"""Port: project drafts awaiting the owner's save (`domain.project_draft`; decision `project_owner_texts_by_draft.md`)."""
from abc import ABC, abstractmethod
from typing import Callable, Optional

from ..domain.project_draft import ProjectDraft

MAX_CODE_ATTEMPTS = 5


class ProjectDraftRepository(ABC):
    """Project drafts of every kind, keyed by (user_id, code), and two records of the projects specialist's proposals:
    which proposals were made (the repeat guard) and the latest proposal of each place (an earlier one is stale).

    Tenancy: the user_id is part of the key; another user's code is absent. Backend errors propagate.
    """

    @abstractmethod
    async def create_draft(self, user_id: str, code: str, draft: ProjectDraft) -> bool:
        """Create a draft keyed by (user_id, code); it expires 7 days after creation. False when that code exists for
        the user; the stored draft is then unchanged."""

    @abstractmethod
    async def get_draft(self, user_id: str, code: str) -> Optional[ProjectDraft]:
        """The draft, or None when it is absent, expired (whether or not the backend removed it yet; a naive expiry is
        UTC) or corrupt (including a kind this code does not know)."""

    @abstractmethod
    async def delete_draft(self, user_id: str, code: str) -> None:
        """Delete a draft; a missing draft is not an error. No consume-once read: two concurrent readers both see the
        draft until one deletes it."""

    @abstractmethod
    async def claim_proposal(self, user_id: str, key: str) -> bool:
        """Record that the proposal `key` was made (`domain.project_proposal.proposal_key`); False when it was already
        recorded and has not expired (a draft's lifetime, 7 days). The record is never read otherwise."""

    @abstractmethod
    async def set_current_proposal(self, user_id: str, origin: str, code: str) -> None:
        """Make `code` the latest proposal of the place `origin` (a draft's lifetime), replacing an earlier one."""

    @abstractmethod
    async def current_proposal(self, user_id: str, origin: str) -> Optional[str]:
        """The code of the latest proposal of the place `origin`, or None when there is none (or it expired)."""

    async def store_draft(self, draft: ProjectDraft, code_source: Callable[[], str]) -> Optional[str]:
        """Store `draft` under the first code `code_source` draws that its user does not hold yet, trying at most
        `MAX_CODE_ATTEMPTS` codes; None when every one was taken. The one code allocation every drafter shares."""
        for _ in range(MAX_CODE_ATTEMPTS):
            code = code_source()
            if await self.create_draft(draft.user_id, code, draft):
                return code
        return None
