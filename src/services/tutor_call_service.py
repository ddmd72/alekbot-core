"""
TutorCallService — a tutor call (`VoiceMode.TUTOR`) on the words of the Learning project the tutor is bound to
(alek-ops `designs/learning_type_build_plan.md` §4, §2.7). With no binding, or a closed project, nothing here applies
and the call runs exactly as before.

Two moments:
- `call_context(user_id)`, at call start: the bound project's slug, the block the call's session config carries
  (`domain/tutor_call_block`): the learner's profile, the project's mode, the must-say words with their meanings, the
  latest lesson's phrases, the words already answered today and the open topics, read from the project's files and
  drawn by code; the must-say words themselves (the call's opening list); and the learnt list the relay answers
  `learnt_phrases` from (`domain/voice_learnt_phrases`). A failure is logged and answers None: a call is never refused
  for a missing block.
- `send_call(...)`, when the learner sends a kept lesson call to its project (the call page's button, asking Lelik
  during the call, or Send on its Cabinet card; all through the owner inbox's `send_one`): the call goes to the project
  it opened with (`opening.slug`), never to whatever the tutor is bound to now, and only while that project is open and
  has its channel (else `no_project`). The call's file (the whole call verbatim, rendered by the caller from the call's
  reported turns; no model summary) gets the opening's must_say_today as its last part
  (`tutor_call_review_texts.with_must_say`), is kept in the project's workspace under `calls/` FIRST, then posted in the
  project's Slack channel, and one `tutor_call_review` worker task is queued for the project's own run "call review"
  (`TutorCallReviewTask`, which reads the kept file). Kept first, so a send is idempotent: a file this call already
  kept (`REUSED`, the name is the call's own) means it was sent, and nothing is posted or reviewed again; a post that
  failed takes the kept file back, so the next press posts it. The send answers in seconds: the run takes minutes, and
  Cloud Run throttles the CPU once a response is sent, so it never runs in the request. The run records the results
  with `learner_record`; nothing here writes `words.md`.
- `record_call_day(user_id, slug, started)`, when a call bound to a project ends, sent or not (`TutorCallHandoff`): the
  learner's day the call started, in their zone, goes on the project's clock (`ProjectStorePort.record_call_day`), the
  call's trace the silence ladder reads as activity (`learning_silence.project_last_active_day`). A failure is logged
  and answers False: the call itself is never held up by it.

The module also holds the two small value objects of the service's moments (`TutorCallContext`, `CallDelivery`): the
one-public-class rule is waived on purpose, they are the service's own arguments and answers.

Public interface:
    TutorCallService(bound_project, projects, template_of, workspace, users, *, delivery, now=...)
    call_context(user_id) -> Optional[TutorCallContext]
    send_call(user_id, account_id, text, name, title, opening=None) -> CallTextFileOutcome     never raises
    record_call_day(user_id, slug, started) -> bool                                           never raises
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Awaitable, Callable, Optional, Tuple

from ..domain.call_opening import CallOpening
from ..domain.call_text_file import CallTextFileOutcome
from ..domain.local_time import local_date
from ..domain.project import Project
from ..domain.project_awaiting_answers import local_today
from ..domain.project_fold_inputs import project_file_path
from ..domain.project_template import ProjectTemplate, RegistryRole
from ..domain.tutor_call_block import MustSayWord, learner_profile, lesson_lists, render_tutor_block
from ..domain.tutor_call_review_texts import TUTOR_CALL_ORIGIN, call_file_path, with_must_say
from ..domain.tutor_lesson_opening import LessonOpening
from ..domain.voice_learnt_phrases import LearntList, learnt_from_words
from ..domain.workspace import BackgroundWrite
from ..ports.alert_sink import AlertSinkPort
from ..ports.project_store_port import ProjectStorePort
from ..ports.task_queue import TaskQueue
from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .user_notification_service import UserNotificationService
    from .workspace_service import WorkspaceService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class TutorCallContext:
    slug: str
    block: str
    words: Tuple[MustSayWord, ...] = ()
    learnt: Optional[LearntList] = None

    @property
    def opening(self) -> LessonOpening:
        return LessonOpening(self.slug, self.words)


@dataclass(frozen=True)
class CallDelivery:
    """What sending a call to its project needs: the Slack upload (`notifications`), the workspace write (`files`), the
    review task's queue and dispatch deadline (`queue`, `review_deadline_s`: the run's notification budget) and the
    ops alert of a failure after the upload."""

    notifications: "UserNotificationService"
    files: "WorkspaceService"
    queue: TaskQueue
    review_deadline_s: int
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
            words_text = await self._text(user_id, project.slug, words.path)
            blocks = next(iter(template.ledgers_with_role(RegistryRole.BLOCKS)), None) if template else None
            blocks_text = await self._text(user_id, project.slug, blocks.path) if blocks is not None else ""
            lists = lesson_lists(words, words_text, today, blocks, blocks_text)
            # The must-say words are what the call is judged on: the learnt list never holds one (the tool would give it away).
            learnt = LearntList(today, learnt_from_words(words, words_text, blocks, blocks_text,
                                                         exclude={w.record_id for w in lists.must_say}))
            mode = project.modes[-1].mode if project.modes else ""
            block = render_tutor_block(fields, mode, lists.must_say, lists.practise, lists.new, lists.topics)
            return TutorCallContext(project.slug, block, lists.must_say, learnt)
        except Exception:
            logger.error("[TutorCall] %s: the project block could not be built; call runs without it", user_id[:8],
                         exc_info=True)
            return None

    async def send_call(self, user_id: str, account_id: str, text: str, name: str, title: str,
                        opening: Optional[CallOpening] = None) -> CallTextFileOutcome:
        """Send the call to the project it opened with (module docstring): kept, posted, its review queued; Learning's
        `CallFileSource` (`domain/call_file_source.py`). `no_project` without a lesson opening, or when that project is
        closed, missing or has no channel; `failed` when the project could not be read or nothing reached the channel. A call already kept is answered saved with nothing done again. Once
        the file is posted the answer is saved: a later failure is logged and alerted."""
        if not isinstance(opening, LessonOpening):
            logger.info("[TutorCall] %s: the call names no project it opened with; call not sent", user_id[:8])
            return CallTextFileOutcome(saved=False, reason="no_project")
        try:
            project = await self._open_project(user_id, opening.slug)
        except Exception:
            logger.error("[TutorCall] %s: the call's project could not be read; call not sent", user_id[:8],
                         exc_info=True)
            return CallTextFileOutcome(saved=False, reason="failed")
        if project is None or not project.bound_channel:
            logger.info("[TutorCall] %s: the call's project is not open with a channel; call not sent", user_id[:8])
            return CallTextFileOutcome(saved=False, reason="no_project")
        text = with_must_say(text, opening.words)
        path = call_file_path(project.slug, name)
        kept, problem = await self._keep(user_id, path, text)
        if kept is BackgroundWrite.REUSED:
            logger.info("[TutorCall] %s: the call is already kept in project %s; it was sent, nothing sent again",
                        user_id[:8], project.slug)
            return CallTextFileOutcome(saved=True)
        data = text.encode("utf-8")
        if not await self._post(user_id, account_id, data, name, title, project.bound_channel):
            logger.error("[TutorCall] %s: the call's file was not posted in project %s", user_id[:8], project.slug)
            if kept is BackgroundWrite.WRITTEN:
                await self._take_back(user_id, project.slug, path)
            return CallTextFileOutcome(saved=False, reason="failed")
        logger.info("[TutorCall] %s: call file posted in project %s bytes=%d", user_id[:8], project.slug, len(data))
        if problem:
            await self._failed(user_id, project.slug, problem[0], problem[1])
        elif kept is BackgroundWrite.WRITTEN:
            await self._queue_review(user_id, project.slug, path)
        return CallTextFileOutcome(saved=True)

    async def record_call_day(self, user_id: str, slug: str, started: datetime) -> bool:
        """Record on project `slug`'s clock the learner's day (in their zone) a call bound to it started; True when the
        day was written. The day of a later call already recorded, a missing or closed project, or a failure (logged)
        writes nothing."""
        try:
            user = await self._users.get_user(user_id)
            day = local_date(started, user.config.timezone if user is not None else "UTC")
            return await self._projects.record_call_day(user_id, slug, day)
        except Exception:
            logger.error("[TutorCall] %s/%s: the bound call's day was not recorded; the silence ladder may count the "
                         "learner as quiet", user_id[:8], slug, exc_info=True)
            return False

    async def _keep(self, user_id: str, path: str,
                    text: str) -> Tuple[Optional[BackgroundWrite], Optional[Tuple[str, Optional[BaseException]]]]:
        """Keep the file before it is posted: how the write went (None: it raised) and, when it was not kept, what to
        alert once the post went through (no review then: the review reads the kept file). The call's own file
        already there is `REUSED`: an earlier send of this call."""
        try:
            outcome = await self._delivery.files.write_background(user_id, path, text, origin=TUTOR_CALL_ORIGIN)
        except Exception as exc:
            logger.error("[TutorCall] %s: the call's file could not be kept at %s", user_id[:8], path, exc_info=True)
            return None, (f"the call's file was posted but not kept in the workspace, so it gets no review: {exc}", exc)
        if outcome is BackgroundWrite.TAKEN:
            return outcome, (f"the call's file was posted but {path} holds another file, so it gets no review", None)
        return outcome, None

    async def _post(self, user_id: str, account_id: str, data: bytes, name: str, title: str, channel: str) -> bool:
        """The file posted in the project's channel; False when it was not (a raise counts as not posted: the kept
        file is taken back, so the next press posts it)."""
        try:
            return bool(await self._delivery.notifications.notify_file_bytes(
                user_id, account_id, data, name, title, channel_id_override=channel, platform_override="slack"))
        except Exception:
            logger.error("[TutorCall] %s: posting the call's file raised", user_id[:8], exc_info=True)
            return False

    async def _take_back(self, user_id: str, slug: str, path: str) -> None:
        """The file kept for a post that failed, deleted: a file left there would make the next press answer "already
        sent" for a call that never reached the channel (alerted when it cannot be taken back)."""
        try:
            await self._delivery.files.delete_background(user_id, path, origin=TUTOR_CALL_ORIGIN)
        except Exception as exc:
            await self._failed(user_id, slug, f"the call's file was kept at {path} but not posted, and could not be "
                                              f"taken back: the next send counts it as sent", exc)

    async def _queue_review(self, user_id: str, slug: str, path: str) -> None:
        """One `tutor_call_review` worker task, named by the kept file: a second press of the same call is the same
        task while it lives."""
        try:
            await self._delivery.queue.enqueue_worker_task(
                "tutor_call_review", {"user_id": user_id, "slug": slug, "path": path},
                deadline_seconds=self._delivery.review_deadline_s, dedup_key=f"{user_id}:{path}")
        except Exception as exc:
            await self._failed(user_id, slug, f"the call's file was posted and kept as {path} but its review was not "
                                              f"queued: {exc}", exc)
            return
        logger.info("[TutorCall] %s: call review of %s queued", user_id[:8], slug)

    async def _failed(self, user_id: str, slug: str, what: str, exc: Optional[BaseException] = None) -> None:
        logger.error("[TutorCall] %s/%s: %s", user_id[:8], slug, what, exc_info=exc)
        if self._delivery.alerts is None:
            return
        try:
            await self._delivery.alerts.post(f"Tutor call to project {slug} (user {user_id[:8]}): {what}")
        except Exception:
            logger.error("[TutorCall] %s: the failure alert failed", user_id[:8], exc_info=True)
