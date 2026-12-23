"""The `tutor_call_review` `/worker` task: the call review run of a tutor call the learner sent to its Learning project
(alek-ops `designs/learning_type_build_plan.md` §2.7; project_channels ENGINEERING § 16).

`TutorCallService.send_call` posts the call's file in the project's channel, keeps it as `projects/<slug>/calls/<name>`
and queues this task (body `{user_id, slug, path}`, named by the user and the path, so a second press of the same call
is one task while it lives); the route has answered by then. This task reads the kept file and starts the project's own
run through `UserNotificationService.notify` (`origin_detail` `tutor_call`, `project_slug`), the file's whole text as
the turn-local `TurnEvent` lines under the keyed header that names the `lang-call-review` skill
(`domain.coaching_types.learning.tutor_call_review_texts`). The run records the call's results with `learner_record` and
answers the learner
in the channel; its records are dated by the call's day, which the kept file's name holds (`record_day`, the run
context's `RECORD_DAY_KEY`), not by the day the run happens to run.

A project that is a coaching programme (`course_cutoff`, which composition gives, answers the hour its day ends at, and
None for any other project; COACHING_PLATFORM_RFC §5.6.2) gets a review that records into the course. Its run may quote the learner's own lines of the file, and only those
(`RUN_FILE_KEY`, `kept_call.learner_lines`), so what Lelik said can never be stored as the learner's; the call's task
travels beside them for Learning's desk; the turn has an id of its own, the file's, so the same call reviewed again
finds its records. The course's records are dated by the course's day of the call's start, so a call held after midnight
belongs to the evening before it, as a chat of that hour does; the words keep the calendar day. The file's text comes inside the repo's wrapper of outside text, under a header that says it is
material and no request. Whether the project is a programme could not be read: the task raises and is retried, since a
review without it would lose the evidence. Every other project's review is started as before, byte for byte.

The account is the stored profile's, read fresh: a profile that is gone, inactive or without an account runs nothing,
nor does a project closed since the press (the route's own gate refuses a locked user before this). A kept file that
is gone runs nothing (logged). A turn that never started answers 503, so Cloud Tasks retries (the worker's claim by
task name is released on a 5xx); once it started every outcome is final, as for a reminder fire.

**A course's review that fails is tried again**, also when it had started, since the call is the one place its evidence
comes from and nobody would notice the loss: `MAX_REVIEW_TRIES` tries, the later ones about 2 and 15 minutes after the
first (`RETRY_DELAYS_S`), since what fails a run seldom passes within seconds, which is all the queue's own backoff gives.
Each is a task of its own, queued by the failed one with a schedule time and its number in the body (`attempt`; `again`,
which composition gives); the failed one then answers 200. A turn that stalled at its cap is not tried again, as it would
stall the same way. A run that ended well, or reached the channel, is done, whatever came after.

| What went wrong | What follows |
|---|---|
| the run failed or never started, tries are left | the next try is queued |
| that could not be queued | 503: the queue's own retry of this try |
| a read, or the call of the run, raised | it raises: the queue's own retry of this try |
| `MAX_TRY_DELIVERIES` deliveries of one try ended so | the next runs nothing: it queues the next try, or marks the call |
| the last try failed, or no other can be queued | code marks the call in the course (`TutorCallRecord`), and the coach reads one line about it in the chat (`call_unread.py`) |

The next try is queued also when that last delivery cannot even read whose call it is: the queue's own retries are over
within seconds, and a store's outage may not be.

**How fast Lelik spoke** is kept by code once the review is over (`call_pace.py`), whatever the run recorded, so the
coach hears of it also from a call that brought nothing else. Not written: logged, and the review stands, since a run
again would answer the learner twice; the kept file still tells it.

Nothing of an earlier reading is written twice: the kernel knows a quote of the call by its words, and the run's desk also
knows what the earlier one judged (`call_evidence`, given to the run beside the call's task).

Public interface:
    TutorCallReviewTask(...)          an instance is a `WorkerTask`
    ReviewAgain                       queues a later try: (user_id, slug, path, attempt, delay in seconds)
    MAX_REVIEW_TRIES, RETRY_DELAYS_S  how often a course's review is tried, and the wait before each later try
    MAX_TRY_DELIVERIES                how many deliveries of one try start a run
    CALL_REVIEW_KIND                  the run's notification kind (its SLA, and the task's dispatch deadline)
"""
from __future__ import annotations

