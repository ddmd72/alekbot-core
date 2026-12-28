"""The tutor call's project service (`TutorCallService`), built where the projects, the workspace, the notifications and
the task queue exist. None without the workspace or the binding: a tutor call then runs as before, and its call page
has no project to send the call to. The call review run's dispatch deadline comes from its notification SLA here
(services cannot import `infrastructure/`).

The tutor call's handoff (`TutorCallHandoff`) is built by `main()` over its one voice tickets store, as
`voice_resume_setup` builds the resume service: it keeps each bound tutor call in the owner inbox (a `lesson_call` item)
and serves the call page's button and Lelik's `send_call_to_project` alike, through the inbox's single send.

The review of a call the project got (`TutorCallReviewTask`, the worker's `tutor_call_review`) asks the course for the hour
its day ends at once a coaching type is registered (`tutor_review_cutoff`); without one it asks nothing.
What it keeps and asks of the call in the course's record goes through the engine's store and the kernel's one write
(`tutor_call_record`); a review that failed queues its next try through the task dispatch (`review_again`).

A course's call is read whole before its review (`CallReadTask`, the worker's `coaching_call_read`): `_read_first` queues that
reading at the send while `COACHING_TALK_READ` is on. The runner stands also with nothing to read a call, so that a reading
queued before a switch went off still ends with the review queued. What both runners are built with is one bundle
(`build_course_calls`). What a call shows of each form and phrase (`CallBricks`) stands on the engine's half of the fold, the
programme reader and the archives of the project's folds (`build_call_bricks`)."""
import time
from functools import partial
from typing import Any, Awaitable, Callable, NamedTuple, Optional

from ..adapters.firestore_owner_inbox_repository import FirestoreOwnerInboxRepository
from ..config.environment import EnvironmentConfig
from ..domain.coaching_types.learning.lesson_sheet import CallsOf
from ..domain.local_time import local_date
from ..domain.project_template import ProjectType
from ..infrastructure.notification_sla import dispatch_deadline_s
from ..infrastructure.project_flags import talk_read_enabled
from ..ports.alert_sink import AlertSinkPort
from ..ports.ephemeral_store import EphemeralStore
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.project_store_port import ProjectStorePort
from ..ports.task_queue import TaskQueue
from ..ports.user_repository import UserRepository
from ..services.owner_inbox_service import OwnerInboxService
from ..services.coaching.day_talk import DayTalk
from ..services.coaching_types.learning.call_bricks import AskBricks, CallBricks, SentCall
from ..services.coaching_types.learning.call_read_task import AskMarks, CallReads, QueueRead, QueueReview, queue_call_read
from ..services.coaching_types.learning.course_choice_service import CourseChoiceService
from ..services.coaching_types.learning.fold_writes import LearningFold
from ..services.coaching_types.learning.kept_calls import KeptCalls
from ..services.coaching_types.learning.tutor_call_handoff_service import TutorCallHandoff
from ..services.coaching_types.learning.tutor_call_record import TutorCallRecord, course_day
from ..services.coaching_types.learning.tutor_call_review_task import CALL_REVIEW_KIND, Recount, ReviewAgain
from ..services.coaching_types.learning.tutor_call_service import (CallDelivery, ReadFirst, TutorCallService, Unread, queue_review,
                                                                      queue_review_again)
from ..services.task_dispatch_service import TaskDispatchService
from ..services.user_notification_service import UserNotificationService
from .coaching_engine_setup import CoachingEngine
from .coaching_setup import (learning_call_course, learning_call_language, learning_call_mark, learning_course_cutoff,
                             learning_course_summary)
from .project_fold_setup import ProjectFold, archive_text
from .project_setup import ProjectBasis, Projects


class KeptCallsOf(NamedTuple):
    """How the calls of a course's lessons stand, and the owner inbox's one store, where the calls not sent are kept."""

    store: OwnerInboxRepository
    of: CallsOf


def build_kept_calls(db_client: Any, env_config: EnvironmentConfig, basis: ProjectBasis, users: UserRepository) -> KeptCallsOf:
    """For whoever begins a call and for the chat."""
    store = FirestoreOwnerInboxRepository(db_client, env_config)

    async def zone_of(user_id: str) -> Optional[str]:
        user = await users.get_user(user_id)
        return user.config.timezone if user is not None else None

    return KeptCallsOf(store, KeptCalls(store, basis.coaching_store.evidence_since, zone_of=zone_of).of)


def build_tutor_calls(*, container: Any, projects: Projects, basis: ProjectBasis, user_repo: UserRepository,
                      notifications: UserNotificationService, task_queue: TaskQueue,
                      alerts: Optional[AlertSinkPort], calls: Optional[CallsOf] = None,
                      coaching: Optional[CoachingEngine] = None) -> Optional[TutorCallService]:
    """`calls`: how the calls of a course's lessons stand (`build_kept_calls`); `coaching`: the engine whose write marks a call
    that gets no review."""
    if container.workspace_store is None or container.workspace_service is None or projects.tutor_binding is None:
        return None
    return TutorCallService(
        projects=projects.store,
        template_of=basis.registry_guard.catalogues, workspace=container.workspace_store, users=user_repo,
        delivery=CallDelivery(notifications=notifications, files=container.workspace_service, queue=task_queue,
                              review_deadline_s=dispatch_deadline_s(CALL_REVIEW_KIND), alerts=alerts),
        course=learning_call_course(basis.coaching_registry, basis.coaching_store, calls),
        marked=learning_call_mark(basis.coaching_registry, basis.coaching_store), unread=_never_read(coaching),
        read_first=_read_first(coaching, task_queue))


