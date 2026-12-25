"""The owner inbox's type registry: THE registration point a later slice adds one entry to (VOICE_NOTES_RFC §9.2, §9.9,
§9.10).

A declarative tuple, not a `register_type(...)` call, for two reasons. First, the settings floor is built in
`ServiceContainer` long before a type's dependencies exist, so a type's policy must be plain data readable at that
moment; the instance is built later, from `build`. Second, the late-wiring ratchet refuses `register_*`, `attach_*` and
`set_*` calls in composition. One place holds both halves, so a type cannot have settings without an instance definition
or the reverse.

`OWNER_INBOX_TYPES` holds one entry per type: the voice note, the money transaction and the lesson call (a tutor call
bound to a Learning project, kept a week and sent to its project only on the owner's press). A type that takes envelopes
through the owner inbox's intake door (`/inbox-mcp`) declares its `intake` spec in its entry, next to its policy: it is
then a box a connection can be bound to (`intake_specs`, `intake_boxes`). A box holds outside data: its policy must
declare `Provenance.OUTSIDE` (checked here, when the registry is read). A box read by the inbox secretary also names its
`SecretaryBox` (its prompt profile and default skill), and `envelope_box` makes its whole registration: ONE builder makes
the generic `EnvelopeBoxItemType` for every such box, built only with the media store (the envelopes' files), the
secretary service and the skill seed.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Optional, Tuple

from ..config.environment import EnvironmentConfig
from ..domain.inbox_secretary import SecretaryBox
from ..domain.coaching_types.learning.lesson_call import LESSON_CALL_POLICY, LESSON_CALL_TYPE_ID
from ..domain.money_inbox_skill_texts import default_money_inbox_skill
from ..domain.money_transaction import MONEY_TRANSACTION_INTAKE, MONEY_TRANSACTION_POLICY, MONEY_TRANSACTION_TYPE_ID
from ..domain.owner_inbox_intake import IntakeBox, InboxIntakeSpec
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..domain.voice_note import VOICE_NOTE_POLICY, VOICE_NOTE_SKILL_NAME, VOICE_NOTE_TYPE_ID
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.audio_transcription_port import AudioTranscriptionPort
from ..ports.media_storage_port import MediaStoragePort
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.sealed_note_opener_port import SealedNoteOpenerPort
from ..services.envelope_box_item_type import EnvelopeBoxItemType
from ..services.coaching_types.learning.lesson_call_item_type import CourseName, LessonCallItemType
from ..services.owner_inbox_skill_seed import OwnerInboxSkillSeed
from ..services.voice_note_item_type import VoiceLanguages
from ..services.voice_note_wake import SkillPresent, VoiceNoteWake
from .voice_notes_setup import build_voice_note_type

if TYPE_CHECKING:
    from ..services.coaching_types.learning.course_choice_service import CourseChoiceService
    from ..services.call_text_file_service import CallTextFileService
    from ..services.inbox_secretary_service import InboxSecretaryService
    from ..services.skill_service import SkillService
    from ..services.user_notification_service import UserNotificationService
    from ..services.workspace_service import WorkspaceService


@dataclass(frozen=True)
class InboxTypeDeps:
    """What a type's `build` may take; a later slice adds the fields its type needs. The voice note type's: the sealed
    note opener, the media store, the transcriber, the workspace service (the verbatim files), the reader of an owner's
    voice languages, and for its wake-up the users, the notification service, the agents' builder and the skill service
    (each None when absent in this process, which leaves the type out). The money transaction's: the media store. The
    lesson call's: the call-file service (its title and its send to the project), and for its
    course's name the course choice and the UI language."""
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
    store: Optional[OwnerInboxRepository] = None     # the inbox store: a type keeps its skill-seed marker there
    secretary: Optional["InboxSecretaryService"] = None     # the envelope boxes' hand-over
    seed: Optional[OwnerInboxSkillSeed] = None       # the one default-skill seeder every type shares (skills + store)
    call_text_files: Optional["CallTextFileService"] = None     # the lesson call's title and send
    courses: Optional["CourseChoiceService"] = None             # what its card calls its course
    language_service: Any = None                                # the owner's UI language, which the name is in


@dataclass(frozen=True)
class InboxTypeRegistration:
    """`policy` is a domain constant of the type (its built-in settings feed the settings floor); `build` makes the type
    from `InboxTypeDeps`, or None when its dependencies are absent in this process; `intake` makes the type a box of
    the intake door (None: it takes no records from outside); `secretary` makes a box read by the inbox secretary (set
    by `envelope_box`)."""
    type_id: str
    policy: InboxTypePolicy
    build: Callable[[InboxTypeDeps], Optional[InboxItemTypePort]]
    intake: Optional[InboxIntakeSpec] = None
    secretary: Optional[SecretaryBox] = None


