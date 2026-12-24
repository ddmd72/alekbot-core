"""Composition helper: what a voice call's end report reaches, built over `main()`'s one voice tickets store.

- `summary_consumer`: the companion call's end-of-call note (`voice_call_summary`; a kept note's facts reach memory only
  through the owner's memory inbox, decisions/lelik_call_summary_keep.md).
- `tutor_handoff`: a tutor call's way to its Learning project (`tutor_call_setup.build_tutor_call_handoff`,
  decisions/lesson_calls_in_owner_inbox.md): the end report keeps a bound call in the owner inbox, or sends it when
  Lelik was asked to; the call page's button and the Cabinet send the kept one. One instance, shared by the control
  plane and the web call blueprints.
- `tutor_pace`: the speed of Lelik's voice the owner last asked for in an ordinary tutor call
  (decisions/lelik_voice_modes.md § The speed of his voice): the end report writes it, the web call's setup starts the
  next such call at it.

The two builders are called through their modules, so a test that records a builder's arguments patches the module it
lives in.
"""
from dataclasses import dataclass
from typing import Optional

from ..ports.companion_extractor_port import CompanionExtractorPort
from ..ports.ephemeral_store import EphemeralStore
from ..ports.user_repository import UserRepository
from ..services.memory_inbox_service import MemoryInboxService
from ..services.owner_inbox_service import OwnerInboxService
from ..services.coaching_types.learning.tutor_call_handoff_service import TutorCallHandoff
from ..services.tutor_pace_service import TutorPaceService
from ..services.user_notification_service import UserNotificationService
from . import tutor_call_setup, voice_call_summary


@dataclass(frozen=True)
class VoiceCallEnd:
    summary_consumer: voice_call_summary.VoiceSummaryConsumer
    tutor_handoff: TutorCallHandoff
    tutor_pace: TutorPaceService


def build_voice_call_end(*, store: EphemeralStore, digest_key: bytes, extractor: CompanionExtractorPort,
                         user_repo: UserRepository, notification_service: UserNotificationService,
                         memory_inbox: Optional[MemoryInboxService],
                         owner_inbox: Optional[OwnerInboxService]) -> VoiceCallEnd:
    """All three over the voice tickets `store`. `memory_inbox` / `owner_inbox` are None without a task queue (no
    note's facts offered / no lesson call kept)."""
    return VoiceCallEnd(
        summary_consumer=voice_call_summary.build_voice_summary_consumer(
            extractor=extractor, user_repo=user_repo, ephemeral_store=store, digest_key=digest_key,
            notification_service=notification_service, memory_inbox=memory_inbox),
        tutor_handoff=tutor_call_setup.build_tutor_call_handoff(
            store=store, digest_key=digest_key, inbox=owner_inbox),
        tutor_pace=TutorPaceService(user_repo))