def _never_read(coaching: Optional[CoachingEngine]) -> Optional[Unread]:
    """The mark of a sent call whose review could not be queued; nothing for a project that is no programme."""
    cutoff = tutor_review_cutoff(coaching)
    if coaching is None or cutoff is None:
        return None
    since, write = coaching.store.evidence_since, coaching.write

    async def unread(user_id: str, slug: str, zone: str, path: str, text: str) -> None:
        hour = await cutoff(user_id, slug)
        if hour is not None:
            await TutorCallRecord(since, write).unread(user_id, slug, zone, path, text, course_day(path, hour),
                                                       local_date(time.time(), zone), True)

    return unread


def _read_first(coaching: Optional[CoachingEngine], queue: TaskQueue) -> Optional[ReadFirst]:
    """The reading of a course's call, queued at its send; None without a course to read for."""
    cutoff = tutor_review_cutoff(coaching)
    if cutoff is None:
        return None

    async def read_first(user_id: str, slug: str, path: str) -> bool:
        if not talk_read_enabled() or await cutoff(user_id, slug) is None:
            return False
        await queue_call_read(queue, user_id, slug, path)
        return True

    return read_first


class CourseCalls(NamedTuple):
    """What the reading of a sent call and its review share, and how each queues the other and its own next try."""

    reads: CallReads
    cutoff: Optional[Callable[[str, str], Awaitable[Optional[int]]]]
    record: Optional[TutorCallRecord]
    queue_review: QueueReview
    queue_read: QueueRead
    again: Optional[ReviewAgain]
    recount: Optional[Recount] = None


def build_call_bricks(coaching: Optional[CoachingEngine], projects: ProjectStorePort, fold: Optional[ProjectFold],
                      ask: Optional[AskBricks]) -> Optional[CallBricks]:
    """None without what it stands on (module docstring)."""
    half = coaching.folds.get(ProjectType.LEARNING.value) if coaching is not None else None
    sources = half.brick_sources() if isinstance(half, LearningFold) else None
    if coaching is None or coaching.programmes is None or fold is None or sources is None:
        return None
    text = archive_text(fold.files)
    day = DayTalk(projects, coaching.store, coaching.registry, coaching.programmes.read, text)
    return CallBricks(sources, day, ask, coaching.write, text)


def build_course_calls(coaching: Optional[CoachingEngine], dispatch: Optional[TaskDispatchService], ask: Optional[AskMarks],
                       bricks: Optional[CallBricks] = None) -> CourseCalls:
    """`ask`: what reads a call (`coaching_checker_setup.build_call_reader`); without a task queue each
    raises, and the reading, which nothing sends then, answers that nothing was queued."""

    async def recount(call: SentCall) -> int:
        return await bricks.recount(call) if bricks is not None and talk_read_enabled() else 0

    async def no_language(user_id: str, slug: str) -> str:
        return ""

    async def nowhere(*args: Any) -> None:
        raise RuntimeError("no task queue to queue the call's next run on")

    language = learning_call_language(coaching.registry, coaching.store) if coaching is not None else no_language
    return CourseCalls(
        CallReads(ask, language, talk_read_enabled, bricks), tutor_review_cutoff(coaching), tutor_call_record(coaching),
        partial(queue_review, dispatch, dispatch_deadline_s(CALL_REVIEW_KIND)) if dispatch is not None else nowhere,
        partial(queue_call_read, dispatch) if dispatch is not None else nowhere, review_again(dispatch),
        recount if bricks is not None else None)


def build_course_choice(*, projects: Projects, basis: ProjectBasis, user_repo: UserRepository) -> Optional[CourseChoiceService]:
    """The courses a caller chooses from; None without the voice binding the choice moves."""
    if projects.tutor_binding is None:
        return None
    return CourseChoiceService(projects.store, user_repo, projects.tutor_binding,
                               learning_course_summary(basis.coaching_registry, basis.coaching_store))


def tutor_review_cutoff(coaching: Optional[CoachingEngine]) -> Optional[Callable[[str, str], Awaitable[Optional[int]]]]:
    return learning_course_cutoff(coaching.registry, coaching.store) if coaching is not None else None


def tutor_call_record(coaching: Optional[CoachingEngine]) -> Optional[TutorCallRecord]:
    return TutorCallRecord(coaching.store.evidence_since, coaching.write) if coaching is not None else None


def review_again(dispatch: Optional[TaskDispatchService]) -> Optional[ReviewAgain]:
    return partial(queue_review_again, dispatch, dispatch_deadline_s(CALL_REVIEW_KIND)) if dispatch is not None else None


def build_tutor_call_handoff(*, store: EphemeralStore, digest_key: bytes,
                             inbox: Optional[OwnerInboxService]) -> TutorCallHandoff:
    """The handoff over the voice tickets `store` and the owner `inbox` (None without a task queue: no call is kept,
    the button answers failed)."""
    return TutorCallHandoff(store, inbox, digest_key=digest_key)
