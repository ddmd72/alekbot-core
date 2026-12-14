"""A reference SEALER for `.vnote` notes: the phone's side of the format (docs/10_rfcs/VOICE_NOTES_RFC.md §7.3), written
only on `cryptography` primitives and the domain's nonce/AAD helpers so the server's reader is tested against an
independent writer. No KEM is run here: a test passes the shared secret and the `enc` bytes it likes (the KEM step is
exercised only against the mocked KMS client). `FakeNoteOpener` returns a fixed shared secret instead of calling KMS and then
runs the real `decrypt_note`."""
import struct
import uuid
from datetime import datetime, timezone
from typing import Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from src.adapters.gcp_kms_note_opener_adapter import decrypt_note
from src.domain.voice_note_envelope import NoteHeader, NoteKem, chunk_nonce, header_aad, parse_header
from src.ports.sealed_note_opener_port import OpenedNote, SealedNoteKey, SealedNoteOpenerPort

FIXED_SECRET = bytes(range(32))
FIXED_NOTE_ID = uuid.UUID("9f1c2a3b-7d4e-4f5a-8b6c-1d2e3f4a5b6c")
FIXED_NONCE_PREFIX = bytes(range(0xA0, 0xA7))
RECORDED_AT = datetime(2026, 12, 14, 9, 30, tzinfo=timezone.utc)
ENC_BYTES = {NoteKem.XWING: 1120, NoteKem.RSA_OAEP_3072_SHA256: 384}


def build_header(*, note_id: uuid.UUID = FIXED_NOTE_ID, kem: NoteKem = NoteKem.XWING, key_version: str = "1",
                 enc: Optional[bytes] = None, recorded_at: datetime = RECORDED_AT, utc_offset_min: int = 0,
                 nonce_prefix: bytes = FIXED_NONCE_PREFIX, magic: bytes = b"ALVN", version: int = 1,
                 codec: int = 1, sample_rate: int = 16000, channels: int = 1) -> bytes:
    enc = enc if enc is not None else bytes([7]) * ENC_BYTES[kem]
    key = key_version.encode("ascii")
    ms = int((recorded_at - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds() * 1000)
    return (magic + struct.pack(">BB", version, int(kem)) + note_id.bytes + struct.pack(">B", len(key)) + key
            + struct.pack(">H", len(enc)) + enc + struct.pack(">qhBIB", ms, utc_offset_min, codec, sample_rate, channels)
            + nonce_prefix)


def seal(pcm: bytes, *, shared_secret: bytes = FIXED_SECRET, chunk_size: int = 32000, finish: bool = True,
         truncate_tail: int = 0, header: Optional[bytes] = None, **header_fields: object) -> bytes:
    """The `.vnote` bytes of `pcm`. `finish=False` leaves no flagged chunk (a recording cut short); `truncate_tail=n`
    drops the last n bytes of the output (an interrupted write)."""
    raw_header = header if header is not None else build_header(**header_fields)  # type: ignore[arg-type]
    parsed, _ = parse_header(raw_header)
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=parsed.note_id.bytes,
               info=b"alek-voice-note-v1|" + parsed.key_version.encode("ascii")).derive(shared_secret)
    aead, aad = AESGCM(key), header_aad(parsed)
    pieces = [pcm[i:i + chunk_size] for i in range(0, len(pcm), chunk_size)] or []
    if finish and not pieces:
        pieces = [b""]
    out = bytearray(raw_header)
    for counter, piece in enumerate(pieces):
        last = finish and counter == len(pieces) - 1
        sealed = aead.encrypt(chunk_nonce(parsed.nonce_prefix, counter, last), piece, aad)
        out += struct.pack(">I", len(sealed)) + sealed
    return bytes(out[:len(out) - truncate_tail]) if truncate_tail else bytes(out)


class FakeNoteOpener(SealedNoteOpenerPort):
    """Opens with a fixed shared secret through the real `decrypt_note`; `fail` is raised by `open` when set."""

    def __init__(self, shared_secret: bytes = FIXED_SECRET, key_version: str = "1") -> None:
        self._secret = shared_secret
        self._version = key_version
        self.fail: Optional[Exception] = None
        self.opened = 0

    async def open(self, sealed: bytes) -> OpenedNote:
        self.opened += 1
        if self.fail is not None:
            raise self.fail
        return decrypt_note(sealed, self._secret)

    async def public_key(self) -> SealedNoteKey:
        return SealedNoteKey(self._version, NoteKem.XWING, bytes(1216))
