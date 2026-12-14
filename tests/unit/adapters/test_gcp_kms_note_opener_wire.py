"""Wire tests of GcpKmsNoteOpener at the SDK boundary (ADAPTER_WIRE_TESTING.md; VOICE_NOTES_RFC §6.3, §7).

The KMS async client's `decapsulate`, `asymmetric_decrypt` and `get_public_key` are replaced by capturing functions that
answer with real `google.cloud.kms` response types; every request dict is checked by building the real request type from it
(an unknown field raises). The CRC32C rule is asserted directly: `KMS_CRC32C_BOTH_WAYS` reads a `plaintext` /
`ciphertext` plus AAD pair and these KEM requests carry no AAD. The KEM itself is never run (no X-Wing library): the
mocked KMS returns a fixed shared secret, and the sealer of `tests/support` seals under it.
"""
from typing import Any, Callable, Dict, List

import google_crc32c
import pytest
from google.api_core import exceptions as gax
from google.cloud import kms

from src.adapters.gcp_kms_note_opener_adapter import GcpKmsNoteOpener, decrypt_note
from src.domain.voice_note_envelope import NoteKem
from src.ports.sealed_note_opener_port import NoteOpenError, NoteOpenUnavailable
from tests.support.voice_note_sealer import FIXED_SECRET, build_header, seal

KEY = "projects/p-test/locations/l-test/keyRings/r-test/cryptoKeys/k-test/cryptoKeyVersions/1"
ALGS = kms.CryptoKeyVersion.CryptoKeyVersionAlgorithm
PCM = bytes(range(256)) * 400       # 102 400 bytes: two chunks of 65 536 and 36 864 at the default chunk size below
XWING_PUBLIC = bytes([9]) * 1216


def crc(data: bytes) -> int:
    return int(google_crc32c.value(data))


class CapturingKms:
    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []
        self.secret = FIXED_SECRET
        self.decapsulate_answer: Callable[[Dict[str, Any]], Any] = self._decapsulate_ok
        self.decrypt_answer: Callable[[Dict[str, Any]], Any] = self._decrypt_ok
        self.public_key_answer: Callable[[Dict[str, Any]], Any] = self._xwing_public_key

    def _decapsulate_ok(self, request):
        return kms.DecapsulateResponse(shared_secret=self.secret, shared_secret_crc32c=crc(self.secret),
                                       verified_ciphertext_crc32c=True)

    def _decrypt_ok(self, request):
        return kms.AsymmetricDecryptResponse(plaintext=self.secret, plaintext_crc32c=crc(self.secret),
                                             verified_ciphertext_crc32c=True)

    @staticmethod
    def _xwing_public_key(request):
        return kms.PublicKey(algorithm=ALGS.KEM_XWING, public_key=kms.ChecksummedData(
            data=XWING_PUBLIC, crc32c_checksum=crc(XWING_PUBLIC)))

    async def decapsulate(self, request):
        kms.DecapsulateRequest(**request)
        self.calls.append({"op": "decapsulate", "request": request})
        return self.decapsulate_answer(request)

    async def asymmetric_decrypt(self, request):
        kms.AsymmetricDecryptRequest(**request)
        self.calls.append({"op": "asymmetric_decrypt", "request": request})
        return self.decrypt_answer(request)

    async def get_public_key(self, request):
        kms.GetPublicKeyRequest(**request)
        self.calls.append({"op": "get_public_key", "request": request})
        return self.public_key_answer(request)


@pytest.fixture
def sdk() -> CapturingKms:
    return CapturingKms()


@pytest.fixture
def opener(sdk) -> GcpKmsNoteOpener:
    return GcpKmsNoteOpener(KEY, client=sdk)


def assert_ciphertext_request(request: Dict[str, Any], enc: bytes) -> None:
    assert request["name"] == KEY
    assert request["ciphertext"] == enc and request["ciphertext_crc32c"] == crc(enc)


async def test_an_xwing_note_is_decapsulated_with_name_ciphertext_and_crc_then_decrypted(opener, sdk):
    sealed = seal(PCM, chunk_size=65536)
    enc = bytes([7]) * 1120

    opened = await opener.open(sealed)

    assert [c["op"] for c in sdk.calls] == ["decapsulate"]
    assert_ciphertext_request(sdk.calls[0]["request"], enc)
    assert opened.pcm == PCM and opened.cut_short is False and opened.header.kem is NoteKem.XWING


