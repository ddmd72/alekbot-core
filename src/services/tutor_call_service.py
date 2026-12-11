"""
TutorCallService — a tutor call (`VoiceMode.TUTOR`) on the words of the Learning project the tutor is bound to
(alek-ops `designs/learning_type_build_plan.md` §4, §2.7). With no binding, or a closed project, nothing here applies
and the call runs exactly as before.

Two moments:
- `call_context(user_id)`, at call start: the bound project's slug and the block the call's session config carries
  (`domain/tutor_call_block`): the learner's profile, the project's mode and today's must-say words, read from the
  project's files and drawn by code. A failure is logged and answers None: a call is never refused for a missing block.
- `send_call(...)`, when the learner presses the call page's "to the project" button: the call's file (the whole call
  verbatim with Lelik's notes, rendered by the caller; no model summary) is posted in the bound project's Slack channel,
  kept in the project's workspace under `calls/`, and the project's own run "call review" starts with the file's text
  in its event (`domain/tutor_call_review_texts`). The run records the results with `learner_record`; this service
  never writes `words.md`. It runs before the route answers (Cloud Run throttles the CPU after the response).

The module also holds the two small value objects of the service's moments (`TutorCallContext`, `CallDelivery`): the
one-public-class rule is waived on purpose, they are the service's own arguments and answers.

Public interface:
    TutorCallService(bound_project, projects, template_of, workspace, users, *, delivery, now=...)
    call_context(user_id) -> Optional[TutorCallContext]
    send_call(user_id, account_id, text, name, title) -> CallTextFileOutcome     never raises
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Optional

from ..domain.call_text_file import CallTextFileOutcome
from ..domain.notification_kind import NotificationKind
from ..domain.project import Project
from ..domain.project_awaiting_answers import local_today
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_template import ProjectTemplate, RegistryRole
from ..domain.tutor_call_block import learner_profile, must_say_words, render_tutor_block
from ..domain.tutor_call_review_texts import TUTOR_CALL_ORIGIN, alert_frame, event_header
from ..domain.turn_event import TurnEvent
from ..domain.workspace import BackgroundWrite
from ..ports.alert_sink import AlertSinkPort
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .user_notification_service import UserNotificationService
    from .workspace_service import WorkspaceService

# The folder of a project's sent calls, relative to the project's folder.
CALLS_FOLDER = "calls/"
# The run's SLA: one Smart run that reads the call, records its results in one batch and answers the learner. A
# reminder may end silent, which this run must not (the learner asked for it); the external task's budget fits it.
CALL_REVIEW_KIND = NotificationKind.EXTERNAL_TASK


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class TutorCallContext:
    slug: str
    block: str


@dataclass(frozen=True)
class CallDelivery:
    """What sending a call to its project needs: the Slack upload and the run (`notifications`), the workspace write
    (`files`), the user's agents before the run (`ensure_agents`) and the ops alert of a failure after the upload."""

    notifications: "UserNotificationService"
    files: "WorkspaceService"
    ensure_agents: Callable[[str], Awaitable[Any]]
    alerts: Optional[AlertSinkPort] = None


class TutorCallService:
    def __init__(
        self,
        bound_project: Callable[[str], Awaitable[Optional[str]]],
        projects: ProjectStorePort,
        template_of: Callable[[str, str], Awaitable[Optional[ProjectTemplate]]],
        workspace: WorkspaceStorePort,
        users: UserRepository,
        *,
        delivery: CallDelivery,
        now: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._bound_project = bound_project
        self._projects = projects
        self._template_of = template_of
        self._workspace = workspace
        self._users = users
        self._delivery = delivery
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

    async def send_call(self, user_id: str, account_id: str, text: str, name: str, title: str) -> CallTextFileOutcome:
        """Post the call's file in the bound project's channel, keep it in the project's workspace and start the call
        review run. `no_project` when the learner has no open bound project with a channel; `failed` when nothing
        reached the channel. Once the file is posted the answer is saved: a later failure is logged and alerted."""
        try:
            project = await self._open_project(user_id, await self._bound_project(user_id))
        except Exception:
            logger.error("[TutorCall] %s: the bound project could not be read; call not sent", user_id[:8],
                         exc_info=True)
            return CallTextFileOutcome(saved=False, reason="failed")
        if project is None or not project.bound_channel:
            logger.info("[TutorCall] %s: no open bound project with a channel; call not sent", user_id[:8])
            return CallTextFileOutcome(saved=False, reason="no_project")
        data = text.encode("utf-8")
        posted = await self._delivery.notifications.notify_file_bytes(
            user_id, account_id, data, name, title, channel_id_override=project.bound_channel, platform_override="slack")
        if not posted:
            logger.error("[TutorCall] %s: the call's file was not posted in project %s", user_id[:8], project.slug)
            return CallTextFileOutcome(saved=False, reason="failed")
        logger.info("[TutorCall] %s: call file posted in project %s bytes=%d", user_id[:8], project.slug, len(data))
        path = await self._keep(user_id, project.slug, name, text)
        await self._start_review(user_id, account_id, project.slug, path, text)
        return CallTextFileOutcome(saved=True)

    async def _keep(self, user_id: str, slug: str, name: str, text: str) -> str:
        """The workspace path the file is kept at; "" when it could not be (logged and alerted)."""
        path = project_file_path(slug, CALLS_FOLDER + name)
        try:
            outcome = await self._delivery.files.write_background(user_id, path, text, origin=TUTOR_CALL_ORIGIN)
        except Exception as exc:
            await self._failed(user_id, slug, f"the call's file was posted but not kept in the workspace: {exc}", exc)
            return ""
        if outcome is BackgroundWrite.TAKEN:
            await self._failed(user_id, slug, f"the call's file was posted but {path} holds another file")
            return ""
        return path

    async def _start_review(self, user_id: str, account_id: str, slug: str, path: str, text: str) -> None:
        try:
            await self._delivery.ensure_agents(user_id)
            result = await self._delivery.notifications.notify(
                user_id=user_id, account_id=account_id, system_alert=alert_frame(path), kind=CALL_REVIEW_KIND,
                agent_id_override=f"smart_response_agent_{user_id}", suppress_transient_retry=True,
                origin_detail=TUTOR_CALL_ORIGIN, project_slug=slug,
                turn_event=TurnEvent(event_header(path), tuple(text.splitlines())))
        except Exception as exc:
            await self._failed(user_id, slug, f"the call's file was posted but the review run failed: {exc}", exc)
            return
        logger.info("[TutorCall] %s: call review in %s delivered=%s", user_id[:8], slug, result.delivered)
        if not result.delivered:
            await self._failed(user_id, slug, f"the call's file was posted but the review run was not delivered "
                                              f"({result.error})")

    async def _failed(self, user_id: str, slug: str, what: str, exc: Optional[BaseException] = None) -> None:
        logger.error("[TutorCall] %s/%s: %s", user_id[:8], slug, what, exc_info=exc)
        if self._delivery.alerts is None:
            return
        try:
            await self._delivery.alerts.post(f"Tutor call to project {slug} (user {user_id[:8]}): {what}")
        except Exception:
            logger.error("[TutorCall] %s: the failure alert failed", user_id[:8], exc_info=True)
