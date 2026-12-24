"""
TutorCallService — a tutor call (`VoiceMode.TUTOR`) on the words of the Learning project the tutor is bound to
(alek-ops `designs/learning_type_build_plan.md` §4, §2.7). With no binding, or a closed project, nothing here applies
and the call runs exactly as before.

Two moments:
- `call_context(project)`, at call start, for the open project the user's voice binding names (the host reads the
  binding and asks hook 6 with the project, `voice_bound_project`; P8): the project's slug, the block the call's session config carries
  (`domain/coaching_types/learning/tutor_call_block`): the project's mode, the must-say words with their meanings, the
  latest lesson's phrases, the words already answered today and the open topics, read from the project's files and
  drawn by code; the must-say words themselves (the call's opening list); and the learnt list the relay answers
  `learnt_phrases` from (`domain/coaching_types/learning/voice_learnt_phrases`). The block's learner fields (language,
  minutes, how to talk)
  are empty: the profile they were read from went with the Learning PoC's old ledgers (COACHING_PLATFORM_RFC §6.3
  P5b2). A failure is logged and answers None: a call is never refused for a missing block.
  A course says itself which stage the block has (`CallCourse.mode`): it knows one before the project has a mode.
  When the project is a coaching programme (`course`, a reader composition gives) the call takes more
  (COACHING_PLATFORM_RFC §5.6.2, `call_course`): the learner's languages and wishes, the task the lesson plan has for a
  call, what is known of the call itself, a must_say_today that takes in the phrases on hold and has those of the task's scene first, and three lists to ask for (`call_word_lists`) in place of
  the learnt one. The reader's failure is logged, and the call then runs as a course's without what could not be read.
  Without a reader, and for a project that is no programme, the call is built as before, byte for byte.
- `send_call(...)`, when the learner sends a kept lesson call to its project (the call page's button, asking Lelik
  during the call, or Send on its Cabinet card; all through the owner inbox's `send_one`): the call goes to the project
  it opened with (`opening.slug`), never to whatever the tutor is bound to now, and only while that project is open and
  has its channel (else `no_project`). The call's file (the whole call verbatim, rendered by the caller from the call's
  reported turns; no model summary) gets the opening's task, when it had one (`kept_call.with_task`), and its
  must_say_today as its last part (`tutor_call_review_texts.with_must_say`), is kept in the project's workspace under `calls/` FIRST, then posted in the
  project's Slack channel without the task and what is told of the pace (the learner reads that copy, and a scene that was
  broken off is played again), and one `tutor_call_review` worker task is queued for the project's own run "call review"
  (`TutorCallReviewTask`, which reads the kept file). Kept first, so a send is idempotent: a file this call already
  kept (`REUSED`, the name is the call's own) means it was sent, and nothing is posted or reviewed again, but for a call
  of a course that is still unread because its review failed: that one gets a new try (`send_call_again`); a post that
  failed takes the kept file back, so the next press posts it. The send answers in seconds: the run takes minutes, and
  Cloud Run throttles the CPU once a response is sent, so it never runs in the request. The run records the results
  with `learner_record`; nothing here writes `words.md`.

- `send_call_again(...)`, when the learner sends a call that already went (the owner inbox answers such a press without
  `send_call`, `OwnerInboxService.send_one`): a call whose review failed and that is still unread (`marked`, which
  composition gives for a course, answers the call's newest mark; `domain/coaching_types/learning/call_unread`) gets a try at
  once, one for all the presses of `ONE_PRESS_S` seconds. Any other call stays as it is: one that was read, and one whose
  review is still going on.

The module also holds the two small value objects of the service's moments (`TutorCallContext`, `CallDelivery`): the
one-public-class rule is waived on purpose, they are the service's own arguments and answers.

Public interface:
    TutorCallService(projects, template_of, workspace, users, *, delivery, now=..., course=None, marked=none_marked)
        course(user_id, slug, zone) -> Optional[CallCourse]      None: the project is no programme
        marked(user_id, slug, path) -> Optional[CallMark]        how a sent call stands whose review failed; None: none did
    call_context(project) -> Optional[TutorCallContext]
    send_call(user_id, account_id, text, name, title, opening=None) -> CallTextFileOutcome     never raises
    send_call_again(user_id, name, opening) -> bool      never raises; False: a new try was due and could not be started
    queue_review_again(queue, deadline_s, user_id, slug, path, attempt, delay_s, name="")       a later try of a review that
                                                         failed; `name`: what names the task, when it is not the try's number
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Awaitable, Callable, Optional, Tuple, Union

from ....domain.call_local_tool import ServeList
from ....domain.call_opening import CallOpening
from ....domain.call_text_file import CallTextFileOutcome
from ....domain.project import Project
from ....domain.project_awaiting_answers import local_today
from ....domain.project_fold_inputs import project_file_path
from ....domain.project_template import LedgerFile, ProjectTemplate, RegistryRole
from ....domain.coaching_types.learning.call_course import CallCourse
from ....domain.coaching_types.learning.call_pace import with_pace, with_paces
from ....domain.coaching_types.learning.call_tries import MAX_REVIEW_TRIES
from ....domain.coaching_types.learning.call_unread import CallMark
from ....domain.coaching_types.learning.call_word_lists import course_must_say, course_tools
from ....domain.coaching_types.learning.kept_call import CallTask, with_task
from ....domain.coaching_types.learning.tutor_call_block import (MustSayWord, lesson_lists, render_course_block,
                                                                 render_tutor_block)
from ....domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_ORIGIN, call_file_path, with_must_say
from ....domain.coaching_types.learning.tutor_lesson_opening import LessonOpening
from ....domain.coaching_types.learning.voice_learnt_phrases import LearntList, learnt_from_words
from ....domain.voice_pace import VoicePace
from ....domain.workspace import BackgroundWrite
from ....ports.alert_sink import AlertSinkPort
from ....ports.project_store_port import ProjectStorePort
from ....ports.task_queue import TaskQueue
from ....ports.user_repository import UserRepository
from ....ports.workspace_store_port import WorkspaceStorePort
from ....utils.logger import logger

if TYPE_CHECKING:
    from ...task_dispatch_service import TaskDispatchService
    from ...user_notification_service import UserNotificationService
    from ...workspace_service import WorkspaceService


CourseOf = Callable[[str, str, str], Awaitable[Optional[CallCourse]]]
MarkOf = Callable[[str, str, str], Awaitable[Optional[CallMark]]]
ONE_PRESS_S = 300           # presses that close together are one: the queue refuses a second task of one name


async def none_marked(user_id: str, slug: str, path: str) -> Optional[CallMark]:
    """Where no project is a course: no call's failed review is marked, so a call sent again stays as it is."""
    return None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class TutorCallContext:
    """`learnt`: the learnt list of a project that is no course; a course has `course_tools` in its place, and `task`
    when its line asks something of a call, and always `pace`, as its block says it."""

    slug: str
    block: str
    words: Tuple[MustSayWord, ...] = ()
    learnt: Optional[LearntList] = None
    task: Optional[CallTask] = None
    course_tools: Tuple[ServeList, ...] = ()
    pace: Optional[VoicePace] = None

    @property
    def opening(self) -> LessonOpening:
        return LessonOpening(self.slug, self.words, self.task, self.pace)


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


