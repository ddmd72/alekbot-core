"""Passphrase file encryption in the public age v1 format (https://age-encryption.org/v1, scrypt recipient).

A facts backup the server encrypts with `age_encrypt` opens with the standard `age -d` tool, and a file made by `age -p`
opens through `age_open` and `age_decrypt_chunks`. The format is implemented here, not shelled out to: only `cryptography` and the stdlib.

File layout: a text header (`age-encryption.org/v1`, one `-> scrypt <salt> <log2 N>` stanza carrying the wrapped file key,
`--- <mac>`), then a 16-byte nonce and the STREAM payload: 64 KiB chunks sealed with ChaCha20-Poly1305, the last one
flagged final in its nonce. The final flag is what makes a cut file fail instead of looking like a shorter valid one.

`age_encrypt` yields the file while its source is consumed and holds about one chunk. If the source raises, the exception
propagates and the final chunk is never written, so what was emitted does not decrypt.
Decryption is stateless so that a large file can be opened in slices: `age_open(head, passphrase)` turns the header and
passphrase into the payload key and the offset of the first sealed chunk; `age_decrypt_chunks(key, first_index, sealed,
final=...)` then opens a run of whole chunks by key and counter. The caller must send the file's last chunk with
final=True and every earlier chunk with final=False: that flag is what exposes a truncated file. Every failure is an
`AgeDecryptError` with a short fixed reason that never carries the passphrase, the key or any plaintext. A wrong
passphrase and a damaged wrapped key are deliberately the same error.
scrypt blocks the CPU (about a second at the largest work factor): `age_encrypt` runs it in a thread, `age_open` is
synchronous and its caller threads it.
"""
import asyncio
import base64
import binascii
import hashlib
import hmac
import os
from dataclasses import dataclass, field
from typing import AsyncIterator, List, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

WORK_FACTOR = 18  # scrypt log2(N) we write; also the largest we accept (2**18 * 8 * 128 B = 256 MiB)
CHUNK_SIZE = 64 * 1024
SEALED_CHUNK_SIZE = CHUNK_SIZE + 16  # public: the slicing arithmetic of callers

_MAGIC = b"age-encryption.org/v1"
_SCRYPT_LABEL = b"age-encryption.org/v1/scrypt"
_TAG = 16
_MAX_COUNTER = 2 ** 88
_SALT_LEN = 16
_NONCE_LEN = 16
_FILE_KEY_LEN = 16
_WRAPPED_KEY_LEN = _FILE_KEY_LEN + _TAG
_BODY_COLUMNS = 64
_MAX_HEADER = 1024


@dataclass(frozen=True)
class AgeOpened:
    payload_key: bytes = field(repr=False)  # 32 bytes; kept out of repr
    payload_offset: int  # header length + the 16-byte nonce: where the first sealed chunk starts


class AgeDecryptError(Exception):
    """The file cannot be opened: wrong passphrase, not an age scrypt file, damaged, truncated, or over a limit. The message never contains the passphrase or any plaintext."""


def _b64(data: bytes) -> bytes:
    return base64.b64encode(data).rstrip(b"=")


def _unb64(text: bytes, reason: str) -> bytes:
    # Never raise inside an `except` block: the raised error would carry the caught one as `__context__`.
    raw = None
    try:
        raw = base64.b64decode(text + b"=" * (-len(text) % 4), validate=True)
    except (binascii.Error, ValueError):
        raw = None  # refused below, outside the handler
    if raw is None or _b64(raw) != text:  # age accepts only the canonical unpadded form
        raise AgeDecryptError(reason)
    return raw


def _passphrase_bytes(passphrase: str) -> Optional[bytes]:
    """None for a passphrase that is not valid text. A UnicodeEncodeError's `.object` is the whole passphrase, so it is
    caught here and never becomes the `__context__` of anything raised."""
    try:
        return passphrase.encode("utf-8")
    except UnicodeEncodeError:
        return None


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
    if secret is None:
        raise ValueError("passphrase is not valid text")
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


