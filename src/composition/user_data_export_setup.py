"""Wiring of the GDPR data export and its index restore (docs/05_building_blocks/user_cabinet/README.md "Data export",
"Import").

The export: the service over the graph's user and account stores, the drive connections, the credential store (read
for the connected addresses only), the agent workspace, the uploaded-files listing and the projects' stores (the coaching
programmes through `coaching_setup.coaching_export`); an absent store (no workspace
bucket, no drive) is listed in the manifest, never silently skipped.

The import: the service over the graph's user store (the lock check), the mail index's own repository (the deletion
window, the cursors) with its create-only restore store, the credential store (which Gmail is connected now) and the
drive connections and drive index (transcripts; without a drive that part answers `no_connection`), and for the memory
parts the `MemoryRestoreService` over the fact repository, the embedding service, the biographical cache refresher, the
quota service, the confirmed people list and the profile answers."""
from typing import Any, Optional

from ..adapters.firestore_mail_index_restore import FirestoreMailIndexRestore
from ..adapters.firestore_user_data_export_source import FirestoreUserDataExportSource
from ..config.environment import EnvironmentConfig
from ..ports.account_repository import AccountRepository
from ..ports.project_inbox_port import ProjectInboxPort
from ..ports.project_awaiting_answers_port import ProjectAwaitingAnswersPort
from ..ports.project_store_port import ProjectStorePort
from ..ports.user_file_listing_port import UserFileListingPort
from ..ports.user_repository import UserRepository
from ..services.user_data_export_service import CoachingSource, UserDataExportService
from ..services.memory_restore_service import MemoryRestoreService
from ..services.user_data_import_service import UserDataImportService
from .service_container import ServiceContainer


def build_user_data_export(db_client: Any, env_config: EnvironmentConfig, *, container: ServiceContainer,
                           user_repo: UserRepository, account_repo: AccountRepository,
                           projects: Optional[ProjectStorePort] = None,
                           inbox: Optional[ProjectInboxPort] = None,
                           awaiting_answers: Optional[ProjectAwaitingAnswersPort] = None,
                           coaching: Optional[CoachingSource] = None) -> UserDataExportService:
    uploads = container.file_storage if isinstance(container.file_storage, UserFileListingPort) else None
    return UserDataExportService(
        source=FirestoreUserDataExportSource(db_client, env_config), users=user_repo, accounts=account_repo,
        drive_connections=container.drive_connection_repo, credentials=container.oauth_credentials,
        workspace=container.workspace_store, uploads=uploads, projects=projects,
        inbox=inbox, awaiting_answers=awaiting_answers, coaching=coaching)


def build_user_data_import(db_client: Any, env_config: EnvironmentConfig, *, container: ServiceContainer,
                           user_repo: UserRepository) -> UserDataImportService:
    return UserDataImportService(
        users=user_repo, mail_restore=FirestoreMailIndexRestore(db_client, env_config),
        email_index=container.indexed_email_repo, credentials=container.oauth_credentials,
        drive_connections=container.drive_connection_repo, drive_index=container.drive_index_repo,
        memory=MemoryRestoreService(
            facts=container.repository, embeddings=container.embedding_service,
            bio_cache=container.biographical_context_service, quota=container.quota_service,
            confirmed_people=container.confirmed_people, profile_answers=container.profile_answers))