async def queue_review_again(queue: Union["TaskDispatchService", TaskQueue], deadline_s: int, user_id: str, slug: str, path: str,
                             attempt: int, delay_s: int, name: str = "") -> None:
    """The review of a course's call once more, `delay_s` seconds from now (`TutorCallReviewTask`, which counts the tries).
    Named by the call and the try, so a repeated enqueue makes no second one. An enqueue that failed raises."""
    await queue.enqueue_worker_task(
        "tutor_call_review", {"user_id": user_id, "slug": slug, "path": path, "attempt": attempt},
        delay_seconds=delay_s, deadline_seconds=deadline_s, dedup_key=f"{user_id}:{path}:{name or attempt}")


class TutorCallService:
    def __init__(
        self,
        projects: ProjectStorePort,
        template_of: Callable[[str, str], Awaitable[Optional[ProjectTemplate]]],
        workspace: WorkspaceStorePort,
        users: UserRepository,
        *,
        delivery: CallDelivery,
        now: Callable[[], datetime] = _utcnow,
        course: Optional[CourseOf] = None,
        marked: MarkOf = none_marked,
    ) -> None:
        self._projects = projects
        self._template_of = template_of
        self._workspace = workspace
        self._users = users
        self._delivery = delivery
        self._now = now
        self._course = course
        self._marked = marked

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

    async def call_context(self, project: Project) -> Optional[TutorCallContext]:
        """The call's block from `project`, the open project the user's voice binding names (the host reads it, hook 6);
        None when the call has none (no words registry, or the read failed)."""
        user_id = project.user_id
        try:
            template = await self._template_of(user_id, project.slug)
            words = next(iter(template.ledgers_with_role(RegistryRole.WORDS)), None) if template else None
            if words is None:
                logger.warning("[TutorCall] %s: project %s has no words registry; call runs without it",
                               user_id[:8], project.slug)
                return None
            user = await self._users.get_user(user_id)
            zone = user.config.timezone if user is not None else "UTC"
            today = local_today(self._now(), zone)
            blocks = next(iter(template.ledgers_with_role(RegistryRole.BLOCKS)), None) if template else None
            files = self._files(user_id, project.slug, words, blocks)
            if self._course is None:
                words_text, blocks_text = await files
            else:
                (words_text, blocks_text), course = await asyncio.gather(
                    files, self._course_of(self._course, user_id, project.slug, zone))
                if course is not None:
                    return self._of_course(project, course, words, words_text, blocks, blocks_text, today)
            lists = lesson_lists(words, words_text, today, blocks, blocks_text)
            # The must-say words are what the call is judged on: the learnt list never holds one (the tool would give it away).
            learnt = LearntList(today, learnt_from_words(words, words_text, blocks, blocks_text,
                                                         exclude={w.record_id for w in lists.must_say}))
            block = render_tutor_block({}, self._mode(project), lists.must_say, lists.practise, lists.new, lists.topics)
            return TutorCallContext(project.slug, block, lists.must_say, learnt)
        except Exception:
            logger.error("[TutorCall] %s: the project block could not be built; call runs without it", user_id[:8],
                         exc_info=True)
            return None

    @staticmethod
    def _mode(project: Project) -> str:
        return project.modes[-1].mode if project.modes else ""

    async def _files(self, user_id: str, slug: str, words: LedgerFile,
                     blocks: Optional[LedgerFile]) -> Tuple[str, str]:
        words_text = await self._text(user_id, slug, words.path)
        return words_text, await self._text(user_id, slug, blocks.path) if blocks is not None else ""

    @staticmethod
    async def _course_of(course: CourseOf, user_id: str, slug: str, zone: str) -> Optional[CallCourse]:
        try:
            return await course(user_id, slug, zone)
        except Exception:
            logger.error("[TutorCall] %s: the course of project %s could not be read; the call runs without its task",
                         user_id[:8], slug, exc_info=True)
            return CallCourse(read=False)

    def _of_course(self, project: Project, course: CallCourse, words: LedgerFile, words_text: str,
                   blocks: Optional[LedgerFile], blocks_text: str, today: date) -> TutorCallContext:
        lists = lesson_lists(words, words_text, today, blocks, blocks_text,
                             must_say=course_must_say(words, words_text, today, course.scene, course.last_call))
        profile = {"language": course.language, "first_language": course.first_language,
                   "how_to_talk": course.how_to_talk}
        mode, way = course.mode(self._mode(project)), course.way(self._mode(project))
        block = render_course_block(profile, mode, lists, course.task.text if course.task else "",
                                    course.task.measure if course.task else None, way, course.known)
        return TutorCallContext(
            project.slug, block, lists.must_say, task=course.task, pace=way.pace,
            course_tools=course_tools(words, words_text, blocks, blocks_text, today, lists.must_say, course))

    async def send_call(self, user_id: str, account_id: str, text: str, name: str, title: str,
                        opening: Optional[CallOpening] = None) -> CallTextFileOutcome:
        """Send the call to the project it opened with (module docstring): kept, posted, its review queued; Learning's
        `CallFileSource` (`domain/call_file_source.py`). `no_project` without a lesson opening, or when that project is
        closed, missing or has no channel; `failed` when the project could not be read or nothing reached the channel, or a
        new try of a call still unread could not be started. A call already kept is answered saved, with nothing else done
        again. Once the file is posted the answer is saved: a later failure is logged and alerted."""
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
        posted = with_must_say(text, opening.words)
        text = with_must_say(with_task(with_pace(with_paces(text, opening.call_paces), opening.told), opening.task), opening.words)
        path = call_file_path(project.slug, name)
        kept, problem = await self._keep(user_id, path, text)
        if kept is BackgroundWrite.REUSED:
            logger.info("[TutorCall] %s: the call is already kept in project %s; it was sent, nothing sent again",
                        user_id[:8], project.slug)
            again = await self._tried_again(user_id, project.slug, path)
            return CallTextFileOutcome(saved=again, reason="" if again else "failed")
        data = posted.encode("utf-8")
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

    async def send_call_again(self, user_id: str, name: str, opening: Optional[CallOpening] = None) -> bool:
        """The learner sent a call again that already went (module docstring)."""
        if not isinstance(opening, LessonOpening):
            return True
        try:
            project = await self._open_project(user_id, opening.slug)
        except Exception:
            logger.error("[TutorCall] %s: the call's project could not be read; no new try", user_id[:8], exc_info=True)
            return False
        return project is None or await self._tried_again(user_id, project.slug, call_file_path(project.slug, name))

    async def _tried_again(self, user_id: str, slug: str, path: str) -> bool:
        """One try at once of a call that is still unread; False when it was due and could not be started."""
        try:
            mark = await self._marked(user_id, slug, path)
            if mark is None or mark.is_read:
                return True
            press = int(self._now().timestamp()) // ONE_PRESS_S
            await queue_review_again(self._delivery.queue, self._delivery.review_deadline_s, user_id, slug, path,
                                     MAX_REVIEW_TRIES, 0, name=f"sent-again-{press}")
        except Exception:
            logger.error("[TutorCall] %s/%s: a call still unread was sent again and got no new try", user_id[:8], slug,
                         exc_info=True)
            return False
        logger.info("[TutorCall] %s/%s: a call still unread was sent again; a new try is queued", user_id[:8], slug)
        return True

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
