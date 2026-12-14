"""The cross-language `.vnote` vectors (`tests/fixtures/voice_note/vnote_vector_v1.json` at 16 kHz and
`vnote_vector_v2.json` at 24 kHz, shared byte for byte with the iOS app): this implementation opens each case to the
vector's PCM and cut-short flag, derives its header, AAD, HKDF inputs, content key and nonces, and builds the vector's
exact `note_submit` message."""
import base64
import hashlib
import json
import uuid
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from src.domain.voice_note import note_submit_message
from src.domain.voice_note_envelope import chunk_nonce, header_aad, note_key_info, note_key_salt, parse_header
from tests.support.voice_note_sealer import FakeNoteOpener

VECTOR = json.loads((Path(__file__).resolve().parents[2] / "fixtures/voice_note/vnote_vector_v1.json").read_text())
INPUTS, EXPECTED, CASES = VECTOR["inputs"], VECTOR["expected"], VECTOR["cases"]


def pcm(n: int) -> bytes:
    return bytes((i * 31 + 7) % 256 for i in range(n))


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
async def test_each_case_opens_to_the_vectors_pcm_and_flag(case):
    blob = base64.b64decode(case["vnote_b64"])
    assert len(blob) == case["vnote_bytes"] and hashlib.sha256(blob).hexdigest() == case["vnote_sha256_hex"]

    opened = await FakeNoteOpener(bytes.fromhex(INPUTS["shared_secret_hex"]), key_version="3").open(blob)

    assert opened.pcm == pcm(case["pcm_bytes"])
    assert opened.cut_short is (not case["finish"])


def test_the_header_aad_hkdf_inputs_and_content_key_are_the_vectors():
    header, offset = parse_header(base64.b64decode(CASES[0]["vnote_b64"]))

    assert header.raw.hex() == EXPECTED["header_hex"] and offset == EXPECTED["header_bytes"]
    assert header_aad(header).hex() == EXPECTED["aad_hex"]
    assert note_key_salt(header).hex() == EXPECTED["hkdf_salt_hex"]
    assert note_key_info(header).decode() == EXPECTED["hkdf_info_utf8"]
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=note_key_salt(header), info=note_key_info(header)).derive(
        bytes.fromhex(INPUTS["shared_secret_hex"]))
    assert key.hex() == EXPECTED["content_key_hex"]
    assert header.note_id == uuid.UUID(INPUTS["note_id"]) and header.nonce_prefix.hex() == INPUTS["nonce_prefix_hex"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_chunk_nonces_are_the_vectors(case):
    prefix = bytes.fromhex(INPUTS["nonce_prefix_hex"])
    count = len(case["chunk_nonces_hex"])
    built = [chunk_nonce(prefix, i, case["finish"] and i == count - 1).hex() for i in range(count)]
    assert built == case["chunk_nonces_hex"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_note_submit_message_is_the_vectors_exact_bytes(case):
    blob = base64.b64decode(case["vnote_b64"])

    message = note_submit_message(uuid.UUID(INPUTS["note_id"]), hashlib.sha256(blob).digest(), INPUTS["sealed_at"])

    assert message == case["note_submit_message"].encode("utf-8")


# ---------------------------------------------------------------------------------------------- v2: 24 kHz

V2 = json.loads((Path(__file__).resolve().parents[2] / "fixtures/voice_note/vnote_vector_v2.json").read_text())


@pytest.mark.parametrize("case", V2["cases"], ids=[c["name"] for c in V2["cases"]])
async def test_each_v2_case_opens_at_24_khz_to_the_vectors_pcm_flag_nonces_and_message(case):
    blob = base64.b64decode(case["vnote_b64"])
    assert len(blob) == case["vnote_bytes"] and hashlib.sha256(blob).hexdigest() == case["vnote_sha256_hex"]

    opened = await FakeNoteOpener(bytes.fromhex(V2["inputs"]["shared_secret_hex"]), key_version="3").open(blob)

    assert opened.header.sample_rate == V2["inputs"]["sample_rate"] == 24000
    assert opened.pcm == pcm(case["pcm_bytes"]) and opened.cut_short is (not case["finish"])
    prefix, count = bytes.fromhex(V2["inputs"]["nonce_prefix_hex"]), len(case["chunk_nonces_hex"])
    built = [chunk_nonce(prefix, i, case["finish"] and i == count - 1).hex() for i in range(count)]
    assert built == case["chunk_nonces_hex"]
    message = note_submit_message(uuid.UUID(V2["inputs"]["note_id"]), hashlib.sha256(blob).digest(),
                                  V2["inputs"]["sealed_at"])
    assert message == case["note_submit_message"].encode("utf-8")


def test_the_v2_header_aad_and_content_key_are_the_vectors():
    header, offset = parse_header(base64.b64decode(V2["cases"][0]["vnote_b64"]))

    assert header.raw.hex() == V2["expected"]["header_hex"] and offset == V2["expected"]["header_bytes"]
    assert header_aad(header).hex() == V2["expected"]["aad_hex"]
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=note_key_salt(header), info=note_key_info(header)).derive(
        bytes.fromhex(V2["inputs"]["shared_secret_hex"]))
    assert key.hex() == V2["expected"]["content_key_hex"]
