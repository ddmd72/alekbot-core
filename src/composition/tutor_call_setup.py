"""The tutor call's project service (`TutorCallService`), built where the projects, the workspace, the notifications and
the task queue exist. None without the workspace or the binding: a tutor call then runs as before, and its call page
has no project to send the call to. The call review run's dispatch deadline comes from its notification SLA here
(services cannot import `infrastructure/`).

The tutor call's handoff (`TutorCallHandoff`) is built by `main()` over its one voice tickets store, as
`voice_resume_setup` builds the resume service: it keeps each tutor call's reported turns for its project and serves
the call page's button and Lelik's `send_call_to_project` alike."""
from typing import Any, Optional

from ..infrastructure.notification_sla import dispatch_deadline_s
from ..ports.alert_sink import AlertSinkPort
from ..ports.ephemeral_store import EphemeralStore
from ..ports.task_queue import TaskQueue
from ..ports.user_repository import UserRepository
from ..services.call_text_file_service import CallTextFileService
from ..services.tutor_call_handoff_service import TutorCallHandoff
from ..services.tutor_call_review_task import CALL_REVIEW_KIND
from ..services.tutor_call_service import CallDelivery, TutorCallService
from ..services.user_notification_service import UserNotificationService
from .project_setup import ProjectBasis, Projects


def build_tutor_calls(*, container: Any, projects: Projects, basis: ProjectBasis, user_repo: UserRepository,
                      notifications: UserNotificationService, task_queue: TaskQueue,
                      alerts: Optional[AlertSinkPort]) -> Optional[TutorCallService]:
    if container.workspace_store is None or container.workspace_service is None or projects.tutor_binding is None:
        return None
    return TutorCallService(
        bound_project=projects.tutor_binding.bound_project, projects=projects.store,
        template_of=basis.registry_guard.catalogues, workspace=container.workspace_store, users=user_repo,
        delivery=CallDelivery(notifications=notifications, files=container.workspace_service, queue=task_queue,
                              review_deadline_s=dispatch_deadline_s(CALL_REVIEW_KIND), alerts=alerts))


def build_tutor_call_handoff(*, store: EphemeralStore, digest_key: bytes, call_text_files: CallTextFileService,
                             tutor_calls: Optional[TutorCallService] = None) -> TutorCallHandoff:
    """The handoff over the voice tickets `store`; it saves through `call_text_files`, whose tutor call service (None
    without the workspace) answers `no_project` when there is no project to send to. `tutor_calls` records each bound
    call's day on its project's clock (the Learning silence ladder's activity); None records none."""
    return TutorCallHandoff(store, call_text_files, digest_key=digest_key,
                            call_day=tutor_calls.record_call_day if tutor_calls is not None else None)
