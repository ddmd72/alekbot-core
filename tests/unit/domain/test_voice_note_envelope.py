"""The `.vnote` header and chunk framing (docs/10_rfcs/VOICE_NOTES_RFC.md §7.3): a pinned vector fixes the byte format so a
change cannot pass silently; every refusal has its stable code."""
import struct
import uuid
from datetime import datetime, timezone

import pytest

from src.domain.voice_note_envelope import (EnvelopeError, NoteKem, chunk_nonce, header_aad, iter_chunks,
                                            note_key_info, note_key_salt, parse_header)
from tests.support.voice_note_sealer import FIXED_NONCE_PREFIX, FIXED_NOTE_ID, build_header, seal

PINNED_ENC = bytes([0x42]) * 384


def pinned_header() -> bytes:
    return build_header(kem=NoteKem.RSA_OAEP_3072_SHA256, enc=PINNED_ENC, utc_offset_min=60, key_version="7")


def test_the_pinned_vector_fixes_the_header_bytes_and_the_aad():
    raw = pinned_header()

    assert len(raw) == 433
    assert raw[:40].hex() == "414c564e01029f1c2a3b7d4e4f5a8b6c1d2e3f4a5b6c013701804242424242424242424242424242"
    assert raw[-30:].hex() == "42424242424242000001a273e335c0003c0100003e8001a0a1a2a3a4a5a6"
    header, offset = parse_header(raw)
    assert offset == 433
    assert header_aad(header).hex() == "d3ac497e6b546b18b40e8b75b13c216e7a4e227db40f510529da78670d9c9768"


def test_a_header_reads_back_every_field_and_keeps_its_exact_bytes():
    raw = pinned_header()

    header, offset = parse_header(raw + b"chunks")

    assert (header.version, header.kem, header.note_id, header.key_version) == (
        1, NoteKem.RSA_OAEP_3072_SHA256, FIXED_NOTE_ID, "7")
    assert header.enc == PINNED_ENC
    assert header.recorded_at == datetime(2026, 12, 14, 9, 30, tzinfo=timezone.utc)
    assert (header.utc_offset_min, header.codec, header.sample_rate, header.channels) == (60, 1, 16000, 1)
    assert header.nonce_prefix == FIXED_NONCE_PREFIX
    assert header.raw == raw and offset == len(raw)


def test_an_xwing_header_carries_a_1120_byte_enc():
    header, _ = parse_header(build_header())
    assert header.kem is NoteKem.XWING and len(header.enc) == 1120


def test_the_key_derivation_inputs_are_the_note_id_and_a_tagged_key_version():
    header, _ = parse_header(pinned_header())
    assert note_key_salt(header) == FIXED_NOTE_ID.bytes
    assert note_key_info(header) == b"alek-voice-note-v1|7"


def test_the_chunk_nonce_is_prefix_counter_and_flag():
    assert chunk_nonce(FIXED_NONCE_PREFIX, 5, True).hex() == "a0a1a2a3a4a5a60000000501"
    assert chunk_nonce(FIXED_NONCE_PREFIX, 0, False).hex() == "a0a1a2a3a4a5a6" + "00000000" + "00"
    with pytest.raises(ValueError):
        chunk_nonce(b"short", 0, False)
    with pytest.raises(ValueError):
        chunk_nonce(FIXED_NONCE_PREFIX, 2 ** 32, False)


@pytest.mark.parametrize("blob, code", [
    (b"XXXX" + pinned_header()[4:], "bad_magic"),
    (build_header(version=2), "bad_version"),
    (build_header(key_version="12345678901"), "bad_field"),
    (build_header(key_version="1a"), "bad_field"),
    (build_header(key_version=""), "bad_field"),
    (build_header(enc=b"short"), "bad_field"),
    (build_header(utc_offset_min=841), "bad_field"),
    (build_header(codec=2), "bad_field"),
    (build_header(sample_rate=44100), "bad_field"),
    (build_header(channels=2), "bad_field"),
    (pinned_header()[:100], "truncated"),
    (b"", "truncated"),
])
def test_a_defective_header_is_refused_with_its_code(blob, code):
    with pytest.raises(EnvelopeError) as err:
        parse_header(blob)
    assert err.value.code == code


@pytest.mark.parametrize("rate", [16000, 24000])
def test_a_header_at_either_accepted_rate_parses_and_carries_its_rate(rate):
    header, _ = parse_header(build_header(sample_rate=rate))
    assert header.sample_rate == rate


@pytest.mark.parametrize("rate", [8000, 22050, 32000, 48000])
def test_a_header_at_any_other_rate_is_a_bad_field(rate):
    with pytest.raises(EnvelopeError) as err:
        parse_header(build_header(sample_rate=rate))
    assert err.value.code == "bad_field"


def test_an_unknown_kem_is_a_bad_field():
    raw = bytearray(build_header())
    raw[5] = 9
    with pytest.raises(EnvelopeError) as err:
        parse_header(bytes(raw))
    assert err.value.code == "bad_field"


def test_chunks_are_split_by_their_length_prefix():
    blob = seal(b"\x01" * 100, chunk_size=40)
    _, offset = parse_header(blob)

    frames = list(iter_chunks(blob, offset))

    assert [len(f) for f in frames] == [40 + 16, 40 + 16, 20 + 16]


def test_a_truncated_tail_frame_is_ignored_silently():
    blob = seal(b"\x01" * 100, chunk_size=40, truncate_tail=10)
    _, offset = parse_header(blob)

    assert [len(f) for f in iter_chunks(blob, offset)] == [56, 56]


def test_a_partial_length_prefix_at_the_tail_is_ignored():
    blob = seal(b"\x01" * 40, chunk_size=40, finish=False) + b"\x00\x00"
    _, offset = parse_header(blob)

    assert len(list(iter_chunks(blob, offset))) == 1


@pytest.mark.parametrize("declared", [15, 65553])
def test_a_declared_length_outside_the_chunk_range_is_a_bad_field(declared):
    blob = build_header() + struct.pack(">I", declared) + b"\x00" * 20
    _, offset = parse_header(blob)
    with pytest.raises(EnvelopeError) as err:
        list(iter_chunks(blob, offset))
    assert err.value.code == "bad_field"


def test_the_fixed_note_id_is_a_uuid():
    assert isinstance(FIXED_NOTE_ID, uuid.UUID)
