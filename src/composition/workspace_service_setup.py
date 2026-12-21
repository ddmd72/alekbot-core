"""The container's one `WorkspaceService` (AGENT_WORKSPACE_RFC): over the workspace store, the copy sources of the file
conversion service and, when the projects are built, the registry guard (a registry line is checked when written, the
record tools find their registries, `due_today` is told the project's mode). No workspace store: no service."""
from typing import Optional

from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.file_conversion_service import FileConversionService
from ..services.project_registry_guard import ProjectRegistryGuard
from ..services.workspace_service import WorkspaceService


def build_workspace_service(*, store: Optional[WorkspaceStorePort], file_conversion: Optional[FileConversionService],
                            registry_guard: Optional[ProjectRegistryGuard]) -> Optional[WorkspaceService]:
    if store is None:
        return None
    return WorkspaceService(
        store=store, file_conversion=file_conversion,
        registry_ledger=registry_guard.ledger_for if registry_guard else None,
        registry_template=registry_guard.catalogues if registry_guard else None,
        project_mode=registry_guard.mode_of if registry_guard else None)