import secrets
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Final, Mapping, Optional, Tuple, Union

from ....domain.agent import AgentStatus
from ....domain.call_text_markdown import call_project_file_day, call_project_file_start
from ....domain.cloud_task_delivery import CloudTaskDelivery
from ....domain.notification_kind import NotificationKind
from ....domain.notify_result import NotifyResult, is_retryable_failure, is_turn_cap
from ....domain.project_turn_keys import RunFile
from ....domain.turn_event import TurnEvent
from ....domain.file_ref import FileRefKind
from ....domain.untrusted_text import wrap_untrusted
from ....domain.coaching_types.learning.call_evidence import RECORDED_FIELD, HeldPiece, read_again
from ....domain.coaching_types.learning.call_measure import review_of_measure
from ....domain.coaching_types.learning.call_pace import PACE_IN_REVIEW, pace_kept
from ....domain.coaching_types.learning.kept_call import TASK_FIELD, learner_lines, task_of
from ....domain.coaching_types.learning.tutor_call_review_texts import (
    TUTOR_CALL_ORIGIN,
    alert_frame,
    course_event_header,
    event_header,
    is_call_file_path,
)
from ....ports.project_store_port import ProjectStorePort
from ....domain.user import UserProfile
from ....ports.user_repository import UserRepository
from ....ports.workspace_store_port import WorkspaceStorePort
from ....utils.logger import logger

if TYPE_CHECKING:
    from .tutor_call_record import TutorCallRecord
    from ...user_notification_service import UserNotificationService

# The run's SLA: one Smart run that reads the call, records its results in one batch and answers the learner. A
# reminder may end silent, which this run must not (the learner asked for it); the external task's budget fits it.
CALL_REVIEW_KIND = NotificationKind.EXTERNAL_TASK
RETRY_DELAYS_S: Final[Tuple[int, ...]] = (120, 780)         # after the first failure, after the second
MAX_REVIEW_TRIES: Final[int] = len(RETRY_DELAYS_S) + 1
MAX_TRY_DELIVERIES: Final[int] = 3
ReviewAgain = Callable[[str, str, str, int, int], Awaitable[None]]


def _attempt(value: Any) -> int:
    """Which try this is, from 1: the task the call's send queued carries no number."""
    return value if isinstance(value, int) and value > 1 else 1


def _earlier_deliveries(headers: Mapping[str, str]) -> int:
    """How many deliveries of this try came before this one."""
    delivery = CloudTaskDelivery.from_headers(headers)
    return delivery.retry_count or 0 if delivery is not None else 0


def _failed(result: NotifyResult) -> bool:
    """The review did not come to its end: the turn never started, or it ended in failure and nothing left for the
    channel. An answer that was only not posted is no failed review: what it recorded is there."""
    return is_retryable_failure(result) or (
        not result.delivered and not result.sent and result.agent_status is not AgentStatus.SUCCESS)


