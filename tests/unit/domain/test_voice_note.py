"""The voice note type's contract with the phone and the inbox (docs/10_rfcs/VOICE_NOTES_RFC.md §8, §10)."""
import hashlib
import uuid
from datetime import date, datetime

import pytest

from src.domain.owner_inbox_policy import InboxInvariants, OptionEffect, InboxSchedule
from src.domain.voice_note import MAX_UPLOAD_BYTES, VOICE_NOTE_POLICY, note_submit_message, voice_note_file_path
from src.domain.voice_note import voice_note_file_text, voice_note_path
from src.domain.workspace import is_code_owned_path, parse_workspace_path
from tests.support.voice_note_sealer import seal

NOTE_ID = uuid.UUID("9f1c2a3b-7d4e-4f5a-8b6c-1d2e3f4a5b6c")


def test_the_signed_message_is_pinned_byte_for_byte():
    message = note_submit_message(NOTE_ID, hashlib.sha256(b"abc").digest(), 1797240600)

    assert message == (b"alek-app-key-v2\nnote_submit\n9f1c2a3b-7d4e-4f5a-8b6c-1d2e3f4a5b6c\n"
                       b"ungWv48Bz-pBQUDeXa4iI7ADYaOWF3qctBD_YfIAFa0\n1797240600")


def test_a_body_digest_of_the_wrong_size_is_refused():
    with pytest.raises(ValueError):
        note_submit_message(NOTE_ID, b"short", 1)


def test_a_kept_notes_file_is_a_valid_workspace_path_per_month():
    path = voice_note_file_path(date(2026, 12, 14))

    assert path == "references/voice-notes/2026-12.md"
    assert parse_workspace_path(path)


def test_the_policy_holds_its_invariants_and_offers_discard_to_the_cabinet():
    invariants = VOICE_NOTE_POLICY.invariants

    assert isinstance(invariants, InboxInvariants)
    assert VOICE_NOTE_POLICY.settings.schedule is InboxSchedule.DAILY
    assert {o.name: o.effect for o in invariants.options} == {
        "accept": OptionEffect.ACCEPT, "defer": OptionEffect.DEFER, "discard": OptionEffect.DISCARD}


def test_the_upload_cap_admits_a_five_minute_24_khz_note_with_the_largest_header():
    pcm = bytes(300 * 24000 * 2)        # the phone's 5-minute stop, mono s16le

    sealed = seal(pcm, sample_rate=24000, key_version="1234567890", chunk_size=24000)    # half a second a chunk

    assert len(sealed) <= MAX_UPLOAD_BYTES < 16 * 1024 * 1024     # and under Quart's default MAX_CONTENT_LENGTH
    assert MAX_UPLOAD_BYTES == 15_448_576


# ---------------------------------------------------------------------------------------------- the per-note file (§10.2)

def test_a_notes_own_file_is_named_by_its_local_time_and_id_inside_the_code_owned_folder():
    path = voice_note_path(datetime(2026, 12, 14, 7, 5), "9F1C2A3B-7d4e-4f5a-8b6c-1d2e3f4a5b6c")

    assert path == "references/voice-notes/2026-12/2026-12-14-0705-9f1c2a3b.md"
    assert parse_workspace_path(path, writable=True) == path        # a background write takes it
    assert is_code_owned_path(path)


@pytest.mark.parametrize("offset, cut_short, languages, head", [
    (60, False, ["en", "pt"], ["Recorded: 2026-12-14 08:30 (UTC+01:00)", "Length: 12.5 s",
                               "Transcription languages: en, pt", "Note id: n1"]),
    (-330, True, None, ["Recorded: 2026-12-14 08:30 (UTC-05:30)", "Length: 12.5 s",
                        "Transcription languages: detected",
                        "Cut short: the recording ended before the owner finished", "Note id: n1"]),
])
def test_a_notes_file_is_a_code_written_head_then_the_transcript_verbatim(offset, cut_short, languages, head):
    transcript = "Call dad, Peter Doe, about the roofing felt for the dry garden shed.\n  *not* <@U1> formatted  "

    text = voice_note_file_text(recorded_local=datetime(2026, 12, 14, 8, 30), utc_offset_min=offset, duration_s=12.5,
                                languages=languages, cut_short=cut_short, note_id="n1", transcript=transcript)

    head_text, _, body = text.partition("\n\n")
    assert head_text.split("\n") == head
    assert body == transcript
