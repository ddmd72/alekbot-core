"""GcpKmsNoteOpener — SealedNoteOpenerPort over a Cloud KMS key version (docs/10_rfcs/VOICE_NOTES_RFC.md §6.3, §7).

The note's header carries `enc`, the KEM ciphertext; KMS recovers the 32-byte shared secret from it (X-Wing
`decapsulate`, or `asymmetric_decrypt` of an RSA-OAEP-3072 key), the private key never leaving KMS. From the secret the
chunk key is HKDF-SHA256 (salt: the note id, info: a version tag and the key version), and each chunk is AES-256-GCM
under the nonce and AAD the envelope module defines. `decrypt_note` is that pure part (no KMS), run in a thread: a
note is up to 12 MB and the service has 2 vCPUs.

Every KMS request carries the CRC32C of its ciphertext and every answer's checksums are verified (Cloud KMS data-integrity
guidelines); a mismatch is `NoteOpenUnavailable` (transient), never a degraded value. A key version a header names that is
newer than this adapter's (or not a number) never reaches KMS; an earlier one is opened under its own version name. The key version's resource name is configuration, never a tracked value.

The client is created on first use, inside the running event loop (like `GcpKmsCipherAdapter`); the public key is fetched
once and kept under an `asyncio.Lock`.
"""
import asyncio
import re
from typing import Any, Optional

import google_crc32c
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from google.api_core import exceptions as gax
from google.cloud import kms

from ..domain.voice_note_envelope import (EnvelopeError, NoteHeader, NoteKem, chunk_nonce, header_aad, iter_chunks,
                                          key_version_number,
                                          note_key_info, note_key_salt, parse_header)
from ..ports.sealed_note_opener_port import (NoteOpenError, NoteOpenUnavailable, OpenedNote, SealedNoteKey,
                                             SealedNoteOpenerPort)
from ..utils.logger import logger

_VERSION_NAME = re.compile(r"/cryptoKeyVersions/(\d{1,10})$")
_SHARED_SECRET_BYTES = 32


def _crc32c(data: bytes) -> int:
    return int(google_crc32c.value(data))


def decrypt_note(sealed: bytes, shared_secret: bytes) -> OpenedNote:
    """Open every chunk of `sealed` under `shared_secret` (pure: no KMS). The final-flag rules: a chunk is tried with flag 0,
    then flag 1; a flagged chunk must end the blob, with no byte after it (bad_field); no flagged chunk means the recording
    was cut short and what authenticates is returned; a complete frame failing both flags is `chunk_auth`."""
    try:
        header, offset = parse_header(sealed)
        frames = list(iter_chunks(sealed, offset))
    except EnvelopeError as exc:
        raise NoteOpenError(exc.code) from exc
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=note_key_salt(header),
               info=note_key_info(header)).derive(shared_secret)
    aead, aad = AESGCM(key), header_aad(header)
    parts, finished, consumed = [], False, offset
    for counter, frame in enumerate(frames):
        if finished:
            raise NoteOpenError("bad_field")
        plain: Optional[bytes] = None
        for last in (False, True):
            try:
                plain = aead.decrypt(chunk_nonce(header.nonce_prefix, counter, last), frame, aad)
            except InvalidTag:
                continue
            finished = last
            break
        if plain is None:
            raise NoteOpenError("chunk_auth")
        parts.append(plain)
        consumed += 4 + len(frame)
    if finished and consumed != len(sealed):
        raise NoteOpenError("bad_field")
    return OpenedNote(pcm=b"".join(parts), cut_short=not finished, header=header)


