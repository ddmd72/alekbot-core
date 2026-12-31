"""
TutorCallService — a tutor call (`VoiceMode.TUTOR`) of the course the tutor is bound to (COACHING_PLATFORM_RFC §5.6.2). With
no binding, or a closed project, nothing here applies and the call runs exactly as before.

Two moments:
- `call_context(project)`, at call start, for the open project the user's voice binding names (the host reads the
  binding and asks hook 6 with the project, `voice_bound_project`; P8): the project's slug, the block the call's session config
  carries (`domain/coaching_types/learning/tutor_call_block`) and the three lists the learner can ask for (`call_word_lists`).
  Both are drawn by code from what the call takes from its course (`course`, a reader composition gives; `call_course`): the
  learner's languages and wishes, the sheet of the lesson that waits or another task, the way of talking. What the ids of a
  sheet stand for comes from the course, and for the learner's own words from the project's words file, which is read here.
  The project's mode is the stage the course has none for itself (`CallCourse.mode`).
  A failure is logged and answers None: a call is never refused for a missing block. When the course alone could not be read,
  the call runs as a course's without what is missing. A Learning project that is no course answers None too, with a log
  line: every one of them is a course, so one that is not has lost its record.
- `send_call(...)`, when the learner sends a kept lesson call to its project (the call page's button, asking Lelik
  during the call, or Send on its Cabinet card; all through the owner inbox's `send_one`): the call goes to the project
  it opened with (`opening.slug`), never to whatever the tutor is bound to now, and only while that project is open and
  has its channel (else `no_project`). The call's file (the whole call verbatim, rendered by the caller from the call's
  reported turns; no model summary) gets the opening's sheet, when it had one (`kept_call.with_sheet`), or its task (`with_task`), and,
  when the call is an old one whose opening has words, the list of these words as its last part
  (`tutor_call_review_texts.with_must_say`). It is kept in the project's workspace under `calls/` FIRST, then posted in the
  project's Slack channel without the sheet, the task, the lines about the call's text and what is told of the pace (the learner reads that copy and may play
  the situation again, whose surprise the sheet tells), and one `tutor_call_review` worker task is queued for the project's
  own run "call review"
  (`TutorCallReviewTask`, which reads the kept file). Kept first, so a send is idempotent: a file this call already
  kept (`REUSED`, the name is the call's own) means it was sent, and nothing is posted or reviewed again, but for a call
  of a course that is still unread because its review failed: that one gets a new try (`send_call_again`); a post that
  failed takes the kept file back, so the next press posts it. The send answers in seconds: the run takes minutes, and
  Cloud Run throttles the CPU once a response is sent, so it never runs in the request. A review that could not be queued is
  told in the course as a call nobody read (`unread`, which composition gives for a course), so every reader of its marks
  knows of it, and the next press gets it a try. The run records the results
  with `learner_record`; nothing here writes `words.md`.

- `send_call_again(...)`, when the learner sends a call that already went (the owner inbox answers such a press without
  `send_call`, `OwnerInboxService.send_one`): a call whose review failed and that is still unread (`marked`, which
  composition gives for a course, answers the call's newest mark; `domain/coaching_types/learning/call_unread`) gets a try at
  once, one for all the presses of `ONE_PRESS_S` seconds. Any other call stays as it is: one that was read, and one whose
  review is still going on.

The module also holds the two small value objects of the service's moments (`TutorCallContext`, `CallDelivery`): the
one-public-class rule is waived on purpose, they are the service's own arguments and answers.

Public interface:
    TutorCallService(projects, template_of, workspace, users, *, delivery, now=..., course=None, marked=none_marked,
                     unread=None, read_first=None)
        course(user_id, slug, zone) -> Optional[CallCourse]      None: the project is no programme;
                                                                 no reader at all: as if none were
        marked(user_id, slug, path) -> Optional[CallMark]        how a sent call stands whose review failed; None: none did
        unread(user_id, slug, zone, path, text)                  marks a sent call that gets no review
        read_first(user_id, slug, path) -> bool                  queues the reading of a course's call, which then queues the
                                                                 review itself (`call_read_task.py`); False: nothing reads it,
                                                                 and the review is queued here
    call_context(project) -> Optional[TutorCallContext]
    send_call(user_id, account_id, text, name, title, opening=None) -> CallTextFileOutcome     never raises
    send_call_again(user_id, name, opening) -> bool      never raises; False: a new try was due and could not be started
    queue_review(queue, deadline_s, user_id, slug, path, marks=())      the review of a sent call; `marks`: what a reader of the
                                                         whole call marked (`call_marks.marks_sent`)
    queue_review_again(queue, deadline_s, user_id, slug, path, attempt, delay_s, name="", marks=())     a later try of a review that
                                                         failed; `name`: what names the task, when it is not the try's number
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Optional, Sequence, Tuple, Union

from ....domain.call_local_tool import ServeList
from ....domain.call_opening import CallOpening
from ....domain.call_text_file import CallTextFileOutcome
from ....domain.project import Project
from ....domain.project_awaiting_answers import local_today
from ....domain.project_fold_inputs import project_file_path
from ....domain.project_registry import read_registry
from ....domain.project_template import LedgerFile, ProjectTemplate, RegistryRole
from ....domain.coaching_types.learning.call_course import CallCourse
from ....domain.coaching_types.learning.call_pace import with_pace, with_paces
from ....domain.coaching_types.learning.call_tries import MAX_REVIEW_TRIES
from ....domain.coaching_types.learning.call_unread import CallMark
from ....domain.coaching_types.learning.call_word_lists import course_tools
from ....domain.coaching_types.learning.kept_call import CallTask, with_sheet, with_task
from ....domain.coaching_types.learning.lesson_sheet import OpenedSheet, sheet_block
from ....domain.coaching_types.learning.tutor_call_block import opens_with_text_away, render_course_block
from ....domain.coaching_types.learning.tutor_call_review_texts import TUTOR_CALL_ORIGIN, call_file_path, with_must_say
from ....domain.coaching_types.learning.tutor_lesson_opening import LessonOpening
from ....domain.voice_pace import VoicePace
from ....domain.voice_text_view import without_mark_lines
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
Unread = Callable[[str, str, str, str, str], Awaitable[None]]
ReadFirst = Callable[[str, str, str], Awaitable[bool]]
ONE_PRESS_S = 300           # presses that close together are one: the queue refuses a second task of one name


async def none_marked(user_id: str, slug: str, path: str) -> Optional[CallMark]:
    """Where no project is a course: no call's failed review is marked, so a call sent again stays as it is."""
    return None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _words_named(words: LedgerFile, words_text: str) -> Dict[str, str]:
    """The learner's words by their ids, as Lelik listens for them, each with its meaning, which he may say in their place."""
    held = {r.record_id: r.fields for r in read_registry(words_text, words) if r.fields is not None}
    return {i: f"{word} ({meaning})" if (meaning := fields.get("meaning", "")) else word
            for i, fields in held.items() if (word := fields.get("word", ""))}