class TutorCallReviewTask:
    """Starts one call review run; a `WorkerTask`."""

    def __init__(self, *, users: UserRepository, projects: ProjectStorePort, workspace: WorkspaceStorePort,
                 notification_service: "UserNotificationService",
                 ensure_agents: Callable[[str], Awaitable[Any]],
                 course_cutoff: Optional[Callable[[str, str], Awaitable[Optional[int]]]] = None,
                 call_record: Optional["TutorCallRecord"] = None, again: Optional[ReviewAgain] = None) -> None:
        self._users = users
        self._projects = projects
        self._workspace = workspace
        self._notification = notification_service
        self._ensure_agents = ensure_agents
        self._course_cutoff = course_cutoff
        self._record = call_record
        self._again = again

    async def __call__(self, payload: dict[str, Any], headers: dict[str, Any]) -> Tuple[dict[str, Any], int]:
        """Outcomes: 400 a body that names no call file of the project; `skipped` (200) no active profile with an
        account, or the project gone or closed; `gone` (200) the kept file is not there; 503 the turn never started;
        `reviewed` (200) whatever the started turn did, logged; for a course (module docstring) `again_later` (200) when
        a failed review has its next try queued, 503 when it could not be, and `unread` (200) once there is none. A store
        error raises, so Cloud Tasks retries."""
        user_id, slug, path = payload.get("user_id"), payload.get("slug"), payload.get("path")
        if not (isinstance(user_id, str) and user_id and isinstance(slug, str) and slug and isinstance(path, str)
                and is_call_file_path(slug, path)):
            logger.warning("[TutorCallReview] payload refused: not a call file of a project")
            return {"error": "not a tutor call review"}, 400
        attempt, before = _attempt(payload.get("attempt")), _earlier_deliveries(headers)
        worn = before >= MAX_TRY_DELIVERIES
        try:
            found = await self._found(user_id, slug, path)
        except Exception:
            if not (worn and self._record is not None and attempt < MAX_REVIEW_TRIES):
                raise
            logger.error("[TutorCallReview] %s/%s: the call could not be read on any delivery of try %d", user_id[:8], slug,
                         attempt, exc_info=True)
            if not await self._queued_again(user_id, slug, path, attempt):
                raise
            return {"status": "again_later"}, 200
        if isinstance(found, str):
            return {"status": found}, 200
        profile, text, cutoff = found
        who = f"{user_id[:8]}/{slug}"
        # The results are the call's day's, in the learner's zone, as the kept file's name holds it; a name that holds
        # no day leaves the run's own day.
        call_day = call_project_file_day(path.rsplit("/", 1)[-1])
        given: Dict[str, Any] = {"record_day": call_day.isoformat()} if call_day is not None else {}
        day = self._course_day(path, cutoff) if cutoff is not None else None
        record = self._record if cutoff is not None else None
        if record is not None and worn:
            if attempt < MAX_REVIEW_TRIES and await self._queued_again(user_id, slug, path, attempt):
                return {"status": "again_later"}, 200
            return await self._unread(record, profile, slug, path, text, day, "no delivery of the try came to its end")
        if cutoff is None:
            given = {"turn_event": TurnEvent(event_header(path), tuple(text.splitlines())), **given}
        else:
            held = await record.held(user_id, slug, path, day) if record is not None and attempt + before > 1 else None
            given = {**given, **self._of_course(path, text, day, held)}
        await self._ensure_agents(user_id)
        result = await self._notification.notify(
            user_id=user_id, account_id=profile.account_id, system_alert=alert_frame(path), kind=CALL_REVIEW_KIND,
            agent_id_override=f"smart_response_agent_{user_id}",
            # A whole-execution retry re-runs every tool call of the turn; `_call_llm`'s per-call retry covers a blip.
            suppress_transient_retry=True, origin_detail=TUTOR_CALL_ORIGIN, project_slug=slug,
            **given)
        if record is not None and _failed(result):
            if attempt < MAX_REVIEW_TRIES and not is_turn_cap(result):
                logger.warning("[TutorCallReview] %s: the review failed (agent_status=%s, error=%s), try %d of %d", who,
                               result.agent_status, result.error, attempt, MAX_REVIEW_TRIES)
                if await self._queued_again(user_id, slug, path, attempt):
                    return {"status": "again_later"}, 200
                return {"error": "review failed"}, 503
            return await self._unread(record, profile, slug, path, text, day, result.error or str(result.agent_status))
        if is_retryable_failure(result):
            logger.warning("[TutorCallReview] %s: the turn never started (%s); retried", who,
                           result.error or "no channel")
            return {"error": "not delivered"}, 503
        if record is not None:
            await self._pace_kept(record, profile, slug, path, text, day)
        if result.delivered:
            logger.info("[TutorCallReview] %s: call reviewed", who)
        else:
            logger.error("[TutorCallReview] %s: the review run failed (agent_status=%s, error=%s); the turn started, "
                         "not retried", who, result.agent_status, result.error)
        return {"status": "reviewed"}, 200

    async def _found(self, user_id: str, slug: str, path: str) -> Union[str, Tuple[UserProfile, str, Optional[int]]]:
        """Whose call it is, its text, and the hour the course's day ends at (None: the project is no course); a word
        when there is nothing to run for."""
        who = f"{user_id[:8]}/{slug}"
        profile = await self._users.get_user(user_id)        # fresh: the lock may have landed since the press
        if profile is None or not profile.is_active or not profile.account_id:
            logger.info("[TutorCallReview] %s: no active profile with an account; nothing run", who)
            return "skipped"
        project = await self._projects.get_project(user_id, slug)
        if project is None or project.archived is not None:
            logger.info("[TutorCallReview] %s: the project is gone or closed; nothing run", who)
            return "skipped"
        try:
            blob = await self._workspace.read(user_id, path)
        except FileNotFoundError:
            logger.error("[TutorCallReview] %s: the kept call file is gone; nothing run", who)
            return "gone"
        cutoff = await self._course_cutoff(user_id, slug) if self._course_cutoff is not None else None
        return profile, blob.data.decode("utf-8", errors="replace"), cutoff

    async def _queued_again(self, user_id: str, slug: str, path: str, attempt: int) -> bool:
        """The try after `attempt`, queued for later; False when it could not be. Asked twice: a create that landed and
        answered an error is refused by its name the second time, where a retry of this try would run beside it."""
        if self._again is None:
            return False
        for last in (False, True):
            try:
                await self._again(user_id, slug, path, attempt + 1, RETRY_DELAYS_S[attempt - 1])
                break
            except Exception:
                if last:
                    logger.error("[TutorCallReview] %s/%s: the next try was not queued", user_id[:8], slug, exc_info=True)
                    return False
        logger.info("[TutorCallReview] %s/%s: try %d in %d s", user_id[:8], slug, attempt + 1, RETRY_DELAYS_S[attempt - 1])
        return True

    @staticmethod
    async def _unread(record: "TutorCallRecord", profile: UserProfile, slug: str, path: str, text: str,
                      day: Optional[date], why: str) -> Tuple[dict[str, Any], int]:
        """The end of a review that failed for good: the call is marked in the course."""
        marked = await record.mark_unread(profile.user_id, slug, profile.config.timezone, path, learner_lines(text), day)
        logger.error("[TutorCallReview] %s/%s: the call's review failed for good (%s); %s", profile.user_id[:8], slug, why,
                     "marked in the course" if marked else "the learner said nothing in it, so nothing is marked")
        return {"status": "unread"}, 200

    @staticmethod
    async def _pace_kept(record: "TutorCallRecord", profile: UserProfile, slug: str, path: str, text: str,
                         day: Optional[date]) -> None:
        told = pace_kept(text)
        if told is None:
            return
        try:
            await record.keep_pace(profile.user_id, slug, profile.config.timezone, path, learner_lines(text), day, told)
        except Exception:
            logger.error("[TutorCallReview] %s/%s: the call's pace was not kept", profile.user_id[:8], slug, exc_info=True)

    @staticmethod
    def _course_day(path: str, cutoff: int) -> Optional[date]:
        """The course's day of the call's start; None for a file whose name holds none."""
        started = call_project_file_start(path.rsplit("/", 1)[-1])
        return (started - timedelta(hours=cutoff)).date() if started is not None else None

    @staticmethod
    def _of_course(path: str, text: str, day: Optional[date],
                   held: Optional[Tuple[HeldPiece, ...]]) -> Dict[str, Any]:
        """What the review of a course's call is started with (module docstring). A call in which the learner said
        nothing has no file to quote, so its run can record nothing of theirs, and the course's day is the run's.
        `held`: the evidence an earlier, failed review left; None on the first."""
        name, said, task = path.rsplit("/", 1)[-1], learner_lines(text), task_of(text)
        block = wrap_untrusted(text, nonce=secrets.token_hex(8), store=FileRefKind.WORKSPACE.value, ref=path, label=name)
        header = course_event_header(path, review_of_measure(task.measure, task.checks) if task is not None else "",
                                     (PACE_IN_REVIEW if pace_kept(text) else "")
                                     + (read_again(held) if held is not None else ""))
        event = {"turn_event": TurnEvent(header, tuple(block.splitlines())), "turn_id": f"call:{name}"}
        if not said.strip():
            return {**event, "record_day": day.isoformat()} if day is not None else event
        about: Dict[str, Any] = {TASK_FIELD: task.to_record()} if task is not None else {}
        if held:
            about[RECORDED_FIELD] = [piece.to_record() for piece in held]
        return {**event, "run_file": RunFile(path, said, about, day)}
