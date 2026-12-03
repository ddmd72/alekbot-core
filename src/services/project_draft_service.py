"""ProjectDraftService — the owner's save of a project draft, one path for every kind (`domain.project_draft`; decision
`project_owner_texts_by_draft.md`).

The owner saves a draft by the Save click (`ProjectDraftSaveChoice`) or by `$project save CODE`; both end here. The save
reads the draft under the owner's own id (another user's code is never found), hands it to the applier of its kind and,
once the applier wrote, deletes it. The applier re-runs every check of its kind before it writes and refuses with
`ProjectDraftRefused`; a refusal leaves the draft in place. Today's appliers: `ProjectTextService` for `brief` and
`rules`, `ProjectManagementService` for the projects specialist's kinds (`create`, `bind`, `attach`, `detach`, `model`,
`unbind`; those answer with the `$project` reply of what they did, carried on the result as `reply`). A save may carry
an option the kind offers as a second button (`SAVE_OPTIONS`: a `model` switch that also starts fresh); an option the
kind does not offer is refused as no such draft, and only a save with an option hands it to the applier. A kind with
no applier (the composition left it out) is refused as unavailable and logged at ERROR.

Once the applier has written, and once it has refused for good, the save tells `events` (when wired), which queues the
turn that follows the owner's choice (`domain.project_draft_event`: which kinds and refusals get one; a save with an
option gets none). The event is queued after the write and the draft's delete, never at the press; a failure to queue
it is logged at ERROR and changes nothing of the save or its answer.

Drafts are written by the drafters themselves through the one store (`ProjectDraftRepository.store_draft`).
"""
from typing import Awaitable, Mapping, Optional, Protocol, Union, cast

from ..domain.exceptions import ProjectDraftRefused
from ..domain.project_command import ProjectReply
from ..domain.project_draft import ProjectDraft, ProjectDraftKind, ProjectDraftSaved, SaveOutcome, SaveRefusal
from ..domain.project_draft_event import emits_on_refusal, emits_on_save
from ..domain.project_draft_receipt import option_allowed
from ..ports.project_draft_repository import ProjectDraftRepository
from ..utils.logger import logger


class ProjectDraftApplier(Protocol):
    """Writes one kind of draft on the owner's save: `SaveOutcome` when it wrote (or the kind's own reply, for a kind
    that answers itself), `ProjectDraftRefused` when a check failed (nothing written). Backend errors propagate."""

    async def apply(self, draft: ProjectDraft, code: str) -> Union[SaveOutcome, ProjectReply]: ...


class ProjectDraftOptionApplier(Protocol):
    """An applier whose kinds take a save option (`SAVE_OPTIONS`)."""

    async def apply(self, draft: ProjectDraft, code: str,
                    option: Optional[str] = None) -> Union[SaveOutcome, ProjectReply]: ...


class ProjectDraftEvents(Protocol):
    """Queues the turn that follows the owner's save (`ProjectDraftEventSender`). Backend errors propagate."""

    async def saved(self, code: str, saved: ProjectDraftSaved) -> None: ...

    async def refused(self, code: str, refused: ProjectDraftRefused) -> None: ...


class ProjectDraftService:
    """See the module docstring."""

    def __init__(self, drafts: ProjectDraftRepository, appliers: Mapping[ProjectDraftKind, ProjectDraftApplier],
                 events: Optional[ProjectDraftEvents] = None) -> None:
        self._drafts = drafts
        self._appliers = dict(appliers)
        self._events = events

    async def save(self, user_id: str, code: str, option: Optional[str] = None) -> ProjectDraftSaved:
        """Apply the draft `code` of `user_id` (with `option`, a second button's save); `ProjectDraftRefused` when there
        is none, when its kind takes no such option, when its kind has no applier, or when the applier refused.
        Backend errors propagate."""
        draft = await self._drafts.get_draft(user_id, code)
        if draft is None or not option_allowed(draft.kind, option):
            raise ProjectDraftRefused(SaveRefusal.NOT_FOUND)
        applier = self._appliers.get(draft.kind)
        if applier is None:
            logger.error("[ProjectDraft] draft %s of %s has kind %s, which no applier serves", code, user_id[:8],
                         draft.kind.value)
            raise ProjectDraftRefused(SaveRefusal.UNAVAILABLE, draft)
        try:
            applied = (await applier.apply(draft, code) if option is None
                       else await cast(ProjectDraftOptionApplier, applier).apply(draft, code, option))
        except ProjectDraftRefused as refused:
            if self._events is not None and emits_on_refusal(draft.kind, refused.reason, option):
                await self._tell(code, draft, self._events.refused(code, refused))
            raise
        reply: Optional[ProjectReply] = applied if isinstance(applied, ProjectReply) else None
        outcome = SaveOutcome.APPLIED if reply is not None else applied
        try:
            await self._drafts.delete_draft(user_id, code)
        except Exception as e:
            logger.error("[ProjectDraft] draft %s of %s not deleted after the save: %s", code, user_id[:8], e)
        logger.info("[ProjectDraft] saved %s of %s for %s: %s", draft.kind.value, draft.slug, user_id[:8],
                    outcome.value)
        saved = ProjectDraftSaved(outcome=outcome, draft=draft, reply=reply)
        if self._events is not None and emits_on_save(draft.kind, option):
            await self._tell(code, draft, self._events.saved(code, saved))
        return saved

    async def peek(self, user_id: str, code: str) -> Optional[ProjectDraft]:
        """The draft `code` of `user_id`, or None; reads only (the Save button's label and owner check)."""
        return await self._drafts.get_draft(user_id, code)

    @staticmethod
    async def _tell(code: str, draft: ProjectDraft, queued: Awaitable[None]) -> None:
        """Await the queue of the save's turn; a failure is logged at ERROR and the save's answer stands."""
        try:
            await queued
        except Exception as e:
            logger.error("[ProjectDraft] the turn after the save of %s (%s of %s for %s) was not queued: %s: %s",
                         code, draft.kind.value, draft.slug, draft.user_id[:8], type(e).__name__, e)
