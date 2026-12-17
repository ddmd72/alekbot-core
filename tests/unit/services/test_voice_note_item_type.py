"""VoiceNoteItemType (VOICE_NOTES_RFC §10): prepare over the reference sealer and `FakeNoteOpener` (the real decryption),
a recording transcriber and an in-memory media store; process, render, execute over `InMemoryWorkspaceStore`, on_final.
Assertions are on what the type returns and on what the stores hold."""
import os
import wave
from datetime import datetime, timezone
from typing import List, Optional, Sequence

import pytest

from src.domain.owner_inbox import InboxRunContext, OwnerInboxItem, PrepareDiscard, received_item
from src.domain.owner_inbox_cabinet_view import InboxCard
from src.domain.voice_note import VOICE_NOTE_POLICY
from src.ports.audio_transcription_port import AudioTranscriptionPort
from src.ports.sealed_note_opener_port import NoteOpenError
from src.services.voice_note_item_type import VoiceNoteItemType
from src.services.workspace_service import WorkspaceService
from tests.support.task_file_fakes import InMemoryMediaStorage
from tests.support.voice_note_sealer import FakeNoteOpener, seal
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
CALL_DAD = "Call dad about Christmas lunch at Maria's"
BLOB_KEY = "owner-inbox/u1/voice_note/n1/abcd.vnote"
PCM = bytes(32000 * 3)          # three seconds of silence


class Transcriber(AudioTranscriptionPort):
    def __init__(self, text: str = CALL_DAD) -> None:
        self.text = text
        self.languages: List[Optional[Sequence[str]]] = []
        self.paths: List[str] = []
        self.wav: Optional[tuple] = None
        self.fail: Optional[Exception] = None

    async def transcribe(self, local_path: str, mime_type: str, languages=None) -> str:
        self.paths.append(local_path)
        self.languages.append(languages)
        assert mime_type == "audio/wav" and os.path.exists(local_path)
        with wave.open(local_path, "rb") as w:
            self.wav = (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes())
        if self.fail is not None:
            raise self.fail
        return self.text

    async def transcribe_metered(self, local_path, mime_type, languages=None):
        raise AssertionError("the type bills nothing")


class Wake:
    """The wake-up as the type sees it: records the paths it was handed and answers `fire_key` (None: not started)."""

    def __init__(self) -> None:
        self.fire_key: Optional[str] = "voice_notes_wake:k1"
        self.calls: List[tuple] = []

    async def wake(self, user_id: str, paths: Sequence[str]) -> Optional[str]:
        self.calls.append((user_id, list(paths)))
        return self.fire_key


class Rig:
    def __init__(self, text: str = CALL_DAD) -> None:
        self.opener = FakeNoteOpener()
        self.media = InMemoryMediaStorage()
        self.transcriber = Transcriber(text)
        self.workspace = InMemoryWorkspaceStore()
        self.wake = Wake()
        self.asked: List[str] = []

        async def languages(user_id: str):
            self.asked.append(user_id)
            return ["en", "pt"]

        self.type = VoiceNoteItemType(opener=self.opener, media=self.media, transcriber=self.transcriber,
                                      files=WorkspaceService(self.workspace), wake=self.wake,
                                      voice_languages=languages)

    def item(self, source: str = "n1", *, transcript: Optional[str] = None, offset: int = 60,
             recorded: str = "2026-12-14T23:30:00+00:00", **extra) -> OwnerInboxItem:
        payload = {"note_id": source, "blob_key": BLOB_KEY, "body_sha256": "ab", "key_version": "1",
                   "recorded_at": recorded, "utc_offset_min": offset}
        if transcript is not None:
            payload.update(transcript=transcript, cut_short=False, duration_s=3.0)
        payload.update(extra)
        return received_item(user_id="u1", account_id="a1", type_id="voice_note", source_id=source, body_hash="ab",
                             payload=payload, occurred_at=NOW, now=NOW)

    async def store_note(self, pcm: bytes = PCM, **kw) -> None:
        await self.media.store(seal(pcm, **kw), BLOB_KEY, "application/octet-stream")


@pytest.fixture
def rig():
    return Rig()


# ---------------------------------------------------------------------------------------------- prepare

async def test_prepare_opens_transcribes_in_the_owners_languages_and_adds_the_text(rig):
    await rig.store_note()

    prepared = await rig.type.prepare(rig.item())

    assert prepared["transcript"] == CALL_DAD and prepared["cut_short"] is False and prepared["duration_s"] == 3.0
    assert prepared["blob_key"] == BLOB_KEY and prepared["note_id"] == "n1"          # the payload is kept
    assert rig.transcriber.languages == [["en", "pt"]] and rig.asked == ["u1"]
    assert rig.transcriber.wav == (16000, 1, 2, 48000)


