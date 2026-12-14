"""The owner inbox (VOICE_NOTES_RFC): its store and the service the four `/worker` runners (`owner_inbox_prepare`,
`owner_inbox_process`, `owner_inbox_execute`, `owner_inbox_tick`, registered by `build_worker_tasks`) call.

Built after the notifications and before the memory services, over the one owner-zone resolver of `Identity` and the
container's configuration service (which implements `InboxSettingsPort`). The types come from the declarative registry
`OWNER_INBOX_TYPES`; a type whose `build` answers None is left out. Without a
task queue there is no inbox (None): the service enqueues its own steps, so the four task types answer as unavailable,
as the memory inbox's do.

The chat surface (VOICE_NOTES_RFC §9.6, §9.7) is built here too: the delivery ledger, the digest service (its `deliver_run`
is the bundle's `deliver_run`, which the process runner awaits), the decisions seam every surface decides through, the
`$inbox` / reply service, the two click handlers and the Cabinet tab's service. The voice-note type's schedule row of
Cabinet Settings (`InboxScheduleSettingsService`) is built here too, over the users and the configuration service.
Every registered type is wrapped so its final hook also starts the purge clock of the digests that showed the item.
"""
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping, Optional, Tuple

from ..config.environment import EnvironmentConfig
from ..adapters.firestore_owner_inbox_repository import FirestoreOwnerInboxRepository
from ..adapters.firestore_owner_inbox_delivery_ledger import FirestoreInboxDeliveryLedger
from ..domain.owner_inbox import InboxRunResult
from ..ports.choice_handler_port import ChoiceHandlerPort
from ..ports.owner_inbox_delivery_ledger import InboxDeliveryLedger
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.owner_inbox_settings_port import InboxSettingsPort
from ..services.inbox_schedule_settings_service import InboxScheduleSettingsService
from ..services.owner_inbox_cabinet import OwnerInboxCabinet
from ..services.owner_inbox_chat import OwnerInboxChat
from ..services.owner_inbox_choice import OwnerInboxChoice
from ..services.owner_inbox_decisions import OwnerInboxDecisions
from ..services.owner_inbox_digest_service import OwnerInboxDigestService
from ..services.owner_inbox_pick_choice import OwnerInboxPickChoice
from ..services.owner_inbox_purging_type import PurgingInboxType
from ..services.owner_inbox_service import OwnerInboxService
from ..services.owner_inbox_showing_purge import OwnerInboxShowingPurge
from ..services.owner_timezone_resolver import OwnerTimezoneResolver
from .operations_setup import Operations
from ..domain.voice_note import VOICE_NOTE_POLICY, VOICE_NOTE_TYPE_ID
from .owner_inbox_types import OWNER_INBOX_TYPES, InboxTypeDeps
from .voice_notes_setup import VoiceNotes, build_voice_note_opener, build_voice_notes, voice_languages_of


@dataclass(frozen=True)
class OwnerInbox:
    """`types` in registration order (each wrapped by `PurgingInboxType`). `deliver_run` is what the `owner_inbox_process`
    runner awaits with a run that proposed or failed items: the digest service's. `decisions` is the one seam a surface
    decides through, so every message that showed the item is redrawn."""

    service: OwnerInboxService
    store: OwnerInboxRepository
    types: Mapping[str, InboxItemTypePort]
    settings: InboxSettingsPort
    owner_zones: OwnerTimezoneResolver
    deliver_run: Optional[Callable[[InboxRunResult], Awaitable[None]]] = None
    ledger: Optional[InboxDeliveryLedger] = None
    digests: Optional[OwnerInboxDigestService] = None
    decisions: Optional[OwnerInboxDecisions] = None      # the seam every surface (chat, Cabinet) decides through
    chat: Optional[OwnerInboxChat] = None
    choices: Tuple[ChoiceHandlerPort, ...] = ()          # the click handlers: `owner_inbox` and `owner_inbox_pick`
    cabinet: Optional[OwnerInboxCabinet] = None          # the Cabinet Inbox tab's lists, decisions (through `decisions`), process now
    voice_notes: Optional[VoiceNotes] = None     # the voice notes upload and key routes; None without a KMS key version or a transcriber
    # the "Voice notes" row of Cabinet Settings (the voice-note type's schedule at the user's level); None without `users`
    voice_note_settings: Optional[InboxScheduleSettingsService] = None


