"""The `coaching_call_read` `/worker` task: a sent call of a course read whole before its review (COACHING_PLATFORM_RFC §5.6.2).

`TutorCallService.send_call` queues it in place of the review (`queue_call_read`, body `{user_id, slug, path, attempt}`, and `left`). A
model marks each of the learner's answers (`domain/coaching_types/learning/call_marks.py`), code writes a record for each
one they did not follow, and then the task queues `tutor_call_review` with all the marks in its body, so the review has them
beside the call's text.

**A call of the intake is read for its bricks too** (`call_bricks.py`): what the learner's words show of each form and phrase in
speaking. It goes on beside the marks, inside the same bound, so the map holds it before the review can end the intake. Neither
reading costs the other anything, nor the review: what came is written, and what did not is all that the next try does (`left` in the
body: the word `marks`, the word `bricks` for all of them, or their ids; with no `left` a try does everything).

**The review is never lost, never waits long and never runs twice.** The learner waits for its answer, so the first reading is
bounded to a few minutes (`COACHING_CALL_READER`), and whatever goes wrong with it, the review is queued all the same, without
marks. It has one name however often it is queued (`queue_review`).

| What happens | What follows |
|---|---|
| the call is read | its records and labels are written, the review is queued with the marks |
| a reading fails, or a record is not written | the review is queued, with the marks when there are any, and the next try is queued for what is left |
| the delivery died, and the queue delivers again | nothing is read in it: the review without marks, and the next try |
| the review cannot be queued | 503: the queue delivers again; on the last such delivery the call is marked as one nobody read |
| a later try (`attempt` from 2) | it writes the records alone, and never queues a review, which has run by then |
| a later try fails | the next one is queued, after the waits of `READ_WAITS_S`; after the last, logged |
| nothing reads calls: no reader, the switch off, or a project that is no programme | the review alone, as without this task |

An account that is gone or inactive and a project gone or closed since the press run nothing at all, as in the review's own
task. What is on record of the call is not written again, whatever a later reading says (`TutorCallRecord.not_followed`).

Three public names beside the task on purpose: they are its own arguments and its own queueing.

Public interface:
    CallReadTask(...)               an instance is a `WorkerTask`
    CallReads(ask, language, on, bricks=None)    what reads a call; `ask` None: nothing does; `bricks` None: nobody asks for them
        ask(account_id, project, talk, language, count, in_a_hurry) -> Tuple[Mark, ...]     raises when there is no answer
        language(user_id, slug) -> str        the course's, by its English name
    CALL_READ_TASK, CALL_READ_DEADLINE_S
    queue_call_read(queue, user_id, slug, path, attempt=1, delay_s=0, left=())       raises when it is not queued
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Final, Mapping, Optional, Sequence, Tuple, Union

from ....domain.cloud_task_delivery import CloudTaskDelivery
from ....domain.coaching_types.learning.call_marks import (CANNOT_TELL, READ_WAITS_S, TRIES, Mark, answers_of, marks_sent,
                                                           numbered_talk)
from ....domain.coaching_types.learning.call_talk_read import read_for_bricks
from ....domain.coaching_types.learning.tutor_call_review_texts import is_call_file_path
from ....domain.local_time import local_date
from ....domain.project import Project
from ....domain.user import UserProfile
from ....ports.project_store_port import ProjectStorePort
from ....ports.task_queue import TaskQueue
from ....ports.user_repository import UserRepository
from ....ports.workspace_store_port import WorkspaceStorePort
from ....utils.logger import logger
from .call_bricks import CallBricks, SentCall
from .tutor_call_record import course_day
from .tutor_call_review_task import MAX_TRY_DELIVERIES

if TYPE_CHECKING:
    from ...task_dispatch_service import TaskDispatchService
    from .tutor_call_record import TutorCallRecord

CALL_READ_TASK: Final[str] = "coaching_call_read"
CALL_READ_DEADLINE_S: Final[int] = 1800         # the Cloud Tasks maximum, for a later try, whose reading may take 22 minutes
Answer = Tuple[Dict[str, Any], int]
AskMarks = Callable[[str, Project, str, str, int, bool], Awaitable[Tuple[Mark, ...]]]
QueueReview = Callable[[str, str, str, Sequence[Any]], Awaitable[None]]
QueueRead = Callable[..., Awaitable[None]]         # `queue_call_read` over its queue
_MARKS, _BRICKS = "marks", "bricks"


async def queue_call_read(queue: Union["TaskDispatchService", TaskQueue], user_id: str, slug: str, path: str,
                          attempt: int = 1, delay_s: int = 0, left: Sequence[str] = ()) -> None:
    """Named by the call and the try, so a repeated enqueue makes no second one."""
    await queue.enqueue_worker_task(
        "coaching_call_read", {"user_id": user_id, "slug": slug, "path": path, "attempt": attempt, **({"left": list(left)} if left else {})},
        delay_seconds=delay_s, deadline_seconds=CALL_READ_DEADLINE_S, dedup_key=f"{CALL_READ_TASK}:{user_id}:{path}:{attempt}")


@dataclass(frozen=True)
class CallReads:
    """See the module docstring."""

    ask: Optional[AskMarks]
    language: Callable[[str, str], Awaitable[str]]
    on: Callable[[], bool]
    bricks: Optional[CallBricks] = None


@dataclass(frozen=True)
class _Call:
    """One delivery: whose call, and which try."""

    user_id: str
    slug: str
    path: str
    attempt: int
    before: int         # the deliveries of this try before this one
    left: Tuple[str, ...] = ()      # what earlier tries left to do; none: all of it

    @property
    def who(self) -> str:
        return f"{self.user_id[:8]}/{self.slug}"


@dataclass(frozen=True)
class _Found:
    profile: UserProfile
    project: Project
    text: str
    cutoff: Optional[int]       # the hour the course's day ends at; None: the project is no course
    day: Optional[date]


@dataclass(frozen=True)
class _Done:
    """What one delivery brought: the marks, and what is left for the next try."""

    marks: Tuple[Mark, ...] = ()
    left: Tuple[str, ...] = ()


def _left(value: Any) -> Tuple[str, ...]:
    return tuple(v for v in value if isinstance(v, str) and v) if isinstance(value, list) else ()


async def _nothing_to_mark() -> Tuple[Tuple[Mark, ...], bool]:
    return (), True


async def _no_bricks() -> Tuple[str, ...]:
    return ()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CallReadTask:
    """See the module docstring."""

    def __init__(self, *, users: UserRepository, projects: ProjectStorePort, workspace: WorkspaceStorePort,
                 reads: CallReads, queue_review: QueueReview, queue_read: QueueRead,
                 course_cutoff: Optional[Callable[[str, str], Awaitable[Optional[int]]]] = None,
                 call_record: Optional["TutorCallRecord"] = None, clock: Callable[[], datetime] = _utc_now) -> None:
        self._users = users
        self._projects = projects
        self._workspace = workspace
        self._reads = reads
        self._queue_review = queue_review
        self._queue_read = queue_read
        self._course_cutoff = course_cutoff
        self._record = call_record
        self._clock = clock

    async def __call__(self, payload: Dict[str, Any], headers: Mapping[str, Any]) -> Answer:
        """Outcomes: 400 a body that names no call file of the project; `skipped`, `gone` nothing to run for; `read` the marks
        are made and the records written; `not_read` neither, or not all; `unread` the call gets no review and is marked so;
        503 the review, or a later try, could not be queued."""
        user_id, slug, path = payload.get("user_id"), payload.get("slug"), payload.get("path")
        if not (isinstance(user_id, str) and user_id and isinstance(slug, str) and slug and isinstance(path, str)
                and is_call_file_path(slug, path)):
            logger.warning("[CallRead] payload refused: not a call file of a project")
            return {"error": "not a tutor call"}, 400
        attempt, delivery = payload.get("attempt"), CloudTaskDelivery.from_headers(headers)
        call = _Call(user_id, slug, path, attempt if isinstance(attempt, int) and attempt > 1 else 1,
                     delivery.retry_count or 0 if delivery is not None else 0, _left(payload.get("left")))
        found: Optional[_Found] = None
        done: Optional[_Done] = None
        reads = True
        try:
            looked = await self._found(call)
            if isinstance(looked, str):
                return {"status": looked}, 200
            found = looked
            reads = self._read_at_all(found)
            if reads:
                done = await self._read(call, found) if not call.before else _Done(left=self._wanted(call, found))
        except Exception as e:
            self._came_to_nothing(call, "reading", e)
        if call.attempt == 1 and not await self._review_queued(call, done.marks if done is not None else ()):
            if call.before < MAX_TRY_DELIVERIES or found is None or not await self._marked_unread(call, found):
                return {"error": "review not queued"}, 503
            return {"status": "unread"}, 200
        if done is not None and not done.left or not reads:
            return {"status": "read" if reads else "not_read"}, 200
        left = done.left if done is not None else call.left
        return await self._again(call, () if found is not None and left == self._everything(found) else left)

    async def _found(self, call: _Call) -> Union[str, _Found]:
        """Whose call it is, and its text; a word when there is nothing to run for."""
        profile = await self._users.get_user(call.user_id)      # fresh: the lock may have landed since the press
        if profile is None or not profile.is_active or not profile.account_id:
            logger.info("[CallRead] %s: no active profile with an account; nothing run", call.who)
            return "skipped"
        project = await self._projects.get_project(call.user_id, call.slug)
        if project is None or project.archived is not None:
            logger.info("[CallRead] %s: the project is gone or closed; nothing run", call.who)
            return "skipped"
        try:
            blob = await self._workspace.read(call.user_id, call.path)
        except FileNotFoundError:
            logger.error("[CallRead] %s: the kept call file is gone; nothing run", call.who)
            return "gone"
        cutoff = await self._course_cutoff(call.user_id, call.slug) if self._course_cutoff is not None else None
        return _Found(profile, project, blob.data.decode("utf-8", errors="replace"), cutoff,
                      course_day(call.path, cutoff) if cutoff is not None else None)

    def _read_at_all(self, found: _Found) -> bool:
        return (self._reads.ask is not None and self._record is not None and self._reads.on() and found.cutoff is not None
                and bool(answers_of(found.text)))

    def _everything(self, found: _Found) -> Tuple[str, ...]:
        bricks = self._reads.bricks is not None and found.day is not None and read_for_bricks(found.text)
        return (_MARKS, _BRICKS) if bricks else (_MARKS,)

    def _wanted(self, call: _Call, found: _Found) -> Tuple[str, ...]:
        """What this try is to do: of what was left, what this call can still have."""
        everything = self._everything(found)
        return tuple(w for w in call.left if w == _MARKS or _BRICKS in everything) if call.left else everything

    async def _read(self, call: _Call, found: _Found) -> _Done:
        """Both readings at once (module docstring)."""
        wanted = self._wanted(call, found)
        of_bricks = tuple(w for w in wanted if w != _MARKS)
        (marks, marked), left = await asyncio.gather(
            self._marked(call, found) if _MARKS in wanted else _nothing_to_mark(),
            self._bricks(call, found, of_bricks) if of_bricks else _no_bricks())
        return _Done(marks, (*(() if marked else (_MARKS,)), *left))

    async def _marked(self, call: _Call, found: _Found) -> Tuple[Tuple[Mark, ...], bool]:
        """The marks, whatever became of their records, and whether nothing of them is left to do."""
        marks: Tuple[Mark, ...] = ()
        try:
            marks = await self._marks(call, found)
            await self._written(call, found, marks)
            return marks, True
        except Exception as e:
            self._came_to_nothing(call, "reading", e)
            return marks, False

    async def _bricks(self, call: _Call, found: _Found, wanted: Tuple[str, ...]) -> Tuple[str, ...]:
        """What is left of `wanted`."""
        try:
            if self._reads.bricks is None or found.day is None:         # `_everything` asked before
                raise RuntimeError("nothing to read a call's bricks with")
            sent = SentCall(call.user_id, call.slug, found.profile.config.timezone, call.path, found.text, found.day)
            language = await self._reads.language(call.user_id, call.slug)
            return await self._reads.bricks.read(sent, found.profile.account_id or "", found.project, language, call.attempt == 1,
                                                 None if _BRICKS in wanted else wanted)
        except Exception as e:
            self._came_to_nothing(call, "the bricks, reading", e)
            return wanted

    @staticmethod
    def _came_to_nothing(call: _Call, what: str, e: Exception) -> None:
        logger.error("[CallRead] %s: %s %d of %d came to nothing: %s: %s", call.who, what, call.attempt, TRIES, type(e).__name__, e,
                     exc_info=e)

    async def _marks(self, call: _Call, found: _Found) -> Tuple[Mark, ...]:
        if self._reads.ask is None:             # `_read_at_all` asked before
            raise RuntimeError("no model to read a call with")
        language = await self._reads.language(call.user_id, call.slug)
        return await self._reads.ask(found.profile.account_id or "", found.project, numbered_talk(found.text), language,
                                     len(answers_of(found.text)), call.attempt == 1)

    async def _written(self, call: _Call, found: _Found, marks: Tuple[Mark, ...]) -> None:
        if self._record is None:
            raise RuntimeError("nothing to keep a call's marks in")
        written = await self._record.not_followed(call.user_id, call.slug, found.profile.config.timezone, call.path, found.text,
                                                  found.day, marks)
        logger.info("[CallRead] %s: read on try %d: answers=%d not_followed=%d cannot_tell=%d written=%d", call.who, call.attempt,
                    len(marks), sum(m.not_followed for m in marks), sum(m.followed == CANNOT_TELL for m in marks), written)

    async def _review_queued(self, call: _Call, marks: Tuple[Mark, ...]) -> bool:
        """Asked twice, since a create that landed may have answered an error; the second is then refused by its name."""
        sent = marks_sent(marks)
        if marks and not sent:
            logger.warning("[CallRead] %s: the marks are too long to send; the review runs without them", call.who)
        for last in (False, True):
            try:
                await self._queue_review(call.user_id, call.slug, call.path, sent)
                return True
            except Exception:
                if last:
                    logger.error("[CallRead] %s: the review of the call was not queued", call.who, exc_info=True)
        return False

    async def _marked_unread(self, call: _Call, found: _Found) -> bool:
        """A call that gets no review is marked so, as the send itself does; True also where no programme holds a mark."""
        if self._record is None or found.cutoff is None:
            return True
        zone = found.profile.config.timezone
        try:
            await self._record.unread(call.user_id, call.slug, zone, call.path, found.text, found.day,
                                      local_date(self._clock(), zone), True)
            return True
        except Exception:
            logger.error("[CallRead] %s: a call that gets no review is not marked so", call.who, exc_info=True)
            return False

    async def _again(self, call: _Call, left: Tuple[str, ...]) -> Answer:
        """`left`: what the next try is to do; none for all of it."""
        if call.attempt >= TRIES:
            logger.error("[CallRead] %s: no reading of the call came through; not on record: %s", call.who,
                         ", ".join(left) or "what they did not follow, and the bricks of a call of the intake")
            return {"status": "not_read"}, 200
        try:
            await self._queue_read(call.user_id, call.slug, call.path, call.attempt + 1, READ_WAITS_S[call.attempt - 1],
                                   **({"left": left} if left else {}))
        except Exception:
            logger.error("[CallRead] %s: try %d of the reading was not queued", call.who, call.attempt + 1, exc_info=True)
            return {"error": "next try not queued"}, 503
        return {"status": "not_read"}, 200
