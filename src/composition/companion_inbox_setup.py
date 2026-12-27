"""The companions and the owner inbox (COACHING_PLATFORM_RFC §5.6.2, VOICE_NOTES_RFC).

They need each other in both directions: a course's call asks the inbox how the calls of its lessons stand, and the inbox
sends a kept call through the companions' call text files. So the caller builds the inbox's one store first, which the course
chat's hooks ask too; then come the companions, then the inbox over both. Built after the agents (the voice note's wake-up builds the owner's agents before its turn)
and before the memory services, which take the inbox's click handlers.
"""
from dataclasses import dataclass
from typing import Any, Optional

from ..config.environment import EnvironmentConfig
from .agents_setup import Agents
from .boot_setup import BootChecks
from .coaching_engine_setup import CoachingEngine
from .companion_setup import Companions, build_companions
from .document_service_setup import DocumentBackends
from .file_delivery_setup import FileDelivery
from .identity_setup import DeviceAuth, Identity
from .language_setup import Languages
from .notification_setup import Notifications
from .operations_setup import Operations
from .owner_inbox_setup import OwnerInbox, build_owner_inbox
from .project_setup import ProjectBasis, Projects
from .tutor_call_setup import KeptCallsOf


@dataclass(frozen=True)
class CompanionInbox:
    companions: Companions
    owner_inbox: Optional[OwnerInbox]        # None without a task queue


def build_companion_inbox(db_client: Any, env_config: EnvironmentConfig, *, container: Any, boot: BootChecks,
                          identity: Identity, ops: Operations, documents: DocumentBackends, delivery: FileDelivery,
                          languages: Languages, notifications: Notifications, device_auth: DeviceAuth, agents: Agents,
                          projects: Projects, basis: ProjectBasis, key_version: Optional[str], kept: KeptCallsOf,
                          coaching: Optional[CoachingEngine]) -> CompanionInbox:
    """`kept`: the inbox's one store, and how the calls of a course's lessons stand (`build_kept_calls`);
    `coaching`: the engine that keeps what becomes of a sent call;
    `key_version`: the KMS key version of the voice notes; None: no voice notes."""
    companions = build_companions(
        db_client, env_config, container=container, user_repo=identity.user_repo, quota_service=container.quota_service,
        notification_service=notifications.service, languages=languages, projects=projects, basis=basis,
        task_queue=ops.task_queue, alerts=ops.alert_sink, calls=kept.of, coaching=coaching)
    owner_inbox = build_owner_inbox(
        db_client, env_config, container=container, ops=ops, owner_zones=identity.owner_zones,
        passkeys=device_auth.passkeys, inactive=identity.inactive_users, media=delivery.media_storage,
        transcriber=documents.transcriber, users=identity.user_repo, workspace_service=container.workspace_service,
        key_version=key_version, notifications=notifications, ensure_agents=agents.factory.ensure_agents_for_user,
        skills=container.skill_service, digest_key=boot.digest_key, language_service=languages.resolver,
        call_text_files=companions.call_text_files, store=kept.store, courses=companions.courses)
    return CompanionInbox(companions, owner_inbox)
