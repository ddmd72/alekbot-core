"""Project drafts (decision project_owner_texts_by_draft.md; alek-ops design project_conversational_management.md): the one
draft store, the drafter and applier of the owner texts (`ProjectTextService`, the `brief` and `rules` kinds), the
projects specialist's service, which reads projects and drafts and applies new projects, bindings and the changes of a
project (`ProjectManagementService`, the `create`, `bind`, `attach`, `detach`, `model` and `unbind` kinds; `ProjectStructureService`, the `subproject`, `restructure` and `close_subproject` kinds), and the one save (`ProjectDraftService`), which dispatches a
draft to the applier of its kind. Built after the `$project` service (the management service writes through it) and
the container (the workspace and its store, the shared security port). Without working files (a project's files live
there) none is built; without the `$project` service the management service is not built and its kinds have no
applier."""
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Optional

from ..adapters.firestore_project_draft_repository import FirestoreProjectDraftRepository
from ..config.environment import EnvironmentConfig
from ..domain.project import ProjectExecutionSetting
from ..domain.project_draft import ProjectDraftKind
from ..domain.provider_catalogue import ProviderCatalogue
from ..domain.workspace import BackgroundWrite
from ..ports.notification_state_port import NotificationStatePort
from ..ports.project_inbox_port import InboxHandover
from ..ports.security_port import SecurityPort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.channel_binding_service import ChannelBindingService
from ..services.project_close_reminders import ProjectCloseReminders
from ..services.project_command_service import ProjectCommandService
from ..infrastructure.notification_sla import dispatch_deadline_s
from ..ports.localization_port import LocalizationPort
from ..ports.task_queue import TaskQueue
from ..services.project_draft_event_sender import ProjectDraftEventSender
from ..services.project_draft_event_task import DRAFT_EVENT_KIND
from ..services.project_draft_service import ProjectDraftApplier, ProjectDraftEvents, ProjectDraftService
from ..services.project_management_service import ProjectManagementService
from ..services.project_structure_service import ProjectStructureService
from ..services.project_text_service import ProjectTextService
from ..services.workspace_service import WorkspaceService
from .project_setup import Projects


def build_draft_events(task_queue: Optional[TaskQueue], localization: LocalizationPort,
                       projects: Projects) -> Optional[ProjectDraftEventSender]:
    """The one sender of the turn after a project change: a saved proposal's (the save) and a module attached by the
    `$project add` command's (the command service). None without a task queue: no such turn."""
    if task_queue is None:
        return None
    return ProjectDraftEventSender(task_queue, localization, dispatch_deadline_s(DRAFT_EVENT_KIND),
                                   packages=projects.packages)


@dataclass(frozen=True)
class ProjectDrafts:
    """`texts` drafts the owner texts (Smart's tool, the fold); `management` is the projects specialist's service;
    `service` is the save behind `$project save` and the Save button. All None without working files."""
    texts: Optional[ProjectTextService] = None
    service: Optional[ProjectDraftService] = None
    management: Optional[ProjectManagementService] = None
    structure: Optional[ProjectStructureService] = None


@dataclass(frozen=True)
class ProjectManagementDeps:
    """What the projects specialist's service needs besides the drafts: the `$project` service it writes through, the
    channel bindings and the primary chats it reads where a turn is from, the providers' tier models it prices, and the
    owner's main Smart setting its costs are compared with; the notice of a closed project's open reminders (None:
    none is sent)."""
    commands: Optional[ProjectCommandService]
    bindings: ChannelBindingService
    notification_state: NotificationStatePort
    catalogue: ProviderCatalogue
    main_setting: Callable[[str], Awaitable[ProjectExecutionSetting]]
    close_reminders: Optional[ProjectCloseReminders] = None


def _inbox_handover(projects: Projects, workspace: WorkspaceService) -> Optional[InboxHandover]:
    """The inbox the specialist sends to, with the copy a handed-over workspace file takes into the target project's
    folder (`WorkspaceService.keep_copy_background`); None without an inbox."""
    if projects.inbox is None:
        return None

    async def keep_copy(user_id: str, src: str, dst: str, origin: str) -> BackgroundWrite:
        return await workspace.keep_copy_background(user_id, src, dst, origin=origin)

    return InboxHandover(port=projects.inbox, keep_copy=keep_copy)


def build_project_drafts(db_client: Any, env_config: EnvironmentConfig, projects: Projects, *,
                         workspace: Optional[WorkspaceService], workspace_store: Optional[WorkspaceStorePort],
                         security: SecurityPort, management: Optional[ProjectManagementDeps] = None,
                         events: Optional[ProjectDraftEvents] = None) -> ProjectDrafts:
    """One draft repository shared by the drafters and the save; `security` is the container's one shared stateless
    port; `events` queues the turn after a save (None, no task queue: no such turn). A later kind adds its applier to
    the save's map here."""
    if workspace is None or workspace_store is None:
        return ProjectDrafts()
    drafts = FirestoreProjectDraftRepository(db_client, env_config)
    texts = ProjectTextService(drafts=drafts, store=projects.store, packages=projects.packages,
                               workspace_store=workspace_store, workspace=workspace, security=security)
    appliers: Dict[ProjectDraftKind, ProjectDraftApplier] = {ProjectDraftKind.BRIEF: texts,
                                                             ProjectDraftKind.RULES: texts}
    manager: Optional[ProjectManagementService] = None
    structure: Optional[ProjectStructureService] = None
    if management is not None and management.commands is not None:
        manager = ProjectManagementService(
            store=projects.store, packages=projects.packages, drafts=drafts, commands=management.commands,
            bindings=management.bindings, notification_state=management.notification_state, security=security,
            catalogue=management.catalogue, main_setting=management.main_setting,
            close_reminders=management.close_reminders, inbox=_inbox_handover(projects, workspace))
        for kind in (ProjectDraftKind.CREATE, ProjectDraftKind.BIND, ProjectDraftKind.ATTACH, ProjectDraftKind.DETACH,
                     ProjectDraftKind.MODEL, ProjectDraftKind.UNBIND, ProjectDraftKind.ARCHIVE, ProjectDraftKind.RENAME,
                     ProjectDraftKind.MODE):
            appliers[kind] = manager
        structure = ProjectStructureService(store=projects.store, packages=projects.packages, drafts=drafts,
                                            workspace_store=workspace_store, manager=manager)
        for kind in (ProjectDraftKind.SUBPROJECT, ProjectDraftKind.RESTRUCTURE, ProjectDraftKind.CLOSE_SUBPROJECT):
            appliers[kind] = structure
    return ProjectDrafts(texts=texts, service=ProjectDraftService(drafts, appliers=appliers, events=events),
                         management=manager, structure=structure)
