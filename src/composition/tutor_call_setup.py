"""The tutor call's project service (`TutorCallService`), built where the projects, the workspace, the notifications and
the user's agents exist. None without the workspace or the binding: a tutor call then runs as before, and its call page
has no project to send the call to."""
from typing import Any, Awaitable, Callable, Optional

from ..ports.alert_sink import AlertSinkPort
from ..ports.user_repository import UserRepository
from ..services.tutor_call_service import CallDelivery, TutorCallService
from ..services.user_notification_service import UserNotificationService
from .project_setup import ProjectBasis, Projects


def build_tutor_calls(*, container: Any, projects: Projects, basis: ProjectBasis, user_repo: UserRepository,
                      notifications: UserNotificationService, ensure_agents: Callable[[str], Awaitable[Any]],
                      alerts: Optional[AlertSinkPort]) -> Optional[TutorCallService]:
    if container.workspace_store is None or container.workspace_service is None or projects.tutor_binding is None:
        return None
    return TutorCallService(
        bound_project=projects.tutor_binding.bound_project, projects=projects.store,
        template_of=basis.registry_guard.catalogues, workspace=container.workspace_store, users=user_repo,
        delivery=CallDelivery(notifications=notifications, files=container.workspace_service,
                              ensure_agents=ensure_agents, alerts=alerts))
