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

Public interface:
    TutorCallReviewTask(...)          an instance is a `WorkerTask`
    CALL_REVIEW_KIND                  the run's notification kind (its SLA, and the task's dispatch deadline)
"""
from __future__ import annotations

import secrets
from datetime import timedelta
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Optional, Tuple

from ....domain.call_text_markdown import call_project_file_day, call_project_file_start
from ....domain.notification_kind import NotificationKind
from ....domain.notify_result import is_retryable_failure
from ....domain.project_turn_keys import RunFile
from ....domain.turn_event import TurnEvent
from ....domain.file_ref import FileRefKind
from ....domain.untrusted_text import wrap_untrusted
from ....domain.coaching_types.learning.kept_call import TASK_FIELD, learner_lines, task_of
from ....domain.coaching_types.learning.tutor_call_review_texts import (
    TUTOR_CALL_ORIGIN,
    alert_frame,
    course_event_header,
    event_header,
    is_call_file_path,
)
from ....ports.project_store_port import ProjectStorePort
from ....ports.user_repository import UserRepository
from ....ports.workspace_store_port import WorkspaceStorePort
from ....utils.logger import logger

if TYPE_CHECKING:
    from ...user_notification_service import UserNotificationService

# The run's SLA: one Smart run that reads the call, records its results in one batch and answers the learner. A
# reminder may end silent, which this run must not (the learner asked for it); the external task's budget fits it.
CALL_REVIEW_KIND = NotificationKind.EXTERNAL_TASK


class TutorCallReviewTask:
    """Starts one call review run; a `WorkerTask`."""

    def __init__(self, *, users: UserRepository, projects: ProjectStorePort, workspace: WorkspaceStorePort,
                 notification_service: "UserNotificationService",
                 ensure_agents: Callable[[str], Awaitable[Any]],
                 course_cutoff: Optional[Callable[[str, str], Awaitable[Optional[int]]]] = None) -> None:
        self._users = users
        self._projects = projects
        self._workspace = workspace
        self._notification = notification_service
        self._ensure_agents = ensure_agents
        self._course_cutoff = course_cutoff

    async def __call__(self, payload: dict[str, Any], headers: dict[str, Any]) -> Tuple[dict[str, Any], int]:
        """Outcomes: 400 a body that names no call file of the project; `skipped` (200) no active profile with an
        account, or the project gone or closed; `gone` (200) the kept file is not there; 503 the turn never started;
        `reviewed` (200) whatever the started turn did, logged. A store error raises, so Cloud Tasks retries."""
        user_id, slug, path = payload.get("user_id"), payload.get("slug"), payload.get("path")
        if not (isinstance(user_id, str) and user_id and isinstance(slug, str) and slug and isinstance(path, str)
                and is_call_file_path(slug, path)):
            logger.warning("[TutorCallReview] payload refused: not a call file of a project")
            return {"error": "not a tutor call review"}, 400
        who = f"{user_id[:8]}/{slug}"
        profile = await self._users.get_user(user_id)        # fresh: the lock may have landed since the press
        if profile is None or not profile.is_active or not profile.account_id:
            logger.info("[TutorCallReview] %s: no active profile with an account; nothing run", who)
            return {"status": "skipped"}, 200
        project = await self._projects.get_project(user_id, slug)
        if project is None or project.archived is not None:
            logger.info("[TutorCallReview] %s: the project is gone or closed; nothing run", who)
            return {"status": "skipped"}, 200
        try:
            blob = await self._workspace.read(user_id, path)
        except FileNotFoundError:
            logger.error("[TutorCallReview] %s: the kept call file is gone; nothing run", who)
            return {"status": "gone"}, 200
        text = blob.data.decode("utf-8", errors="replace")
        # The results are the call's day's, in the learner's zone, as the kept file's name holds it; a name that holds
        # no day leaves the run's own day.
        call_day = call_project_file_day(path.rsplit("/", 1)[-1])
        given: Dict[str, Any] = {"record_day": call_day.isoformat()} if call_day is not None else {}
        cutoff = await self._course_cutoff(user_id, slug) if self._course_cutoff is not None else None
        given = ({"turn_event": TurnEvent(event_header(path), tuple(text.splitlines())), **given} if cutoff is None
                 else {**given, **self._of_course(path, text, cutoff)})
        await self._ensure_agents(user_id)
        result = await self._notification.notify(
            user_id=user_id, account_id=profile.account_id, system_alert=alert_frame(path), kind=CALL_REVIEW_KIND,
            agent_id_override=f"smart_response_agent_{user_id}",
            # A whole-execution retry re-runs every tool call of the turn; `_call_llm`'s per-call retry covers a blip.
            suppress_transient_retry=True, origin_detail=TUTOR_CALL_ORIGIN, project_slug=slug,
            **given)
        if is_retryable_failure(result):
            logger.warning("[TutorCallReview] %s: the turn never started (%s); retried", who,
                           result.error or "no channel")
            return {"error": "not delivered"}, 503
        if result.delivered:
            logger.info("[TutorCallReview] %s: call reviewed", who)
        else:
            logger.error("[TutorCallReview] %s: the review run failed (agent_status=%s, error=%s); the turn started, "
                         "not retried", who, result.agent_status, result.error)
        return {"status": "reviewed"}, 200

    @staticmethod
    def _of_course(path: str, text: str, cutoff: int) -> Dict[str, Any]:
        """What the review of a course's call is started with (module docstring). A call in which the learner said
        nothing has no file to quote, so its run can record nothing of theirs, and the course's day is the run's."""
        name, said, task = path.rsplit("/", 1)[-1], learner_lines(text), task_of(text)
        started = call_project_file_start(name)
        day = (started - timedelta(hours=cutoff)).date() if started is not None else None
        block = wrap_untrusted(text, nonce=secrets.token_hex(8), store=FileRefKind.WORKSPACE.value, ref=path, label=name)
        event = {"turn_event": TurnEvent(course_event_header(path), tuple(block.splitlines())), "turn_id": f"call:{name}"}
        if not said.strip():
            return {**event, "record_day": day.isoformat()} if day is not None else event
        about = {TASK_FIELD: task.to_record()} if task is not None else {}
        return {**event, "run_file": RunFile(path, said, about, day)}
