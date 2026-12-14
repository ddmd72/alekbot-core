"""The owner inbox's type registry: THE registration point a later slice adds one entry to (VOICE_NOTES_RFC §9.2, §9.9,
§9.10).

A declarative tuple, not a `register_type(...)` call, for two reasons. First, the settings floor is built in
`ServiceContainer` long before a type's dependencies exist, so a type's policy must be plain data readable at that
moment; the instance is built later, from `build`. Second, the late-wiring ratchet refuses `register_*`, `attach_*` and
`set_*` calls in composition. One place holds both halves, so a type cannot have settings without an instance definition
or the reverse.

`OWNER_INBOX_TYPES` holds one entry per type: the voice note.
"""
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Optional, Tuple

from ..config.environment import EnvironmentConfig
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..domain.voice_note import VOICE_NOTE_POLICY, VOICE_NOTE_SKILL_NAME, VOICE_NOTE_TYPE_ID
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.audio_transcription_port import AudioTranscriptionPort
from ..ports.media_storage_port import MediaStoragePort
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.sealed_note_opener_port import SealedNoteOpenerPort
from ..services.voice_note_item_type import VoiceLanguages
from ..services.voice_note_wake import SkillPresent, VoiceNoteWake
from .voice_notes_setup import build_voice_note_type

if TYPE_CHECKING:
    from ..services.skill_service import SkillService
    from ..services.user_notification_service import UserNotificationService
    from ..services.workspace_service import WorkspaceService


@dataclass(frozen=True)
class InboxTypeDeps:
    """What a type's `build` may take; a later slice adds the fields its type needs. The voice note type's: the sealed
    note opener, the media store, the transcriber, the workspace service (the verbatim files), the reader of an owner's
    voice languages, and for its wake-up the users, the notification service, the agents' builder and the skill service
    (each None when absent in this process, which leaves the type out)."""
    db_client: Any
    env_config: EnvironmentConfig
    opener: Optional[SealedNoteOpenerPort] = None
    media_storage: Optional[MediaStoragePort] = None
    transcriber: Optional[AudioTranscriptionPort] = None
    workspace_service: Optional["WorkspaceService"] = None
    voice_languages: Optional[VoiceLanguages] = None
    users: Any = None
    notifications: Optional["UserNotificationService"] = None
    ensure_agents: Optional[Callable[[str], Awaitable[Any]]] = None
    skills: Optional["SkillService"] = None
    store: Optional[OwnerInboxRepository] = None     # the inbox store: the voice type keeps its skill-seed marker there


@dataclass(frozen=True)
class InboxTypeRegistration:
    """`policy` is a domain constant of the type (its built-in settings feed the settings floor); `build` makes the type
    from `InboxTypeDeps`, or None when its dependencies are absent in this process."""
    type_id: str
    policy: InboxTypePolicy
    build: Callable[[InboxTypeDeps], Optional[InboxItemTypePort]]


def voice_notes_skill_present(skills: "SkillService") -> SkillPresent:
    """Whether the owner has his own `voice-notes` skill (VOICE_NOTES_RFC §10.4: it picks the wake-up's header). A
    failed read raises: the hand-over then did not start and is retried."""
    async def present(user_id: str) -> bool:
        custom, _ = await skills.list_owned(user_id)
        return any(skill.name == VOICE_NOTE_SKILL_NAME for skill in custom)

    return present


def _build_voice_note(deps: InboxTypeDeps) -> Optional[InboxItemTypePort]:
    if (deps.voice_languages is None or deps.users is None or deps.notifications is None or deps.ensure_agents is None
            or deps.skills is None):
        return None
    wake = VoiceNoteWake(policy=VOICE_NOTE_POLICY, users=deps.users, notifications=deps.notifications,
                         ensure_agents=deps.ensure_agents, skill_present=voice_notes_skill_present(deps.skills))
    return build_voice_note_type(opener=deps.opener, media=deps.media_storage, transcriber=deps.transcriber,
                                 files=deps.workspace_service, wake=wake, voice_languages=deps.voice_languages,
                                 skills=deps.skills, schedules=deps.store)


OWNER_INBOX_TYPES: Tuple[InboxTypeRegistration, ...] = (
    InboxTypeRegistration(type_id=VOICE_NOTE_TYPE_ID, policy=VOICE_NOTE_POLICY, build=_build_voice_note),
)
