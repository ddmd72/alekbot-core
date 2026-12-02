"""Project drafts (decision project_owner_texts_by_draft.md): the one draft store, the drafter and applier of the owner
texts (`ProjectTextService`, the `brief` and `rules` kinds) and the one save (`ProjectDraftService`), which dispatches a
draft to the applier of its kind. Built after the Projects bundle and the container (the workspace and its store, the
shared security port). Without working files (a project's files live there) neither is built."""
from dataclasses import dataclass
from typing import Any, Optional

from ..adapters.firestore_project_draft_repository import FirestoreProjectDraftRepository
from ..config.environment import EnvironmentConfig
from ..domain.project_draft import ProjectDraftKind
from ..ports.security_port import SecurityPort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.project_draft_service import ProjectDraftService
from ..services.project_text_service import ProjectTextService
from ..services.workspace_service import WorkspaceService
from .project_setup import Projects


@dataclass(frozen=True)
class ProjectDrafts:
    """`texts` drafts the owner texts (Smart's tool, the fold); `service` is the save behind `$project save` and the
    Save button. Both None without working files."""
    texts: Optional[ProjectTextService] = None
    service: Optional[ProjectDraftService] = None


def build_project_drafts(db_client: Any, env_config: EnvironmentConfig, projects: Projects, *,
                         workspace: Optional[WorkspaceService], workspace_store: Optional[WorkspaceStorePort],
                         security: SecurityPort) -> ProjectDrafts:
    """One draft repository shared by the drafter and the save; `security` is the container's one shared stateless
    port. A later kind adds its applier to the save's map here."""
    if workspace is None or workspace_store is None:
        return ProjectDrafts()
    drafts = FirestoreProjectDraftRepository(db_client, env_config)
    texts = ProjectTextService(drafts=drafts, store=projects.store, packages=projects.packages,
                               workspace_store=workspace_store, workspace=workspace, security=security)
    return ProjectDrafts(texts=texts, service=ProjectDraftService(
        drafts, appliers={ProjectDraftKind.BRIEF: texts, ProjectDraftKind.RULES: texts}))
