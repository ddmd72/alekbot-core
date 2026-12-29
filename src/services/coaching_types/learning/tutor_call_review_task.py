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
(`RUN_FILE_KEY`, `kept_call.learner_lines`), so what Lelik said can never be stored as the learner's; the sheet the
call opened with and its lesson, or the task of a call with none, travel beside them for Learning's desk; the turn has an id of its own, the file's, so the same call reviewed again
finds its records. The first run of its first try goes on the setting the type's policy names for it
(`policy_of`, `decisions/project_type_policy.md`); a redelivery and every later try run on the project's. The course's records are dated by the course's day of the call's start, so a call held after midnight
belongs to the evening before it, as a chat of that hour does; the words keep the calendar day. The file's text comes inside the repo's wrapper of outside text, under a header that says it is
material and no request. Whether the project is a programme could not be read: the task raises and is retried, since a
review without it would lose the evidence. Every other project's review is started as before, byte for byte.

The account is the stored profile's, read fresh: a profile that is gone, inactive or without an account runs nothing,
nor does a project closed since the press (the route's own gate refuses a locked user before this). A kept file that
is gone runs nothing (logged). A turn that never started answers 503, so Cloud Tasks retries (the worker's claim by
task name is released on a 5xx); once it started every outcome is final, as for a reminder fire.

**A course's review that fails is tried again**, also when it had started, since the call is the one place its evidence
comes from and nobody would notice the loss: three times within a quarter of an hour, and then for about a day at hours the
learner is awake (`call_tries.py` has the times). Each is a task of its own, queued by the failed one with a schedule time
and its number in the body (`attempt`; `again`, which composition gives); the failed one then answers 200. A turn that
stalled at its cap goes straight to the late tries, as it would stall the same way minutes later. A run that ended well, or
reached the channel, is done, whatever came after.

**Between the first tries and the late ones the call is marked unread** in the course, so that the coach knows of it, and
the marks say what became of it (`call_unread.py`). A late try reads them first: a call read meanwhile, since the learner
sent it again, is not read a second time. The run of one that is still unread is told that it comes late (`read_late`), so
the answer says so. The call the learner sent again (`TutorCallService`) comes here as the last of the first tries; when it
fails, no new row of late tries starts beside one that is still going on.

**One run at a time.** The learner's second send can come while a late try reads the call, or while the try of another press
does, and neither would find what the other writes. So a try that meets a run of the same call runs nothing. The runs are
known by this process alone, as the worker's own claims are (`decisions/worker_task_dedup.md`: one instance).

| What went wrong | What follows |
|---|---|
| the run failed or never started, tries are left | the next try is queued |
| that could not be queued | 503: the queue's own retry of this try; for a late try, the call is marked as given up |
| a read, or the call of the run, raised | it raises: the queue's own retry of this try |
| `MAX_TRY_DELIVERIES` deliveries of one try ended so | the next runs nothing: it queues the next try, or marks the call |
| the first tries failed | the first late try is queued and code marks the call (`TutorCallRecord`): every run that speaks to the learner reads of it |
| a late try failed | the next one is queued |
| the last try failed, or no other can be queued | the call is marked as given up |

The next try is queued also when that last delivery cannot even read whose call it is: the queue's own retries are over
within seconds, and a store's outage may not be. With the first tries over such a delivery raises all the same: a delivery
that comes after the outage then writes the mark.

**A call of a lesson that was read is known as read** by the run's own word on how it went (`learning:call_task`, the
desk's). A run that ended well and never gave it leaves nothing that says so, and the lesson's call would look as if it
were still being read: code then writes the mark that a call was read, the one it writes over a mark that it was not. Such a mark can also stand
before the first try: whoever queued the review took it for not queued, though the queue had it.

**How fast Lelik spoke** is kept by code once the review is over (`call_pace.py`), whatever the run recorded, so the
coach hears of it also from a call that brought nothing else. Not written: logged, and the review stands, since a run
again would answer the learner twice; the kept file still tells it.

**The labels in speaking a lesson's call moves** are counted anew once its review ended well (`recount`, which composition gives;
`call_bricks.py`), from the verdicts and mistakes that review wrote. Not done: logged, and the review stands, for the reason above.

**What a reader of the whole call marked** of each answer comes in the body (`marks`, `call_marks.py`), when a course's call was
read before its review (`call_read_task.py`): it stands in the header, and every later try takes it along.