async def test_an_rsa_note_goes_through_asymmetric_decrypt(opener, sdk):
    sealed = seal(PCM[:1000], kem=NoteKem.RSA_OAEP_3072_SHA256)

    opened = await opener.open(sealed)

    assert [c["op"] for c in sdk.calls] == ["asymmetric_decrypt"]
    assert_ciphertext_request(sdk.calls[0]["request"], bytes([7]) * 384)
    assert opened.pcm == PCM[:1000]


async def test_a_wrong_secret_crc_is_refused_as_transient(opener, sdk):
    sdk.decapsulate_answer = lambda r: kms.DecapsulateResponse(
        shared_secret=sdk.secret, shared_secret_crc32c=crc(sdk.secret) ^ 1, verified_ciphertext_crc32c=True)
    with pytest.raises(NoteOpenUnavailable, match="CRC32C"):
        await opener.open(seal(PCM[:100]))


async def test_a_ciphertext_crc_kms_did_not_verify_is_refused(opener, sdk):
    sdk.decapsulate_answer = lambda r: kms.DecapsulateResponse(
        shared_secret=sdk.secret, shared_secret_crc32c=crc(sdk.secret), verified_ciphertext_crc32c=False)
    with pytest.raises(NoteOpenUnavailable, match="not verified"):
        await opener.open(seal(PCM[:100]))


async def test_a_31_byte_secret_is_refused(opener, sdk):
    short = sdk.secret[:31]
    sdk.decapsulate_answer = lambda r: kms.DecapsulateResponse(
        shared_secret=short, shared_secret_crc32c=crc(short), verified_ciphertext_crc32c=True)
    with pytest.raises(NoteOpenUnavailable, match="32 bytes"):
        await opener.open(seal(PCM[:100]))


async def test_an_rsa_answer_with_a_wrong_crc_is_refused(opener, sdk):
    sdk.decrypt_answer = lambda r: kms.AsymmetricDecryptResponse(
        plaintext=sdk.secret, plaintext_crc32c=crc(sdk.secret) ^ 1, verified_ciphertext_crc32c=True)
    with pytest.raises(NoteOpenUnavailable):
        await opener.open(seal(PCM[:100], kem=NoteKem.RSA_OAEP_3072_SHA256))


async def test_a_header_naming_another_key_version_never_reaches_kms(opener, sdk):
    with pytest.raises(NoteOpenError) as err:
        await opener.open(seal(PCM[:100], key_version="2"))

    assert err.value.code == "unknown_key_version" and sdk.calls == []


async def test_a_bad_envelope_never_reaches_kms(opener, sdk):
    with pytest.raises(NoteOpenError) as err:
        await opener.open(b"not a note")

    assert err.value.code == "bad_magic" and sdk.calls == []


async def test_kms_refusing_the_ciphertext_is_a_permanent_note_error(opener, sdk):
    def refuse(request):
        raise gax.InvalidArgument("bad ciphertext")

    sdk.decapsulate_answer = refuse
    with pytest.raises(NoteOpenError) as err:
        await opener.open(seal(PCM[:100]))
    assert err.value.code == "kms_refused"


async def test_a_kms_outage_propagates_for_a_retry(opener, sdk):
    def down(request):
        raise gax.ServiceUnavailable("down")

    sdk.decapsulate_answer = down
    with pytest.raises(gax.ServiceUnavailable):
        await opener.open(seal(PCM[:100]))


async def test_the_xwing_public_key_is_requested_raw_checked_and_cached(opener, sdk):
    first = await opener.public_key()
    second = await opener.public_key()

    assert (first.key_version, first.kem, first.public_key) == ("1", NoteKem.XWING, XWING_PUBLIC)
    assert second is first
    [call] = sdk.calls
    assert call["request"] == {"name": KEY, "public_key_format": kms.PublicKey.PublicKeyFormat.XWING_RAW_BYTES}


async def test_a_public_key_with_a_wrong_crc_is_refused(opener, sdk):
    sdk.public_key_answer = lambda r: kms.PublicKey(algorithm=ALGS.KEM_XWING, public_key=kms.ChecksummedData(
        data=XWING_PUBLIC, crc32c_checksum=crc(XWING_PUBLIC) ^ 1))
    with pytest.raises(NoteOpenUnavailable, match="CRC32C"):
        await opener.public_key()