async def test_a_note_cut_short_is_transcribed_and_flagged(rig):
    await rig.store_note(finish=False)
    prepared = await rig.type.prepare(rig.item())
    assert prepared["cut_short"] is True and prepared["transcript"] == CALL_DAD


@pytest.mark.parametrize("rate, finish", [(16000, True), (24000, True), (24000, False)])
async def test_the_wav_and_the_length_follow_the_notes_own_rate(rig, rate, finish):
    seconds = 2.5
    pcm = bytes(int(rate * seconds) * 2)
    await rig.store_note(pcm, sample_rate=rate, finish=finish, chunk_size=rate)   # half a second a chunk

    prepared = await rig.type.prepare(rig.item())

    assert rig.transcriber.wav == (rate, 1, 2, int(rate * seconds))
    assert prepared["duration_s"] == seconds and prepared["cut_short"] is (not finish)


async def test_the_temporary_wav_is_gone_after_prepare(rig):
    await rig.store_note()
    await rig.type.prepare(rig.item())
    assert rig.transcriber.paths and not any(os.path.exists(p) for p in rig.transcriber.paths)


async def test_the_temporary_wav_is_gone_when_the_transcriber_raises(rig):
    await rig.store_note()
    rig.transcriber.fail = RuntimeError("provider down")
    with pytest.raises(RuntimeError):
        await rig.type.prepare(rig.item())
    assert rig.transcriber.paths and not any(os.path.exists(p) for p in rig.transcriber.paths)


@pytest.mark.parametrize("text", ["", "   \n"])
async def test_a_blank_transcript_is_a_discard_by_the_type(text):
    rig = Rig(text)
    await rig.store_note()
    discard = await rig.type.prepare(rig.item())
    assert discard == PrepareDiscard(reason="empty_transcript")


async def test_an_empty_recording_is_a_discard_and_is_never_transcribed(rig):
    await rig.store_note(b"")
    discard = await rig.type.prepare(rig.item())
    assert discard == PrepareDiscard(reason="empty_transcript")
    assert rig.transcriber.paths == []


async def test_a_note_that_cannot_open_raises_and_is_not_discarded(rig):
    await rig.store_note()
    rig.opener.fail = NoteOpenError("chunk_auth")
    with pytest.raises(NoteOpenError):
        await rig.type.prepare(rig.item())


async def test_a_missing_blob_raises(rig):
    with pytest.raises(FileNotFoundError):
        await rig.type.prepare(rig.item())


# ---------------------------------------------------------------------------------------------- the verbatim file (§10.2)

NOTE_PATH = "references/voice-notes/2026-12/2026-12-15-0030-n1.md"     # 23:30 UTC + 60 min on the phone's clock


async def test_prepare_keeps_the_transcript_verbatim_in_the_notes_own_file(rig):
    await rig.store_note()

    prepared = await rig.type.prepare(rig.item())

    assert prepared["file_path"] == NOTE_PATH
    assert rig.workspace.live_text("u1", NOTE_PATH) == (
        "Recorded: 2026-12-15 00:30 (UTC+01:00)\nLength: 3.0 s\nTranscription languages: en, pt\nNote id: n1\n\n"
        + CALL_DAD)
    entry = rig.workspace.versions_of("u1", NOTE_PATH)[-1]
    assert entry.origin == "background:voice_note"


async def test_a_retried_prepare_finds_its_own_file_and_writes_nothing_new(rig):
    await rig.store_note()
    await rig.type.prepare(rig.item())

    again = await rig.type.prepare(rig.item())

    assert again["file_path"] == NOTE_PATH and len(rig.workspace.versions_of("u1", NOTE_PATH)) == 1


async def test_a_note_path_held_by_another_writer_raises_and_is_left_alone(rig):
    await rig.store_note()
    rig.workspace.seed("u1", NOTE_PATH, "the owner's own text", origin="chat")

    with pytest.raises(RuntimeError):
        await rig.type.prepare(rig.item())
    assert rig.workspace.live_text("u1", NOTE_PATH) == "the owner's own text"


async def test_a_discarded_note_leaves_no_file(rig):
    await rig.store_note(b"")
    await rig.type.prepare(rig.item())
    assert [p for (_, p) in rig.workspace.objects] == []


