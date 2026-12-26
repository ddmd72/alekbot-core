"""The owner inbox (VOICE_NOTES_RFC): its store and the service the three `/worker` runners (`owner_inbox_prepare`,
`owner_inbox_process`, `owner_inbox_tick`, registered by `build_worker_tasks`) call.

Built after the agents (the voice-note type's wake-up builds the owner's agents before its turn) and before the memory
services, over the one owner-zone resolver of `Identity` and the container's configuration service (which implements
`InboxSettingsPort`). The types come from the declarative registry `OWNER_INBOX_TYPES`; a type whose `build` answers
None is left out. Without a task queue there is no inbox (None): the service enqueues its own steps, so the three task
types answer as unavailable, as the memory inbox's do.

The chat surface (VOICE_NOTES_RFC §9.7) is built here too: the delivery ledger of the `$inbox` pickers, the `$inbox` /
reply service and the picker's click handler; and the Cabinet tab's service (§9.8: the note list, Process now, Retry).
The boxes' schedule rows of Cabinet Settings (`InboxScheduleSettingsService`, one row per built type that has a schedule:
a press-only type, the lesson call, has none and no row) are built here too, over the users, the configuration service
and the built types' policies; so are the intake's keys (`InboxKeyService`, the Cabinet mints them and `/inbox-mcp`
resolves them), over the verify-only `digest_key`, for the built boxes whose intake spec admits keys. The envelope
boxes' hand-over, the inbox secretary (`InboxSecretaryService` over `InboxSecretaryRunner`), is built here too, over the
container's context builder, prompt assembly, file opener, quota and prompt-content store and the languages' resolver;
without the workspace, the file opener or the language service there is none, and no envelope box is built.
"""
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Awaitable, Callable, Mapping, Optional, Tuple

from ..config.environment import EnvironmentConfig
from ..adapters.firestore_owner_inbox_repository import FirestoreOwnerInboxRepository
from ..adapters.firestore_owner_inbox_delivery_ledger import FirestoreInboxDeliveryLedger
from ..adapters.firestore_inbox_key_store import FirestoreInboxKeyStore
from ..ports.choice_handler_port import ChoiceHandlerPort
from ..ports.media_storage_port import MediaStoragePort
from ..ports.owner_inbox_delivery_ledger import InboxDeliveryLedger
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.owner_inbox_settings_port import InboxSettingsPort
from ..infrastructure.agent_config import INBOX_SECRETARY
from ..services.coaching_types.learning.course_choice_service import CourseChoiceService
from ..services.inbox_key_service import InboxKeyService
from ..services.inbox_secretary_service import InboxSecretaryService
from ..services.inbox_schedule_settings_service import InboxScheduleSettingsService
from ..services.owner_inbox_cabinet import OwnerInboxCabinet
from ..services.owner_inbox_chat import OwnerInboxChat
from ..services.owner_inbox_pick_choice import OwnerInboxPickChoice
from ..services.owner_inbox_service import OwnerInboxService
from ..services.owner_timezone_resolver import OwnerTimezoneResolver
from ..services.prompt_builder import PromptBuilder
from .inbox_secretary_runner import InboxSecretaryRunner
from .operations_setup import Operations
from ..domain.voice_note import VOICE_NOTE_TYPE_ID
from .owner_inbox_types import OWNER_INBOX_TYPES, InboxTypeDeps, intake_specs, skill_seed
from .voice_notes_setup import VoiceNotes, build_voice_note_opener, build_voice_notes, voice_languages_of


@dataclass(frozen=True)
class OwnerInbox:
    """`types` in registration order. `chat` serves `$inbox`; `choices` is the picker's click handler."""

    service: OwnerInboxService
    store: OwnerInboxRepository
    types: Mapping[str, InboxItemTypePort]
    settings: InboxSettingsPort
    owner_zones: OwnerTimezoneResolver
    cabinet: OwnerInboxCabinet                           # the Cabinet Inbox tab: the note list, Process now, Retry
    ledger: Optional[InboxDeliveryLedger] = None
    chat: Optional[OwnerInboxChat] = None
    choices: Tuple[ChoiceHandlerPort, ...] = ()          # the click handler: `owner_inbox_pick`
    voice_notes: Optional[VoiceNotes] = None     # the voice notes upload and key routes; None without a KMS key version or a transcriber
    # the rows of Cabinet Settings → Inbox (each built box's schedule at the user's level); None without `users`
    schedules: Optional[InboxScheduleSettingsService] = None
    # where the types keep their files (the voice notes' sealed blobs, the intake's attachments); None without a bucket
    media: Optional[MediaStoragePort] = None
    # the intake's keys (minted in the Cabinet, resolved by `/inbox-mcp`); None without a digest key
    keys: Optional[InboxKeyService] = None