@dataclass(frozen=True)
class TutorCallContext:
    """What a call of a course is given: its block, the sheet or the task it opens with, the three lists the learner can ask
    for, the pace, as its block says it, and whether it opens with its text put away."""

    slug: str
    block: str
    sheet: Optional[OpenedSheet] = None
    task: Optional[CallTask] = None
    course_tools: Tuple[ServeList, ...] = ()
    pace: Optional[VoicePace] = None
    text_away: bool = False

    @property
    def opening(self) -> LessonOpening:
        """What the call is remembered by."""
        return LessonOpening(self.slug, (), self.task, self.pace, sheet=self.sheet)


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


async def queue_review(queue: Union["TaskDispatchService", TaskQueue], deadline_s: int, user_id: str, slug: str, path: str,
                       marks: Sequence[Any] = ()) -> None:
    """The first try of a sent call's review, named by the kept file: whoever queues it, one call has one while it lives. An
    enqueue that failed raises."""
    name = f"{user_id}:{path}"
    if marks:
        await queue.enqueue_worker_task(
            "tutor_call_review", {"user_id": user_id, "slug": slug, "path": path, "marks": list(marks)},
            deadline_seconds=deadline_s, dedup_key=name)
    else:
        await queue.enqueue_worker_task("tutor_call_review", {"user_id": user_id, "slug": slug, "path": path},
                                        deadline_seconds=deadline_s, dedup_key=name)


