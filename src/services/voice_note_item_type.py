"""VoiceNoteItemType — the `voice_note` owner inbox type (docs/10_rfcs/VOICE_NOTES_RFC.md §10).

What it makes of an uploaded note, step by step. `prepare`: the sealed blob is fetched from the media bucket, opened
(KMS, then AES-GCM per chunk), written as a temporary mono WAV at the note's own sample rate (its header's: 16 or 24
kHz) and transcribed in the owner's voice languages; the file is removed whatever happens. The transcript is then kept
verbatim in the note's own workspace file (`keep_file`, `WorkspaceService.write_background`: created, never overwritten;
a retried prepare finds its own file), under the code-owned `references/voice-notes/`. An empty recording or a blank
transcript ends the item `discarded` by the type's own rule, with no file. A note that cannot open, or a transient KMS
or transcriber error, RAISES: the inbox counts an attempt and ends the item `failed` after the limit, which the owner
sees in the Cabinet; it is never turned into a silent discard.

`hand`: the run's new notes, oldest first by recording time, go to the bot as their file paths in ONE wake-up turn of
the owner's main chat (`VoiceNoteWake`, §10.4); a note prepared before its file existed (phase 1) gets its file first.
The turn started: every note is handed, its reference the wake-up's fire key; it never started: nothing is handed. The
transcript never enters a chat message (§10.6): the bot reads it from the file. `render`: the Cabinet's lines, the
note's local recording time, its length, a mark when it was cut short, the transcript and its file, literally.
`on_final`: the sealed blob is deleted (a handed note's server audio goes at the hand-over, §6.3).

The skill seed (§10.2 step 3): after the note's file is kept, a user whose schedule state has no `skill_seeded_at` gets
the default `voice-notes` skill (`SkillService.seed`: only when he has none of that name), and the marker is set by a
precondition write, so a skill the owner later deleted is not restored and concurrent first prepares write it once. A
refusal (cap, security check) is marked with its reason and never blocks the note; a backend failure is logged, leaves
the marker unset and the note prepared: the next note retries.
"""
import asyncio
import os
import tempfile
import wave
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, List, Mapping, Optional, Sequence, Union

from ..domain.owner_inbox import HandOutcome, InboxRunContext, OwnerInboxItem, PrepareDiscard
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..domain.voice_note import (VOICE_NOTE_ORIGIN, VOICE_NOTE_POLICY, VOICE_NOTE_TYPE_ID, voice_note_file_text,
                                 voice_note_path)
from ..domain.voice_note_envelope import CHANNELS, SAMPLE_BYTES
from ..domain.skill import SkillSeedOutcome
from ..domain.voice_note_skill_texts import default_voice_note_skill
from ..domain.workspace import BackgroundWrite
from ..ports.audio_transcription_port import AudioTranscriptionPort
from ..ports.media_storage_port import MediaStoragePort
from ..ports.owner_inbox_repository import OwnerInboxRepository
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.sealed_note_opener_port import SealedNoteOpenerPort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .skill_service import SkillService
    from .voice_note_wake import VoiceNoteWake
    from .workspace_service import WorkspaceService

_EMPTY = "empty_transcript"

VoiceLanguages = Callable[[str], Awaitable[Optional[Sequence[str]]]]


def _local_of(payload: Mapping[str, Any]) -> datetime:
    """The recording time on the phone's clock (naive): UTC plus the offset the phone sent."""
    recorded = datetime.fromisoformat(str(payload["recorded_at"]))
    shifted = recorded.astimezone(timezone.utc) + timedelta(minutes=int(payload.get("utc_offset_min", 0)))
    return shifted.replace(tzinfo=None)


def _local(item: OwnerInboxItem) -> datetime:
    return _local_of(item.payload)


def _write_wav(path: str, pcm: bytes, sample_rate: int) -> None:
    with wave.open(path, "wb") as out:
        out.setnchannels(CHANNELS)
        out.setsampwidth(SAMPLE_BYTES)
        out.setframerate(sample_rate)
        out.writeframes(pcm)


