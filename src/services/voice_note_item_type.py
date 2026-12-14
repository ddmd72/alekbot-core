"""VoiceNoteItemType — the `voice_note` owner inbox type (docs/10_rfcs/VOICE_NOTES_RFC.md §10).

What it makes of an uploaded note, step by step. `prepare`: the sealed blob is fetched from the media bucket, opened
(KMS, then AES-GCM per chunk), written as a temporary mono WAV at the note's own sample rate (its header's: 16 or 24
kHz) and transcribed in the owner's voice languages; the file is removed whatever happens. The transcript is then kept
verbatim in the note's own workspace file (`keep_file`, `WorkspaceService.write_background`: created, never overwritten;
a retried prepare finds its own file), under the code-owned `references/voice-notes/`. An empty recording or a blank
transcript ends the item `discarded` by the type's own decision, with no file. A note that cannot open, or a transient KMS or
transcriber error, RAISES: the inbox counts an attempt and ends the item `failed` after the limit, which the owner sees
in the Cabinet; it is never turned into a silent discard. `process`: code only, no model: one `keep` proposal per item,
its summary the start of the transcript. `render`: the note's local recording time, its length, a mark when it was cut
short, then the transcript, literally. `execute` (`keep`): the transcript is appended to the month's workspace file,
once per item (a marker line makes a redelivered execute a no-op) and under the file's generation, retried on a
concurrent write; a file over the workspace's size caps raises and the item fails rather than rolling to a new file.
`on_final`: the sealed blob is deleted.

The transcript is the owner's own words; the bot writes it only after the owner accepted (`keep`), the third path the
memory rules allow, and into a workspace file, never into memory directly. Render text is English until the digest
unit localizes it.
"""
import asyncio
import os
import tempfile
import wave
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence, Union

from ..domain.exceptions import WorkspaceConflict
from ..domain.owner_inbox import InboxRunContext, OwnerInboxItem
from ..domain.owner_inbox_policy import InboxTypePolicy
from ..domain.owner_inbox_proposal import InboxDecision, InboxProposal, InboxSurface
from ..domain.voice_note import (VOICE_NOTE_KEEP_ACTION, VOICE_NOTE_POLICY, VOICE_NOTE_PROPOSAL_OPTIONS,
                                 VOICE_NOTE_TYPE_ID, voice_note_file_path)
from ..domain.voice_note_envelope import CHANNELS, SAMPLE_BYTES
from ..domain.voice_note import VOICE_NOTE_ORIGIN, voice_note_file_text, voice_note_path
from ..domain.workspace import BackgroundWrite, WorkspaceWriteMeta, check_caps, check_file_size, check_replace_caps
from ..ports.audio_transcription_port import AudioTranscriptionPort
from ..ports.media_storage_port import MediaStoragePort
from ..ports.owner_inbox_item_type_port import InboxItemTypePort
from ..ports.sealed_note_opener_port import SealedNoteOpenerPort
from ..ports.workspace_store_port import WorkspaceStorePort
from ..utils.logger import logger

if TYPE_CHECKING:
    from .workspace_service import WorkspaceService

_SUMMARY_CHARS = 120
_PUT_ATTEMPTS = 3
_ORIGIN = "background:voice_note"
_EMPTY = "empty_transcript"

VoiceLanguages = Callable[[str], Awaitable[Optional[Sequence[str]]]]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _marker(item: OwnerInboxItem) -> str:
    return f"<!-- owner-inbox:{item.item_id} -->"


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
                 workspace: WorkspaceStorePort, files: "WorkspaceService", voice_languages: VoiceLanguages,
                 clock: Callable[[], datetime] = _utcnow) -> None:
        self._opener = opener
        self._media = media
        self._transcriber = transcriber
        self._workspace = workspace
        self._files = files
        self._languages = voice_languages
        self._clock = clock

    @property
    def type_id(self) -> str:
        return VOICE_NOTE_TYPE_ID

    @property
    def policy(self) -> InboxTypePolicy:
        return VOICE_NOTE_POLICY

    # ------------------------------------------------------------------ prepare

    async def prepare(self, item: OwnerInboxItem) -> Union[Mapping[str, Any], InboxDecision]:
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

    def _discard(self, item: OwnerInboxItem) -> InboxDecision:
        logger.info(f"[VoiceNote] id={item.item_id[:8]} nothing was said: discarded")
        return InboxDecision(option="discard", surface=InboxSurface.TYPE, at=self._clock(), reason=_EMPTY)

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

    # ------------------------------------------------------------------ process, render

    async def process(self, items: Sequence[OwnerInboxItem],
                      context: InboxRunContext) -> Mapping[str, Union[InboxProposal, InboxDecision]]:
        return {item.item_id: InboxProposal(
            summary=str(item.payload.get("transcript", ""))[:_SUMMARY_CHARS], action=VOICE_NOTE_KEEP_ACTION,
            action_fields={}, action_line="Keep in voice notes", options=VOICE_NOTE_PROPOSAL_OPTIONS) for item in items}

    async def render(self, item: OwnerInboxItem) -> List[str]:
        lines = [_local(item).strftime("%Y-%m-%d %H:%M")]
        duration = item.payload.get("duration_s")
        if duration is not None:
            lines.append(f"{duration} s")
        if item.payload.get("cut_short"):
            lines.append("(cut short)")
        lines.append(str(item.payload.get("transcript", "")))
        return lines

    # ------------------------------------------------------------------ execute, on_final

    async def execute(self, items: Sequence[OwnerInboxItem], decision: InboxDecision) -> Mapping[str, Optional[str]]:
        refs: Dict[str, Optional[str]] = {}
        for item in items:
            refs[item.item_id] = "workspace:" + await self._keep(item)
        return refs

    async def _keep(self, item: OwnerInboxItem) -> str:
        local = _local(item)
        path = voice_note_file_path(local.date())
        entry_text = f"\n{_marker(item)}\n### {local:%Y-%m-%d %H:%M}\n\n{item.payload.get('transcript', '')}\n"
        for _ in range(_PUT_ATTEMPTS):
            try:
                blob = await self._workspace.read(item.user_id, path)
                old, generation = blob.data, blob.entry.generation
            except FileNotFoundError:
                old, generation = b"", 0
            if _marker(item).encode("utf-8") in old:
                return path
            data = old + entry_text.encode("utf-8")
            check_file_size(path, data)
            live = await self._workspace.list(item.user_id, "")
            if generation == 0:
                check_caps(live, len(data))
            else:
                check_replace_caps(live, len(old), len(data))
            try:
                await self._workspace.put(item.user_id, path, data, WorkspaceWriteMeta(origin=_ORIGIN), generation)
            except WorkspaceConflict:
                continue
            logger.info(f"[VoiceNote] id={item.item_id[:8]} kept in {path}")
            return path
        raise WorkspaceConflict(path)

    async def on_final(self, item: OwnerInboxItem) -> None:
        await self._media.delete(str(item.payload["blob_key"]))