def build_owner_inbox(db_client: Any, env_config: EnvironmentConfig, *, container: Any, ops: Operations,
                      owner_zones: OwnerTimezoneResolver, passkeys: Any = None, inactive: Any = None, media: Any = None,
                      transcriber: Any = None, users: Any = None, workspace_store: Any = None,
                      workspace_service: Any = None,
                      key_version: Optional[str] = None, notifications: Optional[Any] = None,
                      cabinet_url: str = "") -> Optional[OwnerInbox]:
    """The inbox over the main Firestore client; None without a task queue. The voice note's dependencies (`passkeys`,
    `inactive`, `media`, `transcriber`, `users`, `workspace_store`, the KMS `key_version`) are built here with the types: its
    opener must exist before the type, and its upload intake after the service. `notifications` is the built notifications
    (its `service` posts the digest, its `interactive` posts the picker); `cabinet_url` the Cabinet tab the digest links.
    Without `notifications` there is no chat surface: the bundle has no digest, chat or click handlers, and the process
    runner delivers nothing."""
    if ops.task_queue is None:
        return None
    store = FirestoreOwnerInboxRepository(db_client, env_config)
    opener = build_voice_note_opener(key_version)
    deps = InboxTypeDeps(db_client=db_client, env_config=env_config, opener=opener, media_storage=media,
                         transcriber=transcriber, workspace_store=workspace_store,
                         workspace_service=workspace_service,
                         voice_languages=voice_languages_of(users))
    registered = {r.type_id: built for r in OWNER_INBOX_TYPES if (built := r.build(deps)) is not None}
    settings = container.config_service
    voice_note_settings = None if users is None else InboxScheduleSettingsService(
        users=users, configuration=settings, type_id=VOICE_NOTE_TYPE_ID, policy=VOICE_NOTE_POLICY)
    if notifications is None:
        types: Mapping[str, InboxItemTypePort] = registered
        service = OwnerInboxService(store=store, types=types, task_queue=ops.task_queue, settings=settings,
                                    owner_zones=owner_zones)
        voice_notes = build_voice_notes(opener=opener, media=media, inbox=service if VOICE_NOTE_TYPE_ID in types else None,
                                        key_version_name=key_version, passkeys=passkeys, inactive=inactive,
                                        db_client=db_client, env_config=env_config)
        return OwnerInbox(service=service, store=store, types=types, settings=settings, owner_zones=owner_zones,
                          voice_notes=voice_notes, voice_note_settings=voice_note_settings)
    ledger = FirestoreInboxDeliveryLedger(db_client, env_config)
    purge = OwnerInboxShowingPurge(store, ledger)
    types = {type_id: PurgingInboxType(built, purge.item_final) for type_id, built in registered.items()}
    service = OwnerInboxService(store=store, types=types, task_queue=ops.task_queue, settings=settings,
                                owner_zones=owner_zones)
    digests = OwnerInboxDigestService(store, types, ledger, settings, owner_zones, notifications.service, cabinet_url,
                                      purge)
    decisions = OwnerInboxDecisions(service, digests)
    chat = OwnerInboxChat(service, store, types, ledger, decisions, digests, notifications.interactive, owner_zones)
    choices: Tuple[ChoiceHandlerPort, ...] = (OwnerInboxChoice(decisions), OwnerInboxPickChoice(chat, ledger, digests))
    voice_notes = build_voice_notes(opener=opener, media=media, inbox=service if VOICE_NOTE_TYPE_ID in types else None,
                                    key_version_name=key_version, passkeys=passkeys, inactive=inactive,
                                    db_client=db_client, env_config=env_config)
    return OwnerInbox(service=service, store=store, types=types, settings=settings, owner_zones=owner_zones,
                      deliver_run=digests.deliver_run, ledger=ledger, digests=digests, decisions=decisions, chat=chat,
                      choices=choices, cabinet=OwnerInboxCabinet(store, types, decisions, service),
                      voice_notes=voice_notes, voice_note_settings=voice_note_settings)