def voice_notes_skill_present(skills: "SkillService") -> SkillPresent:
    """Whether the owner has his own `voice-notes` skill (VOICE_NOTES_RFC §10.4: it picks the wake-up's header). A
    failed read raises: the hand-over then did not start and is retried."""
    async def present(user_id: str) -> bool:
        custom, _ = await skills.list_owned(user_id)
        return any(skill.name == VOICE_NOTE_SKILL_NAME for skill in custom)

    return present


def skill_seed(skills: Optional["SkillService"], store: Optional[OwnerInboxRepository]) -> Optional[OwnerInboxSkillSeed]:
    """The types' one default-skill seeder (`InboxTypeDeps.seed`); None without the skill service or the inbox store."""
    if skills is None or store is None:
        return None
    return OwnerInboxSkillSeed(skills=skills, schedules=store, clock=lambda: datetime.now(timezone.utc))


def _build_voice_note(deps: InboxTypeDeps) -> Optional[InboxItemTypePort]:
    if (deps.voice_languages is None or deps.users is None or deps.notifications is None or deps.ensure_agents is None
            or deps.skills is None):
        return None
    wake = VoiceNoteWake(policy=VOICE_NOTE_POLICY, users=deps.users, notifications=deps.notifications,
                         ensure_agents=deps.ensure_agents, skill_present=voice_notes_skill_present(deps.skills))
    return build_voice_note_type(opener=deps.opener, media=deps.media_storage, transcriber=deps.transcriber,
                                 files=deps.workspace_service, wake=wake, voice_languages=deps.voice_languages,
                                 seed=deps.seed)


def _course_name(deps: InboxTypeDeps) -> Optional[CourseName]:
    courses, languages = deps.courses, deps.language_service
    if courses is None or languages is None:
        return None

    async def name(user_id: str, slug: str) -> Optional[str]:
        return await courses.name_of(user_id, slug, await languages.resolve_ui_language(user_id))

    return name


def _build_lesson_call(deps: InboxTypeDeps) -> Optional[InboxItemTypePort]:
    files = deps.call_text_files
    return (LessonCallItemType(files=files, again=files.send_again, course_name=_course_name(deps))
            if files is not None else None)


def envelope_box(type_id: str, policy: InboxTypePolicy, intake: InboxIntakeSpec,
                 secretary: SecretaryBox) -> InboxTypeRegistration:
    """The registration of an envelope box read by the inbox secretary: its type is the generic `EnvelopeBoxItemType`,
    built only with the media store (where its envelopes' files live) and the secretary service; None otherwise."""
    def build(deps: InboxTypeDeps) -> Optional[InboxItemTypePort]:
        if deps.media_storage is None or deps.secretary is None:
            return None
        return EnvelopeBoxItemType(type_id=type_id, policy=policy, title=intake.box.title, box=secretary,
                                   secretary=deps.secretary, seed=deps.seed)

    return InboxTypeRegistration(type_id=type_id, policy=policy, build=build, intake=intake, secretary=secretary)


OWNER_INBOX_TYPES: Tuple[InboxTypeRegistration, ...] = (
    InboxTypeRegistration(type_id=VOICE_NOTE_TYPE_ID, policy=VOICE_NOTE_POLICY, build=_build_voice_note),
    envelope_box(MONEY_TRANSACTION_TYPE_ID, MONEY_TRANSACTION_POLICY, MONEY_TRANSACTION_INTAKE,
                 SecretaryBox(profile="inbox_secretary_money_transaction", skill=default_money_inbox_skill)),
    InboxTypeRegistration(type_id=LESSON_CALL_TYPE_ID, policy=LESSON_CALL_POLICY, build=_build_lesson_call),
)


def intake_specs(registrations: Tuple[InboxTypeRegistration, ...] = OWNER_INBOX_TYPES) -> Dict[str, InboxIntakeSpec]:
    """The boxes of the intake door by type id, in registration order. Raises when a box's spec names another type or
    its policy is not `Provenance.OUTSIDE` (a box holds data from outside, never the owner's words)."""
    specs: Dict[str, InboxIntakeSpec] = {}
    for registration in registrations:
        if registration.intake is None:
            continue
        if registration.intake.box.box != registration.type_id:
            raise ValueError(f"the intake of {registration.type_id!r} names the box {registration.intake.box.box!r}")
        registration.intake.check_policy(registration.policy)
        specs[registration.type_id] = registration.intake
    return specs


def intake_boxes(registrations: Tuple[InboxTypeRegistration, ...] = OWNER_INBOX_TYPES) -> Tuple[IntakeBox, ...]:
    """What the consent page and the authorization service know of each box."""
    return tuple(spec.box for spec in intake_specs(registrations).values())