def age_open(head: bytes, passphrase: str) -> AgeOpened:
    """Sync, ~1 s of scrypt (callers thread it). `head` is the first bytes of the file (at least header + nonce; extra bytes after them are ignored). Parses the header, refuses a work factor above WORK_FACTOR before scrypt, unwraps the file key, checks the header MAC, derives the payload key. AgeDecryptError with fixed reasons; a head that ends before the nonce is complete is refused."""
    salt, work_factor, wrapped, mac, header_len = _parse_header(head)
    if len(head) < header_len + _NONCE_LEN:
        raise AgeDecryptError("payload is truncated")
    secret = _passphrase_bytes(passphrase)
    if secret is None:
        raise AgeDecryptError("passphrase is not valid text")
    wrap_key = _scrypt(secret, salt, work_factor)
    file_key = None
    try:
        file_key = ChaCha20Poly1305(wrap_key).decrypt(bytes(12), wrapped, None)
    except InvalidTag:
        file_key = None  # refused below, outside the handler
    if file_key is None:
        raise AgeDecryptError("wrong passphrase or damaged file")
    through_dashes = head[: header_len - len(b" ") - len(_b64(mac)) - 1]
    if not hmac.compare_digest(_header_mac(file_key, through_dashes), mac):
        raise AgeDecryptError("header check failed")
    nonce = head[header_len:header_len + _NONCE_LEN]
    return AgeOpened(payload_key=_hkdf(file_key, nonce, b"payload"), payload_offset=header_len + _NONCE_LEN)


def age_decrypt_chunks(payload_key: bytes, first_index: int, sealed: bytes, *, final: bool) -> bytes:
    """Decrypts a run of whole sealed chunks whose first has counter `first_index`. Every chunk of the run except a final one must be exactly SEALED_CHUNK_SIZE; with final=False every chunk is full and none is opened as final; with final=True the LAST chunk of the run is opened with the final flag (it may be shorter, at least 16 bytes) and the others as non-final. An empty final chunk (16 bytes) is accepted only when its counter is 0. Refuses: an empty `sealed`, a key that is not 32 bytes, a negative index, a counter reaching 2**88, any tag failure. AgeDecryptError, fixed reasons, never key or plaintext in the message."""
    if not isinstance(payload_key, bytes) or len(payload_key) != 32:
        raise AgeDecryptError("payload key is invalid")
    if type(first_index) is not int or first_index < 0:
        raise AgeDecryptError("chunk index is invalid")
    if not isinstance(sealed, (bytes, bytearray, memoryview)):
        raise AgeDecryptError("payload is invalid")
    if not sealed:
        raise AgeDecryptError("payload is truncated")
    chunks = -(-len(sealed) // SEALED_CHUNK_SIZE)
    if first_index + chunks > _MAX_COUNTER:
        raise AgeDecryptError("chunk index is invalid")
    last_len = len(sealed) - (chunks - 1) * SEALED_CHUNK_SIZE
    if (not final and last_len != SEALED_CHUNK_SIZE) or last_len < _TAG:
        raise AgeDecryptError("payload is damaged or truncated")
    aead = ChaCha20Poly1305(payload_key)
    view = memoryview(sealed)
    out = bytearray()
    damaged = False
    try:
        for i in range(chunks):
            is_final = final and i == chunks - 1
            piece = bytes(view[i * SEALED_CHUNK_SIZE:(i + 1) * SEALED_CHUNK_SIZE])
            out += aead.decrypt(_chunk_nonce(first_index + i, is_final), piece, None)
    except InvalidTag:
        damaged = True
    if damaged:
        raise AgeDecryptError("payload is damaged or truncated")
    if final and last_len == _TAG and first_index + chunks - 1 != 0:  # an empty final chunk is only valid as the whole file
        raise AgeDecryptError("payload is damaged or truncated")
    return bytes(out)