def build_owner_inbox(db_client: Any, env_config: EnvironmentConfig, *, container: Any, ops: Operations,
                      owner_zones: OwnerTimezoneResolver, passkeys: Any = None, inactive: Any = None, media: Any = None,
                      transcriber: Any = None, users: Any = None, workspace_service: Any = None,
                      key_version: Optional[str] = None, notifications: Optional[Any] = None,
                      ensure_agents: Optional[Callable[[str], Awaitable[Any]]] = None,
                      skills: Any = None, digest_key: Optional[bytes] = None,
                      language_service: Any = None, call_text_files: Any = None,
                      store: Optional[OwnerInboxRepository] = None,
                      courses: Optional[CourseChoiceService] = None) -> Optional[OwnerInbox]:
    """The inbox over the main Firestore client; None without a task queue. The voice note's dependencies (`passkeys`,
    `inactive`, `media`, `transcriber`, `users`, `workspace_service`, the KMS `key_version`, and for its wake-up
    `notifications`, `ensure_agents` and `skills`) and the envelope boxes' secretary (`workspace_service`, the
    container's file opener, `language_service`) are built here with the types: its opener must exist before the type,
    and its upload intake after the service. The lesson call is built with `call_text_files`, and its
    card names its course with `courses` and `language_service`. `inactive` is also the
    service's account-lock check of a single send. `notifications` is the built notifications (its `service` starts the
    wake-up turn and reads the owner's UI strings, its `interactive` posts the picker). Without `notifications` there is
    no chat surface: the bundle has no chat or click handler (and the voice note has no wake-up, so no type). Without
    `digest_key` there are no inbox keys. `store` is the inbox's one store when the caller has built it already, as
    `build_application_graph` has, since a course's calls and its chat read it too."""
    if ops.task_queue is None:
        return None
    store = store or FirestoreOwnerInboxRepository(db_client, env_config)
    opener = build_voice_note_opener(key_version)
    deps = InboxTypeDeps(db_client=db_client, env_config=env_config, opener=opener, media_storage=media,
                         transcriber=transcriber, workspace_service=workspace_service,
                         voice_languages=voice_languages_of(users), users=users,
                         notifications=notifications.service if notifications is not None else None,
                         ensure_agents=ensure_agents, skills=skills, store=store, seed=skill_seed(skills, store),
                         secretary=_build_secretary(container, store, workspace_service, users, language_service),
                         call_text_files=call_text_files, courses=courses, language_service=language_service)
    types: Mapping[str, InboxItemTypePort] = {
        r.type_id: built for r in OWNER_INBOX_TYPES if (built := r.build(deps)) is not None}
    settings = container.config_service
    schedules = None if users is None else InboxScheduleSettingsService(
        users=users, configuration=settings, policies={type_id: built.policy for type_id, built in types.items()
                                                       if not built.policy.invariants.press_only})
    service = OwnerInboxService(store=store, types=types, task_queue=ops.task_queue, settings=settings,
                                owner_zones=owner_zones, inactive_users=inactive)
    key_store = None if digest_key is None else FirestoreInboxKeyStore(db_client, env_config)
    cabinet = OwnerInboxCabinet(store, types, service, settings, keys=key_store)
    voice_notes = build_voice_notes(opener=opener, media=media, inbox=service if VOICE_NOTE_TYPE_ID in types else None,
                                    key_version_name=key_version, passkeys=passkeys, inactive=inactive,
                                    db_client=db_client, env_config=env_config)
    keys = None if key_store is None or digest_key is None else InboxKeyService(
        key_store, digest_key,
        [box for box, spec in intake_specs().items() if box in types and spec.bearer_keys])
    if notifications is None:
        return OwnerInbox(service=service, store=store, types=types, settings=settings, owner_zones=owner_zones,
                          cabinet=cabinet, voice_notes=voice_notes, schedules=schedules, media=media,
                          keys=keys)
    ledger = FirestoreInboxDeliveryLedger(db_client, env_config)
    chat = OwnerInboxChat(service, store, types, ledger, notifications.service, notifications.interactive, owner_zones)
    choices: Tuple[ChoiceHandlerPort, ...] = (OwnerInboxPickChoice(chat, ledger),)
    return OwnerInbox(service=service, store=store, types=types, settings=settings, owner_zones=owner_zones,
                      cabinet=cabinet, ledger=ledger, chat=chat, choices=choices, voice_notes=voice_notes,
                      schedules=schedules, media=media, keys=keys)


def _build_secretary(container: Any, store: OwnerInboxRepository, workspace_service: Any, users: Any,
                     language_service: Any) -> Optional[InboxSecretaryService]:
    """The inbox secretary over the container's model wiring; None when the workspace (the batches), the file opener
    (the originals), the users or the language service is absent."""
    files = getattr(container, "file_conversion_service", None)
    if workspace_service is None or files is None or users is None or language_service is None:
        return None
    # repo=None is safe: the secretary's prompt is built with include_biographical=False, the only path that reads it.
    reader = InboxSecretaryRunner(
        container.context_builder, users, PromptBuilder(repo=None, assembly_service=container.assembly_service),
        language_service, quota_service=container.quota_service,
        prompt_content_store=container.prompt_content_store,
        effective_config=container.config_service.effective_for)
    # A letter's budget is its model call; `inbox_secretary.may_start_letter` adds the margin.
    return InboxSecretaryService(store=store, files=files, workspace=workspace_service, reader=reader,
                                 call_timeout=timedelta(seconds=INBOX_SECRETARY.call_timeout_s))
