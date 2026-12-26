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
(`tutor_call_record`); a review that failed queues its next try through the task dispatch (`review_again`)."""
from functools import partial
from typing import Any, Awaitable, Callable, Optional

from ..domain.coaching_types.learning.lesson_sheet import CallsOf
from ..infrastructure.notification_sla import dispatch_deadline_s
from ..ports.alert_sink import AlertSinkPort
from ..ports.ephemeral_store import EphemeralStore
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.task_queue import TaskQueue
from ..ports.user_repository import UserRepository
from ..services.owner_inbox_service import OwnerInboxService
from ..services.coaching_types.learning.course_choice_service import CourseChoiceService
from ..services.coaching_types.learning.kept_calls import KeptCalls
from ..services.coaching_types.learning.tutor_call_handoff_service import TutorCallHandoff
from ..services.coaching_types.learning.tutor_call_record import TutorCallRecord
from ..services.coaching_types.learning.tutor_call_review_task import CALL_REVIEW_KIND, ReviewAgain
from ..services.coaching_types.learning.tutor_call_service import CallDelivery, TutorCallService, queue_review_again
from ..services.task_dispatch_service import TaskDispatchService
from ..services.user_notification_service import UserNotificationService
from .coaching_engine_setup import CoachingEngine
from .coaching_setup import learning_call_course, learning_call_mark, learning_course_cutoff, learning_course_summary
from .project_setup import ProjectBasis, Projects


def build_kept_calls(basis: ProjectBasis, inbox: Optional[OwnerInboxRepository], users: UserRepository) -> CallsOf:
    """How the calls of a course's lessons stand while no review has brought them in, for whoever begins a call and for the
    chat; `inbox`: where the calls not sent are kept."""
    async def zone_of(user_id: str) -> Optional[str]:
        user = await users.get_user(user_id)
        return user.config.timezone if user is not None else None

    return KeptCalls(inbox, basis.coaching_store.evidence_since, zone_of=zone_of).of


def build_tutor_calls(*, container: Any, projects: Projects, basis: ProjectBasis, user_repo: UserRepository,
                      notifications: UserNotificationService, task_queue: TaskQueue,
                      alerts: Optional[AlertSinkPort], calls: Optional[CallsOf] = None) -> Optional[TutorCallService]:
    """`calls`: how the calls of a course's lessons stand (`build_kept_calls`)."""
    if container.workspace_store is None or container.workspace_service is None or projects.tutor_binding is None:
        return None
    return TutorCallService(
        projects=projects.store,
        template_of=basis.registry_guard.catalogues, workspace=container.workspace_store, users=user_repo,
        delivery=CallDelivery(notifications=notifications, files=container.workspace_service, queue=task_queue,
                              review_deadline_s=dispatch_deadline_s(CALL_REVIEW_KIND), alerts=alerts),
        course=learning_call_course(basis.coaching_registry, basis.coaching_store, calls),
        marked=learning_call_mark(basis.coaching_registry, basis.coaching_store))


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