# ---------------------------------------------------------------------------------------------- process, render

async def test_render_shows_local_time_length_cut_mark_and_the_transcript(rig):
    item = rig.item(transcript=CALL_DAD, cut_short=True)
    assert await rig.type.render(item) == ["2026-12-15 00:30", "3.0 s", "(cut short)", CALL_DAD]


async def test_render_without_the_cut_mark(rig):
    assert await rig.type.render(rig.item(transcript=CALL_DAD)) == ["2026-12-15 00:30", "3.0 s", CALL_DAD]


def test_the_type_declares_the_policy_and_id(rig):
    assert rig.type.type_id == "voice_note" and rig.type.policy is VOICE_NOTE_POLICY


# ---------------------------------------------------------------------------------------------- on_final

async def test_on_final_deletes_the_sealed_blob_and_an_absent_blob_is_fine(rig):
    await rig.store_note()
    await rig.type.on_final(rig.item())
    assert rig.media.objects == {}
    await rig.type.on_final(rig.item())


# ---------------------------------------------------------------------------------------------- hand (§10.4)

def _with_file(rig: Rig, source: str, recorded: str) -> OwnerInboxItem:
    item = rig.item(source, transcript=CALL_DAD, recorded=recorded)
    return item.model_copy(update={"payload": {**item.payload, "file_path": f"references/voice-notes/{source}.md"}})


async def test_hand_wakes_the_bot_once_with_the_paths_oldest_first_and_hands_every_note(rig):
    later = _with_file(rig, "n2", "2026-12-14T18:00:00+00:00")
    earlier = _with_file(rig, "n1", "2026-12-14T09:00:00+00:00")
    earlier = earlier.model_copy(update={"occurred_at": NOW.replace(hour=9)})
    later = later.model_copy(update={"occurred_at": NOW.replace(hour=18)})

    outcome = await rig.type.hand([later, earlier], InboxRunContext("u1", "a1", "Europe/Lisbon", NOW))

    assert rig.wake.calls == [("u1", ["references/voice-notes/n1.md", "references/voice-notes/n2.md"])]
    assert outcome.started and outcome.refs == {earlier.item_id: "wake:voice_notes_wake:k1",
                                                later.item_id: "wake:voice_notes_wake:k1"}


async def test_a_wake_up_that_never_started_hands_nothing(rig):
    rig.wake.fire_key = None

    outcome = await rig.type.hand([_with_file(rig, "n1", "2026-12-14T09:00:00+00:00")],
                                  InboxRunContext("u1", "a1", "Europe/Lisbon", NOW))

    assert not outcome.started and outcome.refs == {}


async def test_a_note_without_its_file_gets_it_before_the_wake_up(rig):
    item = rig.item(transcript=CALL_DAD)                    # prepared in phase 1: no file_path

    await rig.type.hand([item], InboxRunContext("u1", "a1", "Europe/Lisbon", NOW))

    assert rig.wake.calls == [("u1", [NOTE_PATH])]
    assert rig.workspace.live_text("u1", NOTE_PATH).endswith(CALL_DAD) and rig.asked == ["u1"]


async def test_render_names_the_notes_file(rig):
    item = rig.item(transcript=CALL_DAD, file_path=NOTE_PATH)
    assert (await rig.type.render(item))[-1] == f"workspace:{NOTE_PATH}"


@pytest.mark.parametrize("pcm, text", [(PCM, "  \n"), (b"", CALL_DAD)])
async def test_a_blank_transcript_or_an_empty_recording_is_the_types_own_discard(pcm, text):
    rig = Rig(text)
    await rig.store_note(pcm)

    answer = await rig.type.prepare(rig.item())

    assert answer == PrepareDiscard(reason="empty_transcript")
    assert [p for (_, p) in rig.workspace.objects] == []


async def test_the_card_is_the_transcripts_first_line_its_lines_the_length_the_cut_mark_and_the_file(rig):
    item = rig.item(transcript="Dry garden shed: order the door.\n\n  Ask about the roofing felt.  ", cut_short=True,
                    file_path=NOTE_PATH)
    assert await rig.type.render(item) == InboxCard(
        title="Dry garden shed: order the door.", text=("Dry garden shed: order the door.",
                                                       "Ask about the roofing felt."),
        duration_s=3.0, cut_short=True, file=NOTE_PATH)
    bare = await rig.type.render(rig.item())                    # received, not transcribed yet
    assert (bare.title, bare.text, bare.duration_s, bare.cut_short, bare.file, bare.sender) == (
        "", (), None, False, None, None)
