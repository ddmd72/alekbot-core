"""The `.vnote` byte format of a sealed voice note (docs/10_rfcs/VOICE_NOTES_RFC.md §7.3), read side, pure.

The phone seals one note before it leaves the device: a header, then length-prefixed AES-256-GCM chunks. The key of the
chunks comes from a KEM shared secret (a Cloud KMS key whose private half never leaves KMS), through HKDF. Domain may not
import a crypto library, so this module holds only the bytes' arithmetic: parsing the header, the HKDF inputs (`note_key_salt`,
`note_key_info`), the AAD (`header_aad`), the per-chunk nonce (`chunk_nonce`) and the chunk framing (`iter_chunks`). The
HKDF and AES-GCM calls themselves live in the KMS adapter.

Layout (integers big-endian): magic `ALVN` (4), version (1), kem (1), note id (16 raw UUID bytes), key version (u8
length 1..10, then ASCII digits), `enc` (u16 length, then bytes: 1120 for X-Wing, 384 for RSA-OAEP-3072), recorded-at in
unix milliseconds (i64), the phone's UTC offset in minutes (i16, -840..840), codec (1 = PCM s16le), sample rate (u32,
16000 or 24000; every reader takes the note's own rate), channels (u8, 1), nonce prefix (7). The AAD of every chunk is
SHA-256 of the exact header bytes, so a changed header field makes every chunk fail authentication. Then chunks: u32
sealed length (16..65552), then ciphertext and tag. The nonce is the prefix, a u32 chunk counter from 0 and a flag byte
(1 on the last chunk of a finished recording, else 0).

A frame that runs past the end is a recording cut short in the middle of a write: `iter_chunks` ignores it.

Public interface:
    NoteKem, NoteHeader, EnvelopeError
    parse_header(blob) -> (NoteHeader, chunk_offset)
    note_key_info(header) -> bytes;  note_key_salt(header) -> bytes;  header_aad(header) -> bytes
    chunk_nonce(prefix, counter, last) -> bytes;  iter_chunks(blob, offset) -> Iterator[bytes]
"""
import hashlib
import re
import struct
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import IntEnum
from typing import Iterator, Optional, Tuple

MAGIC = b"ALVN"
VERSION = 1
CODEC_PCM_S16LE = 1
SAMPLE_RATES = frozenset({16000, 24000})    # 16 kHz: notes the first app build queued; 24 kHz: the transcriber's rate
CHANNELS = 1
SAMPLE_BYTES = 2                            # one s16le sample
NONCE_PREFIX_BYTES = 7
TAG_BYTES = 16
MAX_CHUNK_PLAINTEXT = 65536
MIN_SEALED_CHUNK = TAG_BYTES
MAX_SEALED_CHUNK = MAX_CHUNK_PLAINTEXT + TAG_BYTES
MAX_UTC_OFFSET_MIN = 840
_KEY_VERSION_MAX_DIGITS = 10
_KEY_INFO_PREFIX = b"alek-voice-note-v1|"
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


class NoteKem(IntEnum):
    XWING = 1
    RSA_OAEP_3072_SHA256 = 2


_ENC_BYTES = {NoteKem.XWING: 1120, NoteKem.RSA_OAEP_3072_SHA256: 384}