class VoiceNoteItemType(InboxItemTypePort):
    """The `voice_note` type, registered in composition by its `type_id`."""

    def __init__(self, *, opener: SealedNoteOpenerPort, media: MediaStoragePort, transcriber: AudioTranscriptionPort,
                 files: "WorkspaceService", wake: "VoiceNoteWake", voice_languages: VoiceLanguages,
                 skills: Optional["SkillService"] = None, schedules: Optional[OwnerInboxRepository] = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._opener = opener
        self._media = media
        self._transcriber = transcriber
        self._files = files
        self._wake = wake
        self._languages = voice_languages
        self._skills = skills            # both None: no seed (the type then runs without the default skill)
        self._schedules = schedules
        self._clock = clock

    @property
    def type_id(self) -> str:
        return VOICE_NOTE_TYPE_ID

    @property
    def policy(self) -> InboxTypePolicy:
        return VOICE_NOTE_POLICY

    # ------------------------------------------------------------------ prepare

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], PrepareDiscard]:
        blob = await self._media.fetch(str(item.payload["blob_key"]))
        opened = await self._opener.open(blob)
        if not opened.pcm:
            return self._discard(item)
        rate = opened.header.sample_rate
        languages = await self._languages(item.user_id)
        transcript = (await self._transcribe(opened.pcm, rate, languages)).strip()
        if not transcript:
            return self._discard(item)
        duration_s = round(len(opened.pcm) / (rate * CHANNELS * SAMPLE_BYTES), 1)
        payload = {**item.payload, "transcript": transcript, "cut_short": opened.cut_short, "duration_s": duration_s}
        payload["file_path"] = await self.keep_file(item.user_id, payload, languages)
        await self._seed_skill_once(item)
        logger.info(f"[VoiceNote] id={item.item_id[:8]} prepared duration_s={duration_s} cut_short={opened.cut_short}")
        return payload

    async def keep_file(self, user_id: str, payload: Mapping[str, Any], languages: Optional[Sequence[str]]) -> str:
        """Write the note's verbatim file (RFC §10.2) and return its path: created, never overwritten. A retried prepare
        finds its own file (same origin) and goes on; a path held by a file of another origin raises, so the attempt
        counts and the note is never handed without its file. The cut-over script writes a phase-1 note's file with
        this function too."""
        local = _local_of(payload)
        path = voice_note_path(local, str(payload["note_id"]))
        text = voice_note_file_text(
            recorded_local=local, utc_offset_min=int(payload.get("utc_offset_min", 0)),
            duration_s=float(payload.get("duration_s") or 0), languages=languages,
            cut_short=bool(payload.get("cut_short")), note_id=str(payload["note_id"]),
            transcript=str(payload.get("transcript", "")))
        outcome = await self._files.write_background(user_id, path, text, origin=VOICE_NOTE_ORIGIN)
        if outcome is BackgroundWrite.TAKEN:
            logger.error(f"❌ [VoiceNote] user={user_id[:8]} {path} holds a file of another origin; the note is not kept")
            raise RuntimeError("the note's file path is taken")
        logger.info(f"[VoiceNote] user={user_id[:8]} file {outcome.value}: {path}")
        return path

    async def _seed_skill_once(self, item: OwnerInboxItem) -> None:
        """Give the user the default skill at his first prepared note (§10.2 step 3); never raises."""
        if self._skills is None or self._schedules is None:
            return
        user = item.user_id
        try:
            state = await self._schedules.schedule(user, VOICE_NOTE_TYPE_ID)
            if state is not None and state.skill_seeded_at is not None:
                return
            result = await self._skills.seed(user, item.account_id, default_voice_note_skill())
            refusal = result.reason if result.outcome is SkillSeedOutcome.REFUSED else None
            marked = await self._schedules.mark_skill_seeded(user, VOICE_NOTE_TYPE_ID, self._clock(), refusal)
            logger.info(f"[VoiceNote] user={user[:8]} skill seed {result.outcome.value}, marker "
                        f"{'set' if marked else 'already set or no schedule'}")
        except Exception as exc:     # a backend failure must not fail the note: the marker stays unset, the next note retries
            logger.error(f"❌ [VoiceNote] user={user[:8]} skill seed failed and is retried at the next note: "
                         f"{type(exc).__name__}: {exc}")

    @staticmethod
    def _discard(item: OwnerInboxItem) -> PrepareDiscard:
        logger.info(f"[VoiceNote] id={item.item_id[:8]} nothing was said: discarded")
        return PrepareDiscard(reason=_EMPTY)

    async def _transcribe(self, pcm: bytes, sample_rate: int, languages: Optional[Sequence[str]]) -> str:
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            await asyncio.to_thread(_write_wav, path, pcm, sample_rate)
            return await self._transcriber.transcribe(path, "audio/wav", languages)
        finally:
            try:
                os.remove(path)
            except FileNotFoundError:
                logger.debug("[VoiceNote] temp WAV already removed")

    # ------------------------------------------------------------------ hand, render, on_final

    async def hand(self, items: Sequence[OwnerInboxItem], context: InboxRunContext) -> HandOutcome:
        notes = sorted(items, key=lambda item: (item.occurred_at, item.item_id))
        paths: List[str] = []
        for item in notes:
            path = item.payload.get("file_path")
            if not path:            # prepared before the verbatim file existed (phase 1): kept now, the same way
                path = await self.keep_file(item.user_id, item.payload, await self._languages(item.user_id))
            paths.append(str(path))
        fire_key = await self._wake.wake(context.user_id, paths)
        if fire_key is None:
            return HandOutcome.not_started()
        return HandOutcome.handed({item.item_id: f"wake:{fire_key}" for item in notes})

    async def render(self, item: OwnerInboxItem) -> List[str]:
        lines = [_local(item).strftime("%Y-%m-%d %H:%M")]
        duration = item.payload.get("duration_s")
        if duration is not None:
            lines.append(f"{duration} s")
        if item.payload.get("cut_short"):
            lines.append("(cut short)")
        transcript = item.payload.get("transcript")
        if transcript:
            lines.append(str(transcript))
        if item.payload.get("file_path"):
            lines.append(f"workspace:{item.payload['file_path']}")
        return lines

    async def on_final(self, item: OwnerInboxItem) -> None:
        await self._media.delete(str(item.payload["blob_key"]))
