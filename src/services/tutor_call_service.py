"""
TutorCallService — a tutor call (`VoiceMode.TUTOR`) on the words of the Learning project the tutor is bound to
(alek-ops `designs/learning_type_build_plan.md` §4). With no binding, or a closed project, nothing here applies and the
call runs exactly as before.

Two moments:
- `call_context(user_id)`, at call start: the bound project's slug and the block the call's session config carries
  (`domain/tutor_call_block`): the learner's profile, the project's mode and today's must-say words, read from the
  project's files and drawn by code. A failure is logged and answers None: a call is never refused for a missing block.
- `deliver_summary(...)`, at call end, before the route answers (Cloud Run throttles CPU after the response): a separate
  summarizer call with required fields (`domain/tutor_call_summary`), handed to the project's inbox as the sender's
  judgement (source `voice`). The project's own run applies the results with `learner_record`; this service never
  writes `words.md`.

Public interface:
    TutorCallService(bound_project, projects, template_of, workspace, users, extractor, inbox, now=...)
    call_context(user_id) -> Optional[TutorCallContext]
    deliver_summary(user_id, account_id, call_id, slug, turns) -> bool     False: nothing stored (logged)
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

from ..domain.project import Project
from ..domain.project_awaiting_answers import local_today
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_inbox import (
    MAX_OPEN_ITEMS, TEXT_MAX_CHARS, InboxAddressee, InboxItem, InboxSource, InboxSourceKind, InboxWhose,
    inbox_item_id)
from ..domain.project_template import ProjectTemplate, RegistryRole
from ..domain.secret_digest import fingerprint
from ..domain.tutor_call_block import learner_profile, must_say_words, render_tutor_block
from ..domain.tutor_call_summary import check_tutor_summary, render_summary_text
from ..domain.voice_mode import TUTOR_PROJECT_SUMMARIZER_TYPE
from ..ports.companion_extractor_port import CompanionExtractorPort
from ..ports.project_inbox_port import ProjectInboxPort
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class TutorCallContext:
    slug: str
    block: str


class TutorCallService:
    def __init__(
        self,
        bound_project: Callable[[str], Awaitable[Optional[str]]],
        projects: ProjectStorePort,
        template_of: Callable[[str, str], Awaitable[Optional[ProjectTemplate]]],
        workspace: WorkspaceStorePort,
        users: UserRepository,
        extractor: CompanionExtractorPort,
        inbox: ProjectInboxPort,
        now: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._bound_project = bound_project
        self._projects = projects
        self._template_of = template_of
        self._workspace = workspace
        self._users = users
        self._extractor = extractor
        self._inbox = inbox
        self._now = now

    async def _open_project(self, user_id: str, slug: Optional[str]) -> Optional[Project]:
        if not slug:
            return None
        project = await self._projects.get_project(user_id, slug)
        return project if project is not None and project.archived is None else None

    async def _text(self, user_id: str, slug: str, path: str) -> str:
        try:
            blob = await self._workspace.read(user_id, project_file_path(slug, path))
        except FileNotFoundError:
            return ""
        return blob.data.decode("utf-8", errors="replace")

    async def call_context(self, user_id: str) -> Optional[TutorCallContext]:
        """The bound, open project and the call's block; None when the call has none (or the read failed)."""
        try:
            project = await self._open_project(user_id, await self._bound_project(user_id))
            if project is None:
                return None
            template = await self._template_of(user_id, project.slug)
            words = next(iter(template.ledgers_with_role(RegistryRole.WORDS)), None) if template else None
            profile = next(iter(template.ledgers_with_role(RegistryRole.PROFILE)), None) if template else None
            if words is None or profile is None:
                logger.warning("[TutorCall] %s: project %s has no words or profile registry; call runs without it",
                               user_id[:8], project.slug)
                return None
            user = await self._users.get_user(user_id)
            today = local_today(self._now(), user.config.timezone if user is not None else "UTC")
            fields = learner_profile(profile, await self._text(user_id, project.slug, profile.path))
            due = must_say_words(words, await self._text(user_id, project.slug, words.path), today)
            mode = project.modes[-1].mode if project.modes else ""
            return TutorCallContext(project.slug, render_tutor_block(fields, mode, due))
        except Exception:
            logger.error("[TutorCall] %s: the project block could not be built; call runs without it", user_id[:8],
                         exc_info=True)
            return None

    async def deliver_summary(self, user_id: str, account_id: str, call_id: str, slug: str,
                              turns: List[Dict[str, Any]]) -> bool:
        """Summarize the call and put the result in the project's inbox. Raises when the summarizer fails (the route
        alerts); False, logged, when the project is closed or its inbox is full."""
        if await self._open_project(user_id, slug) is None:
            logger.info("[TutorCall] %s: project %s is closed; the call summary is not delivered", user_id[:8], slug)
            return False
        extraction = await self._extractor.extract(TUTOR_PROJECT_SUMMARIZER_TYPE, account_id, user_id, turns)
        summary = check_tutor_summary(extraction)
        if summary.incomplete:
            logger.warning("[TutorCall] %s: summary of call %s is incomplete: %s", user_id[:8], fingerprint(call_id),
                           ",".join(summary.incomplete))
        text = render_summary_text(summary, TEXT_MAX_CHARS)
        turn_id = f"call:{fingerprint(call_id)}"
        if len(await self._inbox.list_open(user_id, slug)) >= MAX_OPEN_ITEMS:
            logger.error("[TutorCall] %s: inbox of %s is full; call summary not stored", user_id[:8], slug)
            return False
        await self._inbox.put(InboxItem(
            item_id=inbox_item_id(turn_id, slug, "", text), user_id=user_id, account_id=account_id,
            addressee=InboxAddressee(ref=slug), source=InboxSource(kind=InboxSourceKind.VOICE, ref="", turn_id=turn_id),
            whose=InboxWhose.SENDER_JUDGEMENT, text=text, created_at=self._now()))
        return True
