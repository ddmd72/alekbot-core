"""
The container's shared services that `UserAgentFactory` takes, as one typed bundle.

`ServiceContainer.agent_services()` builds it and `build_application_graph` passes it as `services=`. It replaces a
dict unpacked with `**` into the factory's keywords: a stringly typed seam the type checker cannot see, the same
reason `decisions/application_graph_builder.md` rejected `blueprint_kwargs`. A field is `Optional` exactly where the
container can hold `None`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from ..adapters.fact_management_adapter import FactManagementAdapter
from ..domain.coaching_hooks import ProjectRunHooks
from ..ports.agent_note_port import AgentNotePort
from ..ports.biographical_cache_port import BiographicalCacheRefresher
from ..ports.confirmed_people_repository import ConfirmedPeopleRepository
from ..ports.embedding_service import EmbeddingService
from ..ports.fact_lifecycle_counters_port import FactLifecycleCountersPort
from ..ports.file_storage_port import FileStoragePort
from ..ports.indexed_email_repository import IndexedEmailRepository
from ..ports.project_spend_recorder import ProjectSpendRecorder
from ..ports.prompt_content_store import PromptContentStore
from ..ports.recurrence_port import RecurrencePort
from ..ports.repository import FactRepository
from ..ports.session_store import SessionStore
from ..ports.tasks_provider_port import TasksProviderPort
from ..services.agent_context_builder import AgentContextBuilder
from ..services.configuration_service import ConfigurationService
from ..services.drive_note_service import DriveNoteService
from ..services.drive_search_service import DriveSearchService
from ..services.email_card_search_service import EmailCardSearchService
from ..services.email_search_service import EmailSearchService
from ..services.external_task_service import ExternalTaskService
from ..services.file_conversion_service import FileConversionService
from ..services.memory_fact_service import MemoryFactService
from ..services.prompt_v3.prompt_assembly_service import PromptAssemblyService
from ..services.search_enrichment_service import SearchEnrichmentService
from ..services.skill_service import SkillService
from ..services.task_indexing_service import TaskIndexingService
from ..services.user_drive_service import UserDriveService
from ..services.workspace_service import WorkspaceService


@dataclass(frozen=True)
class AgentServices:
    """The shared services every user's agents are built from; one per process, built by the container."""

    session_store: SessionStore
    embedding_service: EmbeddingService
    repository: FactRepository
    config_service: ConfigurationService
    biographical_context_service: BiographicalCacheRefresher
    context_builder: AgentContextBuilder
    assembly_service: Optional[PromptAssemblyService]
    fact_management_adapter_factory: Callable[[SearchEnrichmentService], FactManagementAdapter]
    email_search_service: EmailSearchService
    email_card_search: EmailCardSearchService
    indexed_email_repo: IndexedEmailRepository
    confirmed_people: ConfirmedPeopleRepository
    tasks_provider: Optional[TasksProviderPort]
    task_indexing: Optional[TaskIndexingService]
    notes_provider: AgentNotePort
    recurrence: RecurrencePort
    file_conversion_service: Optional[FileConversionService]
    file_storage: Optional[FileStoragePort]
    user_drive_service: Optional[UserDriveService]
    drive_search_service: Optional[DriveSearchService]
    prompt_content_store: Optional[PromptContentStore]
    skill_service: SkillService
    memory_fact_service: MemoryFactService
    lifecycle_counters: FactLifecycleCountersPort
    workspace_service: Optional[WorkspaceService]
    drive_note_service: Optional[DriveNoteService]
    drive_notes_enabled: bool
    external_tasks: Optional[ExternalTaskService] = None   # Smart's task tools (EXTERNAL_TASK_QUEUE_RFC §5.3); set by the graph
    project_prompts: Optional[Any] = None   # a project turn's prompt block, key and setting for Smart (PROJECT_CHANNELS_RFC §5.3)
    project_texts: Optional[Any] = None   # Smart's `propose_project_text` (decision project_owner_texts_by_draft.md)
    project_awaiting_answers: Optional[Any] = None   # Smart's `awaiting_answers` tool and the run's awaiting-answers part (the awaiting-answers list slice)
    # Hooks 1 and 2 for Smart (COACHING_PLATFORM_RFC §5.7): Learning's part (`coaching_setup.learning_run_hooks`); set by
    # the graph, the no-op pair elsewhere.
    project_run_hooks: ProjectRunHooks = ProjectRunHooks()
    project_management: Optional[Any] = None   # Smart's `manage_project` offer and the projects specialist (design S1)
    project_structure: Optional[Any] = None   # the projects specialist's structure tools (subprojects: `ProjectStructureService`)
    playbook_pilot: Optional[Any] = None   # the project pilot's engine (playbook_pilot_setup); None: the pilot is off
    history_reader: Optional[Any] = None   # where the chat agents read history (PROJECT_CHANNELS_RFC §5.2); None: the session store
    project_spend: Optional[ProjectSpendRecorder] = None   # every agent's per-project spend record (the project store); set by the graph
