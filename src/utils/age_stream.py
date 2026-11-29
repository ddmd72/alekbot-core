"""Passphrase file encryption in the public age v1 format (https://age-encryption.org/v1, scrypt recipient).

A facts backup the server encrypts with `age_encrypt` opens with the standard `age -d` tool, and a file made by `age -p`
opens with `age_decrypt`. The format is implemented here, not shelled out to: only `cryptography` and the stdlib.

File layout: a text header (`age-encryption.org/v1`, one `-> scrypt <salt> <log2 N>` stanza carrying the wrapped file key,
`--- <mac>`), then a 16-byte nonce and the STREAM payload: 64 KiB chunks sealed with ChaCha20-Poly1305, the last one
flagged final in its nonce. The final flag is what makes a cut file fail instead of looking like a shorter valid one.

`age_encrypt` yields the file while its source is consumed and holds about one chunk. If the source raises, the exception
propagates and the final chunk is never written, so what was emitted does not decrypt.
`age_decrypt` works on bytes in memory; every failure is an `AgeDecryptError` with a short fixed reason that never
carries the passphrase or any plaintext. A wrong passphrase and a damaged wrapped key are deliberately the same error.
scrypt blocks the CPU (about a second at the largest work factor): `age_encrypt` runs it in a thread, `age_decrypt` is
synchronous and its caller threads it.
"""
import asyncio
import base64
import binascii
import hashlib
import hmac
import os
from typing import AsyncIterator, List, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

WORK_FACTOR = 18  # scrypt log2(N) we write; also the largest we accept (2**18 * 8 * 128 B = 256 MiB)
CHUNK_SIZE = 64 * 1024

_MAGIC = b"age-encryption.org/v1"
_SCRYPT_LABEL = b"age-encryption.org/v1/scrypt"
_TAG = 16
_SALT_LEN = 16
_NONCE_LEN = 16
_FILE_KEY_LEN = 16
_WRAPPED_KEY_LEN = _FILE_KEY_LEN + _TAG
_BODY_COLUMNS = 64
_MAX_HEADER = 1024


class AgeDecryptError(Exception):
    """The file cannot be opened: wrong passphrase, not an age scrypt file, damaged, truncated, or over a limit. The message never contains the passphrase or any plaintext."""


def _b64(data: bytes) -> bytes:
    return base64.b64encode(data).rstrip(b"=")


def _unb64(text: bytes, reason: str) -> bytes:
    try:
        raw = base64.b64decode(text + b"=" * (-len(text) % 4), validate=True)
    except (binascii.Error, ValueError):
        raise AgeDecryptError(reason) from None
    if _b64(raw) != text:  # age accepts only the canonical unpadded form
        raise AgeDecryptError(reason)
    return raw


def _passphrase_bytes(passphrase: str) -> bytes:
    try:
        return passphrase.encode("utf-8")
    except UnicodeEncodeError:  # its `.object` would carry the whole passphrase: drop it
        raise ValueError("passphrase is not valid text") from None


def _scrypt(passphrase: bytes, salt: bytes, work_factor: int) -> bytes:
    # The accepted work-factor cap (WORK_FACTOR), not maxmem, is what bounds memory; maxmem only has to be enough for it.
    return hashlib.scrypt(
        passphrase,
        salt=_SCRYPT_LABEL + salt,
        n=2 ** work_factor,
        r=8,
        p=1,
        maxmem=128 * 8 * (2 ** work_factor + 2) + 128 * 8 + 2 ** 16,
        dklen=32,
    )


def _hkdf(key: bytes, salt: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt or None, info=info).derive(key)


def _header_mac(file_key: bytes, header_through_dashes: bytes) -> bytes:
    return hmac.new(_hkdf(file_key, b"", b"header"), header_through_dashes, hashlib.sha256).digest()


def _chunk_nonce(counter: int, final: bool) -> bytes:
    return counter.to_bytes(11, "big") + (b"\x01" if final else b"\x00")


def _build_header(file_key: bytes, salt: bytes, wrapped: bytes, work_factor: int) -> bytes:
    body = _b64(wrapped)
    lines = [body[i:i + _BODY_COLUMNS] for i in range(0, len(body), _BODY_COLUMNS)]
    head = (
        _MAGIC + b"\n"
        + b"-> scrypt " + _b64(salt) + b" " + str(work_factor).encode() + b"\n"
        + b"".join(line + b"\n" for line in lines)
        + b"---"
    )
    return head + b" " + _b64(_header_mac(file_key, head)) + b"\n"


