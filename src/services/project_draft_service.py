"""ProjectDraftService — the owner's save of a project draft, one path for every kind (`domain.project_draft`; decision
`project_owner_texts_by_draft.md`).

The owner saves a draft by the Save click (`ProjectDraftSaveChoice`) or by `$project save CODE`; both end here. The save
reads the draft under the owner's own id (another user's code is never found), hands it to the applier of its kind and,
once the applier wrote, deletes it. The applier re-runs every check of its kind before it writes and refuses with
`ProjectDraftRefused`; a refusal leaves the draft in place. Today's appliers: `ProjectTextService` for `brief` and
`rules`, `ProjectManagementService` for `create` and `bind` (those answer with the `$project` reply of what they did,
carried on the result as `reply`). A kind with no applier (the composition left it out) is refused as unavailable and
logged at ERROR.

Drafts are written by the drafters themselves through the one store (`ProjectDraftRepository.store_draft`).
"""
from typing import Mapping, Optional, Protocol, Union

from ..domain.exceptions import ProjectDraftRefused
from ..domain.project_command import ProjectReply
from ..domain.project_draft import ProjectDraft, ProjectDraftKind, ProjectDraftSaved, SaveOutcome, SaveRefusal
from ..ports.project_draft_repository import ProjectDraftRepository
from ..utils.logger import logger


class ProjectDraftApplier(Protocol):
    """Writes one kind of draft on the owner's save: `SaveOutcome` when it wrote (or the kind's own reply, for a kind
    that answers itself), `ProjectDraftRefused` when a check failed (nothing written). Backend errors propagate."""

    async def apply(self, draft: ProjectDraft, code: str) -> Union[SaveOutcome, ProjectReply]: ...


class ProjectDraftService:
    """See the module docstring."""

    def __init__(self, drafts: ProjectDraftRepository, appliers: Mapping[ProjectDraftKind, ProjectDraftApplier]) -> None:
        self._drafts = drafts
        self._appliers = dict(appliers)

    async def save(self, user_id: str, code: str) -> ProjectDraftSaved:
        """Apply the draft `code` of `user_id`; `ProjectDraftRefused` when there is none, when its kind has no
        applier, or when the applier refused. Backend errors propagate."""
        draft = await self._drafts.get_draft(user_id, code)
        if draft is None:
            raise ProjectDraftRefused(SaveRefusal.NOT_FOUND)
        applier = self._appliers.get(draft.kind)
        if applier is None:
            logger.error("[ProjectDraft] draft %s of %s has kind %s, which no applier serves", code, user_id[:8],
                         draft.kind.value)
            raise ProjectDraftRefused(SaveRefusal.UNAVAILABLE, draft)
        applied = await applier.apply(draft, code)
        reply: Optional[ProjectReply] = applied if isinstance(applied, ProjectReply) else None
        outcome = SaveOutcome.APPLIED if reply is not None else applied
        try:
            await self._drafts.delete_draft(user_id, code)
        except Exception as e:
            logger.error("[ProjectDraft] draft %s of %s not deleted after the save: %s", code, user_id[:8], e)
        logger.info("[ProjectDraft] saved %s of %s for %s: %s", draft.kind.value, draft.slug, user_id[:8],
                    outcome.value)
        return ProjectDraftSaved(outcome=outcome, draft=draft, reply=reply)

    async def peek(self, user_id: str, code: str) -> Optional[ProjectDraft]:
        """The draft `code` of `user_id`, or None; reads only (the Save button's label and owner check)."""
        return await self._drafts.get_draft(user_id, code)