async def queue_review_again(queue: Union["TaskDispatchService", TaskQueue], deadline_s: int, user_id: str, slug: str, path: str,
                             attempt: int, delay_s: int, name: str = "", marks: Sequence[Any] = ()) -> None:
    """The review of a course's call once more, `delay_s` seconds from now (`TutorCallReviewTask`, which counts the tries).
    Named by the call and the try, so a repeated enqueue makes no second one. An enqueue that failed raises."""
    named = f"{user_id}:{path}:{name or attempt}"
    if marks:
        await queue.enqueue_worker_task(
            "tutor_call_review", {"user_id": user_id, "slug": slug, "path": path, "attempt": attempt, "marks": list(marks)},
            delay_seconds=delay_s, deadline_seconds=deadline_s, dedup_key=named)
    else:
        await queue.enqueue_worker_task(
            "tutor_call_review", {"user_id": user_id, "slug": slug, "path": path, "attempt": attempt},
            delay_seconds=delay_s, deadline_seconds=deadline_s, dedup_key=named)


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
        unread: Optional[Unread] = None,
        read_first: Optional[ReadFirst] = None,
    ) -> None:
        self._projects = projects
        self._template_of = template_of
        self._workspace = workspace
        self._users = users
        self._delivery = delivery
        self._now = now
        self._course = course
        self._marked = marked
        self._unread = unread
        self._read_first = read_first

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
        None when the call has none (no words registry, no course, or the read failed)."""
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
            (words_text, blocks_text), course = await asyncio.gather(
                self._files(user_id, project.slug, words, blocks), self._course_of(user_id, project.slug, zone))
            if course is None:
                logger.warning("[TutorCall] %s: project %s is no course; call runs without it", user_id[:8], project.slug)
                return None
            return self._of_course(project, course, words, words_text, blocks, blocks_text, today)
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

    async def _course_of(self, user_id: str, slug: str, zone: str) -> Optional[CallCourse]:
        if self._course is None:
            return None
        try:
            return await self._course(user_id, slug, zone)
        except Exception:
            logger.error("[TutorCall] %s: the course of project %s could not be read; the call runs without its task",
                         user_id[:8], slug, exc_info=True)
            return CallCourse(read=False)

    def _of_course(self, project: Project, course: CallCourse, words: LedgerFile, words_text: str,
                   blocks: Optional[LedgerFile], blocks_text: str, today: date) -> TutorCallContext:
        profile = {"language": course.language, "first_language": course.first_language,
                   "how_to_talk": course.how_to_talk}
        mirrored = self._mode(project)
        way = course.way(mirrored)
        sheet, task = course.sheet.sheet if course.sheet else None, course.task.text if course.task else ""
        if sheet is not None:
            task = sheet_block(sheet, {**course.named, **_words_named(words, words_text)})
        measure = course.task.measure if course.task else None
        block = render_course_block(profile, course.mode(mirrored), task, sheet=sheet, measure=measure, talk=way,
                                    repeat=course.repeat)
        return TutorCallContext(project.slug, block, sheet=course.sheet, task=course.task, pace=way.pace,
                                text_away=opens_with_text_away(sheet, measure),
                                course_tools=course_tools(words, words_text, blocks, blocks_text, today, course))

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
        posted = without_mark_lines(text)
        posted = with_must_say(posted, opening.words) if opening.words else posted
        text = with_task(with_sheet(with_pace(with_paces(text, opening.call_paces), opening.told), opening.sheet), opening.task)
        text = with_must_say(text, opening.words) if opening.words else text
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
        if problem or kept is BackgroundWrite.WRITTEN and not await self._queue_review(user_id, project.slug, path):
            await self._never_read(user_id, project.slug, path, text)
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

    async def _never_read(self, user_id: str, slug: str, path: str, text: str) -> None:
        """The mark that a sent call gets no review, so nobody takes it for one that was never made. Asked twice; not written:
        logged, as the send is done."""
        if self._unread is None:
            return
        for last in (False, True):
            try:
                user = await self._users.get_user(user_id)
                await self._unread(user_id, slug, user.config.timezone if user is not None else "UTC", path, text)
                return
            except Exception:
                if last:
                    logger.error("[TutorCall] %s/%s: a call that gets no review is not marked so", user_id[:8], slug, exc_info=True)

    async def _queue_review(self, user_id: str, slug: str, path: str) -> bool:
        """One `tutor_call_review` worker task, named by the kept file: a second press of the same call is the same
        task while it lives. A course's call is read whole before it, and that reading queues it; where it cannot be, the review
        is queued here, without its marks. False: it could not be queued."""
        if await self._reads_first(user_id, slug, path):
            logger.info("[TutorCall] %s: the reading of a call of %s queued, its review follows it", user_id[:8], slug)
            return True
        try:
            await queue_review(self._delivery.queue, self._delivery.review_deadline_s, user_id, slug, path)
        except Exception as exc:
            await self._failed(user_id, slug, f"the call's file was posted and kept as {path} but its review was not "
                                              f"queued: {exc}", exc)
            return False
        logger.info("[TutorCall] %s: call review of %s queued", user_id[:8], slug)
        return True

    async def _reads_first(self, user_id: str, slug: str, path: str) -> bool:
        if self._read_first is None:
            return False
        try:
            return await self._read_first(user_id, slug, path)
        except Exception:
            logger.error("[TutorCall] %s/%s: the reading of the call was not queued; it is reviewed without it", user_id[:8],
                         slug, exc_info=True)
            return False

    async def _failed(self, user_id: str, slug: str, what: str, exc: Optional[BaseException] = None) -> None:
        logger.error("[TutorCall] %s/%s: %s", user_id[:8], slug, what, exc_info=exc)
        if self._delivery.alerts is None:
            return
        try:
            await self._delivery.alerts.post(f"Tutor call to project {slug} (user {user_id[:8]}): {what}")
        except Exception:
            logger.error("[TutorCall] %s: the failure alert failed", user_id[:8], exc_info=True)
