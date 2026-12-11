"""The tutor call's project service (`TutorCallService`), built where the projects, the workspace and the extractor
exist. None without the workspace, the binding or the inbox: a tutor call then runs as before."""
from typing import Any, Optional

from ..ports.companion_extractor_port import CompanionExtractorPort
from ..ports.user_repository import UserRepository
from ..services.tutor_call_service import TutorCallService
from .project_setup import ProjectBasis, Projects


def build_tutor_calls(*, container: Any, projects: Projects, basis: ProjectBasis, user_repo: UserRepository,
                      extractor: CompanionExtractorPort) -> Optional[TutorCallService]:
    if container.workspace_store is None or projects.tutor_binding is None or projects.inbox is None:
        return None
    return TutorCallService(
        bound_project=projects.tutor_binding.bound_project, projects=projects.store,
        template_of=basis.registry_guard.catalogues, workspace=container.workspace_store, users=user_repo,
        extractor=extractor, inbox=projects.inbox)
