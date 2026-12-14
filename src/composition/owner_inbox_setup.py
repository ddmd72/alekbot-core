"""The owner inbox (VOICE_NOTES_RFC): its store and the service the four `/worker` runners (`owner_inbox_prepare`,
`owner_inbox_process`, `owner_inbox_execute`, `owner_inbox_tick`, registered by `build_worker_tasks`) call.

Built after the notifications and before the memory services, over the one owner-zone resolver of `Identity` and the
container's configuration service (which implements `InboxSettingsPort`). The types come from the declarative registry
`OWNER_INBOX_TYPES` (empty until a type's slice adds its entry); a type whose `build` answers None is left out. Without a
task queue there is no inbox (None): the service enqueues its own steps, so the four task types answer as unavailable,
as the memory inbox's do.
"""
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping, Optional

from ..config.environment import EnvironmentConfig
from ..adapters.firestore_owner_inbox_repository import FirestoreOwnerInboxRepository
from ..domain.owner_inbox import InboxRunResult
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.owner_inbox_settings_port import InboxSettingsPort
from ..services.owner_inbox_service import OwnerInboxService
from ..services.owner_timezone_resolver import OwnerTimezoneResolver
from .operations_setup import Operations
from ..domain.voice_note import VOICE_NOTE_TYPE_ID
from .owner_inbox_types import OWNER_INBOX_TYPES, InboxTypeDeps
from .voice_notes_setup import VoiceNotes, build_voice_note_opener, build_voice_notes, voice_languages_of


@dataclass(frozen=True)
class OwnerInbox:
    """`types` in registration order. `deliver_run` is what the `owner_inbox_process` runner awaits with a run that
    proposed or failed items (the chat surface fills it in a later slice; None: nothing is delivered)."""

    service: OwnerInboxService
    store: OwnerInboxRepository
    types: Mapping[str, InboxItemTypePort]
    settings: InboxSettingsPort
    owner_zones: OwnerTimezoneResolver
    deliver_run: Optional[Callable[[InboxRunResult], Awaitable[None]]] = None
    voice_notes: Optional[VoiceNotes] = None     # the voice notes upload and key routes; None without a KMS key version or a transcriber


def build_owner_inbox(db_client: Any, env_config: EnvironmentConfig, *, container: Any, ops: Operations,
                      owner_zones: OwnerTimezoneResolver, passkeys: Any = None, inactive: Any = None, media: Any = None,
                      transcriber: Any = None, users: Any = None, workspace_store: Any = None,
                      key_version: Optional[str] = None) -> Optional[OwnerInbox]:
    """The inbox over the main Firestore client; None without a task queue. The voice note's dependencies (`passkeys`,
    `inactive`, `media`, `transcriber`, `users`, `workspace_store`, the KMS `key_version`) are built here with the types: its opener must exist
    before the type, and its upload intake after the service."""
    if ops.task_queue is None:
        return None
    store = FirestoreOwnerInboxRepository(db_client, env_config)
    opener = build_voice_note_opener(key_version)
    deps = InboxTypeDeps(db_client=db_client, env_config=env_config, opener=opener, media_storage=media,
                         transcriber=transcriber, workspace_store=workspace_store,
                         voice_languages=voice_languages_of(users))
    types = {r.type_id: built for r in OWNER_INBOX_TYPES if (built := r.build(deps)) is not None}
    settings = container.config_service
    service = OwnerInboxService(store=store, types=types, task_queue=ops.task_queue, settings=settings,
                                owner_zones=owner_zones)
    voice_notes = build_voice_notes(opener=opener, media=media, inbox=service if VOICE_NOTE_TYPE_ID in types else None, key_version_name=key_version,
                                    passkeys=passkeys, inactive=inactive, db_client=db_client, env_config=env_config)
    return OwnerInbox(service=service, store=store, types=types, settings=settings, owner_zones=owner_zones,
                      voice_notes=voice_notes)
