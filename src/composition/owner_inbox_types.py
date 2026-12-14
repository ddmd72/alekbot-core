"""The owner inbox's type registry: THE registration point a later slice adds one entry to (VOICE_NOTES_RFC §9.2, §9.10).

A declarative tuple, not a `register_type(...)` call, for two reasons. First, the settings floor is built in
`ServiceContainer` long before a type's dependencies exist, so a type's policy must be plain data readable at that
moment; the instance is built later, from `build`. Second, the late-wiring ratchet refuses `register_*`, `attach_*` and
`set_*` calls in composition. One place holds both halves, so a type cannot have settings without an instance definition
or the reverse.

`OWNER_INBOX_TYPES` holds one entry per type: the voice note.
"""
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Optional, Tuple

from ..config.environment import EnvironmentConfig
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..domain.voice_note import VOICE_NOTE_POLICY, VOICE_NOTE_TYPE_ID
from ..ports.audio_transcription_port import AudioTranscriptionPort
from ..ports.media_storage_port import MediaStoragePort
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.sealed_note_opener_port import SealedNoteOpenerPort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..services.voice_note_item_type import VoiceLanguages
from .voice_notes_setup import build_voice_note_type

if TYPE_CHECKING:
    from ..services.workspace_service import WorkspaceService


@dataclass(frozen=True)
class InboxTypeDeps:
    """What a type's `build` may take; a later slice adds the fields its type needs. The voice note type's: the sealed
    note opener, the media store, the transcriber, the workspace store and the reader of an owner's voice languages (each
    None when absent in this process, which leaves the type out)."""
    db_client: Any
    env_config: EnvironmentConfig
    opener: Optional[SealedNoteOpenerPort] = None
    media_storage: Optional[MediaStoragePort] = None
    transcriber: Optional[AudioTranscriptionPort] = None
    workspace_store: Optional[WorkspaceStorePort] = None
    workspace_service: Optional["WorkspaceService"] = None
    voice_languages: Optional[VoiceLanguages] = None


@dataclass(frozen=True)
class InboxTypeRegistration:
    """`policy` is a domain constant of the type (its built-in settings feed the settings floor); `build` makes the type
    from `InboxTypeDeps`, or None when its dependencies are absent in this process."""
    type_id: str
    policy: InboxTypePolicy
    build: Callable[[InboxTypeDeps], Optional[InboxItemTypePort]]


def _build_voice_note(deps: InboxTypeDeps) -> Optional[InboxItemTypePort]:
    if deps.voice_languages is None:
        return None
    return build_voice_note_type(opener=deps.opener, media=deps.media_storage, transcriber=deps.transcriber,
                                 workspace=deps.workspace_store, files=deps.workspace_service,
                                 voice_languages=deps.voice_languages)


OWNER_INBOX_TYPES: Tuple[InboxTypeRegistration, ...] = (
    InboxTypeRegistration(type_id=VOICE_NOTE_TYPE_ID, policy=VOICE_NOTE_POLICY, build=_build_voice_note),
)