Nothing of an earlier reading is written twice: the kernel knows a quote of the call by its words, and the run's desk also
knows what the earlier one judged (`call_evidence`, given to the run beside the call's task).

Public interface:
    TutorCallReviewTask(...)          an instance is a `WorkerTask`
    Recount                           counts the labels in speaking anew after a lesson's call (`CallBricks.recount`)
    ReviewAgain                       queues a later try: (user_id, slug, path, attempt, delay in seconds), and `marks` by name
                                      when the call has any
    MAX_REVIEW_TRIES, RETRY_DELAYS_S  how often a course's review is tried at first, and the wait before each later try
    MAX_TRY_DELIVERIES                how many deliveries of one try start a run
    CALL_REVIEW_KIND                  the run's notification kind (its SLA, and the task's dispatch deadline)
"""
from __future__ import annotations

import secrets
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Final, Mapping, Optional, Sequence, Set, Tuple, Union

from ....domain.agent import AgentStatus
from ....domain.call_text_markdown import call_project_file_day
from ....domain.cloud_task_delivery import CloudTaskDelivery
from ....domain.notification_kind import NotificationKind
from ....domain.notify_result import NotifyResult, is_retryable_failure, is_turn_cap
from ....domain.project_turn_keys import RunFile
from ....domain.turn_event import TurnEvent
from ....domain.file_ref import FileRefKind
from ....domain.untrusted_text import wrap_untrusted
from ....domain.coaching_types.learning.call_evidence import RECORDED_FIELD, HeldPiece, read_again, read_late
from ....domain.coaching_types.learning.call_marks import Mark, marks_from, marks_in_review, marks_sent
from ....domain.coaching_types.learning.call_measure import review_of_measure
from ....domain.coaching_types.learning.call_pace import PACE_IN_REVIEW, PACES_IN_REVIEW, pace_kept, paces_in
from ....domain.coaching_types.learning.call_tries import (LAST_TRY, MAX_REVIEW_TRIES, RETRY_DELAYS_S,
                                                          next_try_in, tried_until)
from ....domain.coaching_types.learning.call_unread import READ, CallMark
from ....domain.coaching_types.learning.kept_call import (SHEET_OPENED, TASK_FIELD, learner_lines, opened_of, opened_record,
                                                          task_of)
from ....domain.coaching_types.learning.tutor_call_review_texts import (
    TUTOR_CALL_ORIGIN,
    CallKind,
    alert_frame,
    course_event_header,
    event_header,
    is_call_file_path,
    names_words_due,
)
from ....domain.coaching_types.learning.vocabulary import CALL_TASK
from ....domain.local_time import local_date
from ....domain.project import Project
from ....domain.project_policy import BackgroundWork, PolicyOf
from ....ports.project_store_port import ProjectStorePort
from ....domain.user import UserProfile
from .call_bricks import SentCall
from .tutor_call_record import course_day
from ....ports.user_repository import UserRepository
from ....ports.workspace_store_port import WorkspaceStorePort
from ....utils.logger import logger

if TYPE_CHECKING:
    from .tutor_call_record import TutorCallRecord
    from ...user_notification_service import UserNotificationService

# The run's SLA: one Smart run that reads the call, records its results in one batch and answers the learner. A
# reminder may end silent, which this run must not (the learner asked for it); the external task's budget fits it.
CALL_REVIEW_KIND = NotificationKind.EXTERNAL_TASK
MAX_TRY_DELIVERIES: Final[int] = 3
ReviewAgain = Callable[..., Awaitable[None]]
Recount = Callable[[SentCall], Awaitable[int]]
_NOTHING_SAID: Final[str] = "the learner said nothing in it, so nothing is lost"

__all__ = ["CALL_REVIEW_KIND", "MAX_REVIEW_TRIES", "MAX_TRY_DELIVERIES", "RETRY_DELAYS_S", "Recount", "ReviewAgain", "TutorCallReviewTask"]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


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
                 call_record: Optional["TutorCallRecord"] = None, again: Optional[ReviewAgain] = None,
                 recount: Optional[Recount] = None, clock: Callable[[], datetime] = _utc_now,
                 policy_of: Optional[PolicyOf] = None) -> None:
        self._users = users
        self._projects = projects
        self._workspace = workspace
        self._notification = notification_service
        self._ensure_agents = ensure_agents
        self._course_cutoff = course_cutoff
        self._record = call_record
        self._again = again
        self._recount = recount
        self._clock = clock
        self._policy_of = policy_of             # None: every run is on the project's own setting
        self._reading: Set[str] = set()         # the courses' calls a run reads right now (module docstring, "One run at a time")

    async def __call__(self, payload: dict[str, Any], headers: dict[str, Any]) -> Tuple[dict[str, Any], int]:
        """Outcomes: 400 a body that names no call file of the project; `skipped` (200) no active profile with an
        account, or the project gone or closed; `gone` (200) the kept file is not there; 503 the turn never started;
        `reviewed` (200) whatever the started turn did, logged; for a course (module docstring) `again_later` (200) when
        a failed review has its next try queued within minutes, 503 when it could not be, `unread` (200) once the first tries
        failed, whether or not a late one is queued, `read_already` (200) for a try of a call read meanwhile, and `being_read` (200) for one that
        meets another run of the same call. A store error raises, so Cloud Tasks retries."""
        user_id, slug, path = payload.get("user_id"), payload.get("slug"), payload.get("path")
        if not (isinstance(user_id, str) and user_id and isinstance(slug, str) and slug and isinstance(path, str)
                and is_call_file_path(slug, path)):
            logger.warning("[TutorCallReview] payload refused: not a call file of a project")
            return {"error": "not a tutor call review"}, 400
        attempt, before = _attempt(payload.get("attempt")), _earlier_deliveries(headers)
        worn, marks = before >= MAX_TRY_DELIVERIES, marks_from(payload.get("marks"))
        try:
            found = await self._found(user_id, slug, path)
        except Exception:
            if not (worn and self._record is not None and attempt < LAST_TRY):
                raise
            logger.error("[TutorCallReview] %s/%s: the call could not be read on any delivery of try %d", user_id[:8], slug,
                         attempt, exc_info=True)
            if not await self._queued_again(user_id, slug, path, attempt, None, marks) or attempt >= MAX_REVIEW_TRIES:
                raise
            return {"status": "again_later"}, 200
        if isinstance(found, str):
            return {"status": found}, 200
        if found[2] is None or self._record is None:
            return await self._tried(user_id, slug, path, attempt, before, found, marks)
        call = f"{user_id}:{path}"
        if call in self._reading:
            return await self._beside_a_run(user_id, slug, path, attempt, found[0].config.timezone, marks)
        self._reading.add(call)             # no await since the look: of two tries one reads the call
        try:
            return await self._tried(user_id, slug, path, attempt, before, found, marks)
        finally:
            self._reading.discard(call)

    async def _beside_a_run(self, user_id: str, slug: str, path: str, attempt: int,
                            zone: Optional[str], marks: Tuple[Mark, ...]) -> Tuple[dict[str, Any], int]:
        """A try of a call that another run reads right now: nothing run. A late one leaves its place to the next late one,
        which finds the call read or still unread; the learner's second send has none, since the run that reads it is one."""
        logger.info("[TutorCallReview] %s/%s: try %d met a run that reads the call; nothing run", user_id[:8], slug, attempt)
        if MAX_REVIEW_TRIES < attempt < LAST_TRY and not await self._queued_again(user_id, slug, path, attempt, zone, marks):
            return {"error": "next try not queued"}, 503
        return {"status": "being_read"}, 200

    async def _tried(self, user_id: str, slug: str, path: str, attempt: int, before: int,
                     found: Tuple[UserProfile, str, Optional[int], Project], marks: Tuple[Mark, ...]) -> Tuple[dict[str, Any], int]:
        """One try of the call `_found` found; `before`: its deliveries before this one."""
        profile, text, cutoff, project = found
        who, worn = f"{user_id[:8]}/{slug}", before >= MAX_TRY_DELIVERIES
        # The results are the call's day's, in the learner's zone, as the kept file's name holds it; a name that holds
        # no day leaves the run's own day.
        call_day = call_project_file_day(path.rsplit("/", 1)[-1])
        given: Dict[str, Any] = {"record_day": call_day.isoformat()} if call_day is not None else {}
        day = course_day(path, cutoff) if cutoff is not None else None
        record = self._record if cutoff is not None else None
        if record is not None and worn and attempt < MAX_REVIEW_TRIES and await self._queued_again(
                user_id, slug, path, attempt, None, marks):
            return {"status": "again_later"}, 200
        held: Tuple[HeldPiece, ...] = ()
        mark: Optional[CallMark] = None
        if record is not None and attempt + before > 1:
            held, mark = await record.on_record(user_id, slug, path, day)
        if mark is not None and mark.is_read:
            logger.info("[TutorCallReview] %s: the call was read meanwhile; nothing run", who)
            return {"status": "read_already"}, 200
        if record is not None and worn:
            return await self._unread(record, profile, slug, path, text, day, attempt, mark,
                                      "no delivery of the try came to its end", marks)
        if cutoff is None:
            given = {"turn_event": TurnEvent(event_header(path), tuple(text.splitlines())), **given}
        else:
            again = ""
            if record is not None and attempt + before > 1:
                late = attempt > MAX_REVIEW_TRIES or mark is not None
                again = read_late(held, call_day) if late else read_again(held)
            given = {**given, **self._of_course(path, text, day, held, again, marks)}
        if record is not None and self._policy_of is not None:
            setting = self._policy_of(project.template).execution(
                BackgroundWork.CALL_REVIEW, attempt == 1 and before == 0, project.execution)
            if setting != project.execution:        # the project's own is what a run without one goes on
                given["run_execution"] = setting
        await self._ensure_agents(user_id)
        result = await self._notification.notify(
            user_id=user_id, account_id=profile.account_id, system_alert=alert_frame(path), kind=CALL_REVIEW_KIND,
            agent_id_override=f"smart_response_agent_{user_id}",
            # A whole-execution retry re-runs every tool call of the turn; `_call_llm`'s per-call retry covers a blip.
            suppress_transient_retry=True, origin_detail=TUTOR_CALL_ORIGIN, project_slug=slug,
            talk_follows=False,     # they have just hung up: the next word comes later than any cache is worth keeping
            **given)
        if record is not None and _failed(result):
            if attempt < MAX_REVIEW_TRIES and not is_turn_cap(result):
                logger.warning("[TutorCallReview] %s: the review failed (agent_status=%s, error=%s), try %d of %d", who,
                               result.agent_status, result.error, attempt, MAX_REVIEW_TRIES)
                if await self._queued_again(user_id, slug, path, attempt, None, marks):
                    return {"status": "again_later"}, 200
                return {"error": "review failed"}, 503
            return await self._unread(record, profile, slug, path, text, day, attempt, mark,
                                      result.error or str(result.agent_status), marks)
        if is_retryable_failure(result):
            logger.warning("[TutorCallReview] %s: the turn never started (%s); retried", who,
                           result.error or "no channel")
            return {"error": "not delivered"}, 503
        if record is not None:
            await self._pace_kept(record, profile, slug, path, text, day)
            await self._recounted(profile, slug, path, text, day)
            # An earlier delivery may have queued a late try and failed at the mark.
            if mark is not None or before or await self._stands_unread(record, user_id, slug, path, text, day):
                await self._marked_read(record, profile, slug, path, text, day)
        if result.delivered:
            logger.info("[TutorCallReview] %s: call reviewed", who)
        else:
            logger.error("[TutorCallReview] %s: the review run failed (agent_status=%s, error=%s); the turn started, "
                         "not retried", who, result.agent_status, result.error)
        return {"status": "reviewed"}, 200

    async def _found(self, user_id: str, slug: str, path: str) -> Union[str, Tuple[UserProfile, str, Optional[int], Project]]:
        """Whose call it is, its text, the hour the course's day ends at (None: the project is no course) and the project; a
        word when there is nothing to run for."""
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
        return profile, blob.data.decode("utf-8", errors="replace"), cutoff, project

    async def _queued_again(self, user_id: str, slug: str, path: str, attempt: int, zone: Optional[str],
                            marks: Sequence[Mark] = ()) -> bool:
        """The try after `attempt`, queued for later; False when it could not be. `zone`: the learner's, for a late try's hour
        (None: not known). Asked twice: a create that landed and
        answered an error is refused by its name the second time, where a retry of this try would run beside it."""
        if self._again is None:
            return False
        delay_s, sent = next_try_in(attempt, self._clock(), zone), marks_sent(marks)
        for last in (False, True):
            try:
                await self._again(user_id, slug, path, attempt + 1, delay_s, **({"marks": sent} if sent else {}))
                break
            except Exception:
                if last:
                    logger.error("[TutorCallReview] %s/%s: the next try was not queued", user_id[:8], slug, exc_info=True)
                    return False
        logger.info("[TutorCallReview] %s/%s: try %d in %d s", user_id[:8], slug, attempt + 1, delay_s)
        return True

    async def _unread(self, record: "TutorCallRecord", profile: UserProfile, slug: str, path: str, text: str,
                      day: Optional[date], attempt: int, mark: Optional[CallMark], why: str,
                      marks: Tuple[Mark, ...]) -> Tuple[dict[str, Any], int]:
        """The end of the first tries, or of a late one: the next late try queued, and the mark that says how the call stands
        now. The try is queued first, so that the mark never promises one that is not there; its name keeps a delivery that
        failed at the mark from queueing it twice."""
        zone, now, lines = profile.config.timezone, self._clock(), learner_lines(text)
        who, today = f"{profile.user_id[:8]}/{slug}", local_date(now, zone)
        what = _NOTHING_SAID
        if lines.strip():
            if attempt <= MAX_REVIEW_TRIES and mark is not None and mark.tried_on(today):       # sent again while they go on
                what = f"tried again until {mark.until}, as before"
            else:
                more = attempt < LAST_TRY and await self._queued_again(profile.user_id, slug, path,
                                                                       max(attempt, MAX_REVIEW_TRIES), zone, marks)
                until = tried_until(attempt, now, zone) if more else today
                what = f"tried again until {until}" if more else "given up"
                if not more or mark is None or not mark.tried_on(until):
                    await record.unread(profile.user_id, slug, zone, path, text, day, until, not more)
        logger.error("[TutorCallReview] %s: try %d of the call's review failed (%s); %s", who, attempt, why, what)
        return {"status": "unread"}, 200

    @staticmethod
    async def _stands_unread(record: "TutorCallRecord", user_id: str, slug: str, path: str, text: str, day: Optional[date]) -> bool:
        """Whether nothing on record says that the call was read (module docstring): a mark that it was not still stands, or
        the run that read a lesson's call never said how it went. Not known: left as it is."""
        if not learner_lines(text).strip():
            return False
        try:
            held, mark = await record.on_record(user_id, slug, path, day)
        except Exception:
            logger.error("[TutorCallReview] %s/%s: what the review left could not be read", user_id[:8], slug, exc_info=True)
            return False
        return (mark is not None and not mark.is_read) or (
            opened_of(text) is not None and all(piece.kind != CALL_TASK for piece in held))

    @staticmethod
    async def _marked_read(record: "TutorCallRecord", profile: UserProfile, slug: str, path: str, text: str,
                           day: Optional[date]) -> None:
        """Asked twice, as nothing else keeps a try still queued from reading the call once more; never raised, since the
        queue's retry would do just that."""
        opened = opened_of(text)
        for last in (False, True):
            try:
                await record.mark(profile.user_id, slug, profile.config.timezone, path, learner_lines(text), day, outcome=READ,
                                  lesson=opened.lesson if opened is not None else "")
                return
            except Exception:
                if last:
                    logger.error("[TutorCallReview] %s/%s: the call was read, and its mark still says it was not",
                                 profile.user_id[:8], slug, exc_info=True)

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

    async def _recounted(self, profile: UserProfile, slug: str, path: str, text: str, day: Optional[date]) -> None:
        if self._recount is None or day is None or opened_of(text) is None:
            return
        try:
            count = await self._recount(SentCall(profile.user_id, slug, profile.config.timezone, path, text, day))
            logger.info("[TutorCallReview] %s/%s: %d label(s) in speaking counted anew", profile.user_id[:8], slug, count)
        except Exception:
            logger.error("[TutorCallReview] %s/%s: the labels in speaking are not counted anew", profile.user_id[:8], slug,
                         exc_info=True)

    @staticmethod
    def _of_course(path: str, text: str, day: Optional[date],
                   held: Tuple[HeldPiece, ...], again: str, marks: Tuple[Mark, ...] = ()) -> Dict[str, Any]:
        """What the review of a course's call is started with (module docstring). A call in which the learner said
        nothing has no file to quote, so its run can record nothing of theirs, and the course's day is the run's.
        `held`: the evidence an earlier, failed review left; `again`: what the run of a later try is told of that;
        `marks`: what the reader of the whole call marked."""
        name, said, task, opened = path.rsplit("/", 1)[-1], learner_lines(text), task_of(text), opened_of(text)
        block = wrap_untrusted(text, nonce=secrets.token_hex(8), store=FileRefKind.WORKSPACE.value, ref=path, label=name)
        measured = (review_of_measure(opened.sheet.measure, opened.sheet.checks) if opened is not None
                    else review_of_measure(task.measure, task.checks) if task is not None else "")
        kind = (CallKind.SHEET if opened is not None else CallKind.TALK if task is None
                else CallKind.TASK if task.line is None else CallKind.LINE_TASK)
        header = course_event_header(path, measured, (PACE_IN_REVIEW if pace_kept(text) else "")
                                     + (PACES_IN_REVIEW if paces_in(text) else "") + again,
                                     kind=kind, words_due=names_words_due(text),
                                     marks=marks_in_review(marks, text))
        event = {"turn_event": TurnEvent(header, tuple(block.splitlines()), outside=True), "turn_id": f"call:{name}"}
        if not said.strip():
            return {**event, "record_day": day.isoformat()} if day is not None else event
        about: Dict[str, Any] = {TASK_FIELD: task.to_record()} if task is not None else {}
        if opened is not None:
            about[SHEET_OPENED] = opened_record(opened)
        if held:
            about[RECORDED_FIELD] = [piece.to_record() for piece in held]
        return {**event, "run_file": RunFile(path, said, about, day)}
