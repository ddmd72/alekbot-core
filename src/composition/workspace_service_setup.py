"""The container's one `WorkspaceService` (AGENT_WORKSPACE_RFC): over the workspace store, the copy sources of the file
conversion service and, when the projects are built, the registry guard (a registry line is checked when written, the
record tools find their registries, `due_today` is told the project's stage) and the silence ladder's round cap of a
Learning project (`LearningSilenceReader`, read the way the learning clock reads it, so `due_today` lists the words
the clock's round counted), and the course pack a Learning profile's language selects (the guard's `course_pack`). The Learning journal writer (the rows code writes itself) is built here and returned too, for the pilot's signal reader. The same reader is returned beside the service: the playbook pilot measures a Learning
run's return with it (`playbook_pilot_setup`). No workspace store: no service and no reader."""
from typing import Optional, Tuple

from ..ports.user_repository import UserRepository
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.file_conversion_service import FileConversionService
from ..services.learning_journal_writer import LearningJournalWriter
from ..services.learning_silence_reader import LearningSilenceReader
from ..services.project_registry_guard import ProjectRegistryGuard
from ..services.workspace_service import WorkspaceService


def build_workspace_service(*, store: Optional[WorkspaceStorePort], file_conversion: Optional[FileConversionService],
                            registry_guard: Optional[ProjectRegistryGuard], users: Optional[UserRepository]
                            ) -> Tuple[Optional[WorkspaceService], Optional[LearningSilenceReader], Optional[LearningJournalWriter]]:
    if store is None:
        return None, None, None
    journal_writer = LearningJournalWriter(store)
    silence = (LearningSilenceReader(projects=registry_guard.projects, workspace=store, users=users)
               if registry_guard is not None and users is not None else None)
    return WorkspaceService(
        store=store, file_conversion=file_conversion,
        registry_ledger=registry_guard.ledger_for if registry_guard else None,
        registry_template=registry_guard.catalogues if registry_guard else None,
        project_mode=registry_guard.mode_of if registry_guard else None,
        round_cap=silence.round_cap if silence is not None else None,
        course_pack=registry_guard.course_pack if registry_guard else None,
        learning_sessions=registry_guard.projects if registry_guard else None,
        journal_writer=journal_writer, stage_level=registry_guard.stage_level if registry_guard else None), silence, journal_writer