async def test_an_rsa_public_key_is_sent_as_der(opener, sdk):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    public = rsa.generate_private_key(65537, 3072).public_key()
    pem = public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)

    def answer(request):
        if "public_key_format" in request:
            raise gax.InvalidArgument("no raw format for an RSA key")
        return kms.PublicKey(algorithm=ALGS.RSA_DECRYPT_OAEP_3072_SHA256, pem=pem.decode(), pem_crc32c=crc(pem))

    sdk.public_key_answer = answer

    key = await opener.public_key()

    assert (key.kem, key.public_key) == (NoteKem.RSA_OAEP_3072_SHA256, der)
    assert "public_key_format" not in sdk.calls[-1]["request"]


def test_a_key_version_name_must_be_a_version_resource():
    with pytest.raises(ValueError):
        GcpKmsNoteOpener("projects/p/locations/l/keyRings/r/cryptoKeys/k")


# ---------------------------------------------------------------------------------------------- decrypt_note (pure)

def test_decrypt_note_returns_the_pcm_of_a_finished_recording():
    opened = decrypt_note(seal(PCM, chunk_size=40000), FIXED_SECRET)
    assert opened.pcm == PCM and opened.cut_short is False


def test_a_finished_empty_recording_opens_to_no_audio():
    opened = decrypt_note(seal(b""), FIXED_SECRET)
    assert opened.pcm == b"" and opened.cut_short is False


def test_a_note_without_the_final_flag_opens_cut_short():
    opened = decrypt_note(seal(PCM, chunk_size=40000, finish=False), FIXED_SECRET)
    assert opened.pcm == PCM and opened.cut_short is True


def test_a_truncated_tail_keeps_what_authenticated_and_is_cut_short():
    opened = decrypt_note(seal(PCM, chunk_size=40000, finish=False, truncate_tail=5), FIXED_SECRET)
    assert opened.pcm == PCM[:80000] and opened.cut_short is True


def test_a_flipped_byte_in_a_middle_chunk_fails_authentication():
    sealed = bytearray(seal(PCM, chunk_size=30000))
    sealed[len(build_header()) + 4 + 30016 + 4 + 10] ^= 1      # inside the second chunk's ciphertext
    with pytest.raises(NoteOpenError) as err:
        decrypt_note(bytes(sealed), FIXED_SECRET)
    assert err.value.code == "chunk_auth"


def test_a_changed_header_byte_fails_every_chunk_through_the_aad():
    sealed = bytearray(seal(PCM[:100]))
    sealed[22 + 1 + 1 + 2 + 5] ^= 1      # a byte of `enc`: the AAD is the hash of the whole header
    with pytest.raises(NoteOpenError) as err:
        decrypt_note(bytes(sealed), FIXED_SECRET)
    assert err.value.code == "chunk_auth"


def test_a_wrong_secret_fails_authentication():
    with pytest.raises(NoteOpenError) as err:
        decrypt_note(seal(PCM[:100]), bytes(32))
    assert err.value.code == "chunk_auth"


def test_trailing_bytes_after_the_flagged_chunk_raise():
    with pytest.raises(NoteOpenError) as err:
        decrypt_note(seal(PCM[:100]) + b"\x00\x00", FIXED_SECRET)
    assert err.value.code == "bad_field"


def test_a_whole_frame_after_the_flagged_chunk_raises():
    first = seal(PCM[:100])
    extra = seal(PCM[:100], chunk_size=100)[len(build_header()):]
    with pytest.raises(NoteOpenError) as err:
        decrypt_note(first + extra, FIXED_SECRET)
    assert err.value.code == "bad_field"


async def test_an_earlier_version_note_is_opened_under_its_own_version_name(sdk):
    current = KEY[:-1] + "2"
    opened = await GcpKmsNoteOpener(current, client=sdk).open(seal(PCM[:100], key_version="1"))

    assert opened.pcm == PCM[:100]
    assert sdk.calls[0]["request"]["name"] == KEY


async def test_a_note_sealed_to_a_newer_version_never_reaches_kms(sdk):
    with pytest.raises(NoteOpenError) as err:
        await GcpKmsNoteOpener(KEY, client=sdk).open(seal(PCM[:100], key_version="2"))
    assert err.value.code == "unknown_key_version" and sdk.calls == []