class EnvelopeError(ValueError):
    """A blob that is not a valid sealed note; `code` is stable: bad_magic, bad_version, bad_field, truncated."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


_KEY_VERSION_NUMBER = re.compile(r"^[1-9][0-9]{0,9}$")


def key_version_number(version: str) -> Optional[int]:
    """A KMS key version as the number it is, or None when it is not written as one (no sign, no leading zero)."""
    return int(version) if _KEY_VERSION_NUMBER.match(version) else None


@dataclass(frozen=True)
class NoteHeader:
    version: int
    kem: NoteKem
    note_id: uuid.UUID
    key_version: str
    enc: bytes
    recorded_at: datetime
    utc_offset_min: int
    codec: int
    sample_rate: int
    channels: int
    nonce_prefix: bytes
    raw: bytes                  # the exact header bytes: the AAD is their hash


class _Reader:
    def __init__(self, blob: bytes) -> None:
        self._blob = blob
        self.pos = 0

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self._blob):
            raise EnvelopeError("truncated")
        out = self._blob[self.pos:self.pos + n]
        self.pos += n
        return out

    def unpack(self, fmt: str) -> int:
        value: int = struct.unpack(">" + fmt, self.take(struct.calcsize(">" + fmt)))[0]
        return value


def parse_header(blob: bytes) -> Tuple[NoteHeader, int]:
    """The header of `blob` and the offset where its chunks start. EnvelopeError on any defect."""
    r = _Reader(blob)
    if r.take(4) != MAGIC:
        raise EnvelopeError("bad_magic")
    version = r.unpack("B")
    if version != VERSION:
        raise EnvelopeError("bad_version")
    try:
        kem = NoteKem(r.unpack("B"))
    except ValueError:
        raise EnvelopeError("bad_field") from None
    note_id = uuid.UUID(bytes=r.take(16))
    key_len = r.unpack("B")
    key_bytes = r.take(key_len) if 1 <= key_len <= _KEY_VERSION_MAX_DIGITS else b""
    if not key_bytes or not key_bytes.isascii() or not key_bytes.isdigit():
        raise EnvelopeError("bad_field")
    enc = r.take(r.unpack("H"))
    if len(enc) != _ENC_BYTES[kem]:
        raise EnvelopeError("bad_field")
    recorded_ms = r.unpack("q")
    offset_min = r.unpack("h")
    codec, rate, channels = r.unpack("B"), r.unpack("I"), r.unpack("B")
    nonce_prefix = r.take(NONCE_PREFIX_BYTES)
    if (abs(offset_min) > MAX_UTC_OFFSET_MIN or codec != CODEC_PCM_S16LE or rate not in SAMPLE_RATES
            or channels != CHANNELS):
        raise EnvelopeError("bad_field")
    try:
        recorded_at = _EPOCH + timedelta(milliseconds=recorded_ms)
    except OverflowError:
        raise EnvelopeError("bad_field") from None
    header = NoteHeader(version, kem, note_id, key_bytes.decode("ascii"), enc, recorded_at, offset_min, codec, rate,
                        channels, nonce_prefix, blob[:r.pos])
    return header, r.pos


def note_key_info(header: NoteHeader) -> bytes:
    """The HKDF info of the note key: a version tag and the KMS key version's digits."""
    return _KEY_INFO_PREFIX + header.key_version.encode("ascii")


def note_key_salt(header: NoteHeader) -> bytes:
    """The HKDF salt of the note key: the 16 raw note id bytes."""
    return header.note_id.bytes


def header_aad(header: NoteHeader) -> bytes:
    """The AAD of every chunk: SHA-256 of the exact header bytes."""
    return hashlib.sha256(header.raw).digest()


def chunk_nonce(prefix: bytes, counter: int, last: bool) -> bytes:
    """The 12-byte GCM nonce of chunk `counter`: prefix (7), counter (u32), flag (1 on the last chunk)."""
    if len(prefix) != NONCE_PREFIX_BYTES or not 0 <= counter < 2 ** 32:
        raise ValueError("a nonce is a 7-byte prefix and a u32 counter")
    return prefix + struct.pack(">IB", counter, 1 if last else 0)


def iter_chunks(blob: bytes, offset: int) -> Iterator[bytes]:
    """The sealed chunks (ciphertext and tag) from `offset`. A truncated tail frame ends the walk silently; a complete
    frame's declared length outside 16..65552 is EnvelopeError("bad_field")."""
    pos = offset
    while pos + 4 <= len(blob):
        length = struct.unpack(">I", blob[pos:pos + 4])[0]
        if not MIN_SEALED_CHUNK <= length <= MAX_SEALED_CHUNK:
            raise EnvelopeError("bad_field")
        if pos + 4 + length > len(blob):
            return
        yield blob[pos + 4:pos + 4 + length]
        pos += 4 + length