class GcpKmsNoteOpener(SealedNoteOpenerPort):

    def __init__(self, key_version_name: str, client: Optional[Any] = None) -> None:
        match = _VERSION_NAME.search(key_version_name)
        if match is None:
            raise ValueError("a voice note key is a Cloud KMS cryptoKeyVersions resource name")
        self._name = key_version_name
        self._version = match.group(1)
        self._client = client
        self._key: Optional[SealedNoteKey] = None
        self._lock = asyncio.Lock()

    def _kms(self) -> Any:
        if self._client is None:
            self._client = kms.KeyManagementServiceAsyncClient()
        return self._client

    # ------------------------------------------------------------------ public key

    async def public_key(self) -> SealedNoteKey:
        async with self._lock:
            if self._key is None:
                self._key = await self._fetch_public_key()
            return self._key

    async def _fetch_public_key(self) -> SealedNoteKey:
        formats = kms.PublicKey.PublicKeyFormat
        try:
            response = await self._kms().get_public_key(
                request={"name": self._name, "public_key_format": formats.XWING_RAW_BYTES})
        except gax.InvalidArgument:
            response = await self._kms().get_public_key(request={"name": self._name})   # an RSA key has no raw format
        except Exception as exc:
            logger.error(f"[VoiceNoteKms] get_public_key failed: {type(exc).__name__}: {exc}")
            raise
        algorithms = kms.CryptoKeyVersion.CryptoKeyVersionAlgorithm
        if response.algorithm == algorithms.KEM_XWING:
            data = bytes(response.public_key.data)
            if response.public_key.crc32c_checksum != _crc32c(data):
                raise self._integrity("get_public_key", "public key CRC32C mismatch")
            return SealedNoteKey(self._version, NoteKem.XWING, data)
        if response.algorithm == algorithms.RSA_DECRYPT_OAEP_3072_SHA256:
            pem = response.pem.encode("ascii")
            if response.pem_crc32c != _crc32c(pem):
                raise self._integrity("get_public_key", "PEM CRC32C mismatch")
            der = serialization.load_pem_public_key(pem).public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
            return SealedNoteKey(self._version, NoteKem.RSA_OAEP_3072_SHA256, der)
        raise RuntimeError("the voice note key is not an X-Wing or RSA-OAEP-3072-SHA256 key")

    # ------------------------------------------------------------------ open

    async def open(self, sealed: bytes) -> OpenedNote:
        try:
            header, _ = parse_header(sealed)
        except EnvelopeError as exc:
            raise NoteOpenError(exc.code) from exc
        sealed_to, current = key_version_number(header.key_version), key_version_number(self._version)
        if sealed_to is None or current is None or sealed_to > current:
            raise NoteOpenError("unknown_key_version")
        # An earlier version is opened under its own resource name (rotation grace period); a disabled one fails in KMS.
        name = _VERSION_NAME.sub(f"/cryptoKeyVersions/{header.key_version}", self._name)
        shared_secret = await self._shared_secret(header, name)
        return await asyncio.to_thread(decrypt_note, sealed, shared_secret)

    async def _shared_secret(self, header: NoteHeader, name: str) -> bytes:
        ciphertext_crc = _crc32c(header.enc)
        request = {"name": name, "ciphertext": header.enc, "ciphertext_crc32c": ciphertext_crc}
        try:
            if header.kem is NoteKem.XWING:
                response = await self._kms().decapsulate(request=request)
                secret, secret_crc = bytes(response.shared_secret), response.shared_secret_crc32c
            else:
                response = await self._kms().asymmetric_decrypt(request=request)
                secret, secret_crc = bytes(response.plaintext), response.plaintext_crc32c
        except gax.InvalidArgument as exc:
            logger.error(f"[VoiceNoteKms] KMS refused the note's ciphertext: {type(exc).__name__}")
            raise NoteOpenError("kms_refused") from exc
        except Exception as exc:
            logger.error(f"[VoiceNoteKms] KMS open failed: {type(exc).__name__}: {exc}")
            raise
        if not response.verified_ciphertext_crc32c:
            raise self._integrity("open", "ciphertext CRC32C not verified by KMS")
        if secret_crc != _crc32c(secret):
            raise self._integrity("open", "shared secret CRC32C mismatch")
        if len(secret) != _SHARED_SECRET_BYTES:
            raise self._integrity("open", "the shared secret is not 32 bytes")
        return secret

    @staticmethod
    def _integrity(op: str, reason: str) -> NoteOpenUnavailable:
        logger.error(f"[VoiceNoteKms] KMS {op} integrity check failed: {reason}")
        return NoteOpenUnavailable(f"KMS {op} integrity check failed: {reason}")
