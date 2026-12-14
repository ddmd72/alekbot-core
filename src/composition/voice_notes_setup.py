"""Wiring of voice notes (docs/10_rfcs/VOICE_NOTES_RFC.md §6.3, §8, §10).

Three small builders, in the order the owner inbox needs them: the opener (it must exist before the item type, and the type
before the inbox service), the item type, and, once the inbox service exists, the upload intake. The Cloud KMS key
version's resource name is the `VOICE_NOTE_KMS_KEY_VERSION` setting (a Secret Manager secret of the main service); empty,
there is no opener, no type and no intake, and the upload answers 501. `main.py` and the owner inbox setup call these, never
the constructors (`test_main_construction_allowlist.py`).
"""
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Optional, Sequence

from ..adapters.firestore_window_counter import FirestoreWindowCounter
from ..adapters.gcp_kms_note_opener_adapter import GcpKmsNoteOpener
from ..config.environment import EnvironmentConfig
from ..ports.audio_transcription_port import AudioTranscriptionPort
from ..ports.media_storage_port import MediaStoragePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.sealed_note_opener_port import SealedNoteOpenerPort
from ..services.voice_note_intake_service import VoiceNoteIntakeService
from ..services.voice_note_item_type import VoiceLanguages, VoiceNoteItemType

if TYPE_CHECKING:
    from ..services.inactive_user_check import InactiveUserCheck
    from ..services.owner_inbox_service import OwnerInboxService
    from ..services.passkey_service import PasskeyService
    from ..services.skill_service import SkillService
    from ..services.voice_note_wake import VoiceNoteWake
    from ..services.workspace_service import WorkspaceService


_VERSION_NUMBER = re.compile(r"/cryptoKeyVersions/(\d+)$")


def _key_version_number(name: Optional[str]) -> Optional[str]:
    """The trailing number of a key version resource name, or None when there is none."""
    match = _VERSION_NUMBER.search(name or "")
    return match.group(1) if match else None


@dataclass(frozen=True)
class VoiceNotes:
    """What the voice notes routes need: the upload intake and the opener (the key endpoint's source)."""
    intake: VoiceNoteIntakeService
    opener: SealedNoteOpenerPort


def build_voice_note_opener(key_version_name: Optional[str]) -> Optional[SealedNoteOpenerPort]:
    """The KMS opener over the configured key version; None without one. Calls no KMS API."""
    return GcpKmsNoteOpener(key_version_name) if key_version_name else None


def voice_languages_of(users: Any) -> VoiceLanguages:
    """The reader of an owner's spoken languages (`UserBotConfig.voice_languages`); None: let the provider detect."""
    async def read(user_id: str) -> Optional[Sequence[str]]:
        user = await users.get_user(user_id)
        return user.config.voice_languages if user is not None else None

    return read


def build_voice_note_type(*, opener: Optional[SealedNoteOpenerPort], media: Optional[MediaStoragePort],
                          transcriber: Optional[AudioTranscriptionPort], files: Optional["WorkspaceService"],
                          wake: "VoiceNoteWake", voice_languages: VoiceLanguages,
                          skills: Optional["SkillService"] = None,
                          schedules: Optional[OwnerInboxRepository] = None) -> Optional[VoiceNoteItemType]:
    """The `voice_note` type; None when the opener, the media store, the transcriber (no OpenAI key) or the workspace
    service (it writes a note's verbatim file) is absent: the type is then not registered and the upload answers 501.
    `skills` and the inbox store (`schedules`, holding the seed marker) let its prepare seed the default skill (§10.2)."""
    if opener is None or media is None or transcriber is None or files is None:
        return None
    return VoiceNoteItemType(opener=opener, media=media, transcriber=transcriber, files=files, wake=wake,
                             voice_languages=voice_languages, skills=skills, schedules=schedules)


def build_voice_notes(*, key_version_name: Optional[str] = None, opener: Optional[SealedNoteOpenerPort], media: Optional[MediaStoragePort],
                      inbox: Optional["OwnerInboxService"], passkeys: Optional["PasskeyService"],
                      inactive: "InactiveUserCheck", db_client: Any, env_config: EnvironmentConfig,
                      clock: Optional[Callable[[], datetime]] = None) -> Optional[VoiceNotes]:
    """The intake and the opener; None when the opener, the media store, the inbox service (it needs a task queue) or the
    passkey service is absent."""
    if opener is None or media is None or inbox is None or passkeys is None:
        return None
    intake = VoiceNoteIntakeService(
        passkeys=passkeys, inactive=inactive, counter=FirestoreWindowCounter(db_client, env_config), media=media,
        inbox=inbox, key_version=_key_version_number(key_version_name),
        clock=clock or (lambda: datetime.now(timezone.utc)))
    return VoiceNotes(intake=intake, opener=opener)