async def age_encrypt(parts: AsyncIterator[bytes], passphrase: str, *, work_factor: int = WORK_FACTOR) -> AsyncIterator[bytes]:
    """Yields the age file while `parts` is consumed; holds at most one chunk. If `parts` raises, the exception propagates and no final chunk is written (the file then fails to decrypt as truncated)."""
    if type(work_factor) is not int or not 1 <= work_factor <= WORK_FACTOR:
        raise ValueError("work_factor out of range")
    secret = _passphrase_bytes(passphrase)
    salt = os.urandom(_SALT_LEN)
    file_key = os.urandom(_FILE_KEY_LEN)
    wrap_key = await asyncio.to_thread(_scrypt, secret, salt, work_factor)
    wrapped = ChaCha20Poly1305(wrap_key).encrypt(bytes(12), file_key, None)
    nonce = os.urandom(_NONCE_LEN)
    payload = ChaCha20Poly1305(_hkdf(file_key, nonce, b"payload"))

    yield _build_header(file_key, salt, wrapped, work_factor) + nonce

    buffer = bytearray()
    counter = 0
    async for part in parts:
        buffer += part
        # A chunk is sealed as non-final only while more data is known to follow it.
        while len(buffer) > CHUNK_SIZE:
            chunk = bytes(buffer[:CHUNK_SIZE])
            del buffer[:CHUNK_SIZE]
            yield payload.encrypt(_chunk_nonce(counter, False), chunk, None)
            counter += 1
    yield payload.encrypt(_chunk_nonce(counter, True), bytes(buffer), None)


def _parse_header(data: bytes) -> Tuple[bytes, int, bytes, bytes, int]:
    """Returns (salt, work_factor, wrapped key, mac, header length). Raises AgeDecryptError."""
    end = data.find(b"\n", 0, _MAX_HEADER)
    if end < 0 or data[:end] != _MAGIC:
        raise AgeDecryptError("not an age file")
    lines: List[bytes] = []
    pos = end + 1
    while len(lines) < 3:
        nl = data.find(b"\n", pos, pos + _MAX_HEADER)
        if nl < 0:
            raise AgeDecryptError("header is truncated or malformed")
        lines.append(data[pos:nl])
        pos = nl + 1
    stanza, body, trailer = lines
    fields = stanza.split(b" ")
    if len(fields) != 4 or fields[0] != b"->" or fields[1] != b"scrypt":
        raise AgeDecryptError("not a passphrase (scrypt) age file")
    salt = _unb64(fields[2], "header is malformed")
    if len(salt) != _SALT_LEN:
        raise AgeDecryptError("header is malformed")
    digits = fields[3]
    if not digits.isdigit() or not digits.isascii() or digits.startswith(b"0"):
        raise AgeDecryptError("header is malformed")
    work_factor = int(digits)
    if work_factor > WORK_FACTOR:
        raise AgeDecryptError("scrypt work factor is above the supported maximum")
    if work_factor < 1:
        raise AgeDecryptError("header is malformed")
    wrapped = _unb64(body, "header is malformed")
    if len(wrapped) != _WRAPPED_KEY_LEN or len(body) >= _BODY_COLUMNS:
        raise AgeDecryptError("header is malformed")
    if not trailer.startswith(b"--- "):
        raise AgeDecryptError("header is malformed")
    mac = _unb64(trailer[4:], "header is malformed")
    return salt, work_factor, wrapped, mac, pos


def age_decrypt(data: bytes, passphrase: str, *, max_plaintext: int) -> bytes:
    """The whole plaintext, or AgeDecryptError. Refuses (before running scrypt) a work factor above WORK_FACTOR, and refuses a payload whose plaintext would exceed max_plaintext."""
    salt, work_factor, wrapped, mac, header_len = _parse_header(data)
    sealed = len(data) - header_len - _NONCE_LEN
    if sealed < _TAG:
        raise AgeDecryptError("payload is truncated")
    stride = CHUNK_SIZE + _TAG
    chunks = -(-sealed // stride)
    if sealed - chunks * _TAG > max_plaintext:
        raise AgeDecryptError("plaintext is larger than the allowed maximum")

    try:
        secret = _passphrase_bytes(passphrase)
    except ValueError:
        raise AgeDecryptError("passphrase is not valid text") from None
    wrap_key = _scrypt(secret, salt, work_factor)
    try:
        file_key = ChaCha20Poly1305(wrap_key).decrypt(bytes(12), wrapped, None)
    except InvalidTag:
        raise AgeDecryptError("wrong passphrase or damaged file") from None
    through_dashes = data[: header_len - len(b" ") - len(_b64(mac)) - 1]
    if not hmac.compare_digest(_header_mac(file_key, through_dashes), mac):
        raise AgeDecryptError("header check failed")

    nonce = data[header_len:header_len + _NONCE_LEN]
    payload = ChaCha20Poly1305(_hkdf(file_key, nonce, b"payload"))
    body = memoryview(data)[header_len + _NONCE_LEN:]
    out = bytearray()
    last = 0
    try:
        for counter in range(chunks):
            final = counter == chunks - 1
            piece = bytes(body[counter * stride:(counter + 1) * stride])
            opened = payload.decrypt(_chunk_nonce(counter, final), piece, None)
            last = len(opened)
            out += opened
    except InvalidTag:
        raise AgeDecryptError("payload is damaged or truncated") from None
    if last == 0 and chunks > 1:  # an empty final chunk is only valid as the whole file
        raise AgeDecryptError("payload is damaged or truncated")
    return bytes(out)
